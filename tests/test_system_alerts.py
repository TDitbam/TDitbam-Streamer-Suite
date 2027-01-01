import configparser
import os
import threading
import unittest
from datetime import datetime, timedelta
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication

from core.mobile_mic.voice_alerts import PHRASES
from core.shutdown_schedule import ShutdownSchedule, schedules_to_settings
from core.system_tts import ADDED, SYSTEMS, Switches
from gui.i18n import THAI
from gui.qt import alerts

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class SwitchTest(unittest.TestCase):
    def test_added_systems_follow_what_the_user_had(self):
        config = configparser.ConfigParser()
        self.assertTrue(all(Switches(config).on(key) for key in ADDED))
        config["system_tts"] = {key: "False" for key in SYSTEMS if key not in ADDED}
        self.assertFalse(any(Switches(config).on(key) for key in ADDED), "everything was off: stay silent")
        config["system_tts"]["mic"] = "True"
        self.assertTrue(all(Switches(config).on(key) for key in ADDED))
        config["system_tts"]["app"] = "False"
        self.assertFalse(Switches(config).on("app"))

    def test_titles_are_translated(self):
        for title in SYSTEMS.values():
            self.assertIn(title, THAI)
            self.assertIn(f"System TTS alerts on / off: {title}", THAI)

    def test_every_spoken_key_in_the_code_exists(self):
        import re

        used = set()
        for folder, _dirs, files in os.walk(os.path.join(ROOT, "gui", "qt")):
            for name in files:
                if name.endswith(".py"):
                    with open(os.path.join(folder, name), encoding="utf-8") as file:
                        for call in re.findall(r"(?:\.say|\bsay)\(([^\n]+)", file.read()):
                            used |= set(re.findall(r'"([a-z]+_[a-z_]+)"', call))
        self.assertGreater(len(used), 12)
        self.assertEqual(used - set(PHRASES), set())


class WatcherTest(unittest.TestCase):
    def setUp(self):
        self.qt = QApplication.instance() or QApplication([])
        self.app = app = QObject()
        app.shutdown_event = threading.Event()
        app.opt_config = {"Settings": {}}
        app.cpu_stability = mock.Mock(trim_active=False, trim_status="")
        app.mobile_voice = mock.Mock()
        self.junk, self.ram = {"last_run": {"at": "1"}}, {"at": "1"}
        for target, value in ((alerts.cleanup_run, "load_state"), (alerts.ram_cleanup, "load_report")):
            source = (lambda: self.junk) if value == "load_state" else (lambda: self.ram)
            patcher = mock.patch.object(target, value, source)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.now = datetime(2027, 1, 1, 22, 0, 0)
        self.watcher = alerts.AlertWatcher(app, now=lambda: self.now)

    def said(self):
        keys = [call.args[0] for call in self.app.mobile_voice.say.call_args_list]
        self.app.mobile_voice.say.reset_mock()
        return keys

    def test_shutdown_is_counted_down_once_each(self):
        self.app.opt_config["Settings"] = schedules_to_settings([ShutdownSchedule(time="22:15")])
        for _ in range(16 * 12):
            self.watcher.check()
            self.now += timedelta(seconds=5)
        keys = self.said()
        self.assertEqual(sorted(set(keys), key=keys.index), ["timer_10", "timer_5", "timer_1", "timer_now"])
        self.assertEqual(len([key for key in keys if key != "timer_now"]), 3)

    def test_late_or_cancelled_warnings_stay_silent(self):
        self.app.opt_config["Settings"] = schedules_to_settings([ShutdownSchedule(time="22:08")])
        self.watcher.check()
        self.assertEqual(self.said(), [], "8 minutes left: 'in 10 minutes' would be wrong")
        self.app.opt_config["Settings"] = {}
        self.watcher.check()
        self.now = datetime(2027, 1, 1, 22, 8, 1)
        self.watcher.check()
        self.assertEqual(self.said(), [])

    def test_cleanups_run_by_windows(self):
        def reports(junk=None, ram=None):
            self.junk, self.ram = {"last_run": junk or self.junk["last_run"]}, ram or self.ram
            for _ in range(alerts.REPORTS_EVERY):
                self.watcher.check()
            return self.said()

        self.assertEqual(reports(), [], "the report from before the start is old news")
        self.assertEqual(reports(junk={"at": "2"}), ["cleanup_done"])
        self.assertEqual(reports(junk={"at": "3", "game": "BlackDesert64.exe"}), [])
        self.assertEqual(reports(junk={"at": "4", "error": "x"}), ["cleanup_error"])
        self.assertEqual(reports(ram={"at": "5"}), [], "every hour: only problems")
        self.assertEqual(reports(ram={"at": "6", "error": "x"}), ["cleanup_ram_error"])

    def test_live_trim_that_gives_up(self):
        engine = self.app.cpu_stability
        for status, expected in (("Live trim is off", []),
                                 ("Live trim stopped: power plan changed", ["optimizer_trim_stopped"])):
            engine.trim_active = True
            self.watcher.check()
            engine.trim_active, engine.trim_status = False, status
            self.watcher.check()
            self.watcher.check()
            self.assertEqual(self.said(), expected)


if __name__ == "__main__":
    unittest.main()
