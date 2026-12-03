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


from .cpu_stability_telemetry import SAMPLE_MAX_AGE, TrimPolicy, read_telemetry, read_rtss_frametime
from .live_trim_collector import LiveTrimCollector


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
    telemetry_path: str = ""

    def settings(self, hardware):
        if self.telemetry_path and not Path(self.telemetry_path).is_absolute():
            raise ValueError("Enter an absolute telemetry file path")
        if not hardware.classes or not set(hardware.classes) <= {0, 1, 2}:
            raise ValueError("Unsupported")
        maximum = hardware.maxima[-1] if hardware.maxima else self.p_ceiling
        efficient_max = min(hardware.maxima[:-1]) if hardware.hybrid and hardware.maxima else self.e_ceiling
        if self.mode == "Adaptive Stability":
            p = e = hardware.adaptive_target
            if p is None:
                raise ValueError("Turbo maximum unavailable. Use Custom with verified limits.")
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
    def __init__(self, directory, logger, backend=None, detector=detect_cpu):
        directory = Path(directory)
        self.state_path = directory / "cpu-stability.json"
        self.backup_path = directory / "cpu-stability-backup.json"
        self.logger = logger
        self.backend = backend if backend is not None else WindowsPower()
        self.detector = detector
        self.lock = RLock()
        self.hardware = None
        self._affinity = None
        self._trim = None
        self._telemetry = None
        self._collector = None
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
                return self.apply(Profile(**entry["profile"]), entry["hardware"], entry["plan"])
        return None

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
            policy = self._trim[-2]
            return {
                "initial_mhz": policy.initial_mhz,
                "current_mhz": policy.current_mhz,
                "minimum_mhz": policy.minimum_mhz,
                "bad_windows": policy.bad_windows,
                "good_windows": policy.good_windows,
                "last_changed": policy.last_changed,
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
            plan, expected, frequency_keys, path, policy, trim_scope = self._trim
            try:
                if self.backend.active_plan() != plan:
                    self._stop_trim("Live trim stopped: power plan changed")
                    return
                if not self.backend.on_ac():
                    self._telemetry = None
                    self.trim_status = "Live trim paused: AC power unavailable"
                    policy.bad_windows = policy.good_windows = 0
                    return
                now = time() if now is None else now
                elapsed = monotonic() if elapsed is None else elapsed
                if self._collector is None and not path:
                    self._telemetry = None
                    self.trim_status = "Live trim paused: PresentMon unavailable"
                    return
                sample = (self._collector.sample() if self._collector is not None
                          else (read_rtss_frametime(path, now) if path.lower().endswith((".csv", ".hml"))
                                else read_telemetry(path, now)))
                self._telemetry = sample if sample and sample["timestamp"] > policy.started_at else None
                self.trim_status = ("Live trim is monitoring" if sample
                                    else "Live trim paused: waiting for fresh telemetry")
                target = policy.recommend(sample, elapsed)
                if target == policy.current_mhz:
                    return
                if self._read(plan, expected) != expected:
                    self._stop_trim("Live trim stopped: AC settings changed externally")
                    return
                selected_key = None
                if trim_scope == "Auto":
                    selected_key = frequency_keys[-1] if sample and sample.get("cpu_bound") else frequency_keys[0]
                elif trim_scope == "P-Core":
                    selected_key = frequency_keys[-1]
                elif trim_scope == "E-Core":
                    selected_key = frequency_keys[0]
                values = dict(expected)
                if selected_key is not None:
                    values[selected_key] = target
                else:
                    values.update(dict.fromkeys(frequency_keys, target))
                original = dict(expected)
                self._save_baseline(plan, original, values)
                self._transaction(plan, values, original, plan)
                expected.update(values)
                policy.applied(target, elapsed)
                self.logger.info("Adaptive live trim: %d MHz (%s)", target, plan)
            except (OSError, ValueError, RuntimeError) as error:
                self._stop_trim("Live trim stopped: power update failed")
                self.logger.warning("Adaptive live trim failed: %s", error)

    def _stop_trim(self, reason="Live trim is off"):
        self._trim = None
        if self._collector is not None:
            self._collector.stop()
            self._collector = None
        self._telemetry = None
        self.trim_status = reason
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
            path = profile.telemetry_path if profile.mode in ("Adaptive Stability", "Custom") else ""
            self._save_baseline(plan, original, values)
            changed = self._transaction(plan, values, original, plan)
            if profile.mode in ("Adaptive Stability", "Custom") and path:
                frequency_keys = tuple(SETTINGS["frequency"][band] for band in hardware.classes)
                initial = values[frequency_keys[0]]
                if initial < 3100:
                    raise ValueError("Live Trim requires a Custom frequency cap of at least 3100 MHz")
                policy = TrimPolicy(initial, initial, time(), monotonic(), minimum_mhz=3100)
                self._telemetry = None
                trim_scope = profile.affinity if profile.mode == "Custom" else "Both"
                self._trim = plan, values, frequency_keys, path, policy, trim_scope
                if path:
                    self.trim_status = "Live trim paused: waiting for fresh telemetry"
                else:
                    self._collector = LiveTrimCollector(
                        LiveTrimCollector.game_process_id(),
                        LiveTrimCollector.game_process_name(),
                    )
                    if self._collector.start():
                        self.trim_status = "Live trim is monitoring"
                    else:
                        self._collector = None
                        self.trim_status = "Live trim paused: PresentMon unavailable"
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
            state["last_telemetry_path"] = profile.telemetry_path
            if isinstance(state.get("startup"), dict) and isinstance(state["startup"].get("profile"), dict):
                state["startup"]["profile"]["telemetry_path"] = profile.telemetry_path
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
