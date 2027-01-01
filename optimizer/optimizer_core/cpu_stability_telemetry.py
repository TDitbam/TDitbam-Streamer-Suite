"""Validate CPU clock samples and choose bounded 100 MHz adjustments."""

import json
from dataclasses import dataclass
from pathlib import Path


SAMPLE_MAX_AGE = 8
TRIM_COOLDOWN = 5
FREQUENCY_STEP = 100
# The fastest cores run below this part of their maximum while the PC works: power is short.
POWER_SHORT_CLOCK = 0.90
BUSY_USAGE, IDLE_USAGE = 20, 15  # percent of the whole CPU; between them nothing changes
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


def power_is_short(top_clock, top_maximum, usage):
    """True: the fastest cores lack power. False: they do not. None: cannot tell, keep the caps."""
    if not top_maximum or not top_clock or not _valid_metric("cpu_usage_percent", usage):
        return None
    if usage < IDLE_USAGE or top_clock >= top_maximum * POWER_SHORT_CLOCK:
        return False
    return True if usage >= BUSY_USAGE else None


@dataclass
class TrimPolicy:
    """The cap of one core class.

    Measured on a power-limited laptop: a low cap on the fastest cores only costs frames,
    while a lower cap on the others leaves them more power. So the fastest class gets its
    maximum (or the ceiling the user chose) and the others step down to the minimum while power is short."""
    initial_mhz: int
    current_mhz: int
    started_at: float
    last_changed: float
    last_sample: float = 0
    minimum_mhz: int = 3100
    maximum_mhz: int = 0
    fastest: bool = True
    observed_mhz: float | None = None
    decision: str = "Waiting for CPU clock"

    def reset_observation(self):
        self.observed_mhz = None
        self.decision = "Waiting for CPU clock"

    def recommend(self, sample, elapsed):
        if sample is None:
            self.reset_observation()
            return self.current_mhz
        timestamp = sample["timestamp"]
        if timestamp <= max(self.last_sample, self.started_at):
            return self.current_mhz
        self.last_sample = timestamp
        clock = sample.get("cpu_clock_mhz")
        if not _valid_metric("cpu_clock_mhz", clock) or clock <= 0:
            self.reset_observation()
            return self.current_mhz
        self.observed_mhz = clock
        maximum = self.maximum_mhz or self.initial_mhz
        if self.fastest:
            self.decision = "Highest cap for the fastest cores"
            return maximum
        short = sample.get("power_short")
        self.decision = ("Lowered: the fastest cores need the power" if short
                         else "Enough power" if short is False else "Holding")
        if short is None or elapsed - self.last_changed < TRIM_COOLDOWN:
            return self.current_mhz
        step = -FREQUENCY_STEP if short else FREQUENCY_STEP
        return min(maximum, max(self.minimum_mhz, self.current_mhz + step))

    def applied(self, target, elapsed):
        self.current_mhz = target
        self.last_changed = elapsed
