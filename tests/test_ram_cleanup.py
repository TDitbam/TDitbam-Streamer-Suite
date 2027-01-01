import ctypes
import logging
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from core import cleanup_schedule as sched
from optimizer.optimizer_core import ram_cleanup
from optimizer.optimizer_core.ram_cleanup import Memory

GB = 1024 ** 3


class RamCleanupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = mock.patch.object(ram_cleanup, "get_opt_config_path", lambda: os.path.join(folder.name, "o.ini"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_report(self):
        self.assertEqual(ram_cleanup.load_report(), {})
        with mock.patch.object(ram_cleanup, "purge_standby", return_value=(Memory(GB, 9 * GB), Memory(9 * GB, GB), "RAMMap")):
            self.assertEqual(ram_cleanup.main(), 0)
        report = ram_cleanup.load_report()
        self.assertEqual((report["freed"], report["free"], report["by"], report["error"]), (8 * GB, 9 * GB, "RAMMap", ""))
        with mock.patch.object(ram_cleanup, "purge_standby", side_effect=OSError("refused")):
            self.assertEqual(ram_cleanup.main(), 1)
        self.assertEqual(ram_cleanup.load_report()["error"], "refused")

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_rammap_needs_its_license_and_the_program_folder(self):
        import winreg

        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "RAMMap", "RAMMap64.exe")
            os.mkdir(os.path.dirname(path))
            open(path, "wb").close()
            value = mock.Mock(return_value=(1, 4))
            with mock.patch.multiple(winreg, OpenKey=mock.MagicMock(), QueryValueEx=value), \
                    mock.patch.object(ram_cleanup.sys, "executable", os.path.join(folder, "StreamerSuite.exe")):
                self.assertEqual(ram_cleanup.find_rammap(), "", "not from source")
                with mock.patch.object(ram_cleanup.sys, "frozen", True, create=True):
                    self.assertEqual(ram_cleanup.find_rammap(), path)
                    value.return_value = (0, 4)
                    self.assertEqual(ram_cleanup.find_rammap(), "")
                    value.side_effect = FileNotFoundError
                    self.assertEqual(ram_cleanup.find_rammap(), "")

    def test_stuck_rammap_falls_back(self):
        with mock.patch.object(ram_cleanup.subprocess, "run", side_effect=ram_cleanup.subprocess.TimeoutExpired("x", 1)):
            self.assertFalse(ram_cleanup._run_rammap("RAMMap64.exe"))

    def test_structures(self):
        self.assertEqual(ctypes.sizeof(ram_cleanup._Privileges), 16)
        self.assertEqual(ctypes.sizeof(ram_cleanup._MemoryLists), 22 * ctypes.sizeof(ctypes.c_size_t))

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_task(self):
        written, log = [], logging.getLogger("test")

        def change(*arguments):
            with open(arguments[4], encoding="utf-16") as file:
                written.append((arguments[2], file.read()))
            return True

        self.assertTrue(sched.sync_ram_task(True, log, mock.Mock(), change))
        name, xml = written[0]
        self.assertEqual(name, "TDitbam_FreeRam")
        for part in ("PT1H</Interval>", "--free-ram", "HighestAvailable", "hourly RAM cleanup"):
            self.assertIn(part, xml)
        self.assertNotIn("--cleanup", xml)


class ControllerTests(unittest.TestCase):
    def setUp(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtCore import QObject
            from PySide6.QtWidgets import QApplication
            from gui.qt.controllers import ram_cleanup as module
        except ImportError:
            self.skipTest("PySide6 is not installed")
        ControllerTests.qapp = QApplication.instance() or QApplication([])

        class Host(QObject):
            def tr(self, text):
                return text

            def run_task(self, work, done=None, error=None):
                done(work())

        self.module, self.host = module, Host()
        self.host.mobile_voice = mock.Mock()
        self.host.app_settings, self.host.save_app_setting = {"ram_cleanup": False}, mock.Mock()
        self.report = {}
        self.sync = mock.Mock(return_value=True)
        for patcher in (mock.patch.object(module.ram_cleanup, "load_report", lambda: self.report),
                        mock.patch.object(module.sched, "sync_ram_task", self.sync)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.page = module.RamCleanupController(self.host)

    def test_switch_follows_windows(self):
        self.sync.return_value = False
        self.page.setEnabled(True)
        self.assertEqual((self.page.get("enabled"), self.page.get("message_style")), (False, "danger"))
        self.host.save_app_setting.assert_not_called()
        self.sync.return_value = True
        self.page.setEnabled(True)
        self.assertTrue(self.page.get("enabled"))
        self.host.save_app_setting.assert_called_once_with("ram_cleanup")

    def test_clear_now_asks_for_rights_only_when_needed(self):
        elevated = mock.Mock(return_value=None)
        with mock.patch.multiple(self.module.elevation, is_admin=lambda: False, run_elevated=elevated):
            self.page.clearNow()
        self.assertEqual(elevated.call_args.args[1][-1], "--free-ram")
        self.assertEqual(self.page.get("message"), "The memory was not cleared.")
        with mock.patch.multiple(self.module.elevation, is_admin=lambda: True, run_elevated=elevated), \
                mock.patch.object(self.module.ram_cleanup, "main", return_value=0) as main:
            self.page.clearNow()
        main.assert_called_once()
        self.assertEqual((elevated.call_count, self.page.get("message")), (1, ""))

    def test_last_result(self):
        self.assertEqual(self.page.get("last"), "")
        self.report = {"at": "2026-12-25T14:00:05", "freed": 8 * GB, "free": 9 * GB, "error": ""}
        self.page.refresh()
        self.assertIn("25/12 14:00 · cached memory cleared: 8.0 GB, free memory now: 9.0 GB (Windows)", self.page.get("last"))
        self.report = {"at": "broken"}
        self.page.refresh()
        self.assertEqual(self.page.get("last"), "")


if __name__ == "__main__":
    unittest.main()
