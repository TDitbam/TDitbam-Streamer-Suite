"""Profile calculation and recoverable, plan-scoped AC transactions."""

import ctypes
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from threading import RLock
from time import monotonic, time
from uuid import UUID

from .cpu_power_windows import KNOWN_SETTINGS, SETTINGS, WindowsPower, detect_cpu


from .cpu_stability_telemetry import SAMPLE_MAX_AGE, TrimPolicy, class_clock_mhz, power_is_short
from .windows_cpu_sensors import WindowsCpuSensors


PLATFORM_MULTIPLIERS = {"Desktop": 95, "Laptop": 90, "Unknown": 90}


def calculate_target_frequency(reference_mhz, multiplier=100):
    if type(reference_mhz) is not int or reference_mhz < 500:
        raise ValueError("Invalid CPU maximum frequency")
    if type(multiplier) is not int or not 1 <= multiplier <= 100:
        raise ValueError("Invalid stability multiplier")
    return reference_mhz * multiplier // 10_000 * 100


@dataclass
class Hardware:
    name: str
    classes: tuple
    maxima: tuple
    cores: dict
    platform: str = "Unknown"

    @property
    def fingerprint(self):
        return [self.name, [[band, sorted(self.cores[band])] for band in self.classes]]

    @property
    def hybrid(self):
        return len(self.classes) > 1

    @property
    def adaptive_target(self):
        if not self.maxima or len(self.maxima) != len(self.classes):
            return None
        multiplier = PLATFORM_MULTIPLIERS.get(self.platform, PLATFORM_MULTIPLIERS["Unknown"])
        target = calculate_target_frequency(min(self.maxima), multiplier)
        return target if target >= 500 else None


@dataclass(frozen=True)
class Profile:
    mode: str = "Adaptive Stability"
    p_mhz: int = 0
    e_mhz: int = 0
    min_state: int = 100
    max_state: int = 100
    epp: int = 0
    affinity: str = "All Available Cores"
    sync: bool = False
    p_ceiling: int = 0
    e_ceiling: int = 0
    live_trim: bool = False
    trim_p_mhz: int = 0  # Adaptive: Live Trim never goes above this on the fastest cores; 0 = their maximum

    @classmethod
    def from_saved(cls, values):
        """Until 3.13.0 Live Trim was on when an MSI Afterburner log was chosen."""
        values = dict(values)
        had_log = bool(values.pop("telemetry_path", ""))
        values.setdefault("live_trim", had_log)
        return cls(**values)

    def settings(self, hardware):
        if not hardware.classes or not set(hardware.classes) <= {0, 1, 2}:
            raise ValueError("Unsupported")
        maximum = hardware.maxima[-1] if hardware.maxima else self.p_ceiling
        efficient_max = min(hardware.maxima[:-1]) if hardware.hybrid and hardware.maxima else self.e_ceiling
        if self.mode == "Adaptive Stability":
            p = e = hardware.adaptive_target
            if p is None:
                raise ValueError("Turbo maximum unavailable. Use Custom with verified limits.")
            if self.live_trim and self.trim_p_mhz:
                if type(self.trim_p_mhz) is not int or not 3100 <= self.trim_p_mhz <= maximum:
                    raise ValueError("The Live Trim P-Core ceiling must be between 3100 MHz and the verified maximum")
                p = min(p, self.trim_p_mhz // 100 * 100)
        elif self.mode == "Maximum Performance":
            p = e = 0
        elif self.mode == "Custom":
            p = self.p_mhz
            e = p if self.sync else self.e_mhz
        else:
            raise ValueError("Invalid profile")
        for target, ceiling in [(p, maximum)] + ([(e, efficient_max)] if hardware.hybrid else []):
            if type(target) is not int or not 0 <= target <= 0xffffffff:
                raise ValueError("Invalid frequency")
            if target and not 0 < target <= ceiling:
                raise ValueError("Frequency exceeds the verified maximum or the maximum is unavailable")
        low, high, epp = (self.min_state, self.max_state, self.epp) if self.mode == "Custom" else (100, 100, 0)
        if any(type(value) is not int for value in (low, high, epp)) or not (
            0 <= low <= high <= 100 and 0 <= epp <= 100
        ):
            raise ValueError("Invalid processor state or EPP")
        values = {}
        for band in hardware.classes:
            frequency = p if band == hardware.classes[-1] else e
            for name, value in zip(SETTINGS, (frequency, low, high, epp)):
                values[SETTINGS[name][band]] = value
        return values


class StabilityEngine:
    def __init__(self, directory, logger, backend=None, detector=detect_cpu, sensors=None):
        directory = Path(directory)
        self.state_path = directory / "cpu-stability.json"
        self.backup_path = directory / "cpu-stability-backup.json"
        self.logger = logger
        self.backend = backend if backend is not None else WindowsPower()
        self.detector = detector
        self.sensors = sensors if sensors is not None else WindowsCpuSensors(logger)
        self.lock = RLock()
        self.realtime_path = directory / "live_trim_realtime.json"
        self._last_realtime_write = float("-inf")
        self.hardware = None
        self._affinity = None
        self._trim = None
        self._telemetry = None
        self.trim_status = "Live trim is off"

    @staticmethod
    def load(path):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}

    @staticmethod
    def save(path, data):
        temporary = path.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)

    def refresh(self):
        self.hardware = self.detector()
        return self.hardware

    def _validate_hardware(self, expected):
        hardware = self.refresh()
        if expected is not None and hardware.fingerprint != expected:
            raise ValueError("CPU hardware changed. Recalculate and review the profile.")
        return hardware

    @staticmethod
    def saved_live_trim(state):
        """The last applied Live Trim switch; before 3.14.0 a chosen MSI log meant on."""
        return bool(state.get("last_live_trim", state.get("last_telemetry_path")))

    def save_profile(self, name, profile, expected_hardware=None):
        with self.lock:
            hardware = self._validate_hardware(expected_hardware)
            profile.settings(hardware)
            state = self.load(self.state_path)
            state.setdefault("profiles", {})[name] = {
                "profile": asdict(profile), "hardware": hardware.fingerprint,
            }
            self.save(self.state_path, state)

    def set_startup(self, enabled, profile=None, expected_hardware=None):
        with self.lock:
            state = self.load(self.state_path)
            if enabled:
                hardware = self._validate_hardware(expected_hardware)
                profile.settings(hardware)
                state["startup"] = {"profile": asdict(profile), "hardware": hardware.fingerprint,
                                    "plan": self.backend.active_plan()}
            else:
                state.pop("startup", None)
            self.save(self.state_path, state)

    def apply_startup(self):
        with self.lock:
            entry = self.load(self.state_path).get("startup")
            if entry:
                return self.apply(Profile.from_saved(entry["profile"]), entry["hardware"], entry["plan"])
        return None

    def switch_plan(self, plan):
        """Make ``plan`` the active one; Live Trim of another plan rests. True if it changed."""
        with self.lock:
            if self.backend.active_plan() == plan:
                return False
            self.backend.activate(plan)
            if self._trim and self._trim[0] != plan:
                self._stop_trim("Live trim paused: power plan for the game")
            return True

    def resume_startup(self):
        """Apply the startup profile again after ``switch_plan`` came back to its plan."""
        with self.lock:
            entry = self.load(self.state_path).get("startup")
            if entry and not self.trim_active and entry["plan"] == self.backend.active_plan():
                self.apply_startup()

    def _read(self, plan, keys):
        return {setting: self.backend.read(plan, setting) for setting in keys}

    def _check_plan(self, expected):
        if self.backend.active_plan() != expected:
            raise RuntimeError("Active power plan changed")

    @staticmethod
    def _ordered(values, original):
        # Raise a class's maximum before raising its minimum beyond the old maximum.
        raise_first = {
            maximum for minimum, maximum in zip(SETTINGS["min_state"], SETTINGS["max_state"])
            if minimum in values and maximum in original and values[minimum] > original[maximum]
        }
        lower_last = {
            maximum for minimum, maximum in zip(SETTINGS["min_state"], SETTINGS["max_state"])
            if maximum in values and minimum in original and values[maximum] < original[minimum]
        }
        return sorted(values, key=lambda setting: (setting not in raise_first, setting in lower_last))

    def _transaction(self, plan, values, original, active):
        touched = {}
        try:
            for setting in self._ordered(values, original):
                if values[setting] == original[setting]:
                    continue
                self._check_plan(active)
                if self.backend.read(plan, setting) != original[setting]:
                    raise RuntimeError("Power settings changed externally")
                self.backend.write(plan, setting, values[setting])
                touched[setting] = original[setting]
                self.logger.info("AC %s %s = %d", plan, setting, values[setting])
            self._check_plan(active)
            if touched and plan == active:
                self.backend.activate(plan)
            self._check_plan(active)
            if self._read(plan, values) != values:
                raise RuntimeError("Power setting readback mismatch")
        except Exception as error:
            if touched:
                self.logger.warning("Rolling back AC settings for %s: %s", plan, error)
                failures = []
                for setting in reversed(touched):
                    try:
                        self.backend.write(plan, setting, touched[setting])
                    except OSError as rollback_error:
                        failures.append(str(rollback_error))
                try:
                    if self.backend.active_plan() == plan:
                        self.backend.activate(plan)
                    if self._read(plan, touched) != touched:
                        failures.append("Rollback readback mismatch")
                except OSError as rollback_error:
                    failures.append(str(rollback_error))
                if failures:
                    raise RuntimeError(f"{error}. Rollback incomplete: {' | '.join(failures)}") from error
            raise
        return bool(touched)

    def _save_baseline(self, plan, original, values):
        if original == values:
            return
        backups = self.load(self.backup_path)
        baseline = backups.setdefault(plan, {})
        previous = baseline.copy()
        for setting, value in original.items():
            if value != values[setting]:
                baseline.setdefault(setting, value)
        if baseline != previous:
            self.save(self.backup_path, backups)

    @property
    def trim_active(self):
        return self._trim is not None

    def trim_snapshot(self):
        """Return safe display data for the current adaptive trim state."""
        with self.lock:
            if not self._trim:
                return {}
            policy = self._display_policy
            return {
                "initial_mhz": policy.initial_mhz,
                "current_mhz": policy.current_mhz,
                "minimum_mhz": policy.minimum_mhz,
                "decision": policy.decision,
                "last_changed": policy.last_changed,
                "classes": {
                    str(SETTINGS["frequency"].index(key)): {
                        "current_mhz": item.current_mhz,
                        "maximum_mhz": item.maximum_mhz or item.initial_mhz,
                        "observed_mhz": item.observed_mhz,
                        "decision": item.decision,
                    } for key, item in self._trim[-2].items()
                },
            }

    def telemetry(self):
        sample = self._telemetry
        if sample and 0 <= time() - sample["timestamp"] <= SAMPLE_MAX_AGE:
            return sample
        return {}

    def update_trim(self, now=None, elapsed=None):
        with self.lock:
            if self._trim is None:
                return
            plan, expected, frequency_keys, policies, trim_scope = self._trim
            try:
                if self.backend.active_plan() != plan:
                    self._stop_trim("Live trim stopped: power plan changed")
                    return
                if not self.backend.on_ac():
                    self._telemetry = None
                    self.trim_status = "Live trim paused: AC power unavailable"
                    for policy in policies.values():
                        policy.reset_observation()
                    return
                now = time() if now is None else now
                elapsed = monotonic() if elapsed is None else elapsed
                sample = self.sensors.sample(now)
                fresh_sample = None
                if sample and sample["timestamp"] > self._display_policy.started_at and 0 <= now - sample["timestamp"] <= SAMPLE_MAX_AGE:
                    clock = sample.get("cpu_clock_mhz")
                    if isinstance(sample.get("logical_clocks_mhz"), dict) or (type(clock) in (int, float) and 0 < clock <= 20000):
                        fresh_sample = sample
                self._telemetry = fresh_sample
                monitoring = False
                power_short = None
                if fresh_sample and self.hardware.maxima:
                    top = self.hardware.classes[-1]
                    top_key = SETTINGS["frequency"][top]
                    # A cap the user chose is no sign of missing power.
                    allowed = policies[top_key].maximum_mhz if top_key in policies else expected[top_key]
                    power_short = power_is_short(class_clock_mhz(fresh_sample, self.hardware, top),
                                                 min(allowed or self.hardware.maxima[-1], self.hardware.maxima[-1]),
                                                 fresh_sample.get("cpu_usage_percent"))
                # Never feed stale data into the policy: it must not count windows.
                keys = frequency_keys
                values = {}
                for key, policy in policies.items():
                    if key not in keys:
                        policy.reset_observation()
                        continue
                    self._display_policy = policy
                    group_sample = dict(fresh_sample) if fresh_sample else None
                    if group_sample is not None:
                        group_sample["power_short"] = power_short
                    if group_sample is not None and self.hardware.hybrid:
                        band = SETTINGS["frequency"].index(key)
                        group_sample["cpu_clock_mhz"] = class_clock_mhz(group_sample, self.hardware, band)
                    if group_sample is not None:
                        clock = group_sample.get("cpu_clock_mhz")
                        monitoring |= type(clock) in (int, float) and 0 < clock <= 20000
                    target = policy.recommend(group_sample, elapsed)
                    if target != policy.current_mhz:
                        values[key] = target
                self.trim_status = ("Live trim is monitoring" if monitoring
                                    else "Live trim paused: waiting for fresh CPU clock")
                if not values:
                    return
                if self._read(plan, expected) != expected:
                    self._stop_trim("Live trim stopped: AC settings changed externally")
                    return
                original = {key: expected[key] for key in values}
                self._save_baseline(plan, original, values)
                self._transaction(plan, values, original, plan)
                expected.update(values)
                for key, target in values.items():
                    policies[key].applied(target, elapsed)
                    self.logger.info("Live trim class %d: %d MHz (%s)", SETTINGS["frequency"].index(key), target, plan)
            except (OSError, ValueError, RuntimeError) as error:
                self._stop_trim("Live trim stopped: power update failed")
                self.logger.warning("Adaptive live trim failed: %s", error)
            finally:
                self._record_realtime()

    def _record_realtime(self):
        """Replace one bounded snapshot per second, including unavailable data."""
        tick = monotonic()
        if tick - self._last_realtime_write < 1:
            return
        self._last_realtime_write = tick
        payload = {
            "recorded_at": time(),
            "status": self.trim_status,
            "telemetry": self.telemetry(),
            "classes": {},
        }
        if self._trim:
            policies = self._trim[-2]
            for key, policy in policies.items():
                payload["classes"][str(SETTINGS["frequency"].index(key))] = {
                    "initial_mhz": policy.initial_mhz,
                    "current_mhz": policy.current_mhz,
                    "minimum_mhz": policy.minimum_mhz,
                    "observed_mhz": policy.observed_mhz,
                    "decision": policy.decision,
                }
        temporary = self.realtime_path.with_suffix(".tmp")
        try:
            with temporary.open("w", encoding="utf-8") as stream:
                json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
            os.replace(temporary, self.realtime_path)
        except (OSError, ValueError):
            # A diagnostic write must not interrupt CPU policy execution.
            pass

    def _stop_trim(self, reason="Live trim is off"):
        self._trim = None
        self._telemetry = None
        self.trim_status = reason
        self._last_realtime_write = float("-inf")
        self._record_realtime()
        self.logger.info("%s", reason)

    def apply(self, profile, expected_hardware=None, expected_plan=None):
        with self.lock:
            self.backend.require_admin()
            hardware = self._validate_hardware(expected_hardware)
            if profile.affinity not in ("All Available Cores", "Optimizer Rules", "Auto", "P-Core", "E-Core"):
                raise ValueError("Invalid affinity")
            mode = profile.affinity if profile.mode == "Custom" and profile.affinity != "Auto" else "All Available Cores"
            if mode == "E-Core" and not hardware.hybrid:
                raise ValueError("E-Core affinity requires a hybrid CPU")
            plan = self.backend.active_plan()
            if expected_plan is not None and plan != expected_plan:
                raise RuntimeError("Active power plan changed")
            values = profile.settings(hardware)
            try:
                original = self._read(plan, values)
            except OSError as error:
                raise ValueError(f"Unsupported: {error}") from error
            live_trim = profile.live_trim and profile.mode in ("Adaptive Stability", "Custom")
            frequency_keys = tuple(SETTINGS["frequency"][band] for band in hardware.classes)
            if profile.mode == "Custom" and profile.affinity == "P-Core":
                frequency_keys = frequency_keys[-1:]
            elif profile.mode == "Custom" and profile.affinity == "E-Core":
                frequency_keys = frequency_keys[:-1]
            if live_trim and profile.mode == "Custom" and any(values[key] < 3100 for key in frequency_keys):
                raise ValueError("Live Trim requires Custom frequency caps of at least 3100 MHz")
            self._save_baseline(plan, original, values)
            changed = self._transaction(plan, values, original, plan)
            if live_trim:
                started, elapsed = time(), monotonic()
                policies = {key: TrimPolicy(values[key], values[key], started, elapsed,
                                            minimum_mhz=min(3100, values[key]),
                                            fastest=key == SETTINGS["frequency"][hardware.classes[-1]])
                            for key in frequency_keys}
                for band, maximum in zip(hardware.classes, hardware.maxima or ()):
                    key = SETTINGS["frequency"][band]
                    if key not in policies:
                        continue
                    if profile.mode == "Custom":  # the caps typed there are the highest ones
                        policies[key].maximum_mhz = values[key]
                    elif profile.trim_p_mhz and band == hardware.classes[-1]:
                        policies[key].maximum_mhz = profile.trim_p_mhz // 100 * 100
                    else:
                        policies[key].maximum_mhz = max(values[key], maximum // 100 * 100)
                self._display_policy = policies[frequency_keys[-1]]
                self._telemetry = None
                trim_scope = profile.affinity if profile.mode == "Custom" else "Both"
                self._trim = plan, values, frequency_keys, policies, trim_scope
                self.trim_status = "Live trim paused: waiting for fresh CPU clock"
            else:
                self._stop_trim()
            cores = tuple(sorted(
                cpu for band in hardware.classes for cpu in hardware.cores[band]
                if mode == "All Available Cores"
                or (mode == "P-Core" and band == hardware.classes[-1])
                or (mode == "E-Core" and band != hardware.classes[-1])
            ))
            # psutil's Windows affinity mask only addresses the first group.
            mask_width = ctypes.sizeof(ctypes.c_size_t) * 8
            single_group = all(cpu < mask_width for group in hardware.cores.values() for cpu in group)
            self._affinity = (plan, cores) if cores and single_group else None
            if cores and not single_group:
                self.logger.info("Affinity uses Optimizer Rules on this processor topology")
            result = "Settings applied and verified" if changed else "Power settings already match"
            state = self.load(self.state_path)
            state.pop("last_telemetry_path", None)
            state["last_live_trim"] = profile.live_trim
            state["last_trim_p_mhz"] = profile.trim_p_mhz
            if isinstance(state.get("startup"), dict) and isinstance(state["startup"].get("profile"), dict):
                state["startup"]["profile"].pop("telemetry_path", None)
                state["startup"]["profile"]["live_trim"] = profile.live_trim
                state["startup"]["profile"]["trim_p_mhz"] = profile.trim_p_mhz
            self.save(self.state_path, state)
            self.logger.info("%s (%s)", result, plan)
            return result

    def restore(self, plan=None):
        with self.lock:
            self.backend.require_admin()
            active = self.backend.active_plan()
            plan = str(UUID(plan)) if plan else active
            if self._trim and self._trim[0] == plan:
                self._stop_trim()
            state = self.load(self.state_path)
            if state.get("startup", {}).get("plan") == plan:
                del state["startup"]
                self.save(self.state_path, state)
            backups = self.load(self.backup_path)
            if plan not in backups:
                if self._affinity and self._affinity[0] == plan:
                    self._affinity = None
                return "No saved AC settings for this plan"
            original = backups[plan]
            if not isinstance(original, dict) or not original.keys() <= KNOWN_SETTINGS or any(
                type(value) is not int or not 0 <= value <= 0xffffffff for value in original.values()
            ):
                raise ValueError("Invalid power settings backup")
            # Read companion state limits to determine a valid write order.
            keys = set(original)
            for minimum, maximum in zip(SETTINGS["min_state"], SETTINGS["max_state"]):
                if minimum in keys or maximum in keys:
                    keys.update((minimum, maximum))
            current = self._read(plan, keys)
            restored = current | original
            for minimum, maximum in zip(SETTINGS["min_state"], SETTINGS["max_state"]):
                if minimum in restored and restored[minimum] > restored[maximum]:
                    raise RuntimeError("Power settings changed externally")
            self._transaction(plan, original, current, active)
            if self._affinity and self._affinity[0] == plan:
                self._affinity = None
            del backups[plan]
            self.save(self.backup_path, backups)
            self.logger.info("Original AC settings restored (%s)", plan)
            return "Original AC settings restored"

    def restore_all(self):
        """Undo this application's recorded AC overrides in every affected plan."""
        with self.lock:
            self.backend.require_admin()
            self._stop_trim()
            self._affinity = None
            state = self.load(self.state_path)
            if "startup" in state:
                del state["startup"]
                self.save(self.state_path, state)
            backups = self.load(self.backup_path)
            if not isinstance(backups, dict):
                raise ValueError("Invalid power settings backup")
            restored = 0
            errors = []
            for plan in backups:
                try:
                    if str(UUID(plan)) != plan:
                        raise ValueError("Invalid power settings backup")
                    self.restore(plan)
                    restored += 1
                except (OSError, ValueError, RuntimeError) as error:
                    errors.append(f"{plan} ({error})")
            return restored, errors

    def affinity(self):
        override = self._affinity
        if override:
            try:
                if self.backend.active_plan() == override[0]:
                    return override[1]
            except (ValueError, OSError):
                pass
        return None
