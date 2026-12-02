import unittest
from configparser import ConfigParser
from threading import Event
from unittest.mock import Mock, patch

import psutil

from optimizer.engine.cache import ProcessStateCache
from optimizer.engine.registry import ProcessRegistry
from optimizer.engine.enforcer import Enforcer
from optimizer.policy.models import CorePool, Decision, PolicyType
from optimizer.optimizer_core import optimizer_engine
from optimizer.optimizer_core.config_loader import disabled_game_affinities, set_game_affinity


class OptimizerRuntimeTests(unittest.TestCase):
    def test_reused_pid_gets_a_fresh_cache_identity(self):
        cache = ProcessStateCache()
        first_process = (4242, 100.0, "hash-a")
        reused_pid = (4242, 200.0, "hash-a")

        self.assertTrue(cache.needs_update(first_process, [1, 2], 128))
        self.assertFalse(cache.needs_update(first_process, [1, 2], 128))
        self.assertTrue(cache.needs_update(reused_pid, [1, 2], 128))

    def test_registry_reports_stale_identity_for_cache_cleanup(self):
        registry = ProcessRegistry()
        state = registry.update_or_create(99, 123.0, "C:/Game/game.exe")

        removed = registry.remove_stale({})

        self.assertEqual([state.identity], removed)

    @patch.object(psutil, "HIGH_PRIORITY_CLASS", 128, create=True)
    def test_stability_affinity_reuses_optimizer_priority_and_restores_rules(self):
        cache = ProcessStateCache()
        registry = ProcessRegistry()
        state = registry.update_or_create(4242, 100.0, "C:/Game/game.exe")
        proc = Mock()
        proc.cpu_affinity.return_value = [0, 1, 2, 3]
        enforcer = Enforcer(cache, CorePool([0, 1], [2, 3], True), cooldown_ms=0)
        decision = Decision(1, PolicyType.P_CORE, False)

        self.assertTrue(enforcer.enforce(proc, state, decision))
        priority = proc.nice.call_args
        self.assertTrue(enforcer.enforce(proc, state, decision, (0, 1, 2, 3)))
        proc.cpu_affinity.assert_called_with([0, 1, 2, 3])
        self.assertEqual(priority, proc.nice.call_args)
        self.assertFalse(enforcer.enforce(proc, state, decision, (0, 1, 2, 3)))
        self.assertTrue(enforcer.enforce(proc, state, decision))
        proc.cpu_affinity.assert_called_with([0, 1])

    @patch.object(psutil, "HIGH_PRIORITY_CLASS", 128, create=True)
    def test_per_game_off_restores_original_affinity_and_bypasses_global_override(self):
        registry = ProcessRegistry()
        state = registry.update_or_create(4242, 100.0, "C:/Game/game.exe")
        proc = Mock()
        proc.cpu_affinity.return_value = [0, 2, 3]
        pool = CorePool([0, 1], [2, 3], True)
        enforcer = Enforcer(ProcessStateCache(), pool, cooldown_ms=0)
        decision = Decision(1, PolicyType.P_CORE, False)

        enforcer.enforce(proc, state, decision)
        proc.cpu_affinity.return_value = [0, 1]
        registry.invalidate_decisions()
        enforcer = Enforcer(ProcessStateCache(), pool, cooldown_ms=0)
        enforcer.enforce(proc, state, decision, (0, 1, 2, 3), affinity_enabled=False)
        proc.cpu_affinity.assert_called_with([0, 2, 3])
        proc.nice.assert_called_with(psutil.HIGH_PRIORITY_CLASS)
        calls = proc.cpu_affinity.call_count
        enforcer.enforce(proc, state, decision, (0, 1, 2, 3), affinity_enabled=False)
        self.assertEqual(calls, proc.cpu_affinity.call_count)

        new_state = registry.update_or_create(4243, 100.0, "C:/Game/game.exe")
        proc.reset_mock()
        enforcer.enforce(proc, new_state, decision, (0, 1, 2, 3), affinity_enabled=False)
        proc.cpu_affinity.assert_not_called()
        proc.nice.assert_called_once_with(psutil.HIGH_PRIORITY_CLASS)

    def test_game_affinity_defaults_on_and_persists_by_executable(self):
        config = ConfigParser()
        self.assertEqual(set(), disabled_game_affinities(config))
        set_game_affinity(config, "MyGame.EXE", False)
        self.assertEqual({"mygame.exe"}, disabled_game_affinities(config))
        set_game_affinity(config, "mygame.exe", True)
        self.assertEqual(set(), disabled_game_affinities(config))

    def test_pre_stopped_optimizer_does_no_config_or_cleanup_work(self):
        stop_event = Event()
        stop_event.set()

        with patch.object(optimizer_engine, "load_config") as load_config, patch.object(
            optimizer_engine, "clean_junk"
        ) as clean_junk:
            optimizer_engine.optimize_processes(stop_event, 5.0)

        load_config.assert_not_called()
        clean_junk.assert_not_called()


if __name__ == "__main__":
    unittest.main()
