"""MSI-only sensor input, class clocks, and honest missing-data reporting."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from optimizer.optimizer_core.cpu_stability import Hardware
from optimizer.optimizer_core.cpu_stability_telemetry import class_clock_mhz, read_afterburner


class MSITelemetryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "HardwareMonitoring.hml"
        self.now = 1790000000
        self.hardware = Hardware("Hybrid", (0, 1), (3500, 4700), {0: [2, 3], 1: [0, 1]})

    def write_log(self, extra_header="", extra_values=""):
        stamp = datetime.fromtimestamp(self.now).strftime("%d-%m-%Y %H:%M:%S")
        self.path.write_text(
            "02,date,CPU temperature,CPU power,CPU usage,CPU clock,CPU1 clock,CPU2 clock,"
            "CPU3 clock,CPU4 clock,Temp limit,Power limit,Framerate" + extra_header + "\n"
            f"80,{stamp},68,33.123,42.5,3100,3100,3000,2200,2400,1,1,N/A" + extra_values + "\n",
            encoding="utf-8",
        )

    def test_realistic_hml_without_effective_clock_or_cpu_throttle(self):
        self.write_log()
        sample, source = read_afterburner(str(self.path), self.now)
        self.assertEqual("MSI Afterburner", source)
        self.assertEqual((68, 33.123, 42.5), tuple(sample[k] for k in
                         ("cpu_temperature_c", "cpu_package_power_w", "cpu_usage_percent")))
        self.assertEqual(3100, class_clock_mhz(sample, self.hardware, 1))
        self.assertEqual(2400, class_clock_mhz(sample, self.hardware, 0))
        for key in ("effective_clock_mhz", "thermal_throttling", "power_limit_throttling", "fps_median"):
            self.assertNotIn(key, sample)

    def test_explicit_cpu_sensors_and_partial_core_data(self):
        self.write_log(",CPU effective clock,CPU thermal throttling,CPU power limit throttling", ",1850,Yes,0")
        sample, _ = read_afterburner(str(self.path), self.now)
        self.assertEqual(1850, sample["effective_clock_mhz"])
        self.assertIs(sample["thermal_throttling"], True)
        self.assertIs(sample["power_limit_throttling"], False)
        del sample["logical_clocks_mhz"]["0"]
        self.assertIsNone(class_clock_mhz(sample, self.hardware, 1))
        self.assertEqual(2400, class_clock_mhz(sample, self.hardware, 0))

    def test_stale_missing_and_json_are_not_replaced_with_other_sources(self):
        self.write_log()
        for path, now in ((str(self.path), self.now + 9), (str(self.path.with_suffix(".json")), self.now),
                          (str(self.path.parent / "missing.hml"), self.now), ("", self.now)):
            sample, source = read_afterburner(path, now)
            self.assertEqual({}, sample)
            self.assertNotEqual("MSI Afterburner", source)

    def test_gui_reads_only_msi_even_when_other_sensors_are_available(self):
        from gui.cpu_stability_frame import CPUStabilityFrame
        self.write_log()
        engine = SimpleNamespace(
            hardware=self.hardware, state_path="state", backup_path="backup", load=lambda _: {},
            backend=SimpleNamespace(active_plan=lambda: "plan", read=lambda *_: 3100),
        )
        frame = SimpleNamespace(engine=engine)
        with patch("gui.cpu_stability_frame.time", return_value=self.now), patch(
            "optimizer.optimizer_core.hwinfo_sensors.read_hwinfo_sensors", side_effect=AssertionError("HWiNFO called")
        ), patch("optimizer.optimizer_core.cpu_sensor_monitor.read_libre_sensors", side_effect=AssertionError("Libre called")):
            result = CPUStabilityFrame._sample(frame, None, str(self.path))
            self.assertEqual(42.5, result[1])
            self.assertEqual((3100, 2400), result[4])
            self.assertEqual("MSI Afterburner", result[6])
            empty = CPUStabilityFrame._sample(frame, None, "")
            self.assertIsNone(empty[1])
            self.assertEqual({}, empty[5])
