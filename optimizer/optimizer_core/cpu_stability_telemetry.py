"""Validate external telemetry windows and choose bounded 100 MHz adjustments."""

import json
import math
from dataclasses import dataclass
from pathlib import Path


SAMPLE_MAX_AGE = 8
TRIM_COOLDOWN = 30
BAD_WINDOWS = 3
GOOD_WINDOWS = 12
FREQUENCY_STEP = 100
OPTIONAL_METRICS = {
    "effective_clock_mhz": (0, 20_000),
    "cpu_temperature_c": (-50, 150),
    "cpu_package_power_w": (0, 2_000),
}


def read_telemetry(path, now):
    """Read one producer-written window. Missing and stale metrics cannot drive a trim."""
    try:
        with Path(path).open("rb") as stream:
            payload = stream.read(8193)
        if len(payload) > 8192:
            return None
        sample = json.loads(payload)
    except (OSError, ValueError):
        return None
    if not isinstance(sample, dict):
        return None
    timestamp = sample.get("timestamp")
    if type(timestamp) not in (float, int) or not now - SAMPLE_MAX_AGE <= timestamp <= now:
        return None
    for key in ("thermal_throttling", "power_limit_throttling", "cpu_bound"):
        if type(sample.get(key)) is not bool:
            return None
    for key in ("spike_ratio", "frametime_variance_ms2"):
        value = sample.get(key)
        if type(value) not in (float, int) or not 0 <= value < math.inf:
            return None
    if sample["spike_ratio"] > 1:
        return None
    for key, (minimum, maximum) in OPTIONAL_METRICS.items():
        value = sample.get(key)
        if type(value) not in (float, int) or not minimum <= value <= maximum:
            sample.pop(key, None)
    return sample


@dataclass
class TrimPolicy:
    initial_mhz: int
    current_mhz: int
    started_at: float
    last_changed: float
    last_sample: float = 0
    bad_windows: int = 0
    good_windows: int = 0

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
        unstable = throttling or (sample["cpu_bound"] and (spikes >= 0.05 or variance >= 9.0))
        stable = not throttling and spikes <= 0.01 and variance <= 4.0
        self.bad_windows = self.bad_windows + 1 if unstable else 0
        self.good_windows = self.good_windows + 1 if stable else 0
        if elapsed - self.last_changed < TRIM_COOLDOWN:
            return self.current_mhz
        floor = max(500, self.initial_mhz - 300)
        if self.bad_windows >= BAD_WINDOWS:
            return max(floor, self.current_mhz - FREQUENCY_STEP)
        if self.good_windows >= GOOD_WINDOWS:
            return min(self.initial_mhz, self.current_mhz + FREQUENCY_STEP)
        return self.current_mhz

    def applied(self, target, elapsed):
        self.current_mhz = target
        self.last_changed = elapsed
        self.bad_windows = self.good_windows = 0
