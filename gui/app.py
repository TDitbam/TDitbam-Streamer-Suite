import customtkinter as ctk
import configparser
import threading
import os
import logging
import queue
import pystray
from tkinter import TclError
from pystray import MenuItem as item
from PIL import Image
from core.tts_engine import ChatTTSEngine
from concurrent.futures import ThreadPoolExecutor

from optimizer.optimizer_core.cpu_stability import StabilityEngine

from core.app_logger import get_app_dir, get_logger, get_config_path, logger as base_logger
from core import elevation
from optimizer.optimizer_core.config_loader import load_config as load_opt_config
from core.mobile_mic.controller import MobileMicController
from core.mobile_mic.voice_alerts import VoiceAlerts
from core.mobile_mic.settings import load_settings as load_mobile_mic_settings, store_settings as store_mobile_mic_settings

from .sidebar import SidebarFrame
from .dashboard import DashboardFrame
from .chat_frame import ChatFrame
from .optimizer_frame import OptimizerFrame
from .cleanup_frame import CleanupFrame
from .windows_tools_frame import WindowsToolsFrame
from .settings_frame import SettingsFrame
from .mobile_mic_frame import MobileMicFrame
from .screen_share_frame import ScreenShareFrame
from .logic import AppLogic
from .i18n import THAI, LANGUAGE_NAMES
from .ui_theme import COLORS

class GuiLogHandler(logging.Handler):
    def __init__(self, text_widgets):
        super().__init__()
        self.text_widgets = text_widgets
        self.text_widget = text_widgets["all"]
        self.pending = queue.SimpleQueue()
        self._after_id = None
        self._stopped = False

    def emit(self, record):
        self.pending.put((self._category_for(record), self.format(record)))

    def start(self):
        """Start the Tk-owned log pump from the main UI thread."""
        if self._stopped or self._after_id is not None:
            return
        self._after_id = self.text_widget.after(100, self._flush)

    def stop(self):
        self._stopped = True
        if self._after_id is None:
            return
        try:
            self.text_widget.after_cancel(self._after_id)
        except (RuntimeError, TclError):
            pass
        self._after_id = None

    @staticmethod
    def _category_for(record):
        """Route a record to one focused tab while All Logs keeps everything."""
        logger_name = record.name.lower()
        message = record.getMessage().lower()

        if any(component in logger_name for component in ("engine", "youtube", "twitch", "tiktok")):
            return "chat"
        if any(term in message for term in ("bot live chat", "tts", "real-time configuration")):
            return "chat"
        if any(term in message for term in ("[opt]", "optimizer", "cleanup", "junk", "core", "auto-shutdown")):
            return "optimizer"
        return None

    @staticmethod
    def _append_messages(text_widget, messages):
        if not messages:
            return
        text_widget.configure(state="normal")
        text_widget.insert("end", "\n".join(messages) + "\n")
        # Bound each tab so long-running services do not make redraws slower.
        line_count = int(text_widget.index("end-1c").split(".")[0])
        if line_count > 3000:
            text_widget.delete("1.0", f"{line_count - 2500}.0")
        text_widget.see("end")
        text_widget.configure(state="disabled")

    def _flush(self):
        self._after_id = None
        if self._stopped:
            return
        messages = []
        while len(messages) < 200:
            try:
                messages.append(self.pending.get_nowait())
            except queue.Empty:
                break
        try:
            if messages:
                batches = {key: [] for key in self.text_widgets}
                for category, message in messages:
                    batches["all"].append(message)
                    if category in batches and category != "all":
                        batches[category].append(message)
                for key, text_widget in self.text_widgets.items():
                    self._append_messages(text_widget, batches[key])
        except (RuntimeError, TclError):
            pass  # log widgets are gone during shutdown
        finally:
            if not self._stopped:
                delay = 0 if not self.pending.empty() else 100
                try:
                    self._after_id = self.text_widget.after(delay, self._flush)
                except (RuntimeError, TclError):
                    self._after_id = None

class App(ctk.CTk):
    def __init__(self, engine, instance_guard=None):
        super().__init__()
        self.shutdown_event = threading.Event()
        self._ui_callbacks = queue.SimpleQueue()
        self._ui_pump_after_id = None
        # Keep the native window hidden and transparent until the first dark
        # frame is fully laid out. This prevents Windows/Tk from exposing its
        # default white client area during startup.
        self.withdraw()
        try:
            self.attributes("-alpha", 0.0)
        except TclError:
            pass  # transparency not supported by this window manager
        self.title("Streamer Suite")
        self.geometry("1180x820")
        self.minsize(1000, 700)
        self.configure(fg_color=COLORS["app_bg"])
        try:
            self.tk_setPalette(
                background=COLORS["app_bg"],
                foreground=COLORS["text"],
                activeBackground=COLORS["surface_hover"],
                activeForeground=COLORS["text"],
            )
        except TclError:
            pass
        self.instance_guard = instance_guard

        self.icon_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "icon.ico"))
        if os.path.exists(self.icon_path):
            try:
                self.iconbitmap(self.icon_path)
            except TclError:
                pass  # .ico icons are Windows-only
        
        self.engine = engine
        self.logger = get_logger("App")
        self.cpu_stability = StabilityEngine(get_app_dir(), get_logger("CPU Stability"))
        self.cpu_stability_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cpu-stability")
        
        # Load Configs
        self.config = configparser.ConfigParser()
        if os.path.exists(get_config_path()):
            self.config.read(get_config_path(), encoding="utf-8")
        self.language_code = self.config.get("settings", "language", fallback="en-US")
        if self.language_code not in LANGUAGE_NAMES:
            self.language_code = "en-US"
        
        self.opt_config = load_opt_config()
        self.opt_running = False
        self.opt_stop_event = threading.Event()
        self.cpu_monitor_stop_event = threading.Event()
        self.dashboard_metrics_active = threading.Event()
        self._window_visible = False
        self._window_has_been_revealed = False
        self._restore_pending = False
        
        # Variables for Optimizer / System
        self.opt_auto_shutdown = ctk.BooleanVar(value=self.opt_config["Settings"].getboolean("auto_shutdown", fallback=False))
        self.opt_shutdown_time = ctk.StringVar(value=self.opt_config["Settings"].get("shutdown_time", fallback="23:59"))
        self._saved_opt_auto_shutdown = self.opt_auto_shutdown.get()
        self._saved_opt_shutdown_time = self.opt_shutdown_time.get().strip()
        self.opt_exclude_c0 = ctk.BooleanVar(
            value=self.opt_config["Settings"].getboolean("exclude_core_0", fallback=True)
        )
        self.opt_disable_smt = ctk.BooleanVar(
            value=self.opt_config["Settings"].getboolean("disable_smt", fallback=False)
        )
        self.opt_auto_clean = ctk.BooleanVar(
            value=self.opt_config["Settings"].getboolean("auto_cleanup", fallback=False)
        )
        self.opt_clean_interval = ctk.StringVar(
            value=self.opt_config["Settings"].get("cleanup_interval", "1440")
        )
        
        # Mobile Microphone runs independently of its page so Auto Connect /
        # Auto Start work even when the page has never been opened.
        self.mobile_mic = MobileMicController(
            get_app_dir(),
            load_mobile_mic_settings(self.config),
            get_logger("Mobile Mic"),
            on_settings_changed=lambda settings: self.call_in_ui(
                lambda: self.save_mobile_mic_settings(settings, quiet=True)
            ),
        )
        # Spoken alerts (gTTS) for USB / Wi-Fi changes, microphone, screen
        # share and webcam events.
        self.mobile_voice = VoiceAlerts(
            os.path.join(get_app_dir(), "voice_alerts"),
            enabled=lambda: self.mobile_mic.settings.voice_alerts,
            language=lambda: "th" if self.language_code == "th" else "en",
            log=self.mobile_mic.log,
            to_mic=lambda: self.config.getboolean("settings", "system_tts_to_mic", fallback=False),
        )
        self.mobile_mic.announce = self.mobile_voice.say
        self.mobile_mic.extra_activity = lambda: any(
            getattr(frame, "phone_busy", lambda: False)() for frame in tuple(self.frames.values()))

        # System Tray Setup
        self.protocol('WM_DELETE_WINDOW', self._on_close_request)
        self.create_tray_icon()
        
        # Fonts
        self.title_font = ctk.CTkFont(family="Segoe UI", size=24, weight="bold")
        self.section_font = ctk.CTkFont(family="Segoe UI", size=16, weight="bold")
        self.bold_font = ctk.CTkFont(family="Segoe UI", size=14, weight="bold")
        self.default_font = ctk.CTkFont(family="Segoe UI", size=13)
        self.small_font = ctk.CTkFont(family="Segoe UI", size=12)
        
        # Variables for Bot Live Chat
        s = "settings"
        tts_old = "tts"
        self.yt_enabled = ctk.StringVar(value=self.config.get(s, "yt_enabled", fallback=self.config.get(tts_old, "yt_enabled", fallback="True")))
        self.tw_enabled = ctk.StringVar(value=self.config.get(s, "tw_enabled", fallback=self.config.get(tts_old, "tw_enabled", fallback="False")))
        self.tk_enabled = ctk.StringVar(value=self.config.get(s, "tk_enabled", fallback=self.config.get(tts_old, "tk_enabled", fallback="False")))
        self.auto_translate = ctk.StringVar(value=self.config.get(s, "auto_translate", fallback=self.config.get(tts_old, "auto_translate", fallback="False")))
        self.profanity_enabled = ctk.StringVar(value=self.config.get(s, "profanity_enabled", fallback=self.config.get(tts_old, "profanity_enabled", fallback="False")))
        
        # Voice compatibility
        voice_val = self.config.get(s, "voice", fallback=self.config.get(tts_old, "voice", fallback=self.config.get(s, "VOICE", fallback="th-TH-PremwadeeNeural")))
        self.voice_var = ctk.StringVar(value=voice_val)
        self.voice_provider = ctk.StringVar(value=self.config.get(s, "voice_provider", fallback="edge"))
        self.gtts_language = ctk.StringVar(value=self.config.get(s, "gtts_language", fallback="th"))
        self.gemini_api_key = ctk.StringVar(value=self.config.get(s, "gemini_api_key", fallback=""))
        self.gemini_model = ctk.StringVar(value=self.config.get(s, "gemini_model", fallback="gemini-3.1-flash-tts-preview"))
        self.gemini_voice = ctk.StringVar(value=self.config.get(s, "gemini_voice", fallback="Kore"))
        self.gemini_style = ctk.StringVar(value=self.config.get(s, "gemini_style", fallback="Read the transcript naturally and clearly."))
        self.openai_api_key = ctk.StringVar(value=self.config.get(s, "openai_api_key", fallback=""))
        self.openai_model = ctk.StringVar(value=self.config.get(s, "openai_model", fallback="tts-1"))
        self.openai_voice = ctk.StringVar(value=self.config.get(s, "openai_voice", fallback="alloy"))
        self.openai_instructions = ctk.StringVar(value=self.config.get(s, "openai_instructions", fallback="Speak naturally and clearly."))
        self.openai_speed = ctk.StringVar(value=self.config.get(s, "openai_speed", fallback="1.0"))
        
        # General App Settings
        self.start_minimized = ctk.BooleanVar(value=self.config.getboolean(s, "start_minimized", fallback=False))
        self.minimize_to_tray = ctk.BooleanVar(value=self.config.getboolean(s, "minimize_to_tray", fallback=True))
        self.run_on_startup = ctk.BooleanVar(value=self.config.getboolean(s, "run_on_startup", fallback=False))
        self._saved_run_on_startup = self.run_on_startup.get()
        self.auto_start_optimizer = ctk.BooleanVar(value=self.config.getboolean(s, "auto_start_optimizer", fallback=False))
        self.run_as_admin = ctk.BooleanVar(value=self.config.getboolean(s, "run_as_admin", fallback=False))
        self.windows_notifications = ctk.BooleanVar(value=self.config.getboolean(s, "windows_notifications", fallback=True))
        self.auto_check_updates = ctk.BooleanVar(value=self.config.getboolean(s, "auto_check_updates", fallback=True))
        self.latest_update_tag = None
        self.update_download_url = None
        self.update_status_key = "Updates have not been checked yet"
        
        # Initialize Logic
        self.logic = AppLogic(self, self.engine, affinity_provider=self.cpu_stability.affinity)
        
        # UI Setup
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        
        self.sidebar = SidebarFrame(self, self.show_frame)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        
        self.container = ctk.CTkFrame(self, fg_color=COLORS["app_bg"], corner_radius=0)
        self.container.grid(row=0, column=1, sticky="nsew")
        self.container.grid_columnconfigure(0, weight=1)
        self.container.grid_rowconfigure(0, weight=1)
        
        # Dashboard is the only frame required for startup services. Remaining
        # pages are created on first visit, cutting first paint work by more
        # than half while the current page stays visible during construction.
        self._frame_classes = {
            "dashboard": DashboardFrame,
            "chat": ChatFrame,
            "optimizer": OptimizerFrame,
            "cleanup": CleanupFrame,
            "windowstools": WindowsToolsFrame,
            "mobilemic": MobileMicFrame,
            "screenshare": ScreenShareFrame,
            "settings": SettingsFrame,
        }
        self.frames = {}
        self._current_page = None
        self._ensure_frame("dashboard")
            
        # Setup Logger Redirect
        self.log_handler = GuiLogHandler(self.frames["dashboard"].log_boxes)
        self.log_handler.setFormatter(logging.Formatter('%(asctime)s: %(message)s', datefmt='%H:%M:%S'))
        base_logger.addHandler(self.log_handler)
        self.log_handler.start()
        self._start_ui_pump()
        
        # All performance monitoring runs outside Tk's UI thread.
        self.logic.start_cpu_monitor()
        self.logic.start_system_metrics_monitor()
        
        self._setup_listeners()
        self._setup_shortcut_handler()
        self.show_frame("dashboard")
        if self.language_code == "th":
            self.apply_language()

        self.cpu_stability_worker.submit(self._start_cpu_stability)
        self._trim_future = None
        self._trim_timer = self.after(2000, self._tick_cpu_trim)

        # Finish a Windows startup change saved before restarting elevated.
        self.after(600, self.logic.finish_pending_startup_task)
        # Start only after the required startup controls have been initialized.
        if self.auto_start_optimizer.get():
            self.after(800, self.logic.start_optimizer_automatically)
        if self.instance_guard:
            self.after(250, self._poll_activation_request)
        self.after(1200, self.mobile_mic.startup)
        self.after(1500, lambda: self.notify_windows("Streamer Suite", self.tr("Application is ready")))
        if self.auto_check_updates.get():
            self.after(2200, lambda: self.logic.check_for_updates(automatic=True))
        
        # Reveal only after Tk has rendered a complete dark first frame.
        if not self.start_minimized.get():
            self.after_idle(self._reveal_ready_window)

    def _tick_cpu_trim(self):
        if self.shutdown_event.is_set():
            return
        if self.cpu_stability.trim_active and (self._trim_future is None or self._trim_future.done()):
            self._trim_future = self.cpu_stability_worker.submit(self.cpu_stability.update_trim)
        self._trim_timer = self.after(2000, self._tick_cpu_trim)

    def _start_cpu_stability(self):
        try:
            self.cpu_stability.apply_startup()
        except Exception:
            self.logger.exception("CPU Stability startup profile failed")

    def _setup_listeners(self):
        """Setup listeners for real-time config updates."""
        for var in [
            self.auto_translate, self.profanity_enabled, self.voice_var,
            self.voice_provider, self.gtts_language, self.gemini_api_key,
            self.gemini_model, self.gemini_voice, self.gemini_style,
            self.openai_api_key, self.openai_model, self.openai_voice,
            self.openai_instructions, self.openai_speed,
        ]:
            var.trace_add("write", lambda *args: self.logic.apply_realtime_config())

    def _setup_shortcut_handler(self):
        """Register layout-independent global keyboard shortcuts for Ctrl+C, Ctrl+V, etc."""
        def handle_shortcuts(event):
            # Check if Control modifier (mask 4) is active on Windows/Linux
            ctrl = (event.state & 0x0004) != 0
            
            if ctrl:
                widget = event.widget
                if not widget:
                    return
                
                # Determine if widget is normal/editable
                state = "normal"
                if hasattr(widget, "cget"):
                    try:
                        state = str(widget.cget("state"))
                    except (TclError, ValueError):
                        pass  # widget has no state option
                
                # Virtual keycodes for standard letter keys (layout independent)
                # 65 = A, 67 = C, 86 = V, 88 = X, 90 = Z
                if event.keycode == 86:  # V
                    # Tk's widget class binding has already handled a regular
                    # Ctrl+V before this additive global binding runs. Only
                    # synthesize Paste when the active keyboard layout gives
                    # the physical V key a different keysym.
                    if str(event.keysym).lower() == "v":
                        return
                    if state == "normal":
                        widget.event_generate("<<Paste>>")
                        return "break"
                elif event.keycode == 67:  # C
                    widget.event_generate("<<Copy>>")
                    return "break"
                elif event.keycode == 88:  # X
                    if state == "normal":
                        widget.event_generate("<<Cut>>")
                        return "break"
                elif event.keycode == 65:  # A
                    # Select All
                    if widget.winfo_class() == "Text":
                        widget.tag_add("sel", "1.0", "end")
                    elif hasattr(widget, "select_range"):
                        widget.select_range(0, "end")
                        widget.icursor("end")
                    return "break"
                elif event.keycode == 90:  # Z
                    if state == "normal":
                        try:
                            widget.edit_undo()
                        except (TclError, AttributeError):
                            widget.event_generate("<<Undo>>")
                        return "break"

        self.bind_all("<Key>", handle_shortcuts, "+")

    def show_frame(self, page_name):
        if page_name == self._current_page and page_name in self.frames:
            return
        is_new_page = page_name not in self.frames
        if is_new_page and hasattr(self, "sidebar"):
            # Give immediate dark-theme feedback while the first copy of a
            # complex page is being constructed.
            self.sidebar.set_active(page_name)
            self.configure(cursor="watch")
            self.update_idletasks()
        try:
            frame = self._ensure_frame(page_name)
        finally:
            if is_new_page:
                self.configure(cursor="")
        frame.tkraise()
        self._current_page = page_name
        if self._window_visible and page_name == "dashboard":
            self.dashboard_metrics_active.set()
        else:
            self.dashboard_metrics_active.clear()
        if hasattr(self, "sidebar"):
            self.sidebar.set_active(page_name)

    def _ensure_frame(self, page_name):
        frame = self.frames.get(page_name)
        if frame is not None:
            return frame
        frame_class = self._frame_classes[page_name]
        frame = frame_class(self.container, self)
        self.frames[page_name] = frame
        frame.grid(row=0, column=0, sticky="nsew")
        if self.language_code == "th":
            self._translate_widget_tree(frame)
            apply_frame_language = getattr(frame, "apply_language", None)
            if callable(apply_frame_language):
                apply_frame_language()
        return frame

    def tr(self, text):
        """Translate a UI string while preserving an optional emoji prefix."""
        if self.language_code == "th":
            exact = THAI.get(text)
            if exact is not None:
                return exact
            for english, thai in THAI.items():
                if text.endswith(english):
                    return text[:-len(english)] + thai
            return text

        reverse = {thai: english for english, thai in THAI.items()}
        exact = reverse.get(text)
        if exact is not None:
            return exact
        for english, thai in THAI.items():
            if text.endswith(thai):
                return text[:-len(thai)] + english
        return text

    def set_language(self, display_name):
        """Persist and immediately apply the selected UI language."""
        code = next((key for key, name in LANGUAGE_NAMES.items() if name == display_name), "en-US")
        if code == self.language_code:
            return
        self.language_code = code
        if not self.config.has_section("settings"):
            self.config.add_section("settings")
        self.config.set("settings", "language", code)
        with open(get_config_path(), "w", encoding="utf-8") as config_file:
            self.config.write(config_file)
        self.apply_language()

    def apply_language(self):
        """Update existing widgets in-place; no application restart required."""
        self._translate_widget_tree(self)
        for frame in self.frames.values():
            apply_frame_language = getattr(frame, "apply_language", None)
            if callable(apply_frame_language):
                apply_frame_language()

    def _translate_widget_tree(self, widget):
        for option in ("text", "placeholder_text"):
            try:
                current = widget.cget(option)
                if isinstance(current, str) and current:
                    translated = self.tr(current)
                    if translated != current:
                        widget.configure(**{option: translated})
            except (TclError, ValueError, AttributeError):
                pass  # widget has no such option
        for child in widget.winfo_children():
            self._translate_widget_tree(child)

    def _reveal_ready_window(self):
        """Display the already-rendered first frame without a white flash."""
        if self.shutdown_event.is_set() or self._window_has_been_revealed:
            return
        self.update_idletasks()
        try:
            self.attributes("-alpha", 1.0)
        except TclError:
            pass
        self.deiconify()
        self._window_has_been_revealed = True
        self._window_visible = True
        if self._current_page == "dashboard":
            self.dashboard_metrics_active.set()

    # --- System Tray Methods ---
    def create_tray_icon(self):
        icon_path = self.icon_path
        if os.path.exists(icon_path):
            image = Image.open(icon_path)
        else:
            image = Image.new('RGB', (64, 64), color=(40, 167, 69))
            
        menu = (item('Open Streamer Suite', self.show_from_tray, default=True),
                item(
                    lambda _item: 'Stop Mobile Microphone' if self.mobile_mic.is_mic_active() else 'Start Mobile Microphone',
                    lambda _icon, _item: self.mobile_mic.toggle_mic(),
                ),
                item('Exit', self.exit_app))
        self.tray_icon = pystray.Icon("StreamerSuite", image, "Streamer Suite", menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def _poll_activation_request(self):
        """Restore the existing window when the user launches the app again."""
        if self.shutdown_event.is_set():
            return
        if self.instance_guard and self.instance_guard.activation_requested():
            self.show_from_tray()
        try:
            self.after(250, self._poll_activation_request)
        except (RuntimeError, TclError):
            pass

    def call_in_ui(self, callback):
        """Queue a UI callback only while the Tk application is alive."""
        if self.shutdown_event.is_set():
            return False
        self._ui_callbacks.put(callback)
        return True

    def _start_ui_pump(self):
        """Schedule one main-thread pump for callbacks from all workers."""
        if self._ui_pump_after_id is None and not self.shutdown_event.is_set():
            self._ui_pump_after_id = self.after(25, self._drain_ui_callbacks)

    def _drain_ui_callbacks(self):
        self._ui_pump_after_id = None
        if self.shutdown_event.is_set():
            return
        processed = 0
        while processed < 100:
            try:
                callback = self._ui_callbacks.get_nowait()
            except queue.Empty:
                break
            try:
                callback()
            except (RuntimeError, TclError):
                pass
            except Exception as error:
                self.logger.error(f"UI callback failed: {error}")
            processed += 1
            if self.shutdown_event.is_set():
                return
        delay = 0 if not self._ui_callbacks.empty() else 25
        try:
            self._ui_pump_after_id = self.after(delay, self._drain_ui_callbacks)
        except (RuntimeError, TclError):
            self._ui_pump_after_id = None

    def notify_windows(self, title, message):
        """Show a native tray notification using the application's icon."""
        if not self.windows_notifications.get() or not hasattr(self, "tray_icon"):
            return
        try:
            self.tray_icon.notify(message, title)
        except Exception as error:
            self.logger.debug(f"Windows notification unavailable: {error}")

    def _on_close_request(self):
        """Window close button: hide to tray (default) or exit the app."""
        if self.minimize_to_tray.get():
            self.withdraw_to_tray()
        else:
            self.exit_app()

    def save_mobile_mic_settings(self, settings, quiet=False):
        """Persist [mobile_microphone] in the shared config.ini (UI thread)."""
        store_mobile_mic_settings(self.config, settings)
        try:
            with open(get_config_path(), "w", encoding="utf-8") as config_file:
                self.config.write(config_file)
        except OSError as error:
            self.logger.error(f"Could not save Mobile Microphone settings: {error}")
            return
        if not quiet:
            self.logger.debug("Mobile Microphone settings saved.")

    def withdraw_to_tray(self):
        if not self.shutdown_event.is_set():
            self._window_visible = False
            self.dashboard_metrics_active.clear()
            self.withdraw()

    def show_from_tray(self, icon=None, item=None):
        """Queue one non-destructive restore of the existing widget tree."""
        if self.shutdown_event.is_set() or self._restore_pending:
            return False
        self._restore_pending = True
        if not self.call_in_ui(self._restore_window):
            self._restore_pending = False
            return False
        return True

    def _restore_window(self):
        """Restore/focus the window without blanking and repainting the UI."""
        try:
            if self.shutdown_event.is_set():
                return

            first_reveal = not self._window_has_been_revealed
            try:
                window_state = str(self.state())
            except (RuntimeError, TclError):
                window_state = ""

            if window_state in {"withdrawn", "iconic"} or not self._window_visible:
                self.deiconify()
            self._window_visible = True
            if self._current_page == "dashboard":
                self.dashboard_metrics_active.set()

            # The alpha/update sequence is only needed for the first paint
            # (including Start Minimized). Reusing it on every tray/taskbar
            # restore blanks the native window and visibly refreshes all UI.
            if first_reveal:
                try:
                    self.update_idletasks()
                except (RuntimeError, TclError):
                    pass
                try:
                    self.attributes("-alpha", 1.0)
                except TclError:
                    pass
                self._window_has_been_revealed = True

            self.lift()
            # A short topmost pulse reliably brings the existing window to
            # the foreground after a duplicate launch, then restores normal
            # window behavior.
            try:
                self.attributes("-topmost", True)
                self.after(150, self._release_restore_topmost)
            except (RuntimeError, TclError):
                pass
            try:
                self.focus_force()
            except (RuntimeError, TclError):
                pass
        finally:
            self._restore_pending = False

    def _release_restore_topmost(self):
        if self.shutdown_event.is_set():
            return
        try:
            self.attributes("-topmost", False)
        except (RuntimeError, TclError):
            pass

    def exit_app(self, icon=None, item=None):
        """Request a clean shutdown from either Tk or the tray thread."""
        if self.shutdown_event.is_set():
            return
        if threading.current_thread() is threading.main_thread():
            self._shutdown_ui()
        else:
            self.call_in_ui(self._shutdown_ui)

    def _shutdown_ui(self):
        if self.shutdown_event.is_set():
            return
        self.shutdown_event.set()
        self.logger.info("Exiting application...")
        self.opt_stop_event.set()
        self.cpu_monitor_stop_event.set()
        self.logic.shutdown()
        try:
            self.mobile_mic.shutdown()
        except Exception:
            self.logger.exception("Mobile Microphone shutdown failed")
        self.mobile_voice.shutdown()
        self.after_cancel(self._trim_timer)
        self.cpu_stability_worker.shutdown(wait=False, cancel_futures=True)
        for frame in tuple(self.frames.values()):
            shutdown = getattr(frame, "shutdown", None)
            if callable(shutdown):
                shutdown()
        self.engine.stop()
        if hasattr(self, "tray_icon"):
            try:
                self.tray_icon.stop()
            except Exception:
                self.logger.debug("Tray icon did not stop cleanly", exc_info=True)
        if hasattr(self, "log_handler"):
            self.log_handler.stop()
            base_logger.removeHandler(self.log_handler)
        if self._ui_pump_after_id is not None:
            try:
                self.after_cancel(self._ui_pump_after_id)
            except (RuntimeError, TclError):
                pass
            self._ui_pump_after_id = None
        try:
            self.quit()
            self.destroy()
        except (RuntimeError, TclError):
            pass

    def is_admin(self):
        return elevation.is_admin()

    def ensure_admin(self, feature):
        """Return True when admin rights are available for ``feature``.

        Otherwise ask the user to restart the app through the UAC prompt and
        return False; the caller must not continue the action.
        """
        if elevation.is_admin():
            return True
        from tkinter import messagebox

        message = self.tr("{feature} needs administrator rights. Restart Streamer Suite as administrator now?").replace(
            "{feature}", self.tr(feature))
        if not messagebox.askyesno(self.tr("Administrator rights needed"), message, parent=self):
            self.logger.info("%s skipped: administrator rights were not granted", feature)
            return False
        self.restart_as_admin()
        return False

    def restart_as_admin(self):
        """Start an elevated copy, then close this one so it can take over."""
        self.logger.info("Restarting as administrator...")
        if elevation.relaunch_as_admin():
            self.exit_app()
            return True
        from tkinter import messagebox

        messagebox.showwarning(
            self.tr("Administrator rights needed"),
            self.tr("Windows did not start Streamer Suite as administrator. The app keeps running as a normal user."),
            parent=self,
        )
        return False

    # Delegate logic methods for easier access from frames
    def toggle_tts(self): self.logic.toggle_tts()
    def toggle_optimizer(self): self.logic.toggle_optimizer()
    def save_chat_settings(self): self.logic.save_chat_settings()
    def save_opt_settings(self): self.logic.save_opt_settings()
    def reset_opt_config(self): return self.logic.reset_opt_config()
    def update_popular_games(self): return self.logic.update_popular_games()
    def save_app_settings(self): self.logic.save_app_settings()
    def check_for_updates(self): self.logic.check_for_updates()
    def open_update_page(self): self.logic.open_update_page()
    def refresh_opt_list(self): self.logic.refresh_opt_list()
    def refresh_path_list(self): self.logic.refresh_path_list()
    def add_opt_target(self): self.logic.add_opt_target()
    def add_selected_process(self): self.logic.add_selected_process()
    def refresh_running_processes(self): self.logic.refresh_running_processes()
    def filter_running_processes(self): self.logic.filter_running_processes()
    def browse_opt_target(self): self.logic.browse_opt_target()
    def remove_opt_target(self, name): self.logic.remove_opt_target(name)
    def add_opt_path(self): self.logic.add_opt_path()
    def remove_opt_path(self, path): self.logic.remove_opt_path(path)
    def run_junk_cleanup(self): self.logic.run_junk_cleanup()
    def update_topology_stats(self): self.logic.update_topology_stats()

    def run(self):
        self.mainloop()
