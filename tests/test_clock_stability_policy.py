"""Simulate temporal GHz stability independently of absolute clock and FPS."""
import unittest

from optimizer.optimizer_core.cpu_stability_telemetry import TrimPolicy


class ClockStabilityTests(unittest.TestCase):
    def setUp(self):
        self.policy = TrimPolicy(3500, 3500, 1000, 0, maximum_mhz=4700)
        self.second = 0

    def tick(self, clock, **extra):
        # Samples 6 s apart: past the 5 s cooldown, within SAMPLE_MAX_AGE.
        self.second += 6
        sample = {"timestamp": 1000 + self.second, "cpu_clock_mhz": clock, **extra}
        target = self.policy.recommend(sample, self.second)
        if target != self.policy.current_mhz:
            self.policy.applied(target, self.second)
        return target

    def test_low_but_steady_clock_recovers_without_needing_to_hit_cap(self):
        self.assertEqual([3500, 3600, 3700], [self.tick(1800) for _ in range(3)])
        self.assertEqual([3800, 3900, 4000], [self.tick(1800) for _ in range(3)])

    def test_one_window_rules_with_first_sample_as_reference(self):
        # First sample only sets the reference; the cap does not move.
        self.assertEqual(3500, self.tick(3400))
        self.assertEqual([3400], self.policy.clock_history)
        self.assertEqual(0, self.policy.good_windows)
        # One stable window -> +100 MHz.
        self.assertEqual(3600, self.tick(3400))
        # One drop window (>=10% below reference) -> -100 MHz.
        self.assertEqual(3500, self.tick(3000))
        self.assertEqual("CPU clock dropped", self.policy.decision)
        # 5 s cooldown: a sample 4 s after the last change cannot change the cap.
        self.policy.recommend({"timestamp": 1000 + self.second + 4, "cpu_clock_mhz": 2000}, self.second + 4)
        self.assertEqual(3500, self.policy.current_mhz)

    def test_stable_keeps_raising_even_when_clock_is_below_cap(self):
        # Class at the 3.1 GHz floor while the CPU runs 2887 MHz and is stable.
        self.policy = TrimPolicy(3500, 3100, 1000, 0, minimum_mhz=3100, maximum_mhz=3500)
        self.assertEqual(3100, self.tick(2887))  # first sample seeds the reference
        self.assertEqual([3200, 3300, 3400, 3500, 3500], [self.tick(2887) for _ in range(5)])

    def test_varying_clock_steps_down_to_base_ceiling(self):
        self.tick(3400)
        self.tick(3400)  # stable -> 3600
        self.assertEqual(3500, self.tick(3200))
        self.assertEqual("CPU clock varying", self.policy.decision)
        self.assertEqual(3300, self.policy.base_cap_mhz)

    def test_ignores_digits_below_one_tenth_ghz(self):
        for clock in (3100.1, 3199.9, 3155.5):
            self.tick(clock)
            self.assertEqual(3100, self.policy.observed_mhz)
        self.assertEqual(3700, self.policy.current_mhz)
        self.assertEqual(3100, self.policy.reference_mhz)

    def test_first_drop_reduces_immediately_then_stable_level_recovers(self):
        self.tick(3200)
        self.tick(3200)
        self.assertEqual(3500, self.tick(2800))
        self.assertEqual("CPU clock dropped", self.policy.decision)
        self.assertEqual(0, self.policy.good_windows)
        self.assertEqual([3600, 3700, 3800], [self.tick(2800) for _ in range(3)])

    def test_small_jitter_is_stable_but_wider_jitter_does_not_increase(self):
        self.assertEqual([3500, 3600, 3700], [self.tick(c) for c in (3000, 3050, 2980)])
        self.policy.reset_observation()
        caps = [self.tick(clock) for clock in (3000, 3250) * 12]
        # Varying never raises the cap; it steps down to base (3.0 + 0.1 GHz).
        self.assertTrue(all(b <= a for a, b in zip(caps, caps[1:])))
        self.assertEqual(3100, caps[-1])
        self.assertEqual(0, self.policy.good_windows)
        self.assertLessEqual(len(self.policy.clock_history), 3)

    def test_clock_rise_is_not_a_drop_and_fps_has_no_influence(self):
        self.tick(1500, fps_median=200, fps_p5=1, frametime_variance_ms2=999)
        self.assertEqual(3400, self.tick(3000, fps_median=1, fps_p5=1))
        self.assertEqual(0, self.policy.bad_windows)
        caps = [self.tick(3000, fps_median=1, fps_p5=1, spike_ratio=1) for _ in range(4)]
        self.assertEqual([3300, 3400, 3500, 3600], caps)

    def test_missing_gap_and_duplicates_do_not_build_stability(self):
        self.tick(3000)
        self.policy.recommend({"timestamp": 1002, "cpu_clock_mhz": 1000}, 3)
        self.assertEqual(0, self.policy.good_windows)
        self.assertEqual(3500, self.policy.current_mhz)
        self.policy.recommend(None, 4)
        self.assertEqual([], self.policy.clock_history)
        self.tick(1000)
        self.assertEqual(0, self.policy.good_windows)
        self.second += 10
        self.assertEqual(3500, self.tick(500))
        self.assertEqual(0, self.policy.good_windows)
        for invalid in (None, float('nan'), float('inf'), True, -1, 0):
            self.tick(invalid)
            self.assertEqual(0, self.policy.good_windows)
            self.assertEqual([], self.policy.clock_history)

    def test_floor_maximum_and_cooldown(self):
        for _ in range(20):
            self.tick(3500, thermal_throttling=True)
        self.assertEqual(3100, self.policy.current_mhz)
        for _ in range(90):
            self.tick(2000)
        self.assertEqual(4700, self.policy.current_mhz)
        self.policy = TrimPolicy(3500, 3500, 1000, 0, maximum_mhz=4700)
        for elapsed, clock in ((0.1, 3000), (0.2, 2000), (0.3, 1000)):
            self.assertEqual(3500, self.policy.recommend({"timestamp": 1000+elapsed, "cpu_clock_mhz": clock}, elapsed))
        self.assertEqual(3500, self.policy.recommend({"timestamp": 1004.9, "cpu_clock_mhz": 800}, 4.9))
        self.assertEqual(3400, self.policy.recommend({"timestamp": 1005, "cpu_clock_mhz": 700}, 5))

    def test_own_cap_reduction_is_not_counted_as_a_new_drop(self):
        self.tick(3500)
        self.policy.applied(3100, self.second)
        self.assertEqual(3200, self.tick(3100))
        self.assertEqual(0, self.policy.bad_windows)
