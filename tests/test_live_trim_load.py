"""Isolated load tests for the in-memory Live Trim collector.

Run with: python -m unittest tests.test_live_trim_load -v
"""

import unittest
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from optimizer.optimizer_core.live_trim_collector import LiveTrimCollector


class LiveTrimLoadTests(unittest.TestCase):
    def test_ring_buffer_stays_bounded_under_sustained_frames(self):
        collector = LiveTrimCollector()
        with patch(
            "optimizer.optimizer_core.live_trim_collector.read_hwinfo_sensors",
            return_value={},
        ):
            for batch in range(200):
                with collector.lock:
                    collector.samples.extend(16.6 if batch % 10 else 80.0 for _ in range(60))
                sample = collector.sample()
                self.assertIsNotNone(sample)
        self.assertLessEqual(len(collector.samples), 2400)

    def test_sample_reports_spikes_without_disk_telemetry(self):
        collector = LiveTrimCollector()
        with collector.lock:
            collector.samples.extend([16.6] * 59 + [80.0])
        with patch(
            "optimizer.optimizer_core.live_trim_collector.read_hwinfo_sensors",
            return_value={},
        ):
            sample = collector.sample()
        self.assertGreater(sample["spike_ratio"], 0)
        self.assertIn("frametime_variance_ms2", sample)

    def test_missing_presentmon_fails_without_child_process(self):
        collector = LiveTrimCollector(process_name="BlackDesert64.exe")
        with patch.object(collector, "find_presentmon", return_value=None):
            self.assertFalse(collector.start())
        self.assertIsNone(collector.process)

    def test_debug_json_is_throttled_to_interval(self):
        collector = LiveTrimCollector(debug_interval=60)
        collector._last_debug_write = 0
        with patch("optimizer.optimizer_core.live_trim_collector.tempfile.gettempdir", return_value=tempfile.gettempdir()):
            with patch(
                "optimizer.optimizer_core.live_trim_collector.read_hwinfo_sensors",
                return_value={},
            ), patch("optimizer.optimizer_core.live_trim_collector.time.time", side_effect=[100, 101]):
                with collector.lock:
                    collector.samples.extend([16.6] * 30)
                collector.sample()
                with collector.lock:
                    collector.samples.extend([16.6] * 30)
                collector.sample()
            debug_path = Path(collector.debug_path)
            self.assertTrue(debug_path.exists())
            payload = json.loads(debug_path.read_text(encoding="utf-8"))
            self.assertIn("timestamp", payload)
            debug_path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
