"""Qt Quick (QML) front end of Streamer Suite.

``run(engine, instance_guard)`` replaces ``gui.app.App(...).run()``:

* one ``QApplication`` (needed for ``QSystemTrayIcon``), one QML engine and
  one window that is created once and only hidden/shown afterwards, so
  minimize/restore never rebuilds pages or reloads QML;
* Direct3D 11 through Qt RHI by default, probed before the window exists,
  with WARP / the software renderer as fallback (``--graphics`` or
  ``STREAMER_SUITE_GRAPHICS`` override it);
* persistent graphics resources and scene graph, so a restore only has to
  present one new frame;
* UI timers are paused while the window is hidden or minimized (see
  ``AppBackend.set_window_state``); background services keep running.

All Python here is kept compatible with Python 3.9.
"""

import ctypes
import logging
import os
import sys
import time

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Slot, qInstallMessageHandler, QtMsgType
from PySide6.QtGui import QFont, QGuiApplication, QIcon, QWindow
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonInstance
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from core.app_logger import get_app_dir, get_logger

from .alerts import AlertWatcher
from .backend import AppBackend
from .controllers.chat import ChatController
from .controllers.calculator import CalculatorController
from .controllers.chat_overlay import ChatOverlayController
from .controllers.cpu_stability import CpuStabilityController
from .controllers.dashboard import DashboardController
from .controllers.mic_cleaner import MicCleanerController
from .controllers.mobile_mic import MobileMicPageController
from .controllers.optimizer import OptimizerController
from .controllers.screen_share import ScreenShareController
from .controllers.shortcuts import ShortcutsController
from .controllers.assistant import AssistantController
from .controllers.cleanup_schedule import CleanupScheduleController
from .controllers.ram_cleanup import RamCleanupController
from .controllers.reminders import RemindersController
from .controllers.system_tts import SystemTtsController
from .controllers.voice_maker import VoiceMakerController
from .controllers.shutdown_timer import ShutdownTimerController
from .controllers.windows_tools import WindowsToolsController
from .backend import SettingsController
from .services import ChatService, OptimizerService
from .settings_search import SettingsSearch
from .tray_menu import TrayMenu

QML_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qml")
ICON_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "icon.ico"))
GRAPHICS_CHOICES = ("auto", "d3d11", "warp", "software", "opengl", "vulkan", "d3d12")
FALLBACK_MARKER = "graphics_fallback.txt"

qml_logger = get_logger("QML")


# ------------------------------------------------------------------ graphics
def _d3d11_available(driver_type):
    """Ask D3D11 whether a device of ``driver_type`` can be created (no device is kept)."""
    if os.name != "nt":
        return False
    try:
        d3d11 = ctypes.windll.d3d11
    except OSError:
        return False
    feature_level = ctypes.c_uint(0)
    try:
        result = d3d11.D3D11CreateDevice(
            None, driver_type, None, 0, None, 0, 7,  # D3D11_SDK_VERSION
            None, ctypes.byref(feature_level), None,
        )
    except Exception:
        return False
    # With no device requested a successful probe returns S_FALSE (1).
    return result in (0, 1) and feature_level.value >= 0xA000  # feature level 10.0+


def requested_graphics(argv):
    for arg in argv:
        if arg.startswith("--graphics="):
            return arg.split("=", 1)[1].strip().lower()
    return (os.environ.get("STREAMER_SUITE_GRAPHICS") or "auto").strip().lower()


def configure_graphics(argv, logger):
    """Pick the scene graph backend before any window exists. Returns its name."""
    choice = requested_graphics(argv)
    if choice not in GRAPHICS_CHOICES:
        logger.warning(f"Unknown graphics backend '{choice}', using auto")
        choice = "auto"
    marker = os.path.join(get_app_dir(), FALLBACK_MARKER)
    if choice == "auto" and os.path.exists(marker):
        # The previous run could not start its renderer: stay on the safe one.
        choice = "software"
        logger.warning("Previous graphics failure recorded; using the software renderer "
                       f"(delete {marker} to try Direct3D 11 again).")
    if choice == "auto":
        if _d3d11_available(1):  # D3D_DRIVER_TYPE_HARDWARE
            choice = "d3d11"
        elif _d3d11_available(5):  # D3D_DRIVER_TYPE_WARP
            choice = "warp"
        else:
            choice = "software"
    api = {
        "d3d11": QSGRendererInterface.GraphicsApi.Direct3D11,
        "warp": QSGRendererInterface.GraphicsApi.Direct3D11,
        "d3d12": QSGRendererInterface.GraphicsApi.Direct3D12,
        "opengl": QSGRendererInterface.GraphicsApi.OpenGL,
        "vulkan": QSGRendererInterface.GraphicsApi.Vulkan,
        "software": QSGRendererInterface.GraphicsApi.Software,
    }[choice]
    if choice == "warp":
        os.environ["QSG_RHI_PREFER_SOFTWARE_RENDERER"] = "1"
    QQuickWindow.setGraphicsApi(api)
    return choice


def _qt_message(mode, context, message):
    level = {
        QtMsgType.QtDebugMsg: logging.DEBUG, QtMsgType.QtInfoMsg: logging.INFO,
        QtMsgType.QtWarningMsg: logging.WARNING, QtMsgType.QtCriticalMsg: logging.ERROR,
        QtMsgType.QtFatalMsg: logging.CRITICAL,
    }.get(mode, logging.INFO)
    where = ""
    if context is not None and context.file:
        where = f" ({os.path.basename(context.file)}:{context.line})"
    qml_logger.log(level, f"{message}{where}")


# -------------------------------------------------------------------- window
class WindowManager(QObject):
    """Show/hide/restore the one QML window and the tray icon."""

    def __init__(self, qapp, backend, window, graphics, logger):
        super().__init__(backend)
        self.qapp = qapp
        self.backend = backend
        self.window = window
        self.logger = logger
        self.graphics = graphics
        self._restore_started = None
        self._restore_reason = ""
        self._first_frame_logged = False
        self.tray = None

        window.setPersistentGraphics(True)
        window.setPersistentSceneGraph(True)
        if os.path.exists(ICON_PATH):
            window.setIcon(QIcon(ICON_PATH))
        window.visibilityChanged.connect(self._visibility_changed)
        window.windowStateChanged.connect(lambda _state: self._visibility_changed(window.visibility()))
        # Never run Python on the render thread: with the threaded render
        # loop (D3D11) the GUI thread can hold the GIL while it waits for the
        # render thread (hide, grab, resize), which would deadlock. These
        # signals are queued to the GUI thread instead, and frameSwapped is
        # only connected while a restore or the first frame is being timed.
        window.sceneGraphInitialized.connect(self._scene_graph_ready, Qt.QueuedConnection)
        self._timing = False
        self._watch_frames()
        window.sceneGraphError.connect(self._scene_graph_error)
        backend.restoreRequested.connect(self.restore)
        backend.hideRequested.connect(self.hide_to_tray)

        self._topmost_timer = QTimer(self)
        self._topmost_timer.setSingleShot(True)
        self._topmost_timer.setInterval(150)
        self._topmost_timer.timeout.connect(self._release_topmost)

    # ------------------------------------------------------------- tray
    def create_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.logger.warning("System tray is not available")
            return
        icon = QIcon(ICON_PATH) if os.path.exists(ICON_PATH) else self.qapp.windowIcon()
        tray = QSystemTrayIcon(icon, self)
        tray.setToolTip("Streamer Suite")
        self._tray_menu = TrayMenu(self.backend, self.restore)
        tray.setContextMenu(self._tray_menu.menu)
        self._tray_menu.menuReplaced.connect(lambda: tray.setContextMenu(self._tray_menu.menu))
        tray.activated.connect(self._tray_activated)
        tray.show()
        self.tray = tray
        self.backend.notifier = lambda title, message: tray.showMessage(
            title, message, QSystemTrayIcon.MessageIcon.Information, 5000)

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore()

    # ----------------------------------------------------- visibility
    def _visibility_changed(self, visibility):
        visible = self.window.isVisible() and visibility != QWindow.Visibility.Hidden
        minimized = visibility == QWindow.Visibility.Minimized or bool(
            self.window.windowStates() & Qt.WindowState.WindowMinimized)
        was_active = self.backend.ui_active
        self.backend.set_window_state(visible, minimized)
        if (self.backend.ui_active and not was_active and self._restore_started is None
                and self._first_frame_logged):
            # Taskbar click / Alt+Tab restore: time it as well.
            self._restore_started = time.perf_counter()
            self._restore_reason = "taskbar"
            self._watch_frames()

    def show_first(self):
        self.window.show()
        self.window.raise_()
        self.window.requestActivate()

    @Slot()
    def restore(self):
        """Bring the existing window back; nothing is rebuilt or reloaded."""
        if self.backend.shutdown_event.is_set():
            return
        window = self.window
        self._restore_started = time.perf_counter()
        self._restore_reason = "tray"
        self._watch_frames()
        states = window.windowStates()
        if states & Qt.WindowState.WindowMinimized:
            window.setWindowStates(states & ~Qt.WindowState.WindowMinimized)
        if not window.isVisible():
            window.show()
        window.raise_()
        window.requestActivate()
        self._pulse_topmost()

    @Slot()
    def hide_to_tray(self):
        if not self.backend.shutdown_event.is_set():
            self.window.hide()

    def _hwnd(self):
        try:
            return int(self.window.winId())
        except Exception:
            return 0

    def _pulse_topmost(self):
        # Same trick as the Tk window: a short topmost pulse reliably brings
        # the window to the front after a duplicate launch or tray click.
        if os.name != "nt":
            return
        hwnd = self._hwnd()
        if not hwnd:
            return
        user32 = ctypes.windll.user32
        flags = 0x0001 | 0x0002 | 0x0010  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
        user32.SetWindowPos(ctypes.c_void_p(hwnd), ctypes.c_void_p(-1), 0, 0, 0, 0, flags)
        user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
        self._topmost_timer.start()

    def _release_topmost(self):
        hwnd = self._hwnd()
        if hwnd and os.name == "nt":
            flags = 0x0001 | 0x0002 | 0x0010
            ctypes.windll.user32.SetWindowPos(ctypes.c_void_p(hwnd), ctypes.c_void_p(-2), 0, 0, 0, 0, flags)

    # --------------------------------------------- render diagnostics
    def _watch_frames(self):
        if not self._timing:
            self._timing = True
            self.window.frameSwapped.connect(self._frame_swapped, Qt.QueuedConnection)

    def _frame_swapped(self):
        if self._timing:
            self._timing = False
            self.window.frameSwapped.disconnect(self._frame_swapped)
        started = self._restore_started
        if started is not None:
            self._restore_started = None
            elapsed = (time.perf_counter() - started) * 1000
            self.logger.debug(f"Restore ({self._restore_reason}): first frame after {elapsed:.1f} ms")
        if not self._first_frame_logged:
            self._first_frame_logged = True
            self.logger.debug(f"First frame presented {(time.perf_counter() - STARTED) * 1000:.0f} ms after start")

    def _scene_graph_ready(self):
        try:
            api = self.window.rendererInterface().graphicsApi()
            name = getattr(api, "name", str(api))
        except Exception:
            name = "unknown"
        detail = ""
        try:
            rhi = self.window.rhi()
            if rhi is not None:
                info = rhi.driverInfo()
                detail = f" on {bytes(info.deviceName).decode(errors='replace') if not isinstance(info.deviceName, str) else info.deviceName}"
        except Exception:
            pass
        self.logger.info(f"Graphics: {name} (requested {self.graphics}){detail}")

    def _scene_graph_error(self, error, message):
        self.logger.error(f"Graphics initialisation failed ({error}): {message}")
        if self.graphics != "software":
            try:
                with open(os.path.join(get_app_dir(), FALLBACK_MARKER), "w", encoding="utf-8") as marker:
                    marker.write(f"{self.graphics}: {message}\n")
            except OSError:
                pass
        _message_box("Streamer Suite",
                     "The graphics renderer could not start. Streamer Suite will use the software renderer "
                     "the next time it starts.\n\n" + str(message))
        self.backend.requestExit()


def _message_box(title, text):
    if os.name == "nt":
        try:
            ctypes.windll.user32.MessageBoxW(None, str(text), str(title), 0x10)
            return
        except Exception:
            pass
    print(f"{title}: {text}", file=sys.stderr)


# --------------------------------------------------------------- controllers
def build_controllers(backend):
    holder = {}

    def services_changed():
        dashboard = holder.get("dashboard")
        if dashboard is not None:
            dashboard.refresh_services()
        chat = holder.get("chat")
        if chat is not None:
            chat.sync_asking()

    chat_service = ChatService(backend, services_changed)
    optimizer_service = OptimizerService(backend, services_changed)
    dashboard = DashboardController(backend, chat_service, optimizer_service)
    holder["dashboard"] = dashboard
    optimizer = OptimizerController(backend, optimizer_service, dashboard)
    controllers = {
        "dashboard": dashboard,
        "chat": ChatController(backend, chat_service),
        "chatoverlay": ChatOverlayController(backend, chat_service),
        "miccleaner": MicCleanerController(backend),
        "optimizer": optimizer,
        "cpustability": CpuStabilityController(backend, optimizer_service, optimizer),
        "windowstools": WindowsToolsController(backend),
        "shutdowntimer": ShutdownTimerController(backend),
        "cleanup": CleanupScheduleController(backend),
        "ramcleanup": RamCleanupController(backend),
        "mobilemic": MobileMicPageController(backend),
        "screenshare": ScreenShareController(backend),
        "systemtts": SystemTtsController(backend),
        "reminders": RemindersController(backend),
        "calculator": CalculatorController(backend),
        "shortcuts": ShortcutsController(backend),
        "assistant": AssistantController(backend, chat_service),
        "voicemaker": VoiceMakerController(backend),
        "settings": SettingsController(backend),
        "search": SettingsSearch(backend),
    }
    backend.controllers.update(controllers)
    holder["chat"] = controllers["chat"]
    controllers["chat"].sync_asking()
    backend.optimizer_service = optimizer_service
    backend.chat_service = chat_service

    # Shutdown hooks run in reverse order: pages first, then services.
    backend.add_shutdown_hook(optimizer_service.shutdown)
    for name in ("chatoverlay", "miccleaner", "dashboard", "cpustability", "windowstools", "mobilemic", "screenshare", "reminders", "shortcuts", "voicemaker"):
        backend.add_shutdown_hook(controllers[name].shutdown)
    return controllers


# ----------------------------------------------------------------------- run
STARTED = time.perf_counter()


def platform_arguments():
    """Let Qt draw menus itself. With a Qt Quick window it would use native
    Windows menus, whose submenus crash Qt 6.10 (stack overflow in qwindows)."""
    if os.name != "nt" or os.environ.get("QT_QPA_PLATFORM"):
        return []
    return ["-platform", "windows:menus=none"]


def run(engine, instance_guard=None, argv=None):
    global STARTED
    STARTED = time.perf_counter()
    argv = list(sys.argv if argv is None else argv)
    logger = get_logger("App")

    qInstallMessageHandler(_qt_message)
    QQuickStyle.setStyle("Basic")
    graphics = configure_graphics(argv, logger)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    QApplication.setApplicationName("Streamer Suite")
    QApplication.setOrganizationName("TDitbam")
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("TDitbam.StreamerSuite")
        except Exception:
            pass
    qapp = QApplication.instance() or QApplication(argv + platform_arguments())
    qapp.setQuitOnLastWindowClosed(False)  # the tray keeps the app alive
    font = QFont("Segoe UI", 10)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    qapp.setFont(font)
    if os.path.exists(ICON_PATH):
        qapp.setWindowIcon(QIcon(ICON_PATH))

    backend = AppBackend(engine, instance_guard)
    build_controllers(backend)
    qmlRegisterSingletonInstance(AppBackend, "StreamerSuite", 1, 0, "Backend", backend)

    qml = QQmlApplicationEngine()
    qml.addImportPath(QML_DIR)
    qml.load(QUrl.fromLocalFile(os.path.join(QML_DIR, "Main.qml")))
    roots = qml.rootObjects()
    if not roots:
        backend.shutdown()
        raise RuntimeError("Main.qml could not be loaded (see the application log for QML errors)")
    window = roots[0]
    manager = WindowManager(qapp, backend, window, graphics, logger)
    manager.create_tray()
    backend.controllers["chatoverlay"].attach(qml)
    logger.debug(f"QML loaded {(time.perf_counter() - STARTED) * 1000:.0f} ms after start")

    exiting = {"done": False}

    def do_exit():
        if exiting["done"]:
            return
        exiting["done"] = True
        window.hide()
        if manager.tray is not None:
            manager.tray.hide()
        backend.shutdown()
        qapp.quit()

    backend.exitRequested.connect(do_exit)
    qapp.aboutToQuit.connect(lambda: backend.shutdown())

    # ---- startup sequence (same order and delays as the Tk App)
    dashboard = backend.controllers["dashboard"]
    dashboard.start()

    def start_cpu_stability():
        try:
            backend.cpu_stability.apply_startup()
        except Exception:
            logger.exception("CPU Stability startup profile failed")

    backend.cpu_stability_worker.submit(start_cpu_stability)

    trim = {"future": None}

    def tick_trim():
        if backend.shutdown_event.is_set():
            trim_timer.stop()
            return
        future = trim["future"]
        if backend.cpu_stability.trim_active and (future is None or future.done()):
            try:
                trim["future"] = backend.cpu_stability_worker.submit(backend.cpu_stability.update_trim)
            except RuntimeError:
                pass

    trim_timer = QTimer(backend)
    trim_timer.timeout.connect(tick_trim)
    trim_timer.start(2000)

    # Finish a Windows startup change saved before restarting elevated.
    QTimer.singleShot(600, backend.controllers["settings"].finish_pending_startup_task)
    QTimer.singleShot(700, backend.controllers["cleanup"].migrate)
    if backend.app_settings.get("auto_start_optimizer"):
        QTimer.singleShot(800, backend.optimizer_service.start_automatically)
    QTimer.singleShot(1000, backend.chat_service.start_automatically)
    if instance_guard is not None:
        activation_timer = QTimer(backend)

        def poll_activation():
            if instance_guard.activation_requested():
                manager.restore()

        activation_timer.timeout.connect(poll_activation)
        activation_timer.start(250)
    QTimer.singleShot(1200, backend.mobile_mic.startup)
    QTimer.singleShot(1300, backend.controllers["miccleaner"].startup)
    QTimer.singleShot(5000, backend.controllers["systemtts"].prepare_voice)
    QTimer.singleShot(1500, lambda: backend.notify_windows("Streamer Suite", backend.tr("Application is ready")))
    QTimer.singleShot(1500, lambda: backend.mobile_voice.say("app_ready"))
    AlertWatcher(backend).start()
    if backend.app_settings.get("auto_check_updates"):
        QTimer.singleShot(2200, lambda: backend.controllers["settings"].check_for_updates(automatic=True))

    if not backend.app_settings.get("start_minimized"):
        manager.show_first()
    else:
        backend.set_window_state(False, False)

    try:
        return qapp.exec()
    finally:
        backend.shutdown()
        del qml
