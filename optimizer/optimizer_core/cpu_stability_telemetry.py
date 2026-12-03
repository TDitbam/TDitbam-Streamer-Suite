"""Validate external telemetry windows and choose bounded 100 MHz adjustments."""

import json
import math
import csv
from dataclasses import dataclass
from pathlib import Path


SAMPLE_MAX_AGE = 8
TRIM_COOLDOWN = 1
BAD_WINDOWS = 3
GOOD_WINDOWS = 12
FREQUENCY_STEP = 100
OPTIONAL_METRICS = {
    "effective_clock_mhz": (0, 20_000),
    "cpu_temperature_c": (-50, 150),
    "cpu_package_power_w": (0, 2_000),
}


def _read_sample(path, now):
    """Read one fresh producer-written window."""
    if not Path(path).is_absolute():
        return None
    try:
        with Path(path).open("rb") as stream:
            payload = stream.read(8193)
        if len(payload) > 8192:
            return None
        sample = json.loads(payload)
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(sample, dict):
        return None
    timestamp = sample.get("timestamp")
    if type(timestamp) not in (float, int) or not now - SAMPLE_MAX_AGE <= timestamp <= now:
        return None
    return sample


SENSOR_FLAGS = ("thermal_throttling", "power_limit_throttling")


def read_telemetry(path, now):
    """Missing or stale control metrics cannot drive a trim."""
    sample = _read_sample(path, now)
    if sample is None:
        return None
    for key in (*SENSOR_FLAGS, "cpu_bound"):
        if type(sample.get(key)) is not bool:
            return None
    for key in ("spike_ratio", "frametime_variance_ms2"):
        value = sample.get(key)
        if type(value) not in (float, int) or not 0 <= value < math.inf:
            return None
    if sample["spike_ratio"] > 1:
        return None
    for key in OPTIONAL_METRICS:
        if not _valid_metric(key, sample.get(key)):
            sample.pop(key, None)
    return sample


def read_rtss_frametime(path, now):
    """Convert an RTSS CSV frametime log into the safe Live Trim sample shape."""
    if not path or not Path(path).is_absolute():
        return None
    try:
        with Path(path).open("r", encoding="utf-8-sig", errors="replace", newline="") as stream:
            rows = list(csv.reader(stream))
        header = next((row for row in rows if row and row[0].strip() == "02"), None)
        if not header:
            return None
        try:
            frame_index = next(i for i, name in enumerate(header) if name.strip().casefold() == "frametime")
        except StopIteration:
            return None
        try:
            fps_index = next(i for i, name in enumerate(header) if name.strip().casefold() == "framerate")
        except StopIteration:
            fps_index = None
        values = []
        fps_values = []
        latest = None
        # Use only the newest samples so old loading spikes in a growing HML
        # cannot keep the current game marked unstable.
        for row in rows[-60:]:
            if not row or row[0].strip() != "80" or len(row) <= frame_index:
                continue
            try:
                value = float(row[frame_index].strip())
                if value <= 0 and fps_index is not None and len(row) > fps_index:
                    fps = float(row[fps_index].strip())
                    if fps > 0:
                        value = 1000.0 / fps
            except (TypeError, ValueError):
                continue
            if 0 < value < 2000:
                values.append(value)
                latest = row
            if fps_index is not None and len(row) > fps_index:
                try:
                    fps_value = float(row[fps_index].strip())
                    if fps_value > 0:
                        fps_values.append(fps_value)
                except ValueError:
                    pass
        # HML is sampled about once per second; five rows is enough to start
        # monitoring while TrimPolicy still requires repeated windows to act.
        if len(values) < 5:
            return None
        ordered = sorted(values)
        middle = ordered[len(ordered) // 2]
        p95 = ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))]
        variance = sum((value - middle) ** 2 for value in values) / len(values)
        try:
            sample_timestamp = Path(path).stat().st_mtime
        except OSError:
            sample_timestamp = now
        sample = {"timestamp": sample_timestamp, "thermal_throttling": False, "power_limit_throttling": False,
                "cpu_bound": True, "spike_ratio": sum(value > middle * 2 for value in values) / len(values),
                "frametime_variance_ms2": variance,
                "frametime_median_ms": middle,
                "frametime_p95_ms": p95}
        if fps_values:
            fps_ordered = sorted(fps_values)
            sample["fps_median"] = fps_ordered[len(fps_ordered) // 2]
            sample["fps_p5"] = fps_ordered[max(0, int(len(fps_ordered) * 0.05))]
        if latest:
            for label, key, minimum, maximum in (("CPU temperature", "cpu_temperature_c", -50, 150),
                                                 ("CPU power", "cpu_package_power_w", 0, 2000),
                                                 ("CPU clock", "effective_clock_mhz", 0, 20000)):
                try:
                    index = next(i for i, name in enumerate(header) if name.strip().casefold() == label.casefold())
                    number = float(latest[index].strip())
                    if minimum <= number <= maximum:
                        sample[key] = number
                except (StopIteration, IndexError, ValueError):
                    pass
        return sample
    except OSError:
        return None


def _valid_metric(key, value):
    minimum, maximum = OPTIONAL_METRICS[key]
    return type(value) in (float, int) and minimum <= value <= maximum


def read_sensor_window(path, now):
    """Display available sensors without requiring signals used by Live Trim."""
    sample = _read_sample(path, now)
    if sample is None:
        return {}
    metrics = {key: sample[key] for key in OPTIONAL_METRICS if _valid_metric(key, sample.get(key))}
    metrics.update({key: sample[key] for key in SENSOR_FLAGS if type(sample.get(key)) is bool})
    return metrics


@dataclass
class TrimPolicy:
    initial_mhz: int
    current_mhz: int
    started_at: float
    last_changed: float
    last_sample: float = 0
    bad_windows: int = 0
    good_windows: int = 0
    minimum_mhz: int = 3100

    def recommend(self, sample, elapsed):
        if sample is None:
            self.bad_windows = self.good_windows = 0
            return self.current_mhz
        timestamp = sample["timestamp"]
        if timestamp <= max(self.last_sample, self.started_at):
            return self.current_mhz
        if timestamp - self.last_sample > SAMPLE_MAX_AGE:
            self.bad_windows = self.good_windows = 0
        self.last_sample = timestamp
        throttling = sample["thermal_throttling"] or sample["power_limit_throttling"]
        spikes = sample["spike_ratio"]
        variance = sample["frametime_variance_ms2"]
        fps_median = sample.get("fps_median")
        fps_p5 = sample.get("fps_p5")
        fps_ratio = (fps_p5 / fps_median) if fps_median and fps_p5 else None
        if fps_ratio is None:
            # Legacy JSON compatibility; HML uses FPS as the primary signal.
            median_ms = sample.get("frametime_median_ms", 0) or 0
            p95_ms = sample.get("frametime_p95_ms", 0) or 0
            relative_jitter = (p95_ms / median_ms) if median_ms else None
            unstable = throttling or (sample["cpu_bound"] and (
                (spikes >= 0.05 or relative_jitter >= 1.80) if relative_jitter is not None
                else (spikes >= 0.05 or variance >= 9.0)))
            stable = not throttling and ((spikes <= 0.05 and relative_jitter <= 1.60)
                                         if relative_jitter is not None
                                         else (spikes <= 0.01 and variance <= 4.0))
        else:
            unstable = throttling or fps_ratio <= 0.85
            stable = not throttling and fps_ratio >= 0.95
        self.bad_windows = self.bad_windows + 1 if unstable else 0
        self.good_windows = self.good_windows + 1 if stable else 0
        if elapsed - self.last_changed < TRIM_COOLDOWN:
            return self.current_mhz
        floor = max(self.minimum_mhz, self.initial_mhz - 300)
        if self.bad_windows >= BAD_WINDOWS:
            return max(floor, self.current_mhz - FREQUENCY_STEP)
        if self.good_windows >= GOOD_WINDOWS:
            return min(self.initial_mhz, self.current_mhz + FREQUENCY_STEP)
        return self.current_mhz

    def applied(self, target, elapsed):
        self.current_mhz = target
        self.last_changed = elapsed
        self.bad_windows = self.good_windows = 0
