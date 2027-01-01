"""Optimizer and Bot Live Chat services, independent of any widget toolkit.

Ported from ``gui/logic.py`` (``AppLogic``). The algorithms are unchanged:
the Optimizer still runs ``optimize_processes(stop_event, 5.0, ...)`` on its
own ``OptimizerWorker`` thread with the shared ``ProcessRegistry``; only the
way state reaches the screen differs (``on_change`` callbacks on the GUI
thread instead of ``widget.configure``).
"""

import os
import re
import subprocess
import threading

from core import hotkeys
from core.app_logger import get_logger
from core.chat_filter import profanity_file_path, save_filter
from core.local_ai import DEFAULT_MODEL as OLLAMA_MODEL, DEFAULT_URL as OLLAMA_URL
from core.removed_settings import drop_api_voice_settings
from optimizer.engine.registry import ProcessRegistry
from optimizer.optimizer_core.config_loader import update_config as update_opt_config
from optimizer.optimizer_core.game_power import GamePowerPlan
from optimizer.optimizer_core.optimizer_engine import optimize_processes

CREATE_NO_WINDOW = 0x08000000

# Defaults identical to AppLogic.toggle_tts / save_chat_settings.
CHAT_DEFAULTS = {
    "yt_enabled": "True",
    "tw_enabled": "False",
    "tk_enabled": "False",
    "auto_translate": "False",
    "profanity_enabled": "False",
    "yt_video_id": "",
    "tw_channel": "",
    "tk_username": "",
    "voice": "th-TH-PremwadeeNeural",
    "voice_provider": "edge",
    "gtts_language": "th",
    "delay_per_char": "0.01",
    "max_delay": "0.5",
    "speaker_change_delay": "0.25",
    "tts_to_mic": "False",
    "tts_mic_monitor": "True",
    "translate_provider": "google",
    "ollama_model": OLLAMA_MODEL,
    "ollama_url": OLLAMA_URL,
    "read_chat_aloud": "True",  # "False": the chat is only shown on the screen
    "ask_before_reading": "False",  # ring and wait for next_key instead of reading at once
    "next_key": "F8",
}
# Last Start/Stop the user pressed. Closing the app does not change it, so a bot
# that was on starts again with the app.
CHAT_RESUME_KEY = "bot_live_chat_on"
# Keys pushed to a running engine by apply_realtime_config.
REALTIME_KEYS = (
    "voice", "voice_provider", "gtts_language", "delay_per_char", "max_delay", "speaker_change_delay", "auto_translate",
    "profanity_enabled", "tts_to_mic", "tts_mic_monitor", "translate_provider", "ollama_model", "ollama_url",
    "ask_before_reading", "read_chat_aloud",
)


def load_chat_values(config):
    """Read Bot Live Chat values with the same fallbacks as the Tk widgets."""
    s, old = "settings", "tts"

    def value(key, *legacy):
        if config.has_option(s, key):
            return config.get(s, key)
        for section, name in legacy:
            if config.has_option(section, name):
                return config.get(section, name)
        return CHAT_DEFAULTS[key]

    values = {}
    for key in ("yt_enabled", "tw_enabled", "tk_enabled", "auto_translate", "profanity_enabled"):
        values[key] = value(key, (old, key))
    values["voice"] = value("voice", (old, "voice"), (s, "VOICE"))
    for key in ("voice_provider", "gtts_language"):
        values[key] = value(key)
    if values["voice_provider"] not in ("edge", "gtts"):
        values["voice_provider"] = CHAT_DEFAULTS["voice_provider"]
    values["yt_video_id"] = value("yt_video_id", (old, "youtube_video_id"), (s, "YOUTUBE_VIDEO_ID"))
    values["tw_channel"] = value("tw_channel", (old, "tw_channel"))
    values["tk_username"] = value("tk_username", (old, "tk_username"))
    for key in ("delay_per_char", "max_delay", "speaker_change_delay"):
        values[key] = value(key, (old, key))
    for key in ("tts_to_mic", "tts_mic_monitor", "translate_provider", "ollama_model", "ollama_url",
                "ask_before_reading", "read_chat_aloud", "next_key"):
        values[key] = value(key)
    values["next_key"] = hotkeys.tidy(values["next_key"])
    return values


class ChatService:
    """Start/stop the existing ``ChatTTSEngine`` (Edge-TTS logic untouched)."""

    def __init__(self, app, on_change):
        self.app = app
        self.engine = app.engine
        self.logger = get_logger("Logic")
        if drop_api_voice_settings(app.config):
            app.write_config()
        self.values = load_chat_values(app.config)
        self.filter_text = self._read_filter()
        self.busy = False
        self._on_change = on_change

    @property
    def running(self):
        return bool(self.engine.is_running)

    def _read_filter(self):
        path = profanity_file_path()
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8-sig") as file:
                    return file.read()
            except (OSError, UnicodeError) as error:
                self.logger.error("Could not read the bad-words list: %s", error)
                self.filter_load_error = str(error)
        return ""

    def save(self):
        """Persist to config.ini with standardized lowercase keys (same as before)."""
        if getattr(self, "filter_load_error", None):
            self.app.inform("Bot Live Chat", self.filter_load_error)
            return False
        config = self.app.config
        s = "settings"
        if not config.has_section(s):
            config.add_section(s)
        for key in CHAT_DEFAULTS:
            config.set(s, key, str(self.values[key]))
        for old_key in ("youtube_video_id", "VOICE", "YOUTUBE_VIDEO_ID"):
            if config.has_option(s, old_key):
                config.remove_option(s, old_key)
        if config.has_section("tts"):
            config.remove_section("tts")
        self.app.write_config()
        try:
            save_filter(self.filter_text)
        except OSError as error:
            self.logger.error("Could not save the bad-words list: %s", error)
            self.app.inform("Bot Live Chat", str(error))
            return False
        if self.running:
            self.apply_realtime_config()
        self.logger.info("Bot Live Chat settings saved successfully")
        return True

    def save_keys(self, keys):
        """Persist only ``keys`` (switches that save at once, unlike the page's other fields)."""
        config = self.app.config
        if not config.has_section("settings"):
            config.add_section("settings")
        for key in keys:
            config.set("settings", key, str(self.values[key]))
        self.app.write_config()

    def apply_realtime_config(self):
        if self.running:
            self.engine.update_config({key: self.values[key] for key in REALTIME_KEYS})
            self.logger.info("Real-time configuration applied.")

    def _start_config(self):
        conf = {key: self.values[key] for key in REALTIME_KEYS}
        conf.update(
            yt_enabled=self.values["yt_enabled"], yt_id=self.values["yt_video_id"],
            tw_enabled=self.values["tw_enabled"], tw_channel=self.values["tw_channel"],
            tk_enabled=self.values["tk_enabled"], tk_username=self.values["tk_username"],
        )
        return conf

    def _remember(self, on):
        config = self.app.config
        if not config.has_section("settings"):
            config.add_section("settings")
        if config.get("settings", CHAT_RESUME_KEY, fallback="") != str(on):
            config.set("settings", CHAT_RESUME_KEY, str(on))
            self.app.write_config()

    def start_automatically(self):
        """App launch: start again when the user left Bot Live Chat on."""
        if self.running or self.app.config.get("settings", CHAT_RESUME_KEY, fallback="False") != "True":
            return
        self.logger.info("Bot Live Chat was on last time; starting it again...")
        self.toggle()

    def toggle(self, on_cleared_log=None):
        if self.busy:
            return
        starting = not self.running
        if starting:
            # Save on the GUI thread first: the snapshot is what the engine uses.
            if not self.save():
                return
            if on_cleared_log:
                on_cleared_log()
            conf = self._start_config()
        self._remember(starting)
        self.busy = True
        self._on_change()

        def task():
            if starting:
                self.logger.info("Starting Bot Live Chat...")
                self.engine.start(conf)
            else:
                self.logger.info("Stopping Bot Live Chat...")
                self.engine.stop()
            return starting

        def done(started):
            self.busy = False
            self._on_change()
            self.app.mobile_voice.say("chat_started" if started else "chat_stopped")
            self.app.notify_windows(
                "Bot Live Chat", self.app.tr("Bot Live Chat started" if started else "Bot Live Chat stopped"))

        def failed(error):
            self.logger.error(f"TTS Toggle Error: {error}")
            self.app.mobile_voice.say("chat_error")
            self.busy = False
            self._on_change()

        # A dedicated short-lived thread like before: engine.start/stop can
        # take seconds and must not occupy a pooled worker meant for quick jobs.
        def runner():
            try:
                result = task()
            except Exception as error:
                self.app.call_in_ui(lambda error=error: failed(error))
                return
            self.app.call_in_ui(lambda: done(result))

        threading.Thread(target=runner, name="bot-live-chat-toggle", daemon=True).start()


class OptimizerService:
    """CPU Optimizer service lifecycle (unchanged algorithm and interval)."""

    def __init__(self, app, on_change):
        self.app = app
        self.logger = get_logger("Logic")
        self.registry = ProcessRegistry()
        self.affinity_provider = app.cpu_stability.affinity
        self.game_power = GamePowerPlan(app.cpu_stability, self.logger)
        self._thread = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self.running = False
        self.busy = False
        self._on_change = on_change

    def set_game_management(self, enabled):
        """Serialize a global scheduling change with any in-flight enforcement scan."""
        registry = self.registry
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

    def toggle(self, interactive=True):
        if self.busy:
            return
        if not self.running and not self.app.is_admin():
            # Changing other programs' CPU affinity and priority needs admin
            # rights. An automatic start never shows a prompt.
            if not interactive:
                self.logger.warning("Auto Start Optimizer skipped: administrator rights were not granted")
                return
            if not self.app.ensure_admin("Optimizer"):
                return
        self.busy = True
        self._on_change()

        def task():
            with self._lock:
                running = bool(self._thread and self._thread.is_alive())
            if not running:
                self.logger.info("Starting Optimizer Service...")
                stop_event = threading.Event()
                worker = threading.Thread(target=self._run, args=(stop_event,), name="OptimizerWorker", daemon=True)
                with self._lock:
                    current = self._thread
                    if current and current.is_alive():
                        raise RuntimeError("Optimizer is still stopping")
                    self._stop_event = stop_event
                    self._thread = worker
                    self.running = True
                worker.start()
                return True
            self.logger.info("Stopping Optimizer Service...")
            with self._lock:
                stop_event, worker = self._stop_event, self._thread
            stop_event.set()
            # Waiting happens off the GUI thread; the button stays disabled
            # until the worker has really exited (no overlapping runs).
            if worker and worker is not threading.current_thread():
                worker.join()
            with self._lock:
                if self._thread is worker:
                    self._thread = None
                self.running = False
            return False

        def runner():
            try:
                started = task()
            except Exception as error:
                self.logger.error(f"Optimizer Toggle Error: {error}")
                self.app.mobile_voice.say("optimizer_error")
                self.app.call_in_ui(self._idle)
                return

            def finished():
                self._idle()
                self.app.mobile_voice.say("optimizer_started" if started else "optimizer_stopped")
                self.app.notify_windows(
                    "Optimizer", self.app.tr("Optimizer started" if started else "Optimizer stopped"))

            self.app.call_in_ui(finished)

        threading.Thread(target=runner, name="optimizer-toggle", daemon=True).start()

    def _idle(self):
        self.busy = False
        self._on_change()

    def start_automatically(self):
        if self.running or not self.app.app_settings.get("auto_start_optimizer"):
            return
        self.logger.info("Auto Start Optimizer enabled; starting service...")
        self.toggle(interactive=False)

    def _run(self, stop_event):
        failed = False
        try:
            optimize_processes(
                stop_event, 5.0, log_callback=lambda m: self.logger.info(f"[OPT] {m}"),
                affinity_provider=self.affinity_provider, registry=self.registry,
                on_scan=self.game_power.update,
            )
        except Exception as error:
            failed = True
            self.logger.error(f"Optimizer error: {error}")
        finally:
            self.game_power.stop(resume=not self.app.shutdown_event.is_set())
            current = threading.current_thread()
            with self._lock:
                is_current = self._thread is current
                if is_current:
                    self._thread = None
                    self.running = False
            if failed and is_current:
                self.app.mobile_voice.say("optimizer_error")
                self.app.call_in_ui(self._on_change)

    def shutdown(self):
        with self._lock:
            stop_event, worker = self._stop_event, self._thread
        stop_event.set()
        if worker and worker.is_alive() and worker is not threading.current_thread():
            worker.join(timeout=1.5)
        with self.registry.lock:
            self.registry.management_enabled = False
            _, pending = self.registry.release_inactive({})
            if pending:
                self.logger.warning("Could not restore process settings for PIDs %s", pending)
