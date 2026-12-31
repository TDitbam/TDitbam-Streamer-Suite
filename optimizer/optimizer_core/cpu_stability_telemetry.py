"""Validate CPU clock samples and choose bounded 100 MHz adjustments."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median


SAMPLE_MAX_AGE = 8
TRIM_COOLDOWN = 5
GOOD_WINDOWS = 1
FREQUENCY_STEP = 100
CLOCK_DROP_RATIO = 0.10
CLOCK_STABLE_RANGE = 0.05
CLOCK_HISTORY_SIZE = 3
OPTIONAL_METRICS = {
    "cpu_usage_percent": (0, 100),
    "cpu_clock_mhz": (0, 20_000),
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


def class_clock_mhz(sample, hardware, band):
    """Use the fastest observed thread only when every thread in the class is present."""
    logical = sample.get("logical_clocks_mhz", {})
    if not isinstance(logical, dict):
        logical = {}
    clocks = [logical.get(str(cpu)) for cpu in hardware.cores[band]]
    # A thread that slept through the whole window reports 0.
    if clocks and all(_valid_metric("cpu_clock_mhz", value) for value in clocks) and max(clocks) > 0:
        return max(clocks)
    clock = sample.get("cpu_clock_mhz")
    if not hardware.hybrid and _valid_metric("cpu_clock_mhz", clock) and clock > 0:
        return clock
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
    maximum_mhz: int = 0
    clock_history: list = field(default_factory=list)
    reference_mhz: float | None = None
    observed_mhz: float | None = None
    base_cap_mhz: int | None = None
    decision: str = "Waiting for CPU clock"

    def reset_observation(self):
        self.bad_windows = self.good_windows = 0
        self.clock_history.clear()
        self.reference_mhz = self.observed_mhz = None
        self.base_cap_mhz = None
        self.decision = "Waiting for CPU clock"

    def recommend(self, sample, elapsed):
        if sample is None:
            self.reset_observation()
            return self.current_mhz
        timestamp = sample["timestamp"]
        if timestamp <= max(self.last_sample, self.started_at):
            return self.current_mhz
        if timestamp - self.last_sample > SAMPLE_MAX_AGE:
            self.reset_observation()
        self.last_sample = timestamp
        throttling = any(sample.get(key) is True for key in SENSOR_FLAGS)
        clock = sample.get("cpu_clock_mhz")
        valid_clock = _valid_metric("cpu_clock_mhz", clock) and clock > 0
        # Compare tenths of GHz only: 3199 MHz and 3100 MHz both mean 3.1 GHz.
        # Keep integer MHz internally for the Windows power API.
        if valid_clock:
            clock = int(clock) // 100 * 100
            valid_clock = clock > 0
        if not valid_clock and not throttling:
            self.reset_observation()
            return self.current_mhz
        self.observed_mhz = clock if valid_clock else None
        maximum = self.maximum_mhz or self.initial_mhz
        def bounded(value):
            return min(maximum, max(self.minimum_mhz, value))
        self.base_cap_mhz = bounded(clock + FREQUENCY_STEP) if valid_clock else None
        self.reference_mhz = int(median(self.clock_history)) // 100 * 100 if self.clock_history else None
        dropped = (valid_clock and self.reference_mhz is not None
                   and clock <= self.reference_mhz * (1 - CLOCK_DROP_RATIO))
        unstable = throttling or dropped
        if unstable:
            self.bad_windows, self.good_windows = 1, 0
            self.decision = "CPU throttling" if throttling else "CPU clock dropped"
            # Learn the new level rather than repeatedly penalizing the same drop.
            self.clock_history = [clock] if valid_clock else []
        else:
            self.clock_history = [*self.clock_history, clock][-CLOCK_HISTORY_SIZE:]
            spread = max(self.clock_history) - min(self.clock_history)
            stable = self.reference_mhz is not None and spread <= median(self.clock_history) * CLOCK_STABLE_RANGE
            self.bad_windows = 0
            self.good_windows = min(GOOD_WINDOWS, self.good_windows + 1) if stable else 0
            self.decision = "CPU clock stable" if stable else "CPU clock varying"
        if elapsed - self.last_changed < TRIM_COOLDOWN:
            return self.current_mhz
        if unstable:
            return bounded(self.current_mhz - FREQUENCY_STEP)
        if self.reference_mhz is None:
            # The first clock only seeds the reference; comparison starts next window.
            return self.current_mhz
        # Every stable window raises the cap one 100 MHz step, up to the maximum.
        if self.good_windows >= GOOD_WINDOWS:
            return bounded(self.current_mhz + FREQUENCY_STEP)
        # A varying clock never raises the cap; it steps it down toward the
        # base ceiling (observed clock + 100 MHz).
        if self.base_cap_mhz < self.current_mhz:
            return bounded(self.current_mhz - FREQUENCY_STEP)
        return self.current_mhz

    def applied(self, target, elapsed):
        # A cap reduction itself can lower clock; do not interpret that as a new dip.
        self.clock_history = [min(clock, target) for clock in self.clock_history]
        self.current_mhz = target
        self.last_changed = elapsed
        self.bad_windows = self.good_windows = 0
