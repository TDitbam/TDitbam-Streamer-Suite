import json
import logging
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from optimizer.optimizer_core.cpu_power_windows import SETTINGS
from optimizer.optimizer_core.cpu_stability_telemetry import TrimPolicy, read_rtss_fps, read_telemetry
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
        self.engine = StabilityEngine(directory.name, logger, self.power, lambda: self.cpu)
        self.telemetry = Path(directory.name) / "telemetry.json"

    def telemetry_sample(self, elapsed, **changes):
        sample = {
            "timestamp": 1000 + elapsed,
            "thermal_throttling": False,
            "power_limit_throttling": False,
            "cpu_bound": True,
            "fps_median": 100,
            "fps_p5": 99,
            "logical_clocks_mhz": {"0": 3000, "1": 3000, "2": 3000, "3": 3000},
            "spike_ratio": 0.005,
            "frametime_variance_ms2": 2.0,
        }
        sample.update(changes)
        self.telemetry.write_text(json.dumps(sample), encoding="utf-8")
        self.engine.update_trim(now=1000 + elapsed, elapsed=elapsed)

    def start_trim(self):
        from unittest.mock import patch

        with patch("optimizer.optimizer_core.cpu_stability.time", return_value=1000), patch(
            "optimizer.optimizer_core.cpu_stability.monotonic", return_value=0
        ):
            self.engine.apply(Profile(telemetry_path=str(self.telemetry)))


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

    def test_clock_policy_floor_ceiling_and_duplicate_samples(self):
        policy = TrimPolicy(3500, 3500, 1000, 0, maximum_mhz=3700)
        for second in range(1, 25):
            sample = {"timestamp": 1000 + second, "cpu_clock_mhz": 1000, "thermal_throttling": True}
            target = policy.recommend(sample, second)
            if target != policy.current_mhz:
                policy.applied(target, second)
        self.assertEqual(3100, policy.current_mhz)
        for second in range(25, 49):
            sample = {"timestamp": 1000 + second, "cpu_clock_mhz": policy.current_mhz}
            target = policy.recommend(sample, second)
            if target != policy.current_mhz:
                policy.applied(target, second)
        self.assertEqual(3700, policy.current_mhz)
        count = policy.good_windows
        policy.recommend(sample, 50)
        self.assertEqual(count, policy.good_windows)
        policy.recommend({"timestamp": 1051, "cpu_clock_mhz": float("nan")}, 51)
        self.assertEqual((0, 0), (policy.bad_windows, policy.good_windows))
        for second in (52, 53, 54):
            target = policy.recommend({"timestamp": 1000 + second, "cpu_clock_mhz": 3700,
                                       "thermal_throttling": True}, second)
        self.assertEqual(3600, target)

    def test_hml_clock_works_when_fps_is_unavailable(self):
        path = self.telemetry.with_suffix(".hml")
        now = 1_790_000_000
        stamp = datetime.fromtimestamp(now).strftime("%d-%m-%Y %H:%M:%S")
        path.write_text("02,date,Framerate,CPU clock,CPU1 clock,CPU2 clock\n"
                        f"80,{stamp},N/A,3300,3300,2200\n")
        sample = read_rtss_fps(path, now)
        self.assertEqual({"0": 3300, "1": 2200}, sample["logical_clocks_mhz"])
        self.assertEqual(3300, sample["cpu_clock_mhz"])
        self.assertNotIn("fps_median", sample)

    def test_live_trim_uses_msi_only_without_hwinfo(self):
        from unittest.mock import patch
        self.telemetry = self.telemetry.with_suffix(".hml")
        self.start_trim()
        with patch("optimizer.optimizer_core.hwinfo_sensors.read_hwinfo_sensors",
                   side_effect=AssertionError("HWiNFO must not be read")):
            for second in (2, 4, 6):
                stamp = datetime.fromtimestamp(1790000000 + second).strftime("%d-%m-%Y %H:%M:%S")
                self.telemetry.write_text("02,date,CPU1 clock,CPU2 clock,CPU3 clock,CPU4 clock,Temp limit\n"
                                          f"80,{stamp},3500,3500,3500,3500,1\n")
                self.engine.update_trim(now=1790000000 + second, elapsed=second)
        self.assertEqual("Live trim is monitoring", self.engine.trim_status)
        for key in SETTINGS["frequency"][:2]:
            self.assertEqual(3700, self.power.read(self.plan, key))

    def test_hml_uses_real_fps_even_without_frametime(self):
        path = self.telemetry.with_suffix(".hml")
        start = 1_790_000_000
        for extra_header, extra_value in (("", ""), (",Frametime", ",N/A")):
            with self.subTest(header=extra_header):
                def record(second, fps):
                    stamp = datetime.fromtimestamp(start + second).strftime("%d-%m-%Y %H:%M:%S")
                    return f"80,{stamp},{fps},67{extra_value}\n"
                data = f"02,date,Framerate,CPU temperature{extra_header}\n"
                data += "".join(record(i, 100) for i in range(5))
                path.write_text(data)
                sample = read_rtss_fps(path, start + 4)
                self.assertEqual((100, 100), (sample["fps_median"], sample["fps_p5"]))
                self.assertIsNone(read_rtss_fps(path, start + 20))
                path.write_text(data + record(5, "N/A"))
                sensors = read_rtss_fps(path, start + 5)
                self.assertNotIn("fps_p5", sensors)
                self.assertEqual(67, sensors["cpu_temperature_c"])

    def test_custom_auto_respects_class_clocks_and_missing_data(self):
        from unittest.mock import patch
        with patch("optimizer.optimizer_core.cpu_stability.time", return_value=1000), patch(
            "optimizer.optimizer_core.cpu_stability.monotonic", return_value=0
        ):
            self.engine.apply(Profile(mode="Custom", affinity="Auto", p_mhz=4100, e_mhz=3500,
                                      telemetry_path=str(self.telemetry)))
        e, p = SETTINGS["frequency"][:2]
        for i in range(1, 13):
            self.telemetry_sample(i, logical_clocks_mhz={"0": 2000, "1": 2000, "2": 3000, "3": 3000})
        self.assertEqual((3200, 3100), (self.power.read(self.plan, e), self.power.read(self.plan, p)))
        for i in range(13, 25):
            self.telemetry_sample(i, logical_clocks_mhz={}, spike_ratio=1.0)
        self.assertEqual(3100, self.power.read(self.plan, p))
        self.assertEqual(0, self.engine.trim_snapshot()["bad_windows"])
        self.assertEqual("Live trim paused: waiting for fresh CPU clock", self.engine.trim_status)
        for i in range(25, 28):
            self.telemetry_sample(i, logical_clocks_mhz={"0": 3700, "1": 3700, "2": 3000, "3": 3000}, spike_ratio=1.0)
        # P class walks up from the floor one 100 MHz step per stable window.
        self.assertEqual(3200, self.power.read(self.plan, p))
        self.assertEqual("Live trim is monitoring", self.engine.trim_status)
        self.engine.update_trim(now=1027, elapsed=28)
        self.assertEqual(3700, self.engine.trim_snapshot()["classes"]["1"]["observed_mhz"])
        self.telemetry_sample(28, logical_clocks_mhz={"0": 2500, "1": 2500, "2": 3000, "3": 3000})
        self.assertEqual((3200, 3100), (self.power.read(self.plan, e), self.power.read(self.plan, p)))

    def test_trim_status_requires_usable_selected_class_clocks(self):
        from unittest.mock import patch
        with patch("optimizer.optimizer_core.cpu_stability.time", return_value=1000), patch(
            "optimizer.optimizer_core.cpu_stability.monotonic", return_value=0
        ):
            self.engine.apply(Profile(mode="Custom", affinity="P-Core", p_mhz=4100, e_mhz=3500,
                                      telemetry_path=str(self.telemetry)))
        for second, clocks in ((2, {}), (4, {"2": 3500, "3": 3500}), (6, {"0": 4100})):
            self.telemetry_sample(second, logical_clocks_mhz=clocks, cpu_clock_mhz=4100)
            self.assertEqual("Live trim paused: waiting for fresh CPU clock", self.engine.trim_status)
        self.telemetry_sample(8, logical_clocks_mhz={"0": 4100, "1": 4100})
        self.assertEqual("Live trim is monitoring", self.engine.trim_status)
        self.telemetry_sample(10, logical_clocks_mhz={}, thermal_throttling=True)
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
        for seconds in (2, 4, 6):
            self.telemetry_sample(seconds, thermal_throttling=True)
        self.assertEqual(3200, self.power.read(self.plan, cap))
        for seconds in (26, 28, 30):
            self.telemetry_sample(seconds, power_limit_throttling=True)
        self.assertEqual(3100, self.power.read(self.plan, cap))
        for seconds in (32, 34, 36, 38, 40):
            self.telemetry_sample(seconds, logical_clocks_mhz={"0": 3300, "1": 3300, "2": 3300, "3": 3300})
        self.assertEqual(3400, self.power.read(self.plan, cap))
        self.telemetry_sample(42)
        self.assertEqual(3300, self.power.read(self.plan, cap))
        self.engine.restore()
        self.assertFalse(self.engine.trim_active)
        self.assertEqual(self.original, self.power.values[self.plan])

    def test_trim_ignores_frame_spikes_and_holds_when_stale_or_off_ac(self):
        self.start_trim()
        for seconds in (26, 28, 30):
            self.telemetry_sample(seconds, cpu_bound=False, spike_ratio=0.15)
        self.assertEqual(3300, self.power.read(self.plan, SETTINGS["frequency"][0]))
        old = len(self.power.writes)
        self.power.ac = False
        for seconds in (32, 34, 36):
            self.telemetry_sample(seconds, thermal_throttling=True)
        self.power.ac = True
        self.engine.update_trim(now=1060, elapsed=60)
        self.assertEqual(old, len(self.power.writes))
        self.assertIsNone(read_telemetry(self.telemetry, 1060))

    def test_trim_stops_on_external_change(self):
        self.start_trim()
        old = len(self.power.writes)
        self.power.values[self.plan][SETTINGS["epp"][0]] = 10
        for seconds in (26, 28, 30):
            self.telemetry_sample(seconds, thermal_throttling=True)
        self.assertFalse(self.engine.trim_active)
        self.assertEqual(old, len(self.power.writes))

    def test_first_trim_saves_original_when_initial_cap_already_matches(self):
        self.power.values[self.plan].update(Profile().settings(self.cpu))
        baseline = self.power.values[self.plan].copy()
        self.start_trim()
        self.assertFalse(self.engine.backup_path.exists())
        for seconds, clock in ((26, 3500), (28, 3500), (30, 2000)):
            self.telemetry_sample(seconds, logical_clocks_mhz={str(i): clock for i in range(4)})
        self.assertEqual(3500, self.power.read(self.plan, SETTINGS["frequency"][0]))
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
        self.telemetry_sample(35, thermal_throttling=True)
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
