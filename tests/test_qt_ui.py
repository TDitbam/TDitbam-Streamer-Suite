"""Tests for the Qt Quick (QML) front end in gui/qt.

No window is shown, nothing is elevated and no Windows setting is changed:
hardware samplers and system commands are replaced by fakes.
"""

import ast
import gc
import os
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

try:
    from PySide6.QtCore import QEventLoop, QObject, QTimer, QUrl
    from PySide6.QtWidgets import QApplication
    HAVE_QT = True
except ImportError:  # pragma: no cover - PySide6 is a runtime dependency
    HAVE_QT = False


def qt_app():
    from PySide6.QtWidgets import QApplication

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    gc.collect()  # see spin()
    return QApplication.instance() or QApplication([])


def spin(predicate, timeout=3.0):
    """Process Qt events until ``predicate()`` is true or the timeout passes."""
    # Controllers left by earlier tests must not be freed while Qt handles events: Qt crashes.
    gc.collect()
    app = QApplication.instance()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents(QEventLoop.AllEvents, 20)
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


class Python39SyntaxTest(unittest.TestCase):
    """The project targets Python 3.9: new modules must not use newer syntax."""

    def test_new_modules_parse_as_python_39(self):
        paths = [os.path.join(ROOT, "main.py"), os.path.join(ROOT, "tools", "bench_gui.py")]
        for folder, _dirs, files in os.walk(os.path.join(ROOT, "gui", "qt")):
            paths += [os.path.join(folder, name) for name in files if name.endswith(".py")]
        for path in paths:
            with open(path, encoding="utf-8") as handle:
                source = handle.read()
            with self.subTest(path=os.path.relpath(path, ROOT)):
                ast.parse(source, filename=path, feature_version=(3, 9))
                self.assertNotIn("match ", [line.strip()[:6] for line in source.splitlines()])


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class DispatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_app()

    def test_latest_value_keeps_only_newest(self):
        from gui.qt.dispatch import LatestValue

        slot = LatestValue()
        self.assertEqual(slot.get(), (0, None))
        for value in range(100):
            slot.put(value)
        self.assertEqual(slot.get(), (100, 99))
        self.assertEqual(slot.version, 100)

    def test_task_pool_reports_on_gui_thread(self):
        from gui.qt.dispatch import Dispatcher, TaskPool

        dispatcher = Dispatcher()
        pool = TaskPool(dispatcher, workers=2)
        seen = {}

        def work():
            seen["worker"] = threading.current_thread() is threading.main_thread()
            return 42

        def done(result):
            seen["result"] = result
            seen["done_on_main"] = threading.current_thread() is threading.main_thread()

        pool.run(work, done)
        self.assertTrue(spin(lambda: "result" in seen))
        self.assertEqual(seen, {"worker": False, "result": 42, "done_on_main": True})
        pool.shutdown()

    def test_task_pool_errors_and_closed_dispatcher(self):
        from gui.qt.dispatch import Dispatcher, TaskPool

        dispatcher = Dispatcher()
        pool = TaskPool(dispatcher, workers=1)
        errors = []
        pool.run(lambda: 1 / 0, error=errors.append)
        self.assertTrue(spin(lambda: errors))
        self.assertIsInstance(errors[0], ZeroDivisionError)
        dispatcher.close()
        self.assertFalse(dispatcher.call_in_ui(lambda: None))
        pool.shutdown()
        self.assertIsNone(pool.run(lambda: None))


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class StateAndModelsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_app()

    def test_state_object_emits_only_on_change(self):
        from gui.qt.base import StateObject

        state = StateObject()
        changes = []
        state.stateChanged.connect(lambda: changes.append(dict(state.state)))
        state.update_state(a=1, b=[1, 2])
        state.update_state(a=1, b=[1, 2])
        state.update_state({"a": 2})
        self.assertEqual(len(changes), 2)
        self.assertEqual(state.get("a"), 2)
        self.assertEqual(state.get("missing", "x"), "x")

    def test_as_bool(self):
        from gui.qt.base import as_bool

        for value in (True, "True", "true", "1", 1, "yes", "on"):
            self.assertTrue(as_bool(value), value)
        for value in (False, "False", "0", 0, "", None, "off"):
            self.assertFalse(as_bool(value), value)

    def test_log_model_trims_to_capacity(self):
        from gui.qt.models import LogModel

        model = LogModel(capacity=10, trim_to=5)
        model.append_lines([f"line {i}" for i in range(12)])
        self.assertLessEqual(model.rowCount(), 10)
        self.assertTrue(model.text().endswith("line 11"))
        model.clear()
        self.assertEqual(model.rowCount(), 0)

    def test_rows_model_updates_in_place(self):
        from gui.qt.models import RowsModel

        model = RowsModel(("name", "cpu"))
        resets = []
        model.modelReset.connect(lambda: resets.append(1))
        model.set_rows([{"name": "a", "cpu": 1}, {"name": "b", "cpu": 2}])
        changed = []
        model.dataChanged.connect(lambda *_: changed.append(1))
        model.set_rows([{"name": "a", "cpu": 5}, {"name": "b", "cpu": 2}])
        self.assertEqual(len(resets), 1)  # same length: no reset, only dataChanged
        self.assertTrue(changed)
        self.assertEqual(model.rowCount(), 2)


class HardwareMonitorTest(unittest.TestCase):
    """The 250 ms CPU/RAM sampler must not wait for the slow GPU query."""

    @unittest.skipUnless(HAVE_QT, "PySide6 not installed")
    def test_fast_samples_continue_while_gpu_query_blocks(self):
        from gui.qt.controllers import dashboard

        release = threading.Event()

        def slow_gpu():
            release.wait(5)
            return 12.0, {}

        memory = mock.Mock(percent=40.0, used=8 * 1024 ** 3, total=16 * 1024 ** 3)
        active, stop = threading.Event(), threading.Event()
        active.set()
        with mock.patch.object(dashboard, "sample_windows_gpu", slow_gpu), \
                mock.patch.object(dashboard, "sample_program_usage", lambda *_: [{"name": "x"}]), \
                mock.patch.object(dashboard, "split_p_e_cores", lambda *_: ([0, 1], [2, 3])), \
                mock.patch.object(dashboard.psutil, "cpu_percent", lambda **_: [10.0, 20.0, 30.0, 40.0]), \
                mock.patch.object(dashboard.psutil, "virtual_memory", lambda: memory):
            monitor = dashboard.HardwareMonitor(active, stop, mock.Mock())
            monitor.start()
            try:
                deadline = time.monotonic() + 3
                while monitor.snapshot.version < 4 and time.monotonic() < deadline:
                    time.sleep(0.05)
                version, snapshot = monitor.snapshot.get()
                self.assertGreaterEqual(version, 4, "CPU sampler stalled behind the GPU query")
                self.assertIsNone(snapshot["gpu_percent"])
                self.assertFalse(snapshot["gpu_measured"])
                self.assertEqual(snapshot["per_cpu"], [10.0, 20.0, 30.0, 40.0])
                release.set()
                deadline = time.monotonic() + 3
                while not monitor.snapshot.get()[1].get("gpu_measured") and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertEqual(monitor.snapshot.get()[1]["gpu_percent"], 12.0)
            finally:
                release.set()
                stop.set()
                monitor.poke()
                monitor.join(2)

    @unittest.skipUnless(HAVE_QT, "PySide6 not installed")
    def test_hidden_dashboard_skips_slow_samplers(self):
        from gui.qt.controllers import dashboard

        calls = []
        active, stop = threading.Event(), threading.Event()  # not visible
        memory = mock.Mock(percent=40.0, used=1, total=2)
        with mock.patch.object(dashboard, "sample_windows_gpu", lambda: calls.append("gpu") or (None, {})), \
                mock.patch.object(dashboard, "sample_program_usage", lambda *_: calls.append("rows") or []), \
                mock.patch.object(dashboard, "split_p_e_cores", lambda *_: ([0], [])), \
                mock.patch.object(dashboard.psutil, "cpu_percent", lambda **_: [5.0]), \
                mock.patch.object(dashboard.psutil, "virtual_memory", lambda: memory):
            monitor = dashboard.HardwareMonitor(active, stop, mock.Mock())
            monitor.start()
            try:
                time.sleep(0.6)
                self.assertEqual(calls, [])
                self.assertGreaterEqual(monitor.snapshot.version, 1)
            finally:
                stop.set()
                monitor.poke()
                monitor.join(2)


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class GraphicsSelectionTest(unittest.TestCase):
    def test_requested_graphics_from_args_and_env(self):
        from gui.qt import app as qt_main

        self.assertEqual(qt_main.requested_graphics(["x", "--graphics=Software"]), "software")
        with mock.patch.dict(os.environ, {"STREAMER_SUITE_GRAPHICS": "d3d11"}):
            self.assertEqual(qt_main.requested_graphics(["x"]), "d3d11")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("STREAMER_SUITE_GRAPHICS", None)
            self.assertEqual(qt_main.requested_graphics(["x"]), "auto")

    def test_d3d11_probe_returns_bool(self):
        from gui.qt import app as qt_main

        self.assertIsInstance(qt_main._d3d11_available(1), bool)


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class AdminOnDemandTest(unittest.TestCase):
    """The Qt UI asks for admin rights the same way as the Tk App."""

    def _service(self, admin, allow=False):
        from gui.qt.services import OptimizerService

        app = mock.Mock()
        app.is_admin.return_value = admin
        app.ensure_admin.return_value = allow
        return OptimizerService(app, lambda: None), app

    def test_optimizer_asks_before_starting_without_admin(self):
        service, app = self._service(admin=False)
        service.toggle()
        app.ensure_admin.assert_called_once_with("Optimizer")
        self.assertFalse(service.busy)
        self.assertFalse(service.running)

    def test_auto_start_never_prompts_without_admin(self):
        service, app = self._service(admin=False)
        app.app_settings = {"auto_start_optimizer": True}
        service.start_automatically()
        app.ensure_admin.assert_not_called()
        self.assertFalse(service.busy)
        self.assertFalse(service.running)

    def test_optimizer_starts_directly_with_admin(self):
        service, app = self._service(admin=True)
        ran = threading.Event()
        service._run = lambda stop_event: ran.set()
        service.toggle()
        app.ensure_admin.assert_not_called()
        self.assertTrue(ran.wait(3.0))

    def test_ensure_admin_shows_dialog_and_restarts_on_yes(self):
        from gui.qt.backend import AppBackend

        backend = mock.Mock()
        backend._dialog_ids = iter(range(1, 10))
        backend._dialog_callbacks = {}
        backend.tr = lambda text: text
        with mock.patch("gui.qt.backend.elevation.is_admin", return_value=False):
            self.assertFalse(AppBackend.ensure_admin(backend, "CPU Stability"))
        backend.dialogRequested.emit.assert_called_once()
        on_yes, on_no = backend._dialog_callbacks[1]
        self.assertIs(on_yes, backend.restart_as_admin)
        with mock.patch("gui.qt.backend.elevation.is_admin", return_value=True):
            self.assertTrue(AppBackend.ensure_admin(backend, "CPU Stability"))


@unittest.skipUnless(HAVE_QT, "PySide6 not installed")
class QmlCompileTest(unittest.TestCase):
    """Every QML file must compile (catches syntax and import errors)."""

    @classmethod
    def setUpClass(cls):
        cls.app = qt_app()

    def test_all_qml_files_compile(self):
        from PySide6.QtQml import QQmlComponent, QQmlEngine, qmlRegisterSingletonInstance
        from PySide6.QtQuickControls2 import QQuickStyle

        QQuickStyle.setStyle("Basic")

        class FakeBackend(QObject):
            pass

        holder = FakeBackend()
        qmlRegisterSingletonInstance(FakeBackend, "StreamerSuite", 1, 0, "Backend", holder)
        engine = QQmlEngine()
        qml_dir = os.path.join(ROOT, "gui", "qt", "qml")
        engine.addImportPath(qml_dir)
        files = []
        for folder, _dirs, names in os.walk(qml_dir):
            files += [os.path.join(folder, n) for n in names if n.endswith(".qml")]
        self.assertGreater(len(files), 20)
        for path in files:
            with self.subTest(qml=os.path.relpath(path, qml_dir)):
                component = QQmlComponent(engine, QUrl.fromLocalFile(path))
                spin(lambda: component.status() != QQmlComponent.Loading, 5)
                self.assertEqual(component.status(), QQmlComponent.Ready, component.errorString())

    def test_combo_keeps_picked_item_without_backend_key(self):
        """The Optimizer's process picker used to jump back to the first item.

        Runs in its own process: a second QQmlEngine next to the other Qt
        tests of this run crashes Qt.
        """
        import subprocess
        import sys

        env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
        done = subprocess.run([sys.executable, "-c", COMBO_PROBE, os.path.join(ROOT, "gui", "qt", "qml")],
                              capture_output=True, text=True, timeout=60, env=env)
        lines = [l for l in done.stdout.splitlines() if l.startswith("RESULT ")]
        self.assertTrue(lines, done.stdout + done.stderr)
        # First item at start, the click sticks, and a new search list that
        # still holds the pick keeps it selected.
        self.assertEqual(lines[0], "RESULT a.exe,c.exe,c.exe")


COMBO_PROBE = r'''
import os, sys, time
from PySide6.QtCore import Property, QEventLoop, QObject, QUrl
from PySide6.QtWidgets import QApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine, qmlRegisterSingletonInstance
from PySide6.QtQuickControls2 import QQuickStyle

class FakeBackend(QObject):
    strings = Property("QVariantMap", lambda self: {}, constant=True)
    animations = Property(bool, lambda self: False, constant=True)

def settle(app):
    end = time.monotonic() + 0.1
    while time.monotonic() < end:
        app.processEvents(QEventLoop.AllEvents, 20)

app = QApplication([])
QQuickStyle.setStyle("Basic")
backend = FakeBackend()
qmlRegisterSingletonInstance(FakeBackend, "StreamerSuite", 1, 0, "Backend", backend)
qml_dir = sys.argv[1]
engine = QQmlEngine()
engine.addImportPath(qml_dir)
component = QQmlComponent(engine)
component.setData(b"""import QtQuick
AppComboBox {
    items: ["a.exe", "b.exe", "c.exe"]
    property string pickedName: ""
    currentKey: pickedName
    onPicked: function(key) { pickedName = key }
}""", QUrl.fromLocalFile(os.path.join(qml_dir, "components", "Probe.qml")))
combo = component.create()
if combo is None:
    sys.exit("QML error: " + component.errorString())
seen = [combo.property("currentText")]
combo.setProperty("currentIndex", 2)
combo.activated.emit(2)
settle(app)
seen.append(combo.property("currentText"))
combo.setProperty("items", ["c.exe", "d.exe"])
settle(app)
seen.append(combo.property("currentText"))
print("RESULT " + ",".join(seen), flush=True)
os._exit(0)
'''


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class ScreenShareControllerTests(unittest.TestCase):
    """The screen and the phone sound are started, stopped and set up separately."""

    def setUp(self):
        qt_app()
        from core.mobile_mic.settings import DEFAULTS
        from gui.qt.controllers import screen_share

        self.module = screen_share
        self.app = mock.Mock()
        self.app.tr = lambda text: text
        self.app.shutdown_event = threading.Event()
        self.mic = mic = self.app.mobile_mic
        mic.settings = DEFAULTS
        mic.update_settings = lambda settings: setattr(mic, "settings", settings)
        mic.snapshot.return_value = {"device": {"serial": "192.168.1.39:5555"}, "scrcpy_path": "s.exe", "adb_path": "a"}
        self.page = screen_share.ScreenShareController(self._parent())
        self.starts = []

    def _parent(self):
        app = self.app

        class Host(QObject):
            def __getattr__(self, name):
                return getattr(app, name)

        self.host = Host()
        return self.host

    def run_sound(self, serial):
        """Pretend the sound is running on ``serial`` with the current settings."""
        sound = self.page._sound
        sound._settings = self.page._sound_settings(serial)
        sound.state, sound.serial = self.module.RUNNING, serial
        self.page._sound_follow.restart = self.starts.append

    def test_each_start_opens_only_its_own_part(self):
        with mock.patch.object(self.module.share, "private_scrcpy", return_value="private.exe"), \
                mock.patch.object(self.page._share, "start", return_value=True) as screen, \
                mock.patch.object(self.page._sound, "start", return_value=True) as sound:
            self.page.start()
            self.assertTrue(spin(lambda: not self.page._starting))
            sound.assert_not_called()
            self.assertEqual(screen.call_args.args[3].audio, "off")
            self.page.startSound()
            self.assertTrue(spin(lambda: not self.page._sound_starting))
            screen.assert_called_once()
            settings = sound.call_args.args[3]
            self.assertEqual((settings.audio, settings.audio_buffer), ("output", 50))

    def test_separate_buffer_leaves_the_microphone_alone(self):
        self.run_sound("192.168.1.39:5555")
        self.page.set("wifi_buffer", 150)
        self.assertEqual((self.mic.settings.share_wifi_buffer, self.mic.settings.audio_buffer), (150, 200))
        self.mic.apply_buffer.assert_not_called()
        self.assertEqual(len(self.starts), 1, "a running phone sound restarts at once")

    def test_buffer_of_the_other_transport_does_not_restart(self):
        self.run_sound("192.168.1.39:5555")
        self.page.set("usb_buffer", 100)
        self.assertEqual(self.starts, [])

    def test_linked_buffer_changes_both(self):
        self.page.set("same_buffer", True)
        self.run_sound("192.168.1.39:5555")
        self.page.set("wifi_buffer", 100)
        self.assertEqual(self.mic.settings.audio_buffer, 100)
        self.mic.apply_buffer.assert_called_once_with(wireless=True)
        self.assertEqual(len(self.starts), 1)

    def test_picture_buffer_restarts_only_the_running_screen(self):
        screen, serial = self.page._share, "192.168.1.39:5555"
        self.run_sound(serial)
        screen._settings = self.page._settings(serial)
        screen.state, screen.serial = self.module.RUNNING, serial
        restarts = []
        self.page._follow.restart = restarts.append
        self.page.set("usb_video_buffer", 50)
        self.assertEqual(restarts, [], "the cable's buffer is not in use on Wi-Fi")
        self.page.set("wifi_video_buffer", 100)
        self.assertEqual(len(restarts), 1)
        self.assertEqual(self.page._settings(serial).video_buffer, 100)
        self.assertEqual(self.page._settings("USB123").video_buffer, 50)
        self.assertEqual(self.starts, [], "the phone sound keeps playing")


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class NavigationTests(unittest.TestCase):
    def test_cleanup_is_a_tab_of_the_optimizer(self):
        import re
        from gui.i18n import THAI
        from gui.qt.backend import PAGES

        qml = os.path.join(ROOT, "gui", "qt", "qml")
        with open(os.path.join(qml, "Main.qml"), encoding="utf-8") as file:
            pages = re.findall(r'\{ page: "(\w+)"', file.read())
        self.assertEqual(sorted(pages), sorted(PAGES))
        self.assertNotIn("cleanup", pages)
        with open(os.path.join(qml, "pages", "OptimizerPage.qml"), encoding="utf-8") as file:
            optimizer = file.read()
        self.assertIn('"CPU Stability", "Cleanup"]', optimizer)
        self.assertIn("CleanupTab {}", optimizer)
        self.assertEqual(THAI["Bot Live Chat"], "บอทอ่านแชท")


class WindowsScriptTests(unittest.TestCase):
    def test_commands_are_the_authors_own(self):
        from core.windows_scripts import SCRIPTS

        self.assertEqual([s.command for s in SCRIPTS], [
            "irm https://christitus.com/win | iex",
            '& ([scriptblock]::Create((irm "https://raw.githubusercontent.com/zoicware/RemoveWindowsAI/main/'
            'RemoveWindowsAi.ps1")))'])
        self.assertTrue(all(s.website.startswith("https://github.com/") for s in SCRIPTS))


@unittest.skipUnless(HAVE_QT, "PySide6 is not installed")
class SystemTtsSettingTests(unittest.TestCase):
    def test_each_system_has_its_own_switches(self):
        import configparser
        from core.system_tts import SYSTEMS, Switches
        from gui.qt.controllers import system_tts

        qt_app()
        app = mock.Mock()
        app.tr = lambda text: text
        app.config = configparser.ConfigParser()
        app.system_tts = Switches(app.config)

        class Host(QObject):
            def __getattr__(self, name):
                return getattr(app, name)

        host = Host()
        page = system_tts.SystemTtsController(host)
        self.assertEqual([page.get(key) for key in SYSTEMS], [True] * len(SYSTEMS))
        page.setOn("share", False)
        app.run_task.assert_not_called()
        self.assertEqual([key for key in SYSTEMS if not page.get(key)], ["share"], "only this one")
        self.assertEqual(page.get("on_count"), len(SYSTEMS) - 1)
        app.write_config.assert_called_once()
        with mock.patch.object(system_tts.cable_output, "find_cable", return_value=None):
            page.setMic("mic", True)
            app.inform.assert_called_once()
            page.setMic("mic", False)
            app.inform.assert_called_once()
        with mock.patch.object(system_tts.cable_output, "find_cable", return_value=1):
            page.setMic("camera", True)
        self.assertEqual([key for key in SYSTEMS if page.get(key + "_mic")], ["camera"])
        again = Switches(app.config, alerts=False, to_mic=True)  # the old switches no longer count
        self.assertEqual((again.on("mic"), again.on("share"), again.to_mic("mic"), again.to_mic("camera")), (True, False, False, True))
        page.toggle("share")
        app.run_task.assert_called_once_with(app.mobile_voice.prepare_all)
        app.notify_windows.assert_called_with("System TTS", "Screen Share: System TTS is on")
        page.toggle("")
        self.assertEqual(page.get("on_count"), 0)
        page.toggle("")
        self.assertEqual(page.get("on_count"), len(SYSTEMS))

    def test_old_shared_switches_are_the_start(self):
        import configparser
        from core.mobile_mic.voice_alerts import PHRASES
        from core.system_tts import SYSTEMS, Switches, system_of

        old = Switches(configparser.ConfigParser(), alerts=False, to_mic=True)
        self.assertEqual({(old.on(key), old.to_mic(key)) for key in SYSTEMS}, {(False, True)})
        self.assertEqual({system_of(phrase) for phrase in PHRASES}, set(SYSTEMS))
        self.assertEqual([system_of(p) for p in ("usb_lost_wifi", "phone_lost", "mic_error", "share_started")],
                         ["connection", "connection", "mic", "share"])

    def test_folded_menu_is_remembered(self):
        import configparser
        from gui.qt import backend

        page = mock.Mock()
        page.app.app_settings = dict(backend.APP_SETTING_DEFAULTS, start_minimized=True)
        page.app.config = configparser.ConfigParser()
        page.set = lambda key, value: page.app.app_settings.__setitem__(key, value)
        page.app.save_app_setting = lambda key: backend.AppBackend.save_app_setting(page.app, key)
        backend.SettingsController.toggleSidebar(page)
        self.assertEqual(dict(page.app.config["settings"]), {"sidebar_collapsed": "True"}, "nothing else is saved")

    def test_every_menu_entry_has_an_icon(self):
        from gui.qt.backend import PAGES

        folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "gui", "qt", "qml", "images", "nav")
        for name in (*PAGES, "donate", "fold", "unfold"):
            self.assertTrue(os.path.isfile(os.path.join(folder, name + ".png")), name)


if __name__ == "__main__":
    unittest.main()
