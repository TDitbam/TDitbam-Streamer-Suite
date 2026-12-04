"""Simulate temporal GHz stability independently of absolute clock and FPS."""
import unittest

from optimizer.optimizer_core.cpu_stability_telemetry import TrimPolicy


class ClockStabilityTests(unittest.TestCase):
    def setUp(self):
        self.policy = TrimPolicy(3500, 3500, 1000, 0, maximum_mhz=4700)
        self.second = 0

    def tick(self, clock, **extra):
        self.second += 2
        sample = {"timestamp": 1000 + self.second, "cpu_clock_mhz": clock, **extra}
        target = self.policy.recommend(sample, self.second)
        if target != self.policy.current_mhz:
            self.policy.applied(target, self.second)
        return target

    def test_steady_clock_walks_cap_to_trial_ceiling_one_step_per_window(self):
        self.assertEqual([3500, 3400, 3400], [self.tick(3200) for _ in range(3)])
        for _ in range(60):
            self.assertEqual(3400, self.tick(3200))

    def test_user_example_and_no_accumulation(self):
        self.assertEqual(3500, self.tick(3400))
        self.assertEqual(3600, self.tick(3400))
        for _ in range(100):
            self.assertEqual(3600, self.tick(3400))
        self.assertEqual((3500, 3600), (self.policy.base_cap_mhz, self.policy.probe_cap_mhz))
        # The ceiling only advances again if the observed clock advances.
        self.assertEqual(3700, self.tick(3500))
        self.assertEqual(3700, self.tick(3500))

    def test_varying_clock_revokes_trial_headroom(self):
        self.tick(3400)
        self.tick(3400)
        self.assertEqual(3500, self.tick(3200))
        self.assertEqual("CPU clock varying", self.policy.decision)
        self.assertEqual(0, self.policy.good_windows)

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
        # 1 s cooldown: a second sample inside the same second cannot change the cap.
        self.policy.recommend({"timestamp": 1000 + self.second + 0.5, "cpu_clock_mhz": 3000}, self.second + 0.5)
        self.assertEqual(3500, self.policy.current_mhz)

    def test_ignores_digits_below_one_tenth_ghz(self):
        for clock in (3100.1, 3199.9, 3155.5):
            self.tick(clock)
            self.assertEqual(3100, self.policy.observed_mhz)
        self.assertEqual(3300, self.policy.current_mhz)
        self.assertEqual(3100, self.policy.reference_mhz)

    def test_first_drop_reduces_immediately_then_stable_level_recovers(self):
        self.tick(3200)
        self.tick(3200)
        self.assertEqual(3300, self.tick(2800))
        self.assertEqual("CPU clock dropped", self.policy.decision)
        self.assertEqual(0, self.policy.good_windows)
        self.assertEqual([3200, 3100, 3100, 3100], [self.tick(2800) for _ in range(4)])

    def test_small_jitter_is_stable_but_wider_jitter_does_not_increase(self):
        self.assertEqual([3500, 3400, 3300], [self.tick(c) for c in (3000, 3050, 2980)])
        self.policy.reset_observation()
        caps = [self.tick(clock) for clock in (3000, 3250) * 12]
        self.assertTrue(all(b <= a for a, b in zip(caps, caps[1:])))
        self.assertEqual(3100, caps[-1])
        self.assertEqual(0, self.policy.good_windows)
        self.assertLessEqual(len(self.policy.clock_history), 3)

    def test_clock_rise_is_not_a_drop_and_fps_has_no_influence(self):
        self.tick(1500, fps_median=200, fps_p5=1, frametime_variance_ms2=999)
        self.assertEqual(3400, self.tick(3000, fps_median=1, fps_p5=1))
        self.assertEqual(0, self.policy.bad_windows)
        for _ in range(4):
            cap = self.tick(3000, fps_median=1, fps_p5=1, spike_ratio=1)
        self.assertEqual(3200, cap)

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
        self.assertEqual(3100, self.policy.current_mhz)
        for _ in range(90):
            self.tick(4700)
        self.assertEqual(4700, self.policy.current_mhz)
        self.policy = TrimPolicy(3500, 3500, 1000, 0, maximum_mhz=4700)
        for elapsed, clock in ((0.1, 3000), (0.2, 2000), (0.3, 1000)):
            self.assertEqual(3500, self.policy.recommend({"timestamp": 1000+elapsed, "cpu_clock_mhz": clock}, elapsed))
        self.assertEqual(3400, self.policy.recommend({"timestamp": 1001, "cpu_clock_mhz": 800}, 1))

    def test_own_cap_reduction_is_not_counted_as_a_new_drop(self):
        self.tick(3500)
        self.policy.applied(3100, self.second)
        self.assertEqual(3200, self.tick(3100))
        self.assertEqual(0, self.policy.bad_windows)
