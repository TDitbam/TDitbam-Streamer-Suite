"""The Windows power plan follows the game while the Optimizer runs."""

import logging
import tempfile
import unittest
from configparser import ConfigParser
from types import SimpleNamespace
from unittest import mock

from optimizer.optimizer_core import game_power, optimizer_engine
from optimizer.optimizer_core.cpu_stability import Hardware, Profile, StabilityEngine
from optimizer.optimizer_core.game_power import BALANCED, HIGH_PERFORMANCE, GamePowerPlan
from tests.test_cpu_stability import FakeSensors, MockPower


def config(enabled=True):
    parser = ConfigParser()
    parser["Settings"] = {"game_power_plan": str(enabled)}
    parser["PopularGames"] = {"Game.exe": "P-CORE", "StreamerSuite.exe": "P-CORE", "slow.exe": "P-CORE"}
    parser["Targets"] = {"mine.exe": "P-CORE", "obs64.exe": "E-CORE"}
    return parser


class GameListTests(unittest.TestCase):
    def test_supported_games_and_own_p_core_programs(self):
        self.assertEqual(game_power.game_names(config()), {"game.exe", "slow.exe", "mine.exe"})

    def test_running_game_is_found_whatever_its_letter_case(self):
        running = [SimpleNamespace(info={"name": name}) for name in (None, "obs64.exe", "GAME.exe")]
        with mock.patch.object(game_power.psutil, "process_iter", return_value=running):
            self.assertIs(game_power.find_game(config()), running[2])


class PlanTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        logger = logging.Logger("game-power-tests")
        logger.addHandler(logging.NullHandler())
        self.power = MockPower()
        values = self.power.values.pop(self.power.plan)
        self.power.values = {BALANCED: values, HIGH_PERFORMANCE: dict(values)}
        self.power.plan, self.power.alt = BALANCED, HIGH_PERFORMANCE
        cpu = Hardware("Mock Hybrid", (0, 1), (3900, 4900), {0: [2, 3], 1: [0, 1]})
        self.engine = StabilityEngine(folder.name, logger, self.power, lambda: cpu, FakeSensors())
        self.game, self.searches = None, 0
        self.logger = mock.Mock()
        self.plan = GamePowerPlan(self.engine, self.logger, self.find)

    def find(self, _config):
        self.searches += 1
        return self.game

    def play(self):
        self.game = mock.Mock(info={"name": "Game.exe"})
        self.game.is_running.return_value = True
        self.plan.update(config())

    def close_game(self):
        self.game.is_running.return_value = False
        self.game = None
        self.plan.update(config())

    def test_game_then_closed(self):
        self.plan.update(config())
        self.assertEqual(self.power.activations, [], "no game: nothing is changed")
        self.play()
        self.assertEqual(self.power.plan, HIGH_PERFORMANCE)
        self.plan.update(config())
        self.assertEqual(self.searches, 2, "the game still runs: no new search")
        self.close_game()
        self.assertEqual(self.power.activations, [HIGH_PERFORMANCE, BALANCED])

    def test_second_game_keeps_the_plan(self):
        self.play()
        self.game.is_running.return_value = False
        self.play()
        self.assertEqual(self.power.activations, [HIGH_PERFORMANCE])

    def test_stop_goes_to_balanced(self):
        self.play()
        self.plan.stop()
        self.assertEqual(self.power.plan, BALANCED)
        self.power.plan = HIGH_PERFORMANCE
        self.plan.stop()
        self.assertEqual(self.power.plan, HIGH_PERFORMANCE, "only once")

    def test_choice_by_hand_during_the_game_is_kept(self):
        self.play()
        self.power.plan = BALANCED
        self.plan.update(config())
        self.assertEqual(self.power.plan, BALANCED)

    def test_switched_off_never_touches_windows(self):
        self.game = mock.Mock(info={"name": "Game.exe"})
        self.plan.update(config(False))
        self.plan.stop()
        self.assertEqual((self.power.activations, self.searches), ([], 0))

    def test_switched_off_during_the_game(self):
        self.play()
        self.plan.update(config(False))
        self.assertEqual(self.power.plan, BALANCED)

    def test_cpu_limit_rests_in_the_game_and_returns(self):
        profile = Profile(live_trim=True)
        self.engine.set_startup(True, profile)
        self.engine.apply_startup()
        self.assertTrue(self.engine.trim_active)
        self.play()
        self.assertFalse(self.engine.trim_active)
        self.assertFalse(self.engine.trim_status.startswith("Live trim stopped"), "no spoken alert")
        self.close_game()
        self.assertTrue(self.engine.trim_active)
        self.logger.warning.assert_not_called()

    def test_no_limit_comes_back_when_the_program_ends(self):
        self.engine.set_startup(True, Profile(live_trim=True))
        self.play()
        self.plan.stop(resume=False)
        self.assertEqual((self.power.plan, self.engine.trim_active), (BALANCED, False))

    def test_windows_error_is_logged_once(self):
        self.power.activate = mock.Mock(side_effect=OSError("no such plan"))
        self.play()
        self.plan.update(config())
        self.logger.warning.assert_called_once()

    def test_optimizer_reports_every_scan(self):
        stop, seen = mock.Mock(), []
        stop.is_set.return_value, stop.wait.return_value = False, True
        settings = config()
        settings["Settings"]["manage_game_cpu"] = "False"
        with mock.patch.object(optimizer_engine, "load_config", return_value=settings):
            optimizer_engine.optimize_processes(stop, 5, on_scan=seen.append)
        self.assertEqual(seen, [settings])


class ServiceTests(unittest.TestCase):
    def test_worker_end_goes_to_balanced(self):
        from gui.qt import services

        app = mock.Mock()
        app.shutdown_event.is_set.return_value = True
        service = services.OptimizerService(app, lambda: None)
        service.game_power = mock.Mock()
        with mock.patch.object(services, "optimize_processes", side_effect=RuntimeError("broken")) as run:
            service._run(mock.Mock())
        self.assertIs(run.call_args.kwargs["on_scan"], service.game_power.update)
        service.game_power.stop.assert_called_once_with(resume=False)


if __name__ == "__main__":
    unittest.main()
