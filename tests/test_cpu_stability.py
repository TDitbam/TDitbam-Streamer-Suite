import json
import logging
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from optimizer.optimizer_core.cpu_power_windows import SETTINGS
from optimizer.optimizer_core.cpu_stability_telemetry import TrimPolicy, power_is_short
from optimizer.optimizer_core.cpu_stability import (
    Hardware, Profile, StabilityEngine, calculate_target_frequency,
)


class MockPower:
    def __init__(self):
        self.plan = str(uuid4())
        self.alt = str(uuid4())
        self.values = {
            plan: {
                setting: {"frequency": 0, "min_state": 5, "max_state": 90, "epp": 50}[kind]
                for kind, settings in SETTINGS.items() for setting in settings
            }
            for plan in (self.plan, self.alt)
        }
        self.writes = []
        self.activations = []
        self.fail_at = None
        self.switch_at = None
        self.unsupported = False
        self.ignore_setting = None
        self.admin = True
        self.ac = True

    def require_admin(self):
        if not self.admin:
            raise PermissionError

    def on_ac(self):
        return self.ac

    def active_plan(self):
        return self.plan

    def read(self, plan, setting):
        if self.unsupported:
            raise OSError("Missing power setting")
        return self.values[plan][setting]

    def write(self, plan, setting, value):
        if self.fail_at == len(self.writes):
            self.fail_at = None
            raise OSError("Injected write error")
        self.writes.append((plan, setting, value))
        if setting != self.ignore_setting:
            self.values[plan][setting] = value
        if self.switch_at == len(self.writes):
            self.plan = self.alt

    def activate(self, plan):
        self.activations.append(plan)
        self.plan = plan


class FakeSensors:
    """The newest sample, like WindowsCpuSensors."""
    latest = None

    def sample(self, now):
        return self.latest


class StabilityTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        logger = logging.Logger("cpu-stability-tests")
        logger.addHandler(logging.NullHandler())
        self.power = MockPower()
        self.plan = self.power.plan
        self.original = self.power.values[self.plan].copy()
        self.cpu = Hardware("Mock Hybrid", (0, 1), (3900, 4900), {0: [2, 3], 1: [0, 1]})
        self.sensors = FakeSensors()
        self.engine = StabilityEngine(directory.name, logger, self.power, lambda: self.cpu, self.sensors)

    def telemetry_sample(self, elapsed, **changes):
        sample = {
            "timestamp": 1000 + elapsed,
            "cpu_usage_percent": 30,
            "logical_clocks_mhz": {"0": 3000, "1": 3000, "2": 3000, "3": 3000},
        }
        sample.update(changes)
        self.sensors.latest = sample
        self.engine.update_trim(now=1000 + elapsed, elapsed=elapsed)

    def start_trim(self):
        from unittest.mock import patch

        with patch("optimizer.optimizer_core.cpu_stability.time", return_value=1000), patch(
            "optimizer.optimizer_core.cpu_stability.monotonic", return_value=0
        ):
            self.engine.apply(Profile(live_trim=True))


    def test_round_down(self):
        for frequency, expected in (
            (2800, 2800), (3400, 3400), (3499, 3400), (3500, 3500),
            (3501, 3500), (3999, 3900), (4000, 4000), (5000, 5000),
        ):
            with self.subTest(frequency=frequency):
                self.assertEqual(expected, calculate_target_frequency(frequency))
        for invalid in (499, -1, 3500.0):
            with self.assertRaises(ValueError):
                calculate_target_frequency(invalid)

    def test_power_is_short_only_when_busy_and_below_the_maximum(self):
        for clock, usage, expected in ((3300, 30, True), (4500, 30, False), (3300, 5, False), (3300, 17, None),
                                       (None, 30, None), (3300, None, None)):
            with self.subTest(clock=clock, usage=usage):
                self.assertIs(expected, power_is_short(clock, 4700, usage))
        self.assertIsNone(power_is_short(3300, 0, 30))

    def test_fastest_class_gets_its_maximum_at_once_and_stays(self):
        policy = TrimPolicy(3100, 3100, 1000, 0, maximum_mhz=4700)
        self.assertEqual(4700, policy.recommend({"timestamp": 1002, "cpu_clock_mhz": 3300, "power_short": True}, 2))
        policy.applied(4700, 2)
        for second in range(4, 40, 2):
            sample = {"timestamp": 1000 + second, "cpu_clock_mhz": 1500 if second % 4 else 4000, "power_short": True}
            self.assertEqual(4700, policy.recommend(sample, second))

    def test_other_classes_step_between_minimum_and_maximum(self):
        policy = TrimPolicy(3300, 3300, 1000, 0, maximum_mhz=3500, fastest=False)

        def run(seconds, short):
            for second in seconds:
                target = policy.recommend({"timestamp": 1000 + second, "cpu_clock_mhz": 3000, "power_short": short}, second)
                if target != policy.current_mhz:
                    policy.applied(target, second)
            return policy.current_mhz
        self.assertEqual(3300, run((2, 4), True))  # at most one step in five seconds
        self.assertEqual(3200, run((6, 8), True))
        self.assertEqual(3100, run(range(12, 60, 6), True))
        self.assertEqual(3100, run(range(60, 90, 6), None))
        self.assertEqual(3200, run((90, 90, 90), False))  # the same sample counts once
        self.assertEqual(3500, run(range(96, 150, 6), False))
        self.assertEqual(3500, policy.recommend({"timestamp": 1160, "cpu_clock_mhz": float("nan"), "power_short": True}, 160))
        self.assertEqual("Waiting for CPU clock", policy.decision)

    def test_a_chosen_msi_log_of_older_versions_means_live_trim(self):
        old = {"mode": "Adaptive Stability", "telemetry_path": "D:\\HardwareMonitoring.hml"}
        self.assertTrue(Profile.from_saved(old).live_trim)
        self.assertFalse(Profile.from_saved({**old, "telemetry_path": ""}).live_trim)
        self.engine.save(self.engine.state_path, {
            "startup": {"profile": old, "hardware": self.cpu.fingerprint, "plan": self.plan},
            "last_telemetry_path": old["telemetry_path"]})
        self.assertTrue(self.engine.saved_live_trim(self.engine.load(self.engine.state_path)))
        self.engine.apply_startup()
        self.assertTrue(self.engine.trim_active)
        state = self.engine.load(self.engine.state_path)
        self.assertNotIn("last_telemetry_path", state)
        self.assertNotIn("telemetry_path", state["startup"]["profile"])
        self.assertTrue(state["last_live_trim"] and state["startup"]["profile"]["live_trim"])
        self.engine.apply(Profile())
        self.assertFalse(self.engine.trim_active)
        self.assertFalse(self.engine.saved_live_trim(self.engine.load(self.engine.state_path)))

    def test_custom_auto_respects_class_clocks_and_missing_data(self):
        from unittest.mock import patch
        with patch("optimizer.optimizer_core.cpu_stability.time", return_value=1000), patch(
            "optimizer.optimizer_core.cpu_stability.monotonic", return_value=0
        ):
            self.engine.apply(Profile(mode="Custom", affinity="Auto", p_mhz=4100, e_mhz=3500,
                                      live_trim=True))
        e, p = SETTINGS["frequency"][:2]
        for i in range(5, 65, 5):
            self.telemetry_sample(i)
        self.assertEqual((3100, 4100), (self.power.read(self.plan, e), self.power.read(self.plan, p)))
        for i in range(65, 125, 5):
            self.telemetry_sample(i, logical_clocks_mhz={})
        self.assertEqual((3100, 4100), (self.power.read(self.plan, e), self.power.read(self.plan, p)))
        self.assertEqual("Live trim paused: waiting for fresh CPU clock", self.engine.trim_status)
        for i in range(125, 185, 5):
            self.telemetry_sample(i, logical_clocks_mhz={"0": 4000, "1": 4000, "2": 3000, "3": 3000})
        self.assertEqual("Live trim is monitoring", self.engine.trim_status)
        self.assertEqual((3500, 4100), (self.power.read(self.plan, e), self.power.read(self.plan, p)))

    def test_adaptive_never_goes_above_the_chosen_ceiling(self):
        from unittest.mock import patch
        e, p = SETTINGS["frequency"][:2]

        def start(**changes):
            with patch("optimizer.optimizer_core.cpu_stability.time", return_value=1000), patch(
                    "optimizer.optimizer_core.cpu_stability.monotonic", return_value=0):
                self.engine.apply(Profile(live_trim=True, **changes))
            self.power.writes.clear()
        start(trim_p_mhz=4050)
        for i in range(5, 65, 5):
            self.telemetry_sample(i)
        self.assertEqual((3100, 4000), (self.power.read(self.plan, e), self.power.read(self.plan, p)))
        # Running at the chosen ceiling is enough power, although far below the 4900 MHz maximum.
        for i in range(65, 125, 5):
            self.telemetry_sample(i, logical_clocks_mhz={"0": 3900, "1": 3900, "2": 3000, "3": 3000})
        self.assertEqual((3900, 4000), (self.power.read(self.plan, e), self.power.read(self.plan, p)))
        self.assertEqual(4000, max(value for _plan, key, value in self.power.writes if key == p))
        start(trim_p_mhz=3200)  # below the calculated 3500: no moment above it
        self.assertEqual(3200, self.power.read(self.plan, p))
        self.assertEqual(3200, self.engine.load(self.engine.state_path)["last_trim_p_mhz"])
        start()
        self.telemetry_sample(5)
        self.assertEqual(4900, self.power.read(self.plan, p))
        for wrong in (40, 3000, 5000):
            with self.assertRaisesRegex(ValueError, "between 3100"):
                self.engine.apply(Profile(live_trim=True, trim_p_mhz=wrong))

    def test_trim_status_requires_usable_selected_class_clocks(self):
        from unittest.mock import patch
        with patch("optimizer.optimizer_core.cpu_stability.time", return_value=1000), patch(
            "optimizer.optimizer_core.cpu_stability.monotonic", return_value=0
        ):
            self.engine.apply(Profile(mode="Custom", affinity="P-Core", p_mhz=4100, e_mhz=3500,
                                      live_trim=True))
        for second, clocks in ((2, {}), (4, {"2": 3500, "3": 3500}), (6, {"0": 4100})):
            self.telemetry_sample(second, logical_clocks_mhz=clocks, cpu_clock_mhz=4100)
            self.assertEqual("Live trim paused: waiting for fresh CPU clock", self.engine.trim_status)
        self.telemetry_sample(8, logical_clocks_mhz={"0": 4100, "1": 4100})
        self.assertEqual("Live trim is monitoring", self.engine.trim_status)

    def test_platform_multipliers(self):
        self.cpu.platform = "Laptop"
        self.assertEqual(3500, self.cpu.adaptive_target)
        self.cpu.platform = "Desktop"
        self.assertEqual(3700, self.cpu.adaptive_target)
        self.assertEqual(3100, calculate_target_frequency(3500, 90))
        self.assertEqual(3100, calculate_target_frequency(3510, 90))

    def test_trim_cooldown_hysteresis_and_revert(self):
        self.start_trim()
        cap = SETTINGS["frequency"][0]
        for seconds in (5, 10):
            self.telemetry_sample(seconds)
        self.assertEqual(3300, self.power.read(self.plan, cap))
        self.telemetry_sample(12)
        self.assertEqual(3300, self.power.read(self.plan, cap))  # cooldown
        for seconds in range(15, 40, 5):
            self.telemetry_sample(seconds)
        self.assertEqual(3100, self.power.read(self.plan, cap))
        for seconds in (45, 50):
            self.telemetry_sample(seconds, cpu_usage_percent=5)
        self.assertEqual(3300, self.power.read(self.plan, cap))
        self.engine.restore()
        self.assertFalse(self.engine.trim_active)
        self.assertEqual(self.original, self.power.values[self.plan])

    def test_trim_holds_when_stale_or_off_ac(self):
        self.start_trim()
        for seconds in (26, 32, 38):
            self.telemetry_sample(seconds)
        self.assertEqual(3200, self.power.read(self.plan, SETTINGS["frequency"][0]))
        old = len(self.power.writes)
        self.power.ac = False
        for seconds in (44, 50, 56):
            self.telemetry_sample(seconds)
        self.power.ac = True
        self.engine.update_trim(now=1070, elapsed=70)
        self.assertEqual(old, len(self.power.writes))

    def test_trim_stops_on_external_change(self):
        self.start_trim()
        old = len(self.power.writes)
        self.power.values[self.plan][SETTINGS["epp"][0]] = 10
        for seconds in (26, 28, 30):
            self.telemetry_sample(seconds)
        self.assertFalse(self.engine.trim_active)
        self.assertEqual(old, len(self.power.writes))

    def test_first_trim_saves_original_when_initial_cap_already_matches(self):
        self.power.values[self.plan].update(Profile().settings(self.cpu))
        baseline = self.power.values[self.plan].copy()
        self.start_trim()
        self.assertFalse(self.engine.backup_path.exists())
        for seconds in (26, 32, 38):
            self.telemetry_sample(seconds)
        self.assertTrue(self.engine.backup_path.exists())
        self.engine.restore()
        self.assertEqual(baseline, self.power.values[self.plan])

    def test_hybrid_supported_and_idempotent_restore_original(self):
        profile = Profile()
        self.assertEqual("Settings applied and verified", self.engine.apply(profile))
        self.assertEqual(3500, self.power.read(self.plan, SETTINGS["frequency"][0]))
        self.assertEqual(3500, self.power.read(self.plan, SETTINGS["frequency"][1]))
        self.assertEqual((0, 1, 2, 3), self.engine.affinity())
        before = len(self.power.writes)
        self.assertEqual("Power settings already match", self.engine.apply(profile))
        self.assertEqual(before, len(self.power.writes))
        self.engine.apply(Profile(mode="Maximum Performance"))
        self.engine.restore()
        self.assertEqual(self.original, self.power.values[self.plan])
        self.assertIsNone(self.engine.affinity())

    def test_slowest_class_and_performance_class_both_constrain_target(self):
        self.cpu = Hardware("Mock Hybrid", (0, 1, 2), (4800, 3999, 3750),
                            {0: [3], 1: [2], 2: [0, 1]})
        self.engine.apply(Profile())
        self.assertEqual([3300, 3300, 3300], [
            self.power.read(self.plan, guid) for guid in SETTINGS["frequency"]
        ])

    def test_non_hybrid(self):
        self.cpu = Hardware("Mock single class", (0,), (4999,), {0: [0, 1]})
        self.engine.apply(Profile())
        self.assertEqual(4400, self.power.read(self.plan, SETTINGS["frequency"][0]))
        self.assertTrue(all(setting in {values[0] for values in SETTINGS.values()}
                            for _, setting, _ in self.power.writes))

    def test_unsupported_or_unelevated_never_writes(self):
        self.power.admin = False
        with self.assertRaises(PermissionError):
            self.engine.apply(Profile())
        self.power.admin = True
        self.power.unsupported = True
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            self.engine.apply(Profile())
        self.power.unsupported = False
        self.cpu = Hardware("Unknown topology", (), (), {})
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            self.engine.apply(Profile())
        self.assertEqual([], self.power.writes)

    def test_missing_maximum_requires_verified_custom_ceiling(self):
        self.cpu.maxima = ()
        with self.assertRaisesRegex(ValueError, "Turbo maximum unavailable"):
            self.engine.apply(Profile())
        with self.assertRaisesRegex(ValueError, "verified maximum"):
            self.engine.apply(Profile(mode="Custom", p_mhz=3500))
        self.assertEqual([], self.power.writes)
        self.engine.apply(Profile(mode="Custom", p_mhz=3000, sync=True,
                                  p_ceiling=4700, e_ceiling=3500, affinity="E-Core"))
        self.assertEqual(3000, self.power.read(self.plan, SETTINGS["frequency"][0]))
        self.assertEqual((2, 3), self.engine.affinity())

    def test_write_failure_rolls_back(self):
        self.power.fail_at = 2
        with self.assertRaisesRegex(OSError, "Injected"):
            self.engine.apply(Profile())
        self.assertEqual(self.original, self.power.values[self.plan])
        self.assertIsNone(self.engine.affinity())

    def test_readback_mismatch_rolls_back(self):
        self.power.ignore_setting = SETTINGS["frequency"][0]
        with self.assertRaisesRegex(RuntimeError, "readback mismatch"):
            self.engine.apply(Profile())
        self.assertEqual(self.original, self.power.values[self.plan])
        self.assertIsNone(self.engine.affinity())

    def test_multigroup_keeps_optimizer_affinity_rules(self):
        self.cpu.cores = {0: [64, 65], 1: [0, 1]}
        self.engine.apply(Profile(mode="Custom", affinity="P-Core"))
        self.assertIsNone(self.engine.affinity())

    def test_plan_switch_rolls_back_without_activating_old_plan(self):
        self.power.switch_at = 2
        with self.assertRaisesRegex(RuntimeError, "Active power plan changed"):
            self.engine.apply(Profile())
        self.assertEqual(self.original, self.power.values[self.plan])
        self.assertEqual(self.power.alt, self.power.active_plan())
        self.assertEqual([], self.power.activations)

    def test_restore_all_across_restarts_keeps_active_plan_and_saved_profiles(self):
        from copy import deepcopy
        before = deepcopy(self.power.values)
        self.engine.save_profile("game", Profile())
        self.engine.apply(Profile())
        self.power.plan = self.power.alt
        self.start_trim()
        self.engine.set_startup(True, Profile())
        reapplied = StabilityEngine(self.engine.state_path.parent, self.engine.logger,
                                    self.power, detector=lambda: self.cpu)
        reapplied.apply_startup()
        self.assertIsNotNone(reapplied.affinity())
        self.power.activations.clear()
        self.assertEqual((2, []), reapplied.restore_all())
        self.assertEqual(before, self.power.values)
        self.assertEqual([self.power.alt], self.power.activations)
        self.assertIsNone(reapplied.affinity())
        self.assertFalse(reapplied.trim_active)
        self.assertIsNone(reapplied.apply_startup())
        self.assertIn("game", reapplied.load(reapplied.state_path)["profiles"])
        self.assertEqual((0, []), reapplied.restore_all())

    def test_restore_all_keeps_only_failed_plan_for_retry(self):
        self.engine.apply(Profile())
        self.power.plan = self.power.alt
        self.engine.apply(Profile())
        self.power.fail_at = len(self.power.writes)
        restored, errors = self.engine.restore_all()
        self.assertEqual(1, restored)
        self.assertEqual(1, len(errors))
        self.assertIn(self.plan, errors[0])
        self.assertEqual([self.plan], list(self.engine.load(self.engine.backup_path)))
        self.assertEqual((1, []), self.engine.restore_all())
        self.assertEqual(self.original, self.power.values[self.plan])

    def test_restore_all_revokes_startup_and_affinity_even_without_backup(self):
        self.engine.set_startup(True, Profile())
        self.engine._affinity = self.plan, (0, 1)
        self.assertEqual((0, []), self.engine.restore_all())
        self.assertIsNone(self.engine.apply_startup())
        self.assertIsNone(self.engine.affinity())
        self.assertFalse(self.power.writes)

    def test_running_trim_cannot_reapply_after_global_reset(self):
        self.start_trim()
        self.assertTrue(self.engine.trim_active)
        self.assertEqual((1, []), self.engine.restore_all())
        count = len(self.power.writes)
        self.telemetry_sample(35)
        self.assertFalse(self.engine.trim_active)
        self.assertEqual(count, len(self.power.writes))

    def test_restore_inactive_plan(self):
        self.engine.apply(Profile())
        self.power.plan = self.power.alt
        self.assertIsNone(self.engine.affinity())
        self.engine.restore(self.plan)
        self.assertEqual(self.original, self.power.values[self.plan])
        self.assertEqual(self.power.alt, self.power.active_plan())

    def test_startup_requires_opt_in_and_matching_plan_and_hardware(self):
        self.assertIsNone(self.engine.apply_startup())
        self.engine.set_startup(True, Profile())
        self.power.plan = self.power.alt
        with self.assertRaisesRegex(RuntimeError, "Active power plan changed"):
            self.engine.apply_startup()
        self.power.plan = self.plan
        self.cpu.name = "Replacement CPU"
        with self.assertRaisesRegex(ValueError, "CPU hardware changed"):
            self.engine.apply_startup()
        self.assertEqual([], self.power.writes)
        self.engine.set_startup(False)
        self.assertIsNone(self.engine.apply_startup())


if __name__ == "__main__":
    unittest.main()
