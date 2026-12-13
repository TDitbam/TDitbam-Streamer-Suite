import threading
from tkinter import TclError, messagebox
from core.app_logger import get_logger, get_config_path
from core.chat_filter import save_filter
from .ui_theme import COLORS
from .logic_app_settings import STARTUP_TASK_PENDING_KEY, AppSettingsMixin  # noqa: F401
from .logic_monitors import MonitorsMixin
from .logic_optimizer_targets import OptimizerTargetsMixin
from optimizer.optimizer_core.config_loader import (
    reset_config as reset_opt_config_file,
    update_popular_games as update_opt_popular_games,
    update_config as update_opt_config,
)
from optimizer.engine.registry import ProcessRegistry
from optimizer.optimizer_core.optimizer_engine import optimize_processes
from optimizer.optimizer_core.cleaner import clean_junk


class AppLogic(OptimizerTargetsMixin, MonitorsMixin, AppSettingsMixin):
    def __init__(self, app, engine, affinity_provider=None):
        self.app = app
        self.affinity_provider = affinity_provider
        self._optimizer_registry = ProcessRegistry()
        self.engine = engine
        self.logger = get_logger("Logic")
        self._cpu_monitor_thread = None
        self._system_metrics_thread = None
        self._process_cpu_cache = {}
        self._optimizer_p_core_count = 0
        self._optimizer_e_core_count = 0
        self._topology_refresh_id = 0
        self._process_refresh_running = False
        self._running_process_names = []
        self._last_process_menu_values = None
        self._process_refresh_after_id = None
        self._update_check_running = False
        self._optimizer_thread = None
        self._optimizer_stop_event = getattr(app, "opt_stop_event", threading.Event())
        self._optimizer_state_lock = threading.Lock()

    def shutdown(self):
        """Stop recurring work before Tk widgets are destroyed."""
        with self._optimizer_state_lock:
            optimizer_event = self._optimizer_stop_event
            optimizer_thread = self._optimizer_thread
        optimizer_event.set()
        self.app.opt_stop_event.set()
        self.app.cpu_monitor_stop_event.set()
        if self._process_refresh_after_id:
            try:
                self.app.after_cancel(self._process_refresh_after_id)
            except (RuntimeError, TclError):
                pass
            self._process_refresh_after_id = None
        self._process_refresh_running = False
        if (
            optimizer_thread
            and optimizer_thread.is_alive()
            and optimizer_thread is not threading.current_thread()
        ):
            optimizer_thread.join(timeout=1.5)
        with self._optimizer_registry.lock:
            self._optimizer_registry.management_enabled = False
            _, pending = self._optimizer_registry.release_inactive({})
            if pending:
                self.logger.warning("Could not restore process settings for PIDs %s", pending)

    def set_game_management(self, enabled):
        """Serialize a global scheduling change with any in-flight enforcement scan."""
        registry = self._optimizer_registry
        with registry.lock:
            self.app.opt_config = update_opt_config(
                lambda cfg: cfg["Settings"].__setitem__("manage_game_cpu", str(enabled))
            )
            registry.management_enabled = enabled
            if enabled:
                return []
            _, pending = registry.release_inactive({})
            return pending

    def restore_windows_defaults(self):
        self.app.cpu_stability.backend.require_admin()
        pending = self.set_game_management(False)
        restored, errors = self.app.cpu_stability.restore_all()
        return restored, errors, pending

    def toggle_tts(self):
        btn_dash = self.app.frames["dashboard"].btn_toggle_tts
        btn_chat = getattr(self.app, "btn_toggle_tts_chat", None)
        
        if btn_dash.cget("state") == "disabled": return

        if not self.app.engine.is_running:
            # A new chat session gets a clean focused tab; All Logs remains a
            # complete application history.
            self.app.frames["dashboard"].clear_log("chat")
        
        btn_dash.configure(state="disabled")
        if btn_chat is not None:
            btn_chat.configure(state="disabled")
        
        def _task():
            try:
                if not self.app.engine.is_running:
                    self.logger.info("Starting Bot Live Chat...")
                    # 1. Save current UI to disk
                    if "chat" in self.app.frames:
                        if not self.save_chat_settings():
                            raise RuntimeError("Could not save chat filter")
                    
                    # 2. Build config dict from the fresh app state (already updated by save_chat_settings)
                    s = "settings"
                    conf = {
                        "yt_enabled": self.app.config.get(s, "yt_enabled", fallback="False"),
                        "yt_id": self.app.config.get(s, "yt_video_id", fallback=""),
                        "tw_enabled": self.app.config.get(s, "tw_enabled", fallback="False"),
                        "tw_channel": self.app.config.get(s, "tw_channel", fallback=""),
                        "tk_enabled": self.app.config.get(s, "tk_enabled", fallback="False"),
                        "tk_username": self.app.config.get(s, "tk_username", fallback=""),
                        "voice": self.app.config.get(s, "voice", fallback="th-TH-PremwadeeNeural"),
                        "voice_provider": self.app.config.get(s, "voice_provider", fallback="edge"),
                        "gtts_language": self.app.config.get(s, "gtts_language", fallback="th"),
                        "gemini_api_key": self.app.config.get(s, "gemini_api_key", fallback=""),
                        "gemini_model": self.app.config.get(s, "gemini_model", fallback="gemini-3.1-flash-tts-preview"),
                        "gemini_voice": self.app.config.get(s, "gemini_voice", fallback="Kore"),
                        "gemini_style": self.app.config.get(s, "gemini_style", fallback="Read the transcript naturally and clearly."),
                        "openai_api_key": self.app.config.get(s, "openai_api_key", fallback=""),
                        "openai_model": self.app.config.get(s, "openai_model", fallback="tts-1"),
                        "openai_voice": self.app.config.get(s, "openai_voice", fallback="alloy"),
                        "openai_instructions": self.app.config.get(s, "openai_instructions", fallback="Speak naturally and clearly."),
                        "openai_speed": self.app.config.get(s, "openai_speed", fallback="1.0"),
                        "delay_per_char": self.app.config.get(s, "delay_per_char", fallback="0.01"),
                        "max_delay": self.app.config.get(s, "max_delay", fallback="0.5"),
                        "speaker_change_delay": self.app.config.get(s, "speaker_change_delay", fallback="0.25"),
                        "auto_translate": self.app.config.get(s, "auto_translate", fallback="False"),
                        "profanity_enabled": self.app.config.get(s, "profanity_enabled", fallback="False")
                    }
                    
                    self.app.engine.start(conf)
                    
                    def _update_ui_start():
                        btn_dash.configure(text=self.app.tr("STOP BOT LIVE CHAT"), fg_color=COLORS["danger"], hover_color=COLORS["danger_hover"], state="normal")
                        if btn_chat is not None:
                            btn_chat.configure(text=self.app.tr("STOP BOT LIVE CHAT"), fg_color=COLORS["danger"], hover_color=COLORS["danger_hover"], state="normal")
                        self.app.frames["dashboard"].status_label.configure(text=self.app.tr("RUNNING"), text_color=COLORS["success"])
                        self.app.notify_windows("Bot Live Chat", self.app.tr("Bot Live Chat started"))
                    
                    self.app.call_in_ui(_update_ui_start)
                else:
                    self.logger.info("Stopping Bot Live Chat...")
                    self.app.engine.stop()
                    
                    def _update_ui_stop():
                        btn_dash.configure(text=self.app.tr("START BOT LIVE CHAT"), fg_color=COLORS["success"], hover_color=COLORS["success_hover"], state="normal")
                        if btn_chat is not None:
                            btn_chat.configure(text=self.app.tr("START BOT LIVE CHAT"), fg_color=COLORS["success"], hover_color=COLORS["success_hover"], state="normal")
                        if not self.app.opt_running:
                            self.app.frames["dashboard"].status_label.configure(text=self.app.tr("IDLE"), text_color=COLORS["muted"])
                        self.app.notify_windows("Bot Live Chat", self.app.tr("Bot Live Chat stopped"))
                    
                    self.app.call_in_ui(_update_ui_stop)
            except Exception as e:
                self.logger.exception(f"TTS Toggle Error: {e}")
                def restore_buttons():
                    btn_dash.configure(state="normal")
                    if btn_chat is not None:
                        btn_chat.configure(state="normal")
                self.app.call_in_ui(restore_buttons)
        
        threading.Thread(target=_task, daemon=True).start()

    def toggle_optimizer(self, interactive=True):
        if self.app.frames["dashboard"].btn_toggle_opt.cget("state") == "disabled": return
        if not self.app.opt_running and not self._app_is_admin():
            # Changing other programs' CPU affinity and priority needs admin
            # rights. An automatic start never shows a prompt.
            if not interactive:
                self.logger.warning("Auto Start Optimizer skipped: administrator rights were not granted")
                return
            if not self.app.ensure_admin("Optimizer"):
                return
        self.app.frames["dashboard"].btn_toggle_opt.configure(state="disabled")
        
        def _task():
            try:
                with self._optimizer_state_lock:
                    running = bool(
                        self._optimizer_thread
                        and self._optimizer_thread.is_alive()
                    )

                if not running:
                    self.logger.info("Starting Optimizer Service...")
                    stop_event = threading.Event()
                    worker = threading.Thread(
                        target=self._run_opt_service,
                        args=(stop_event,),
                        name="OptimizerWorker",
                        daemon=True,
                    )
                    with self._optimizer_state_lock:
                        current = self._optimizer_thread
                        if current and current.is_alive():
                            raise RuntimeError("Optimizer is still stopping")
                        self._optimizer_stop_event = stop_event
                        self.app.opt_stop_event = stop_event
                        self._optimizer_thread = worker
                        self.app.opt_running = True
                    worker.start()
                    self.app.call_in_ui(lambda: self.app.frames["dashboard"].btn_toggle_opt.configure(text=self.app.tr("STOP OPTIMIZER"), fg_color=COLORS["danger"], hover_color=COLORS["danger_hover"], state="normal"))
                    self.app.call_in_ui(lambda: self.app.frames["dashboard"].status_label.configure(text=self.app.tr("RUNNING"), text_color=COLORS["success"]))
                    self.app.call_in_ui(lambda: self.app.notify_windows("Optimizer", self.app.tr("Optimizer started")))
                else:
                    self.logger.info("Stopping Optimizer Service...")
                    with self._optimizer_state_lock:
                        stop_event = self._optimizer_stop_event
                        worker = self._optimizer_thread
                    stop_event.set()
                    # This wait runs outside Tk. Keeping the button disabled
                    # until the worker really exits prevents overlapping runs.
                    if worker and worker is not threading.current_thread():
                        worker.join()
                    with self._optimizer_state_lock:
                        if self._optimizer_thread is worker:
                            self._optimizer_thread = None
                        self.app.opt_running = False
                    self.app.call_in_ui(lambda: self.app.frames["dashboard"].btn_toggle_opt.configure(text=self.app.tr("START OPTIMIZER"), fg_color=COLORS["cyan"], hover_color="#117A8B", state="normal"))
                    if not self.app.engine.is_running:
                        self.app.call_in_ui(lambda: self.app.frames["dashboard"].status_label.configure(text=self.app.tr("IDLE"), text_color=COLORS["muted"]))
                    self.app.call_in_ui(lambda: self.app.notify_windows("Optimizer", self.app.tr("Optimizer stopped")))
            except Exception as e:
                self.logger.exception(f"Optimizer Toggle Error: {e}")
                self.app.call_in_ui(lambda: self.app.frames["dashboard"].btn_toggle_opt.configure(state="normal"))
        
        threading.Thread(target=_task, daemon=True).start()

    def start_optimizer_automatically(self):
        """Start Optimizer once after launch when enabled in App Settings."""
        if self.app.opt_running or not self.app.auto_start_optimizer.get():
            return
        self.logger.info("Auto Start Optimizer enabled; starting service...")
        self.toggle_optimizer(interactive=False)

    def _run_opt_service(self, stop_event):
        failed = False
        try:
            options = {}
            if self.affinity_provider is not None:
                options["affinity_provider"] = self.affinity_provider
                options["registry"] = self._optimizer_registry
            optimize_processes(
                stop_event, 5.0, log_callback=lambda m: self.logger.info(f"[OPT] {m}"),
                **options,
            )
        except Exception as e:
            failed = True
            self.logger.exception(f"Optimizer error: {e}")
        finally:
            current_thread = threading.current_thread()
            with self._optimizer_state_lock:
                is_current = self._optimizer_thread is current_thread
                if is_current:
                    self._optimizer_thread = None
                    self.app.opt_running = False
            if failed and is_current:
                def restore_optimizer_ui():
                    dashboard = self.app.frames.get("dashboard")
                    if dashboard is None:
                        return
                    dashboard.btn_toggle_opt.configure(
                        text=self.app.tr("START OPTIMIZER"),
                        fg_color=COLORS["cyan"],
                        hover_color="#117A8B",
                        state="normal",
                    )
                    if not self.app.engine.is_running:
                        dashboard.status_label.configure(
                            text=self.app.tr("IDLE"), text_color=COLORS["muted"]
                        )
                self.app.call_in_ui(restore_optimizer_ui)

    def save_chat_settings(self):
        """Save current GUI state to config.ini with standardized lowercase keys."""
        if getattr(self.app, "filter_load_error", None):
            self.app.call_in_ui(lambda: messagebox.showerror("Bot Live Chat", self.app.filter_load_error))
            return False
        if not self.app.config.has_section("settings"): self.app.config.add_section("settings")
        s = "settings"
        self.app.config.set(s, "yt_enabled", self.app.yt_enabled.get())
        self.app.config.set(s, "tw_enabled", self.app.tw_enabled.get())
        self.app.config.set(s, "tk_enabled", self.app.tk_enabled.get())
        self.app.config.set(s, "auto_translate", self.app.auto_translate.get())
        self.app.config.set(s, "profanity_enabled", self.app.profanity_enabled.get())
        
        # Standardized lowercase keys
        self.app.config.set(s, "yt_video_id", self.app.entry_yt.get())
        self.app.config.set(s, "tw_channel", self.app.entry_tw.get())
        self.app.config.set(s, "tk_username", self.app.entry_tk.get())
        self.app.config.set(s, "voice", self.app.voice_var.get())
        self.app.config.set(s, "voice_provider", self.app.voice_provider.get())
        self.app.config.set(s, "gtts_language", self.app.gtts_language.get())
        self.app.config.set(s, "gemini_api_key", self.app.gemini_api_key.get())
        self.app.config.set(s, "gemini_model", self.app.gemini_model.get())
        self.app.config.set(s, "gemini_voice", self.app.gemini_voice.get())
        self.app.config.set(s, "gemini_style", self.app.gemini_style.get())
        self.app.config.set(s, "openai_api_key", self.app.openai_api_key.get())
        self.app.config.set(s, "openai_model", self.app.openai_model.get())
        self.app.config.set(s, "openai_voice", self.app.openai_voice.get())
        self.app.config.set(s, "openai_instructions", self.app.openai_instructions.get())
        self.app.config.set(s, "openai_speed", self.app.openai_speed.get())
        self.app.config.set(s, "delay_per_char", self.app.entry_delay_char.get())
        self.app.config.set(s, "max_delay", self.app.entry_max_delay.get())
        self.app.config.set(
            s, "speaker_change_delay", self.app.entry_speaker_change_delay.get()
        )
        
        # Backward compatibility / Clean up old keys
        for old_key in ["youtube_video_id", "VOICE", "YOUTUBE_VIDEO_ID"]:
            if self.app.config.has_option(s, old_key):
                self.app.config.remove_option(s, old_key)
        
        # Remove old [tts] section if it exists
        if self.app.config.has_section("tts"):
            self.app.config.remove_section("tts")

        with open(get_config_path(), "w", encoding="utf-8") as f: 
            self.app.config.write(f)
            
        try:
            save_filter(self.app.textbox_filter.get("1.0", "end-1c"))
        except OSError as error:
            self.logger.error("Could not save the bad-words list: %s", error)
            self.app.call_in_ui(lambda reason=str(error): messagebox.showerror("Bot Live Chat", reason))
            return False
        
        if self.app.engine.is_running:
            self.app.logic.apply_realtime_config()
            
        self.logger.info("Bot Live Chat settings saved successfully")
        return True

    def apply_realtime_config(self):
        """Apply current GUI settings to the engine in real-time."""
        if self.app.engine.is_running:
            delay_per_char = (
                self.app.entry_delay_char.get()
                if hasattr(self.app, "entry_delay_char")
                else self.app.config.get("settings", "delay_per_char", fallback="0.01")
            )
            max_delay = (
                self.app.entry_max_delay.get()
                if hasattr(self.app, "entry_max_delay")
                else self.app.config.get("settings", "max_delay", fallback="0.5")
            )
            speaker_change_delay = (
                self.app.entry_speaker_change_delay.get()
                if hasattr(self.app, "entry_speaker_change_delay")
                else self.app.config.get(
                    "settings", "speaker_change_delay", fallback="0.25"
                )
            )
            conf = {
                "voice": self.app.voice_var.get(),
                "voice_provider": self.app.voice_provider.get(),
                "gtts_language": self.app.gtts_language.get(),
                "gemini_api_key": self.app.gemini_api_key.get(),
                "gemini_model": self.app.gemini_model.get(),
                "gemini_voice": self.app.gemini_voice.get(),
                "gemini_style": self.app.gemini_style.get(),
                "openai_api_key": self.app.openai_api_key.get(),
                "openai_model": self.app.openai_model.get(),
                "openai_voice": self.app.openai_voice.get(),
                "openai_instructions": self.app.openai_instructions.get(),
                "openai_speed": self.app.openai_speed.get(),
                "delay_per_char": delay_per_char,
                "max_delay": max_delay,
                "speaker_change_delay": speaker_change_delay,
                "auto_translate": self.app.auto_translate.get(),
                "profanity_enabled": self.app.profanity_enabled.get()
            }
            self.app.engine.update_config(conf)
            self.logger.info("Real-time configuration applied.")

    def save_opt_settings(self):
        shutdown_changed = (
            self.app.opt_auto_shutdown.get()
            != getattr(self.app, "_saved_opt_auto_shutdown", False)
            or self.app.opt_shutdown_time.get().strip()
            != getattr(self.app, "_saved_opt_shutdown_time", "23:59")
        )
        values = {
            "exclude_core_0": str(self.app.opt_exclude_c0.get()).lower(),
            "disable_smt": str(self.app.opt_disable_smt.get()).lower(),
            "auto_cleanup": str(self.app.opt_auto_clean.get()).lower(),
            "cleanup_interval": str(self.app.opt_clean_interval.get()),
            "auto_shutdown": str(self.app.opt_auto_shutdown.get()).lower(),
            "shutdown_time": str(self.app.opt_shutdown_time.get()),
        }
        self.app.opt_config = update_opt_config(
            lambda latest: latest["Settings"].update(values)
        )
        if shutdown_changed and self.sync_shutdown_task():
            self.app._saved_opt_auto_shutdown = self.app.opt_auto_shutdown.get()
            self.app._saved_opt_shutdown_time = self.app.opt_shutdown_time.get().strip()
        self.update_topology_stats()

    def reset_opt_config(self):
        """Confirm, persist, and immediately reflect the ready default profile."""
        confirmed = messagebox.askyesno(
            self.app.tr("Reset Optimizer Config"),
            self.app.tr(
                "This will reset Optimizer settings, custom programs, and "
                "directories. The supported game catalog will be kept. "
                "Continue?"
            ),
            parent=self.app,
        )
        if not confirmed:
            return False

        try:
            with self._optimizer_registry.lock:
                config = reset_opt_config_file()
                settings = config["Settings"]
                self.app.opt_config = config
                self._optimizer_registry.management_enabled = settings.getboolean("manage_game_cpu", fallback=True)
            self.app.opt_exclude_c0.set(
                settings.getboolean("exclude_core_0", fallback=True)
            )
            self.app.opt_disable_smt.set(
                settings.getboolean("disable_smt", fallback=False)
            )
            self.app.opt_auto_clean.set(
                settings.getboolean("auto_cleanup", fallback=False)
            )
            self.app.opt_clean_interval.set(
                settings.get("cleanup_interval", "1440")
            )
            self.app.opt_auto_shutdown.set(
                settings.getboolean("auto_shutdown", fallback=False)
            )
            self.app.opt_shutdown_time.set(
                settings.get("shutdown_time", "23:59")
            )

            # Resetting Auto Shutdown also removes any task created by the old
            # profile. The Optimizer worker itself reloads this file each loop.
            self.sync_shutdown_task()
            self.app._saved_opt_auto_shutdown = self.app.opt_auto_shutdown.get()
            self.app._saved_opt_shutdown_time = (
                self.app.opt_shutdown_time.get().strip()
            )
            self.update_topology_stats()

            optimizer_frame = self.app.frames.get("optimizer")
            if optimizer_frame is not None:
                self.refresh_opt_list()
                self.refresh_path_list()
                optimizer_frame.refresh_preset_summary()
                optimizer_frame.refresh_supported_games()

            self.logger.info("Optimizer config reset to ready defaults.")
            messagebox.showinfo(
                self.app.tr("Reset Optimizer Config"),
                self.app.tr(
                    "Optimizer settings have been reset. "
                    "The supported game catalog was kept."
                ),
                parent=self.app,
            )
            return True
        except Exception as error:
            self.logger.error(f"Unable to reset Optimizer config: {error}")
            messagebox.showerror(
                self.app.tr("Reset Optimizer Config"),
                self.app.tr("Unable to reset Optimizer config."),
                parent=self.app,
            )
            return False

    def update_popular_games(self):
        """Refresh only the validated game catalog from GitHub."""
        optimizer_frame = self.app.frames.get("optimizer")
        if optimizer_frame is not None:
            optimizer_frame.set_game_update_busy(True)
            self.app.update_idletasks()

        try:
            self.app.opt_config = update_opt_popular_games(self.app.opt_config)
            if optimizer_frame is not None:
                optimizer_frame.refresh_preset_summary()
                optimizer_frame.refresh_supported_games()
            self.logger.info("Popular game catalog updated from GitHub.")
            messagebox.showinfo(
                self.app.tr("Update Game List"),
                self.app.tr(
                    "The supported game list was updated. "
                    "Your Optimizer settings were not changed."
                ),
                parent=self.app,
            )
            return True
        except Exception as error:
            self.logger.error(f"Unable to update supported game list: {error}")
            messagebox.showerror(
                self.app.tr("Update Game List"),
                self.app.tr(
                    "Unable to update the supported game list. "
                    "The last valid list is still active."
                ),
                parent=self.app,
            )
            return False
        finally:
            if optimizer_frame is not None:
                optimizer_frame.set_game_update_busy(False)

    def run_junk_cleanup(self):
        def _target():
            if self.app.shutdown_event.is_set():
                return

            def prepare_log():
                self.app.clean_log.configure(state="normal")
                self.app.clean_log.insert("end", "Starting junk cleanup...\n")
                self.app.clean_log.see("end")

            self.app.call_in_ui(prepare_log)
            
            def log_fn(msg):
                self.app.call_in_ui(
                    lambda: (
                        self.app.clean_log.insert("end", f"{msg}\n"),
                        self.app.clean_log.see("end"),
                    )
                )
            
            include_system = self._app_is_admin()
            if not include_system:
                log_fn(self.app.tr("Skipping C:\\Windows\\Temp (needs administrator rights)"))
            files, bytes_saved = clean_junk(
                log_fn, cancel_event=self.app.shutdown_event, include_system=include_system
            )
            if self.app.shutdown_event.is_set():
                return
            mb = bytes_saved / (1024 * 1024)
            log_fn("--- Cleanup Finished ---")
            log_fn(f"Files deleted: {files}")
            log_fn(f"Space recovered: {mb:.2f} MB")
            self.app.call_in_ui(lambda: self.app.clean_log.configure(state="disabled"))
            self.app.call_in_ui(lambda: self.app.notify_windows(
                self.app.tr("Cleanup"),
                f"{self.app.tr('Cleanup completed')}: {files} files, {mb:.2f} MB",
            ))
            
        threading.Thread(target=_target, daemon=True).start()

    def run(self):
        self.app.mainloop()
