import configparser
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from core import elevation
from gui.logic import STARTUP_TASK_PENDING_KEY, AppLogic


class RelaunchCommandTests(unittest.TestCase):
    def test_script_run_passes_script_path_and_flag(self):
        program, params = elevation.relaunch_command(
            ["main.py", "--minimized"], frozen=False, executable="C:\\Python\\python.exe")
        self.assertEqual(program, "C:\\Python\\python.exe")
        self.assertIn("main.py", params)
        self.assertTrue(params.endswith("--minimized " + elevation.ELEVATED_RELAUNCH_FLAG))

    def test_frozen_exe_passes_only_arguments(self):
        program, params = elevation.relaunch_command(
            ["C:\\App\\StreamerSuite.exe"], frozen=True, executable="C:\\App\\StreamerSuite.exe")
        self.assertEqual(program, "C:\\App\\StreamerSuite.exe")
        self.assertEqual(params, elevation.ELEVATED_RELAUNCH_FLAG)

    def test_flag_is_not_repeated(self):
        _, params = elevation.relaunch_command(
            ["app.exe", elevation.ELEVATED_RELAUNCH_FLAG], frozen=True, executable="app.exe")
        self.assertEqual(params.count(elevation.ELEVATED_RELAUNCH_FLAG), 1)

    def test_paths_with_spaces_are_quoted(self):
        _, params = elevation.relaunch_command(
            ["C:\\My Apps\\main.py"], frozen=False, executable="python.exe")
        self.assertTrue(params.startswith('"'))


class AcquireAfterRelaunchTests(unittest.TestCase):
    def test_waits_until_old_copy_releases_lock(self):
        instance = MagicMock()
        instance.acquire.side_effect = [False, False, True]
        self.assertTrue(elevation.acquire_after_relaunch(instance, sleep=lambda _: None))
        self.assertEqual(instance.acquire.call_count, 3)

    def test_gives_up_after_timeout(self):
        instance = MagicMock()
        instance.acquire.return_value = False
        times = iter([0.0, 1.0, 2.0, 20.0])
        self.assertFalse(elevation.acquire_after_relaunch(
            instance, timeout=15, sleep=lambda _: None, clock=lambda: next(times)))


class StartupNeedsAdminTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = os.path.join(self.tmp.name, "config.ini")
        self.state = os.path.join(self.tmp.name, "cpu-stability.json")

    def tearDown(self):
        self.tmp.cleanup()

    def write_config(self, **values):
        with open(self.config, "w", encoding="utf-8") as handle:
            handle.write("[settings]\n")
            for key, value in values.items():
                handle.write(f"{key} = {value}\n")

    def test_missing_files_need_no_admin(self):
        self.assertFalse(elevation.startup_needs_admin(self.config, self.state))

    def test_chat_only_settings_need_no_admin(self):
        self.write_config(yt_enabled="True", auto_start_optimizer="False")
        self.assertFalse(elevation.startup_needs_admin(self.config, self.state))

    def test_always_run_as_admin(self):
        self.write_config(run_as_admin="True")
        self.assertTrue(elevation.startup_needs_admin(self.config, self.state))

    def test_auto_start_optimizer(self):
        self.write_config(auto_start_optimizer="True")
        self.assertTrue(elevation.startup_needs_admin(self.config, self.state))

    def test_cpu_stability_startup_profile(self):
        with open(self.state, "w", encoding="utf-8") as handle:
            json.dump({"startup": {"profile": {}}}, handle)
        self.assertTrue(elevation.startup_needs_admin(self.config, self.state))

    def test_bad_values_are_ignored(self):
        self.write_config(run_as_admin="maybe")
        with open(self.state, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        self.assertFalse(elevation.startup_needs_admin(self.config, self.state))


class BoolValue:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


def make_app(admin, opt_running=False):
    config = configparser.ConfigParser()
    config.add_section("settings")
    button = MagicMock()
    button.cget.return_value = "normal"
    return SimpleNamespace(
        config=config,
        start_minimized=BoolValue(False),
        run_on_startup=BoolValue(False),
        _saved_run_on_startup=False,
        auto_start_optimizer=BoolValue(False),
        run_as_admin=BoolValue(False),
        windows_notifications=BoolValue(True),
        auto_check_updates=BoolValue(True),
        opt_running=opt_running,
        opt_stop_event=MagicMock(),
        frames={"dashboard": SimpleNamespace(btn_toggle_opt=button)},
        is_admin=lambda: admin,
        ensure_admin=MagicMock(return_value=False),
    )


class OptimizerAdminTests(unittest.TestCase):
    def test_start_without_admin_asks_and_stops(self):
        app = make_app(admin=False)
        logic = AppLogic(app, MagicMock())
        with patch("gui.logic.threading") as fake_threading:
            logic.toggle_optimizer()
        app.ensure_admin.assert_called_once_with("Optimizer")
        fake_threading.Thread.assert_not_called()

    def test_automatic_start_without_admin_never_prompts(self):
        app = make_app(admin=False)
        logic = AppLogic(app, MagicMock())
        with patch("gui.logic.threading") as fake_threading:
            logic.toggle_optimizer(interactive=False)
        app.ensure_admin.assert_not_called()
        fake_threading.Thread.assert_not_called()

    def test_start_with_admin_runs(self):
        app = make_app(admin=True)
        logic = AppLogic(app, MagicMock())
        with patch("gui.logic.threading") as fake_threading:
            logic.toggle_optimizer()
        app.ensure_admin.assert_not_called()
        fake_threading.Thread.assert_called_once()

    def test_stop_never_needs_admin(self):
        app = make_app(admin=False, opt_running=True)
        logic = AppLogic(app, MagicMock())
        with patch("gui.logic.threading") as fake_threading:
            logic.toggle_optimizer()
        app.ensure_admin.assert_not_called()
        fake_threading.Thread.assert_called_once()


class StartupTaskAdminTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config_path = os.path.join(self.tmp.name, "config.ini")
        patcher = patch("core.app_logger.get_config_path", return_value=self.config_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def test_unelevated_change_is_saved_as_pending_and_asks(self):
        app = make_app(admin=False)
        app.run_on_startup.set(True)
        logic = AppLogic(app, MagicMock())
        logic.sync_startup_task = MagicMock(return_value=True)
        logic.save_app_settings()
        logic.sync_startup_task.assert_not_called()
        app.ensure_admin.assert_called_once_with("Windows startup")
        saved = configparser.ConfigParser()
        saved.read(self.config_path, encoding="utf-8")
        self.assertTrue(saved.getboolean("settings", STARTUP_TASK_PENDING_KEY))
        self.assertTrue(saved.getboolean("settings", "run_on_startup"))

    def test_elevated_restart_finishes_pending_task(self):
        app = make_app(admin=True)
        app.run_on_startup.set(True)
        app.config.set("settings", STARTUP_TASK_PENDING_KEY, "True")
        logic = AppLogic(app, MagicMock())
        logic.sync_startup_task = MagicMock(return_value=True)
        logic.finish_pending_startup_task()
        logic.sync_startup_task.assert_called_once_with()
        self.assertTrue(app._saved_run_on_startup)
        self.assertFalse(app.config.has_option("settings", STARTUP_TASK_PENDING_KEY))

    def test_unelevated_launch_leaves_pending_task(self):
        app = make_app(admin=False)
        app.config.set("settings", STARTUP_TASK_PENDING_KEY, "True")
        logic = AppLogic(app, MagicMock())
        logic.sync_startup_task = MagicMock(return_value=True)
        logic.finish_pending_startup_task()
        logic.sync_startup_task.assert_not_called()

    def test_run_as_admin_is_saved(self):
        app = make_app(admin=True)
        app.run_as_admin.set(True)
        logic = AppLogic(app, MagicMock())
        logic.save_app_settings()
        saved = configparser.ConfigParser()
        saved.read(self.config_path, encoding="utf-8")
        self.assertTrue(saved.getboolean("settings", "run_as_admin"))


if __name__ == "__main__":
    unittest.main()
