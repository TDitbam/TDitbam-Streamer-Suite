import configparser
import json
import logging
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

from core import cleanup_schedule as sched
from core.cleanup_schedule import CleanupSchedule
from optimizer.optimizer_core import cleaner, cleanup_run

LOG = logging.getLogger("test")
NOW = datetime(2026, 12, 25, 10, 30)  # a Friday
NS = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"


def settings(**values):
    config = configparser.ConfigParser(interpolation=None)
    config["Settings"] = values
    return config["Settings"]


class ScheduleTests(unittest.TestCase):
    def test_next_run(self):
        run = lambda **kw: CleanupSchedule(**kw).next_run(NOW)
        self.assertEqual(run(), datetime(2026, 12, 26, 4))
        self.assertEqual(run(time="10:31"), datetime(2026, 12, 25, 10, 31))
        self.assertEqual(run(mode="weekly", days=("fri",), time="10:30"), datetime(2027, 1, 1, 10, 30))
        self.assertIsNone(run(mode="weekly"))
        self.assertEqual(run(mode="hours", hours=1), datetime(2026, 12, 25, 11))
        self.assertEqual(run(mode="hours", hours=6), datetime(2026, 12, 25, 12))
        self.assertEqual(run(mode="hours", hours=12), datetime(2026, 12, 25, 12))
        self.assertEqual(CleanupSchedule(mode="hours", hours=8).next_run(datetime(2026, 12, 31, 23)), datetime(2027, 1, 1))

    def test_saved_and_damaged_values(self):
        section = settings(auto_cleanup="true", cleanup_interval="60", last_cleanup="5")
        wanted = CleanupSchedule(True, "weekly", "03:15", ("mon", "sun"), 4, False)
        sched.store_schedule(section, wanted)
        self.assertEqual(list(section), ["cleanup_schedule"], "the old timer is gone")
        self.assertEqual(sched.load_schedule(section), wanted)
        for text in ("", "{", "[]", '{"mode": 1, "hours": 5, "time": "99", "days": 3}'):
            self.assertEqual(sched.load_schedule(settings(cleanup_schedule=text)), CleanupSchedule(), text)

    def test_old_timer(self):
        old = lambda minutes, last="1798177792.3", on="true": sched.schedule_from_timer(
            settings(auto_cleanup=on, cleanup_interval=minutes, last_cleanup=last))
        self.assertEqual(old("60"), CleanupSchedule(True, "hours", hours=1))
        self.assertEqual(old("5").hours, 1)
        self.assertEqual(old("300").hours, 6)
        self.assertEqual(old("1440"), CleanupSchedule(True))
        self.assertIsNone(old("60", last="0"), "on by default, but it never ran")
        self.assertIsNone(old("60", on="false"))
        self.assertIsNone(old("abc"))
        self.assertIsNone(sched.schedule_from_timer(settings()))

    def test_task_xml(self):
        def root(schedule, **kw):
            return ET.fromstring(sched.task_xml(schedule, NOW, ("C:\\A & B\\x.exe", "--cleanup"), **kw).split("?>", 1)[1])

        hourly = root(CleanupSchedule(True, "hours", hours=6))
        self.assertEqual(hourly.find(f".//{NS}Interval").text, "PT6H")
        self.assertEqual(hourly.find(f".//{NS}StartBoundary").text, "2026-12-25T12:00:00")
        self.assertEqual(hourly.find(f".//{NS}Command").text, "C:\\A & B\\x.exe")
        self.assertEqual(hourly.find(f".//{NS}RunLevel").text, "HighestAvailable")
        self.assertEqual(hourly.find(f".//{NS}StartWhenAvailable").text, "true")
        weekly = root(CleanupSchedule(True, "weekly", days=("mon",)))
        self.assertEqual([d.tag for d in weekly.find(f".//{NS}DaysOfWeek")], [NS + "Monday"])
        self.assertIsNotNone(root(CleanupSchedule(True)).find(f".//{NS}ScheduleByDay"))

    def test_program_flags(self):
        self.assertIn("--cleanup --skip-game", sched._program(CleanupSchedule())[1])
        self.assertNotIn("--skip-game", sched._program(CleanupSchedule(skip_game=False))[1])

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_sync(self):
        change, query = mock.Mock(return_value=True), mock.Mock(return_value=SimpleNamespace(returncode=1))
        self.assertTrue(sched.sync_task(CleanupSchedule(), LOG, query, change))
        change.assert_not_called()  # no task: no UAC prompt either
        query.return_value.returncode = 0
        self.assertTrue(sched.sync_task(CleanupSchedule(), LOG, query, change))
        self.assertEqual(change.call_args.args[0], "/delete")
        self.assertTrue(sched.sync_task(CleanupSchedule(True), LOG, query, change))
        self.assertEqual(change.call_args.args[0], "/create")
        self.assertFalse(os.path.exists(change.call_args.args[4]), "the temporary file is removed")
        with self.assertLogs(LOG, "ERROR"):
            self.assertFalse(sched.sync_task(CleanupSchedule(True), LOG, query, mock.Mock(return_value=False)))


class CleanupRunTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "optimizer_config.ini")
        self.clean = mock.Mock(return_value=(3, 1024))
        for patcher in (mock.patch.object(cleanup_run, "get_opt_config_path", lambda: self.path),
                        mock.patch.object(cleanup_run, "clean_junk", self.clean)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_at(self, moment, **kw):
        cleanup_run.run_cleanup(lambda _line: None, now=moment, **kw)
        return self.clean.call_args.kwargs["include_graphics"]

    def test_graphics_cache_once_a_week(self):
        self.assertTrue(self.run_at(NOW))
        self.assertFalse(self.run_at(NOW + timedelta(hours=1)))
        self.assertFalse(self.run_at(NOW + timedelta(days=6)))
        self.assertTrue(self.run_at(NOW + timedelta(days=7) - timedelta(seconds=30)), "a daily run does not slip a day")
        self.assertFalse(self.run_at(NOW + timedelta(days=8)))

    def test_cancelled_cleanup_does_not_start_the_week(self):
        cancelled = mock.Mock(is_set=lambda: True)
        self.assertTrue(self.run_at(NOW, cancel_event=cancelled))
        self.assertTrue(self.run_at(NOW))

    def test_report(self):
        with mock.patch.object(cleanup_run, "running_game", return_value="game.exe"):
            self.assertEqual(cleanup_run.main(True, False), 0)
        self.clean.assert_not_called()
        self.assertEqual(cleanup_run.load_state()["last_run"]["game"], "game.exe")
        self.assertEqual(cleanup_run.main(False, True), 0)
        self.assertTrue(self.clean.call_args.kwargs["include_system"])
        state = cleanup_run.load_state()
        self.assertEqual((state["last_run"]["files"], state["last_run"]["game"]), (3, ""))
        self.assertIn("graphics_at", state)
        self.clean.side_effect = RuntimeError("disk")
        self.assertEqual(cleanup_run.main(False, True), 1)
        self.assertEqual(cleanup_run.load_state()["last_run"]["error"], "disk")

    def test_damaged_state(self):
        with open(cleanup_run.state_path(), "w") as file:
            file.write("[1")
        self.assertIsNone(cleanup_run.next_graphics_cleanup(NOW))

    def test_this_app_is_not_a_game(self):
        import psutil

        processes = [SimpleNamespace(info={"name": "StreamerSuite.exe"})]
        with mock.patch.object(cleanup_run, "load_catalog_cache", return_value={}), \
                mock.patch.object(cleanup_run, "flatten_catalog", return_value={"StreamerSuite.exe": "E-CORE"}), \
                mock.patch.object(psutil, "process_iter", return_value=processes):
            self.assertEqual(cleanup_run.running_game(), "")

    def test_running_game(self):
        import psutil

        processes = [SimpleNamespace(info={"name": name}) for name in (None, "explorer.exe", "CYBERPUNK2077.exe")]
        with mock.patch.object(cleanup_run, "get_popular_games_cache_path", lambda: self.path + ".none"), \
                mock.patch.object(psutil, "process_iter", return_value=processes):
            self.assertEqual(cleanup_run.running_game(), "CYBERPUNK2077.exe")
            processes.pop()
            self.assertEqual(cleanup_run.running_game(), "")

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_graphics_folders_are_left_out(self):
        with tempfile.TemporaryDirectory() as local:
            os.makedirs(os.path.join(local, "NVIDIA", "DXCache"))
            with mock.patch.dict(os.environ, LOCALAPPDATA=local, TEMP=local):
                self.assertEqual(len(cleaner.get_junk_paths(False)), 2)
                self.assertEqual(cleaner.get_junk_paths(False, include_graphics=False), [local])


class ControllerTests(unittest.TestCase):
    def setUp(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtCore import QObject
            from PySide6.QtWidgets import QApplication
            from gui.qt.controllers import cleanup_schedule
        except ImportError:
            self.skipTest("PySide6 is not installed")
        # Kept on the class: Qt crashes when the application is made twice.
        ControllerTests.qapp = QApplication.instance() or QApplication([])
        self.module, self.state = cleanup_schedule, {}
        test = self

        class Host(QObject):
            language_code = "en"
            admin = True

            def tr(self, text):
                return text

            def is_admin(self):
                return self.admin

            def run_task(self, work, done=None, error=None):
                result = work()
                if done:
                    done(result)

        self.host = Host()
        # On the instance: PySide reads class attributes and crashes on a Mock.
        self.host.optimizer = mock.Mock()
        self.host.controllers = {"optimizer": self.host.optimizer}
        self.config = configparser.ConfigParser(interpolation=None)
        self.config["Settings"] = {}
        self.host.opt_config = self.config
        self.synced, self.accept = [], True

        def update(change):
            change(test.config)
            return test.config

        def sync(schedule, _logger):
            test.synced.append(schedule)
            return test.accept

        for patcher in (mock.patch.object(cleanup_schedule, "update_opt_config", update),
                        mock.patch.object(cleanup_schedule.sched, "sync_task", sync),
                        mock.patch.object(cleanup_schedule.cleanup_run, "load_state", lambda: self.state)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def make(self):
        return self.module.CleanupScheduleController(self.host)

    def test_edit_then_save(self):
        page = self.make()
        self.assertFalse(page.get("enabled"))
        page.set("mode", "weekly")
        page.setEnabled(True)
        self.assertEqual((page.get("message"), self.synced), ("Choose at least one day.", []))
        page.setDay("sun", True)
        page.set("hour", "03")
        page.setEnabled(True)
        self.assertTrue(page.get("enabled"))
        page.set("minute", "45")
        self.assertTrue(page.get("changed"))
        self.assertEqual(len(self.synced), 1, "Windows gets edits only from Save")
        page.save()
        self.assertFalse(page.get("changed"))
        self.assertEqual(sched.load_schedule(self.config["Settings"]), CleanupSchedule(True, "weekly", "03:45", ("sun",)))

    def test_refused(self):
        page = self.make()
        self.accept = False
        page.setEnabled(True)
        self.assertFalse(page.get("enabled"))
        self.assertEqual(page.get("message_style"), "danger")
        self.assertNotIn("cleanup_schedule", self.config["Settings"])

    def test_old_timer_moves_only_with_admin_rights(self):
        self.config["Settings"] = {"auto_cleanup": "true", "cleanup_interval": "60", "last_cleanup": "9"}
        self.host.admin = False
        page = self.make()
        page.migrate()
        self.assertEqual(self.synced, [])
        self.assertEqual((page.get("enabled"), page.get("mode"), page.get("hours")), (False, "hours", "1"))
        self.host.admin = True
        page.migrate()
        self.assertTrue(page.get("enabled"))
        self.assertEqual(self.synced, [CleanupSchedule(True, "hours", hours=1)])
        self.make().migrate()
        self.assertEqual(len(self.synced), 1, "moved once")

    def test_result_of_a_background_run_is_shown_once(self):
        page = self.make()
        self.host.optimizer.reset_mock()
        self.state["last_run"] = {"at": "2026-12-25T04:00:10", "files": 7, "bytes": 1048576, "lines": ["a"], "game": "", "error": ""}
        page.refresh()
        page.refresh()
        lines = self.host.optimizer.cleanup_log.append_lines.call_args_list
        self.assertEqual(len(lines), 1)
        self.assertIn("files removed: 7, 1.00 MB", lines[0].args[0][-1])
        self.assertIn("25/12/2026 04:00", page.get("last"))

    def test_reset_removes_the_task(self):
        page = self.make()
        page.setEnabled(True)
        self.config["Settings"] = {}
        page.config_reset()
        self.assertEqual(self.synced[-1], CleanupSchedule())

    def test_every_text_has_a_translation(self):
        from gui.i18n import THAI

        page, asked = self.make(), set()
        self.host.tr = lambda text: asked.add(text) or text
        self.state["last_run"] = {"at": "2026-12-25T04:00:10", "game": "x"}
        page._publish()
        for report in ({"at": "2026-12-25", "error": "x"}, {"at": "2026-12-25"}):
            page._last_text(report)
        self.assertEqual({text for text in asked if text} - set(THAI), set())


if __name__ == "__main__":
    unittest.main()
