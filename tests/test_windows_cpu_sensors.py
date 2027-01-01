"""CPU clocks from Windows' counters: conversion, averaging windows and the page that shows them."""
import logging
import os
import time
import unittest
from types import SimpleNamespace

from optimizer.optimizer_core.cpu_stability import Hardware
from optimizer.optimizer_core.cpu_stability_telemetry import class_clock_mhz
from optimizer.optimizer_core.windows_cpu_sensors import WindowsCpuSensors, build_sample

HYBRID = Hardware("Hybrid", (0, 1), (3500, 4700), {0: [2, 3], 1: [0, 1]})
VALUES = {
    "performance": {"0,0": 160.0, "0,1": 0.0, "0,2": 100.0, "0,3": 120.0, "0,_Total": 95.0, "_Total": 95.0},
    "frequency": {"0,0": 2500.0, "0,1": 2500.0, "0,2": 2500.0, "0,3": 2500.0, "0,_Total": 2500.0, "_Total": 2500.0},
    "usage": {"0,0": 155.0, "_Total": 104.0},
    "power": {"RAPL_Package0_PKG": 24500.0, "RAPL_Package0_PP0": 14000.0, "_Total": 0.0},
}


class FakeQuery:
    def __init__(self, error=None):
        self.collections, self.error, self.values = 0, error, VALUES

    def collect(self):
        self.collections += 1
        if self.error:
            raise self.error
        return self.values


class SampleTests(unittest.TestCase):
    def test_counters_become_clocks_usage_and_power(self):
        sample = build_sample(VALUES, 1000)
        self.assertEqual({"0": 4000, "1": 0, "2": 2500, "3": 3000}, sample["logical_clocks_mhz"])
        self.assertEqual((4000, 100, 24.5), tuple(sample[key] for key in
                         ("cpu_clock_mhz", "cpu_usage_percent", "cpu_package_power_w")))
        self.assertNotIn("cpu_temperature_c", sample)  # Windows' thermal zone is not the CPU's
        # A sleeping thread (0) does not hide the class; a missing one does.
        self.assertEqual((4000, 3000), (class_clock_mhz(sample, HYBRID, 1), class_clock_mhz(sample, HYBRID, 0)))
        del sample["logical_clocks_mhz"]["1"]
        self.assertIsNone(class_clock_mhz(sample, HYBRID, 1))

    def test_second_processor_group_and_missing_counters(self):
        values = {"performance": {"1,3": 100.0}, "frequency": {"1,3": 3000.0}}
        self.assertEqual({"timestamp": 5, "logical_clocks_mhz": {"67": 3000}, "cpu_clock_mhz": 3000},
                         build_sample(values, 5))
        self.assertIsNone(build_sample({}, 5))

    def test_page_and_live_trim_share_a_sample_and_a_pause_starts_over(self):
        query = FakeQuery()
        sensors = WindowsCpuSensors(logging.getLogger("t"), lambda: query)
        self.assertIsNone(sensors.sample(1000))  # nothing to average yet
        first = sensors.sample(1002)
        self.assertEqual(1002, first["timestamp"])
        self.assertIs(first, sensors.sample(1002.5))
        self.assertEqual(2, query.collections)
        self.assertIsNone(sensors.sample(1100))  # the average would cover 98 s
        self.assertEqual(1101.5, sensors.sample(1101.5)["timestamp"])

    def test_unavailable_counters_warn_once(self):
        opened = []

        def missing():
            opened.append(1)
            raise OSError("no counters")
        sensors = WindowsCpuSensors(logging.getLogger("t"), missing)
        with self.assertLogs("t", "WARNING") as logs:
            self.assertIsNone(sensors.sample(1000))
            self.assertIsNone(sensors.sample(1010))
        self.assertEqual((1, 1), (len(logs.output), len(opened)))

    def test_one_bad_read_keeps_the_last_sample_and_reading_goes_on(self):
        query = FakeQuery()
        sensors = WindowsCpuSensors(logging.getLogger("t"), lambda: query)
        sensors.sample(1000)
        good = sensors.sample(1002)
        query.values = {}
        self.assertIs(good, sensors.sample(1004))
        query.error = OSError("busy")
        with self.assertLogs("t", "WARNING") as logs:
            self.assertIs(good, sensors.sample(1006))
            self.assertIsNone(sensors.sample(1011))  # too old by now
        self.assertEqual(1, len(logs.output))
        query.error, query.values = None, VALUES
        self.assertEqual(1012, sensors.sample(1012)["timestamp"])

    @unittest.skipUnless(os.name == "nt", "Windows counters")
    def test_real_windows_counters(self):
        sensors = WindowsCpuSensors(logging.getLogger("t"))
        sensors.sample(time.time())
        time.sleep(1.1)
        sample = sensors.sample(time.time())
        self.assertGreaterEqual(len(sample["logical_clocks_mhz"]), min(os.cpu_count(), 2))
        self.assertTrue(200 < sample["cpu_clock_mhz"] < 10000, sample)
        self.assertTrue(0 <= sample["cpu_usage_percent"] <= 100)


class PageTests(unittest.TestCase):
    def test_both_interfaces_show_the_windows_sample(self):
        from gui.cpu_stability_frame import CPUStabilityFrame
        from gui.qt.controllers.cpu_stability import sample_stability
        sample = build_sample(VALUES, 1000)
        for latest, clocks in ((sample, (4000, 3000)), (None, (None, None))):
            engine = SimpleNamespace(
                hardware=HYBRID, state_path="state", backup_path="backup", load=lambda _: {},
                backend=SimpleNamespace(active_plan=lambda: "plan", read=lambda *_: 3100),
                sensors=SimpleNamespace(sample=lambda _now, latest=latest: latest))
            for result in (sample_stability(engine, None),
                           CPUStabilityFrame._sample(SimpleNamespace(engine=engine), None)):
                self.assertEqual((clocks, latest or {}), (result[4], result[5]))


if __name__ == "__main__":
    unittest.main()
