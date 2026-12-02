import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from optimizer.optimizer_core.cpu_sensor_monitor import parse_libre_sensors, read_libre_sensors
from optimizer.optimizer_core.cpu_stability_telemetry import read_sensor_window, read_telemetry


def sensor(sensor_id, label, raw=None, value=None):
    return {"SensorId": sensor_id, "Text": label, "RawValue": raw, "Value": value}


class CpuSensorMonitorTests(unittest.TestCase):
    def test_reads_only_matching_package_sensor_types(self):
        tree = {"Children": [
            {"Children": [
                sensor("/intelgpu/0/temperature/0", "CPU Package", 91),
                sensor("/intelcpu/1/temperature/0", "CPU Package", 88),
                sensor("/intelcpu/0/temperature/1", "CPU Package", 57),
                sensor("/intelcpu/0/power/0", "CPU Package", "19,3 W"),
                sensor("/intelcpu/0/clock/0", "Core Average", 4100),
                sensor("/intelcpu/0/clock/1", "Average Effective Clock", value="2.1 GHz"),
            ]},
        ]}
        self.assertEqual(
            {"cpu_temperature_c": 57, "cpu_package_power_w": 19.3, "effective_clock_mhz": 2100},
            parse_libre_sensors(tree),
        )

    def test_keeps_unknown_sensors_missing_and_rejects_invalid_values(self):
        tree = {"Children": [
            sensor("/amdcpu/0/temperature/3", "Core (Tctl/Tdie)", 47),
            sensor("/amdcpu/0/temperature/4", "Core (Tdie)", value="45.0 °C"),
            sensor("/amdcpu/0/clock/0", "Core Average", 9000),
            sensor("/amdcpu/0/power/0", "CPU Package", float("inf")),
            sensor("/amdcpu/0/power/1", "Package", value="4 °C"),
            sensor("/amdcpu/0/power/2", "CPU Package Power", True),
        ]}
        self.assertEqual({"cpu_temperature_c": 45.0}, parse_libre_sensors(tree))

    def test_reads_fixed_loopback_path_and_closes_connection(self):
        response = MagicMock(status=200)
        response.__enter__.return_value = response
        response.read.return_value = json.dumps(
            sensor("/intelcpu/0/temperature/0", "CPU Package", 52)
        ).encode()
        with patch("optimizer.optimizer_core.cpu_sensor_monitor.HTTPConnection") as connect:
            connect.return_value.getresponse.return_value = response
            self.assertEqual(
                ({"cpu_temperature_c": 52}, "LibreHardwareMonitor"), read_libre_sensors()
            )
            connect.assert_called_once_with("127.0.0.1", 8085, timeout=0.35)
            connect.return_value.request.assert_called_once_with("GET", "/data.json")
            connect.return_value.close.assert_called_once()

    def test_redirect_is_not_followed(self):
        response = MagicMock(status=302)
        response.__enter__.return_value = response
        with patch("optimizer.optimizer_core.cpu_sensor_monitor.HTTPConnection") as connect:
            connect.return_value.getresponse.return_value = response
            self.assertEqual(({}, "LibreHardwareMonitor unavailable"), read_libre_sensors())
            connect.return_value.request.assert_called_once()
            response.read.assert_not_called()

    def test_sensor_only_json_does_not_enable_trim_and_expires(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sensor.json"
            path.write_text(json.dumps({
                "timestamp": 1000, "cpu_temperature_c": 52.5,
                "cpu_package_power_w": True, "thermal_throttling": False,
            }))
            self.assertEqual(
                {"cpu_temperature_c": 52.5, "thermal_throttling": False},
                read_sensor_window(path, 1001),
            )
            self.assertIsNone(read_telemetry(path, 1001))
            self.assertEqual({}, read_sensor_window(path, 1009))


if __name__ == "__main__":
    unittest.main()
