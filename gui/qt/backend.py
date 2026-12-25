"""Application backend bridge shared by every QML page.

``AppBackend`` owns the long-lived services that the CustomTkinter ``App``
owned before (TTS engine, CPU Stability engine, Mobile Microphone, voice
alerts, config files) and the cross-page UI plumbing: translations, dialogs,
file pickers, tray notifications, page/visibility state and shutdown.

Nothing here blocks the GUI thread: Windows commands, network requests and
file scans go to ``self.pool`` (persistent workers) and report back through
``self.dispatcher``.
"""

import configparser
import itertools
import logging
import os
import subprocess
import sys
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication

from core import cable_output, elevation
from core.app_logger import get_app_dir, get_config_path, get_logger
from core.mobile_mic.controller import MobileMicController
from core.mobile_mic.settings import (
    load_settings as load_mobile_mic_settings,
    store_settings as store_mobile_mic_settings,
)
from core.mobile_mic.voice_alerts import VoiceAlerts
from core.update_checker import compare_versions, fetch_latest_tag, parse_version_tag
from core.version import APP_VERSION, GITHUB_RELEASES_URL
from optimizer.optimizer_core.config_loader import load_config as load_opt_config
from optimizer.optimizer_core.cpu_stability import StabilityEngine

from ..i18n import LANGUAGE_NAMES, THAI
from .base import StateObject, as_bool, plain
from .dispatch import Dispatcher, TaskPool

CREATE_NO_WINDOW = 0x08000000

PAGES = (
    "dashboard", "chat", "optimizer", "windowstools",
    "mobilemic", "screenshare", "voicemic", "assistant", "reminders", "shortcuts", "settings",
)

# [settings] keys owned by App Settings, with their defaults.
APP_SETTING_DEFAULTS = {
    "start_minimized": False,
    "minimize_to_tray": True,
    "run_on_startup": False,
    "auto_start_optimizer": False,
    "run_as_admin": False,
    "windows_notifications": True,
    "auto_check_updates": True,
    # New with the Qt UI: lightweight transitions can be turned off.
    "ui_animations": True,
    # Mobile alerts ("System TTS") also go into CABLE Input.
    "system_tts_to_mic": False,
    # The menu on the left shows icons only.
    "sidebar_collapsed": False,
    # Empty the standby memory every hour (a Windows task).
    "ram_cleanup": False,
}


def translate(language_code, text):
    """Same rules as the CustomTkinter ``App.tr`` (emoji-prefix aware)."""
    text = "" if text is None else str(text)
    if language_code == "th":
        exact = THAI.get(text)
        if exact is not None:
            return exact
        for english, thai in THAI.items():
            if english and text.endswith(english):
                return text[: -len(english)] + thai
        return text
    return text


class AppBackend(QObject):
    """Root object handed to ``Main.qml`` as the required ``app`` property."""

    languageChanged = Signal()
    pageChanged = Signal()
    uiActiveChanged = Signal()
    animationsChanged = Signal()
    dialogRequested = Signal(int, str, str, str)  # id, kind, title, text
    fileDialogRequested = Signal(int, str, str, "QVariantList")  # id, mode, title, filters
    navigateRequested = Signal(str)
    restoreRequested = Signal()
    exitRequested = Signal()
    hideRequested = Signal()

    def __init__(self, engine, instance_guard=None, parent=None):
        super().__init__(parent)
        self.logger = get_logger("App")
        self.engine = engine
        self.instance_guard = instance_guard
        self.shutdown_event = threading.Event()
        self.dispatcher = Dispatcher(self)
        self.pool = TaskPool(self.dispatcher, workers=4)
        self.notifier = None  # set by the tray integration
        self._dialog_ids = itertools.count(1)
        self._dialog_callbacks = {}
        self._file_callbacks = {}
        self._page = "dashboard"
        self._visited = {"dashboard"}
        self._window_visible = False
        self._window_minimized = False
        self._shutdown_hooks = []

        # ---- configuration (same files and keys as before)
        self.config = configparser.ConfigParser()
        if os.path.exists(get_config_path()):
            self.config.read(get_config_path(), encoding="utf-8")
        self.language_code = self.config.get("settings", "language", fallback="en-US")
        if self.language_code not in LANGUAGE_NAMES:
            self.language_code = "en-US"
        self.opt_config = load_opt_config()
        self.app_settings = {
            key: self.config.getboolean("settings", key, fallback=default)
            for key, default in APP_SETTING_DEFAULTS.items()
        }

        # ---- long-lived services (identical construction to the Tk App)
        self.cpu_stability = StabilityEngine(get_app_dir(), get_logger("CPU Stability"))
        self.cpu_stability_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cpu-stability")
        self.mobile_mic = MobileMicController(
            get_app_dir(),
            load_mobile_mic_settings(self.config),
            get_logger("Mobile Mic"),
            on_settings_changed=lambda settings: self.call_in_ui(
                lambda: self.save_mobile_mic_settings(settings, quiet=True)
            ),
        )
        self.mobile_voice = VoiceAlerts(
            os.path.join(get_app_dir(), "voice_alerts"),
            enabled=lambda: self.mobile_mic.settings.voice_alerts,
            language=lambda: "th" if self.language_code == "th" else "en",
            log=self.mobile_mic.log,
            to_mic=lambda: self.app_settings["system_tts_to_mic"],
        )
        self.mobile_mic.announce = self.mobile_voice.say
        self._phone_busy_checks = []
        self.mobile_mic.extra_activity = lambda: any(check() for check in tuple(self._phone_busy_checks))

        # Controllers are attached by gui.qt.app.build_controllers().
        self.controllers = {}

    # ------------------------------------------------- page controllers
    def _controller(name):
        def getter(self):
            return self.controllers.get(name)
        return getter

    dashboard = Property(QObject, _controller("dashboard"), constant=True)
    chat = Property(QObject, _controller("chat"), constant=True)
    optimizer = Property(QObject, _controller("optimizer"), constant=True)
    cpuStability = Property(QObject, _controller("cpustability"), constant=True)
    shutdownTimer = Property(QObject, _controller("shutdowntimer"), constant=True)
    cleanupSchedule = Property(QObject, _controller("cleanup"), constant=True)
    ramCleanup = Property(QObject, _controller("ramcleanup"), constant=True)
    windowsTools = Property(QObject, _controller("windowstools"), constant=True)
    mobileMic = Property(QObject, _controller("mobilemic"), constant=True)
    screenShare = Property(QObject, _controller("screenshare"), constant=True)
    shortcuts = Property(QObject, _controller("shortcuts"), constant=True)
    reminders = Property(QObject, _controller("reminders"), constant=True)
    assistant = Property(QObject, _controller("assistant"), constant=True)
    settings = Property(QObject, _controller("settings"), constant=True)
    del _controller

    # ------------------------------------------------------------ threading
    def call_in_ui(self, callback):
        if self.shutdown_event.is_set():
            return False
        return self.dispatcher.call_in_ui(callback)

    def run_task(self, work, done=None, error=None):
        return self.pool.run(work, done, error)

    def add_shutdown_hook(self, hook):
        self._shutdown_hooks.append(hook)

    def add_phone_busy_check(self, check):
        self._phone_busy_checks.append(check)

    # ------------------------------------------------------------- language
    def tr(self, text):
        return translate(self.language_code, text)

    def _get_strings(self):
        return THAI if self.language_code == "th" else {}

    strings = Property("QVariantMap", _get_strings, notify=languageChanged)

    def _get_language(self):
        return self.language_code

    language = Property(str, _get_language, notify=languageChanged)

    @Slot(str, result=str)
    def translate(self, text):
        return self.tr(text)

    @Slot(result="QVariantList")
    def languageChoices(self):
        return [{"code": "th", "name": LANGUAGE_NAMES["th"]},
                {"code": "en-US", "name": LANGUAGE_NAMES["en-US"]}]

    @Slot(str)
    def setLanguage(self, code):
        if code not in LANGUAGE_NAMES or code == self.language_code:
            return
        self.language_code = code
        if not self.config.has_section("settings"):
            self.config.add_section("settings")
        self.config.set("settings", "language", code)
        self.write_config()
        self.languageChanged.emit()
        for controller in self.controllers.values():
            hook = getattr(controller, "apply_language", None)
            if callable(hook):
                hook()

    def _get_version(self):
        return APP_VERSION

    version = Property(str, _get_version, constant=True)

    # ------------------------------------------------- pages and visibility
    def _get_page(self):
        return self._page

    currentPage = Property(str, _get_page, notify=pageChanged)

    @Slot(str)
    def showPage(self, page):
        if page not in PAGES or page == self._page:
            return
        self._page = page
        self._page_requested_at = time.perf_counter()
        first_visit = page not in self._visited
        self._visited.add(page)
        self.pageChanged.emit()
        self.uiActiveChanged.emit()
        controller = self.controllers.get(page)
        if controller is not None:
            hook = getattr(controller, "page_shown", None)
            if callable(hook):
                hook(first_visit)

    @Slot(str)
    def pageReady(self, page):
        """Called by Main.qml when a page finished loading (first visit only)."""
        started = getattr(self, "_page_requested_at", None)
        if started is not None and page == self._page:
            self.logger.debug(f"Page '{page}' ready in {(time.perf_counter() - started) * 1000:.0f} ms")

    def page_active(self, page):
        """True only when ``page`` is on screen (current page, window shown)."""
        return self._page == page and self.ui_active

    @property
    def ui_active(self):
        return self._window_visible and not self._window_minimized

    def _get_ui_active(self):
        return self.ui_active

    uiActive = Property(bool, _get_ui_active, notify=uiActiveChanged)

    def set_window_state(self, visible, minimized):
        before = self.ui_active
        self._window_visible = bool(visible)
        self._window_minimized = bool(minimized)
        if before != self.ui_active:
            self.uiActiveChanged.emit()
            for controller in self.controllers.values():
                hook = getattr(controller, "ui_active_changed", None)
                if callable(hook):
                    hook(self.ui_active)

    def _get_animations(self):
        return bool(self.app_settings.get("ui_animations", True))

    animations = Property(bool, _get_animations, notify=animationsChanged)

    # ------------------------------------------------------------- dialogs
    def ask(self, title, text, on_yes, on_no=None, kind="question"):
        """Non-blocking Yes/No dialog drawn in QML."""
        dialog_id = next(self._dialog_ids)
        self._dialog_callbacks[dialog_id] = (on_yes, on_no)
        self.dialogRequested.emit(dialog_id, kind, self.tr(title), self.tr(text))
        return dialog_id

    # ---------------------------------------------------- admin on demand
    def is_admin(self):
        return elevation.is_admin()

    def save_app_setting(self, key):
        """Save one App Settings value without the page's other unsaved switches."""
        if not self.config.has_section("settings"):
            self.config.add_section("settings")
        self.config.set("settings", key, str(self.app_settings[key]))
        self.write_config()

    def ensure_admin(self, feature):
        """Return True when admin rights are available for ``feature``.

        Otherwise ask whether to restart Streamer Suite through the UAC prompt
        and return False; the caller must not continue the action. Same
        behavior as the Tk ``App.ensure_admin``.
        """
        if elevation.is_admin():
            return True
        message = self.tr("{feature} needs administrator rights. Restart Streamer Suite as administrator now?")
        message = message.replace("{feature}", self.tr(feature))

        def declined():
            self.logger.info("%s skipped: administrator rights were not granted", feature)

        dialog_id = next(self._dialog_ids)
        self._dialog_callbacks[dialog_id] = (self.restart_as_admin, declined)
        self.dialogRequested.emit(dialog_id, "question", self.tr("Administrator rights needed"), message)
        return False

    def restart_as_admin(self):
        """Start an elevated copy, then close this one so it can take over."""
        self.logger.info("Restarting as administrator...")
        if elevation.relaunch_as_admin():
            self.exitRequested.emit()
            return True
        self.inform("Administrator rights needed", self.tr(
            "Windows did not start Streamer Suite as administrator. The app keeps running as a normal user."),
            kind="error")
        return False

    def inform(self, title, text, kind="info"):
        dialog_id = next(self._dialog_ids)
        self._dialog_callbacks[dialog_id] = (None, None)
        self.dialogRequested.emit(dialog_id, kind, self.tr(title), text)
        return dialog_id

    @Slot(int, bool)
    def answerDialog(self, dialog_id, accepted):
        on_yes, on_no = self._dialog_callbacks.pop(dialog_id, (None, None))
        callback = on_yes if accepted else on_no
        if callback is not None:
            try:
                callback()
            except Exception:
                self.logger.exception("Dialog action failed")

    def pick_file(self, title, filters, on_chosen, mode="open"):
        dialog_id = next(self._dialog_ids)
        self._file_callbacks[dialog_id] = on_chosen
        self.fileDialogRequested.emit(dialog_id, mode, self.tr(title), list(filters))

    @Slot(int, str)
    def answerFile(self, dialog_id, url_or_path):
        callback = self._file_callbacks.pop(dialog_id, None)
        if callback is None or not url_or_path:
            return
        path = url_or_path
        if path.startswith("file:"):
            path = QUrl(path).toLocalFile()
        try:
            callback(os.path.normpath(path))
        except Exception:
            self.logger.exception("File selection handler failed")

    # --------------------------------------------------------------- misc
    @Slot(str)
    def openUrl(self, url):
        try:
            webbrowser.open(url)
        except Exception as error:
            self.logger.error(f"Unable to open {url}: {error}")

    def open_uri(self, uri, on_error=None):
        try:
            os.startfile(uri)
        except (AttributeError, OSError) as error:
            if on_error:
                on_error(error)
            else:
                self.logger.error(f"Could not open {uri}: {error}")

    @Slot(str)
    def copyText(self, text):
        QGuiApplication.clipboard().setText(text or "")

    def notify_windows(self, title, message):
        if not self.app_settings.get("windows_notifications", True) or self.notifier is None:
            return
        try:
            self.notifier(title, message)
        except Exception as error:
            self.logger.debug(f"Windows notification unavailable: {error}")

    @Slot()
    def openNotices(self):
        base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else \
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        path = os.path.join(base, "THIRD_PARTY_NOTICES.txt")
        if os.path.exists(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        else:
            self.openUrl("https://github.com/TDitbam/TDitbam-Streamer-Suite/blob/main/THIRD_PARTY_NOTICES.txt")

    # ------------------------------------------------------------ config IO
    def write_config(self):
        """Persist config.ini (shared by every page, as before)."""
        try:
            with open(get_config_path(), "w", encoding="utf-8") as config_file:
                self.config.write(config_file)
            return True
        except OSError as error:
            self.logger.error(f"Could not save settings: {error}")
            return False

    def save_mobile_mic_settings(self, settings, quiet=False):
        store_mobile_mic_settings(self.config, settings)
        if self.write_config() and not quiet:
            self.logger.debug("Mobile Microphone settings saved.")

    # ------------------------------------------------------------- shutdown
    @Slot()
    def closeRequested(self):
        """Window close button: hide to the tray when enabled, otherwise exit."""
        if self.app_settings.get("minimize_to_tray", True):
            self.hideRequested.emit()
        else:
            self.exitRequested.emit()

    @Slot()
    def requestExit(self):
        self.exitRequested.emit()

    def shutdown(self):
        if self.shutdown_event.is_set():
            return
        self.shutdown_event.set()
        self.logger.info("Exiting application...")
        for hook in reversed(self._shutdown_hooks):
            try:
                hook()
            except Exception:
                self.logger.exception("Shutdown step failed")
        try:
            self.mobile_mic.shutdown()
        except Exception:
            self.logger.exception("Mobile Microphone shutdown failed")
        self.mobile_voice.shutdown()
        self.cpu_stability_worker.shutdown(wait=False, cancel_futures=True)
        try:
            self.engine.stop()
        except Exception:
            self.logger.exception("Bot Live Chat shutdown failed")
        self.dispatcher.close()
        self.pool.shutdown()


class SettingsController(StateObject):
    """App Settings page (+ the shared startup switches on Mobile Microphone)."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.logger = get_logger("Logic")
        self._saved_run_on_startup = app.app_settings["run_on_startup"]
        # A startup-task change saved while unelevated is finished after the
        # elevated restart (finish_pending_startup_task).
        if app.config.getboolean("settings", STARTUP_TASK_PENDING_KEY, fallback=False):
            self._saved_run_on_startup = not app.app_settings["run_on_startup"]
        self._update_check_running = False
        self.latest_update_tag = None
        self.update_download_url = None
        self.update_status_key = "Updates have not been checked yet"
        self._publish()

    def _publish(self):
        values = dict(self.app.app_settings)
        values.update(
            latest_tag=self.latest_update_tag or "",
            update_status=self.app.tr(self.update_status_key),
            update_status_key=self.update_status_key,
            checking=self.update_status_key == "Checking GitHub tags...",
        )
        self.update_state(values)

    def apply_language(self):
        self._publish()

    @Slot(str, "QVariant")
    def set(self, key, value):
        if key not in APP_SETTING_DEFAULTS:
            return
        self.app.app_settings[key] = as_bool(value)
        if key == "ui_animations":
            self.app.animationsChanged.emit()
        elif key == "system_tts_to_mic":
            self._save_system_tts()
        self._publish()

    @Slot()
    def toggleSystemTts(self):
        """Dashboard button, shortcut and tray menu: the page may be hidden, so say the result."""
        self.set("system_tts_to_mic", not self.app.app_settings["system_tts_to_mic"])
        on = self.app.app_settings["system_tts_to_mic"]
        self.app.notify_windows("System TTS", self.app.tr(
            "System TTS now goes into the microphone" if on else "System TTS now plays on the speakers only"))

    @Slot()
    def toggleSidebar(self):
        self.set("sidebar_collapsed", not self.app.app_settings["sidebar_collapsed"])
        self.app.save_app_setting("sidebar_collapsed")

    def _save_system_tts(self):
        app = self.app
        app.save_app_setting("system_tts_to_mic")
        if app.app_settings["system_tts_to_mic"] and cable_output.find_cable() is None:
            app.inform("System TTS", app.tr(
                "VB-CABLE (CABLE Input) was not found. Install VB-CABLE from the Mobile Microphone page."))

    @Slot(str, "QVariant")
    def setAndSave(self, key, value):
        self.set(key, value)
        self.save()

    @Slot()
    def save(self):
        app = self.app
        s = "settings"
        if not app.config.has_section(s):
            app.config.add_section(s)
        for key in APP_SETTING_DEFAULTS:
            app.config.set(s, key, str(app.app_settings[key]))
        enabled = app.app_settings["run_on_startup"]
        startup_changed = enabled != self._saved_run_on_startup
        # The startup task runs the app with highest privileges, so creating
        # or removing it needs admin rights. Without them, remember the change
        # and finish it after the app restarts elevated.
        defer_startup_task = startup_changed and not app.is_admin()
        if defer_startup_task:
            app.config.set(s, STARTUP_TASK_PENDING_KEY, "True")
        app.write_config()
        self.logger.info("General application settings saved.")
        if defer_startup_task:
            app.ensure_admin("Windows startup")
        elif startup_changed:
            self._sync_startup_task(enabled)

    def _sync_startup_task(self, enabled, finished=None):
        # schtasks can take a while; never run it on the GUI thread.
        def done(ok):
            if ok:
                self._saved_run_on_startup = enabled
                if finished is not None:
                    finished()

        self.app.run_task(lambda: sync_startup_task(enabled, self.logger), done)

    def finish_pending_startup_task(self):
        """Create or remove the startup task saved while running unelevated."""
        app = self.app
        s = "settings"
        if not app.config.getboolean(s, STARTUP_TASK_PENDING_KEY, fallback=False) or not app.is_admin():
            return

        def finished():
            app.config.remove_option(s, STARTUP_TASK_PENDING_KEY)
            app.write_config()

        self._sync_startup_task(app.app_settings["run_on_startup"], finished)

    # ---------------------------------------------------------- updates
    @Slot()
    def checkUpdates(self):
        self.check_for_updates()

    def check_for_updates(self, automatic=False):
        if self._update_check_running or self.app.shutdown_event.is_set():
            return
        self._update_check_running = True
        self.update_status_key = "Checking GitHub tags..."
        self._publish()

        def work():
            update_info = fetch_latest_tag()
            current_version = parse_version_tag(APP_VERSION)
            if current_version is None:
                raise ValueError(f"Invalid application version: {APP_VERSION}")
            return update_info, compare_versions(current_version, update_info.version)

        def done(result):
            update_info, comparison = result
            self._update_check_running = False
            self.latest_update_tag = update_info.tag_name
            self.update_download_url = update_info.download_url
            if comparison < 0:
                self.update_status_key = "A new version is available"
                self.logger.info(f"Update available: {update_info.tag_name} (current: v{APP_VERSION})")
                self.app.notify_windows(
                    "Streamer Suite", f"{self.app.tr('A new version is available')}: {update_info.tag_name}")
            elif comparison == 0:
                self.update_status_key = "You are using the latest version"
                self.logger.info(f"Update check complete: v{APP_VERSION} is current.")
            else:
                self.update_status_key = "This build is newer than the latest GitHub tag"
                self.logger.info(f"Development build v{APP_VERSION}; latest tag is {update_info.tag_name}.")
            self._publish()

        def failed(error):
            self.logger.warning(f"Update check failed: {error}")
            self._update_check_running = False
            self.update_status_key = "Unable to check for updates"
            self._publish()

        self.app.run_task(work, done, failed)

    @Slot()
    def openRelease(self):
        self.app.openUrl(self.update_download_url or GITHUB_RELEASES_URL)


# Set while a Windows startup change waits for the app to restart elevated
# (same key as gui.logic_app_settings).
STARTUP_TASK_PENDING_KEY = "startup_task_pending"


def sync_startup_task(enabled, logger):
    """Sync the elevated startup task with Windows Task Scheduler (worker thread)."""
    if os.name != "nt":
        return True
    task_name = "TDitbam_Startup"
    if enabled:
        if getattr(sys, "frozen", False):
            task_run = f'"{sys.executable}"'
        else:
            app_path = os.path.abspath(sys.argv[0])
            python_exe = sys.executable
            if python_exe.endswith("python.exe"):
                pythonw_exe = python_exe.replace("python.exe", "pythonw.exe")
                if os.path.exists(pythonw_exe):
                    python_exe = pythonw_exe
            task_run = f'"{python_exe}" "{app_path}"'
        # /f updates in place: a failed create keeps the previous entry.
        cmd = ["schtasks", "/create", "/tn", task_name, "/tr", task_run, "/sc", "onlogon", "/rl", "highest", "/f"]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             creationflags=CREATE_NO_WINDOW)
        if res.returncode == 0:
            logger.info("Startup task scheduled successfully with highest privileges (bypassing UAC).")
            return True
        logger.error(f"Failed to schedule startup task. Error: {res.stderr.strip()}")
        return False

    delete_result = subprocess.run(["schtasks", "/delete", "/tn", task_name, "/f"],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                   creationflags=CREATE_NO_WINDOW)
    if delete_result.returncode == 0:
        logger.info("Windows startup task disabled.")
        return True
    query_result = subprocess.run(["schtasks", "/query", "/tn", task_name],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  creationflags=CREATE_NO_WINDOW)
    if query_result.returncode != 0:
        logger.info("Windows startup task is already disabled.")
        return True
    error = delete_result.stderr.strip() or delete_result.stdout.strip()
    logger.error(f"Failed to disable the Windows startup task. Error: {error}")
    return False


__all__ = ["AppBackend", "SettingsController", "translate", "PAGES", "plain"]
