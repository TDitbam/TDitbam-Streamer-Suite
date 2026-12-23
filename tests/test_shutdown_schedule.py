import logging
import os
import unittest
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest import mock

from core import shutdown_schedule as sched
from core.shutdown_schedule import ShutdownSchedule

NOW = datetime(2026, 12, 24, 12, 0)  # a Thursday
LOG = logging.getLogger("test.shutdown")
NS = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"


def root_of(*schedules):
    return ET.fromstring(sched.task_xml(schedules, NOW).split("?>", 1)[1])


class ScheduleTests(unittest.TestCase):
    def test_next_run(self):
        run = lambda **kw: ShutdownSchedule(enabled=True, **kw).next_run(NOW)
        self.assertEqual(run(time="23:30"), datetime(2026, 12, 24, 23, 30))
        self.assertEqual(run(time="08:00"), datetime(2026, 12, 25, 8, 0))
        self.assertEqual(run(mode="weekly", days=("mon", "sat")), datetime(2026, 12, 26, 23, 59))
        self.assertEqual(run(mode="weekly", days=("thu",), time="08:00"), datetime(2026, 12, 31, 8, 0))
        self.assertIsNone(run(mode="weekly"))
        self.assertEqual(run(mode="once", date="2027-01-02", time="01:00"), datetime(2027, 1, 2, 1, 0))
        self.assertIsNone(run(mode="once", date="2026-12-24", time="11:00"))
        self.assertIsNone(run(mode="once", date="bad"))

    def test_settings_round_trip_and_old_daily_config(self):
        schedules = (ShutdownSchedule(True, "weekly", "09:05", ("tue", "sun")), ShutdownSchedule(False, time="01:00"))
        saved = sched.schedules_to_settings(schedules)
        self.assertEqual(sched.load_schedules(saved), schedules)
        self.assertEqual(sched.load_schedules(sched.schedules_to_settings(())), ())
        self.assertEqual(sched.load_schedules({"auto_shutdown": "true", "shutdown_time": "9:05"}),
                         (ShutdownSchedule(True, "daily", "09:05"),))
        self.assertEqual(sched.load_schedules({"auto_shutdown": "false", "shutdown_time": "20:00"}), ())
        self.assertEqual(sched.load_schedules({"shutdown_list": "{broken", "auto_shutdown": "true"}), ())

    def test_several_times(self):
        schedules = (ShutdownSchedule(time="23:30"), ShutdownSchedule(mode="weekly", days=("thu",), time="13:00"),
                     ShutdownSchedule(False, time="12:30"), ShutdownSchedule(mode="once", date="2026-01-01"))
        self.assertEqual(sched.next_shutdown(schedules, NOW), datetime(2026, 12, 24, 13, 0))
        starts = [e.text for e in root_of(*schedules).iter(NS + "StartBoundary")]
        self.assertEqual(starts, ["2026-12-24T23:30:00", "2026-12-24T13:00:00"], "off and passed times are left out")
        self.assertIsNone(sched.next_shutdown(schedules[2:], NOW))

    def test_xml(self):
        weekly = root_of(ShutdownSchedule(True, "weekly", days=("mon", "sat")))
        self.assertEqual([d.tag for d in weekly.find(f".//{NS}DaysOfWeek")], [NS + "Monday", NS + "Saturday"])
        once = root_of(ShutdownSchedule(True, "once", "01:00", date="2027-01-02"))
        self.assertEqual(once.find(f".//{NS}TimeTrigger/{NS}StartBoundary").text, "2027-01-02T01:00:00")
        self.assertIsNotNone(root_of(ShutdownSchedule(True)).find(f".//{NS}ScheduleByDay"))
        self.assertEqual(once.find(f".//{NS}StartWhenAvailable").text, "false")

    @unittest.skipUnless(os.name == "nt", "Windows Task Scheduler")
    def test_sync(self):
        calls = []

        def run(*args):
            calls.append(args[0])
            return SimpleNamespace(returncode=1, stderr="")

        self.assertTrue(sched.sync_task((ShutdownSchedule(False),), LOG, run))
        self.assertEqual(calls, ["/delete", "/query"])
        calls.clear()
        with self.assertLogs(LOG, "ERROR"):
            self.assertFalse(sched.sync_task((ShutdownSchedule(True),), LOG, run))
        self.assertEqual(calls, ["/create"], "a failed change keeps the previous task")


class ControllerTests(unittest.TestCase):
    def setUp(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtCore import QObject
            from PySide6.QtWidgets import QApplication
        except ImportError:
            self.skipTest("PySide6 is not installed")
        from gui.qt.controllers import shutdown_timer

        QApplication.instance() or QApplication([])

        class Host(QObject):
            language_code = "th"
            opt_config = {"Settings": {}}
            tasks = []

            def tr(self, text):
                return text

            def run_task(self, work, done=None, error=None):
                self.tasks.append((work, done, error))

        self.host = Host()
        self.host.tasks = []
        self.config = {"Settings": {}}
        self.synced = []
        self.accept = True

        def update(change):
            change(self.config)
            return self.config

        def sync(schedule, _logger):
            self.synced.append(schedule)
            return self.accept

        for patcher in (mock.patch.object(shutdown_timer, "update_opt_config", update),
                        mock.patch.object(shutdown_timer.sched, "sync_task", sync)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.page = shutdown_timer.ShutdownTimerController(self.host)

    def finish(self):
        work, done, _error = self.host.tasks.pop()
        done(work())

    def test_add_several_times(self):
        self.page.add()
        self.page.set("mode", "weekly")
        self.page.setDay("sat", True)
        self.page.setDay("mon", True)
        self.page.set("hour", "22")
        self.page.set("minute", "15")
        self.assertEqual(self.host.tasks, [], "nothing reaches Windows while editing")
        self.page.save()
        self.finish()
        self.page.add()
        self.page.save()
        self.finish()
        self.assertFalse(self.page.state["editing"])
        self.assertEqual([row["time"] for row in self.page.state["items"]], ["22:15", "23:59"])
        saved = sched.load_schedules(self.config["Settings"])
        self.assertEqual(saved, (ShutdownSchedule(True, "weekly", "22:15", ("mon", "sat")), ShutdownSchedule()))
        self.assertEqual(self.synced[-1], saved)

    def test_edit_switch_and_remove_touch_one_row(self):
        for hour in ("20", "21", "22"):
            self.page.add()
            self.page.set("hour", hour)
            self.page.save()
            self.finish()
        self.page.setEnabled(1, False)
        self.finish()
        self.page.edit(2)
        self.page.set("minute", "05")
        self.page.save()
        self.finish()
        self.page.remove(0)
        self.finish()
        self.assertEqual([(s.time, s.enabled) for s in self.synced[-1]], [("21:59", False), ("22:05", True)])

    def test_cancel_and_refusals(self):
        self.page.add()
        self.page.cancelEdit()
        self.page.save()
        self.page.add()
        self.page.set("mode", "weekly")
        self.page.save()
        self.assertEqual(self.host.tasks, [], "no day chosen")
        self.assertTrue(self.page.state["editing"], "the form stays open")
        self.page.set("mode", "daily")
        self.accept = False
        self.page.save()
        self.finish()
        self.assertTrue(self.page.state["editing"])
        self.assertEqual((self.page.state["items"], self.config["Settings"]), ([], {}), "not saved when Windows refuses")

    def test_passed_date_cannot_be_switched_on(self):
        past = (date.today() - timedelta(days=1)).isoformat()
        self.host.opt_config = {"Settings": sched.schedules_to_settings((ShutdownSchedule(True, "once", date=past),))}
        self.page.config_reset()
        self.host.tasks.clear()
        self.assertFalse(self.page.state["items"][0]["enabled"])
        self.page.setEnabled(0, True)
        self.assertEqual(self.host.tasks, [])


if __name__ == "__main__":
    unittest.main()
