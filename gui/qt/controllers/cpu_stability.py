"""CPU Stability controls (Optimizer > CPU Stability), ported from
``gui/cpu_stability_frame.py``. The engine calls are identical; they run on
the dedicated single ``cpu-stability`` worker exactly as before."""

from dataclasses import asdict
from pathlib import Path
from time import time

from PySide6.QtCore import QObject, Property, QTimer, Slot

from optimizer.optimizer_core.cpu_power_windows import SETTINGS
from optimizer.optimizer_core.cpu_stability import Profile
from optimizer.optimizer_core.cpu_stability_telemetry import class_clock_mhz, read_afterburner

from ..base import StateObject, as_bool, plain
from ..models import LogModel

MODES = ("Adaptive Stability", "Maximum Performance", "Custom")
AFFINITIES = ("All Available Cores", "Optimizer Rules", "Auto", "P-Core", "E-Core")
FIELDS = (
    ("p_mhz", "P-Core cap (MHz, 0 = Unlimited)", ""),
    ("e_mhz", "E-Core cap (MHz, 0 = Unlimited)", ""),
    ("p_ceiling", "P-Core verified maximum (MHz)", ""),
    ("e_ceiling", "E-Core verified maximum (MHz)", ""),
    ("min_state", "Minimum Processor State (%)", "100"),
    ("max_state", "Maximum Processor State (%)", "100"),
    ("epp", "Energy Performance Preference (%)", "0"),
)
SAMPLE_INTERVAL_MS = 1500


def sample_stability(engine, previous_plan, sensor_path):
    """Read power plan limits and MSI telemetry (worker thread)."""
    hardware = engine.hardware or engine.refresh()
    plan = None
    limits = {}
    try:
        plan = engine.backend.active_plan()
        if previous_plan is not None and previous_plan != plan:
            hardware = engine.refresh()
        limits = {band: engine.backend.read(plan, SETTINGS["frequency"][band])
                  for band in hardware.classes if band < len(SETTINGS["frequency"])}
    except (OSError, ValueError):
        limits = {}
    telemetry, source = read_afterburner(sensor_path, time())
    clocks = (class_clock_mhz(telemetry, hardware, hardware.classes[-1]),
              class_clock_mhz(telemetry, hardware, hardware.classes[0]) if hardware.hybrid else None)
    return (hardware, telemetry.get("cpu_usage_percent"), plan, limits, clocks, telemetry, source,
            engine.load(engine.state_path), engine.load(engine.backup_path))


def _format_mhz(value):
    return "N/A" if value is None else f"{value} MHz"


class CpuStabilityController(StateObject):
    def __init__(self, app, optimizer_service, optimizer_controller):
        super().__init__(app)
        self.app = app
        self.engine = app.cpu_stability
        self.service = optimizer_service
        self.optimizer = optimizer_controller
        self.future = None
        self.operation = False
        self._done = None
        self._on_error = None
        self.hardware = None
        self.samples = ()
        self.profile_entries = {}
        self.log = LogModel(capacity=100, trim_to=100, parent=self)
        self.mode = MODES[0]
        self.affinity = AFFINITIES[0]
        self.sync = False
        self.inputs = {key: initial for key, _title, initial in FIELDS}
        saved_path = self.engine.load(self.engine.state_path).get("last_telemetry_path", "")
        if not saved_path and Path(r"D:\HardwareMonitoring.hml").is_file():
            saved_path = r"D:\HardwareMonitoring.hml"
        self.sensor_file = saved_path
        self.telemetry_path = saved_path
        self.selected_plan = "Active Power Plan"
        self.profile_name = ""
        self.startup = False
        self.reset_status_key = ("Restore CPU settings across all saved power plans and return game "
                                 "scheduling to Windows.")
        self.reset_status_extra = ""
        self._plans = []
        self._monitor_lines = []
        self._info_lines = []
        self._timer = QTimer(self)
        self._timer.setInterval(SAMPLE_INTERVAL_MS)
        self._timer.timeout.connect(self._tick)
        self._update_form()

    def _get_log(self):
        return self.log

    logModel = Property(QObject, _get_log, constant=True)

    # ---------------------------------------------------- visibility
    def page_shown(self, _first):
        self._sync_timer()

    def ui_active_changed(self, _active):
        self._sync_timer()

    @Slot(bool)
    def setTabVisible(self, visible):
        self._tab_visible = bool(visible)
        self._sync_timer()

    def _sync_timer(self):
        # Samples only while Optimizer > CPU Stability is on screen (the Tk
        # frame used winfo_ismapped() for the same purpose).
        visible = self.app.page_active("optimizer") and getattr(self, "_tab_visible", False)
        if visible and not self._timer.isActive():
            self._timer.start()
            self._tick()
        elif not visible:
            self._timer.stop()

    def shutdown(self):
        self._timer.stop()

    # ------------------------------------------------------- state
    def _publish(self):
        tr = self.app.tr
        custom = self.mode == "Custom"
        hybrid = bool(self.hardware and self.hardware.hybrid)
        known = bool(self.hardware and self.hardware.maxima)
        fields = []
        for key, title, _initial in FIELDS:
            enabled = custom and (hybrid or not key.startswith("e_"))
            if (key.endswith("_ceiling") and known) or (key == "e_mhz" and self.sync):
                enabled = False
            row = {"key": key, "title": tr(title), "value": self.inputs[key], "enabled": enabled and not self._busy(),
                   "slider": key in ("p_mhz", "e_mhz")}
            if row["slider"]:
                maximum = self._number_or(self.inputs[key[0] + "_ceiling"], 0)
                maximum = max(1, min(maximum, 0xFFFFFFFF))
                row["max"] = maximum
                row["slider_value"] = min(self._number_or(self.inputs[key], 0), maximum)
                row["slider_enabled"] = enabled and maximum > 1 and not self._busy()
            fields.append(row)
        reset_text = tr(self.reset_status_key) if self.reset_status_key else ""
        if self.reset_status_extra:
            reset_text = (reset_text + self.reset_status_extra) if reset_text else self.reset_status_extra
        self.update_state(
            modes=[{"key": k, "label": tr(k)} for k in MODES], mode=self.mode,
            affinities=[{"key": k, "label": tr(k)} for k in AFFINITIES], affinity=self.affinity,
            affinity_enabled=custom, sync=self.sync, sync_enabled=custom and hybrid,
            fields=fields, info="\n".join(self._info_lines), monitor="\n".join(self._monitor_lines),
            profiles=list(self.profile_entries), profile_name=self.profile_name,
            plans=[{"key": "Active Power Plan", "label": tr("Active Power Plan")}]
                  + [{"key": p, "label": p} for p in self._plans],
            selected_plan=self.selected_plan, startup=self.startup,
            manage_games=self._game_management_enabled(), reset_status=reset_text,
            busy=self._busy(), sensor_file=self.sensor_file,
        )

    def _busy(self):
        return bool(self.future is not None and self.operation)

    @staticmethod
    def _number_or(text, default):
        try:
            return int(str(text).strip() or "0")
        except ValueError:
            return default

    @staticmethod
    def _number(text):
        return int(str(text).strip() or "0")

    def apply_language(self):
        self._show_hardware()
        self._show_monitor()

    def _update_form(self):
        hybrid = bool(self.hardware and self.hardware.hybrid)
        if self.mode != "Custom":
            self.affinity = AFFINITIES[0]
            self.inputs.update(min_state="100", max_state="100", epp="0")
            target = self.hardware.adaptive_target if self.hardware and self.mode == MODES[0] else 0
            self.inputs["p_mhz"] = "" if target is None else str(target)
            self.inputs["e_mhz"] = str(target) if hybrid and target is not None else ""
        self._publish()

    # ------------------------------------------------------- inputs
    @Slot(str)
    def setMode(self, mode):
        if mode in MODES:
            self.mode = mode
            self._update_form()

    @Slot(str)
    def setAffinity(self, affinity):
        if affinity in AFFINITIES:
            self.affinity = affinity
            self._publish()

    @Slot(bool)
    def setSync(self, enabled):
        self.sync = bool(enabled)
        if self.sync:
            self.inputs["e_mhz"] = self.inputs["p_mhz"]
        self._update_form()

    @Slot(str, "QVariant")
    def setField(self, key, value):
        if key not in self.inputs:
            return
        value = plain(value)
        if isinstance(value, float):
            value = str(round(value))
        self.inputs[key] = "" if value is None else str(value)
        if key == "p_mhz" and self.sync:
            self.inputs["e_mhz"] = self.inputs["p_mhz"]
        self._publish()

    @Slot(str)
    def setSensorFile(self, path):
        self.sensor_file = path or ""
        self._publish()

    @Slot(str)
    def setProfileName(self, name):
        self.profile_name = name or ""
        self._publish()

    @Slot(str)
    def setPlan(self, plan):
        self.selected_plan = plan or "Active Power Plan"
        self._publish()

    @Slot()
    def browseTelemetry(self):
        def chosen(path):
            self.telemetry_path = path
            self.sensor_file = path
            self._publish()

        self.app.pick_file("Select telemetry log", ["MSI Afterburner HML (*.hml)", "CSV (*.csv)"], chosen)

    # ----------------------------------------------------- operations
    def _submit(self, work, done, operation=True, on_error=None):
        if self.future is not None:
            if self.future.done():
                pass  # its callback is already queued
            elif self.operation:
                return False
            else:
                self.future.cancel()
        try:
            future = self.app.cpu_stability_worker.submit(work)
        except RuntimeError:
            return False
        self.future, self._done, self._on_error, self.operation = future, done, on_error, operation
        future.add_done_callback(lambda f: self.app.call_in_ui(lambda: self._finish(f)))
        if operation:
            self._publish()
        return True

    def _finish(self, future):
        if future is not self.future:
            return
        self.future = None
        done, on_error, operation = self._done, self._on_error, self.operation
        try:
            if future.cancelled():
                return
            done(future.result())
        except Exception as error:
            self.engine.logger.warning("CPU Stability: %s", error)
            self._log(str(error))
            if on_error is not None:
                on_error()
        finally:
            if operation:
                self._publish()

    def _log(self, message):
        self.log.append_lines([self.app.tr(message)])

    def _profile(self):
        path = self.sensor_file.strip() or self.telemetry_path.strip()
        if path and Path(path).suffix.lower() not in (".hml", ".csv"):
            raise ValueError(self.app.tr("Select an MSI Afterburner HML log"))
        if self.mode != "Custom":
            return Profile(mode=self.mode, telemetry_path=path)
        return Profile(mode=self.mode, affinity=self.affinity, sync=self.sync, telemetry_path=path,
                       **{key: self._number(value) for key, value in self.inputs.items()})

    def _act(self, action):
        try:
            action()
        except (ValueError, OSError) as error:
            self._log(str(error))

    @Slot(str)
    def loadProfile(self, name):
        entry = self.profile_entries.get(name)
        if not entry:
            return
        if not self.hardware or self.hardware.fingerprint != entry["hardware"]:
            self._log("CPU hardware changed. Recalculate and review the profile.")
            return
        profile = Profile(**entry["profile"])
        self.mode, self.affinity, self.sync = profile.mode, profile.affinity, profile.sync
        self.telemetry_path = self.sensor_file = profile.telemetry_path
        self.profile_name = name
        values = asdict(profile)
        for key in self.inputs:
            self.inputs[key] = str(values[key])
        self._show_hardware()

    @Slot()
    def apply(self):
        if not self.app.ensure_admin("CPU Stability"):
            return

        def run():
            profile = self._profile()
            hardware = self.hardware.fingerprint if self.hardware else None
            plan = self.samples[1] if self.samples else None
            self._submit(lambda: self.engine.apply(profile, hardware, plan), self._log)
        self._act(run)

    @Slot()
    def restore(self):
        if not self.app.ensure_admin("CPU Stability"):
            return
        plan = None if self.selected_plan == "Active Power Plan" else self.selected_plan
        self._submit(lambda: self.engine.restore(plan), self._log)

    @Slot()
    def recalculate(self):
        self._submit(self.engine.refresh, self._recalculated)

    @Slot()
    def saveProfile(self):
        def run():
            name = self.profile_name.strip()
            if not name or name == self.app.tr("Profile name"):
                raise ValueError("Enter a profile name")
            profile = self._profile()
            fingerprint = self.hardware.fingerprint if self.hardware else None
            self._submit(lambda: self.engine.save_profile(name, profile, fingerprint),
                         lambda _: self._log("Profile saved"))
        self._act(run)

    @Slot(bool)
    def setStartup(self, enabled):
        enabled = as_bool(enabled)
        try:
            profile = self._profile() if enabled else None
        except ValueError as error:
            self._log(str(error))
            self._publish()
            return
        fingerprint = self.hardware.fingerprint if self.hardware else None

        def saved(_):
            self.startup = enabled
            self._log("Startup preference saved")

        if not self._submit(lambda: self.engine.set_startup(enabled, profile, fingerprint), saved):
            self._publish()

    def _game_management_enabled(self):
        return self.app.opt_config.getboolean("Settings", "manage_game_cpu", fallback=True)

    @Slot(bool)
    def setGameManagement(self, enabled):
        enabled = as_bool(enabled)

        def finished(pending):
            self.reset_status_key = ("Some settings still need restoring. See the operation log and retry."
                                     if pending else "Game rules enabled." if enabled
                                     else "Windows manages game scheduling.")
            self.reset_status_extra = ""
            self._show_pending(pending)

        if not self._submit(lambda: self.service.set_game_management(enabled), finished):
            self._publish()

    def _show_pending(self, pending):
        if pending:
            self._log(self.app.tr("Processes still pending") + " " + ", ".join(map(str, pending)))

    @Slot()
    def restoreWindowsDefaults(self):
        if not self.app.ensure_admin("CPU Stability"):
            return
        tr = self.app.tr

        def finished(result):
            restored, errors, pending = result
            text = tr("Power plans restored") + f"  {restored}"
            if errors or pending:
                text += "  •  " + tr("Some settings still need restoring. See the operation log and retry.")
            else:
                text += "  •  " + tr("Windows manages game scheduling.")
            self.reset_status_key, self.reset_status_extra = "", text
            self._log(text)
            for error in errors:
                self._log(error)
            self._show_pending(pending)
            self.startup = False

        def failed():
            self.reset_status_key = "Some settings still need restoring. See the operation log and retry."
            self.reset_status_extra = ""

        if self._submit(self.service.restore_windows_defaults, finished, on_error=failed):
            self.reset_status_key, self.reset_status_extra = "Restoring Windows settings…", ""
            self._publish()

    # -------------------------------------------------------- render
    def _recalculated(self, hardware):
        if self.hardware and self.hardware.fingerprint != hardware.fingerprint:
            self.inputs["p_ceiling"] = self.inputs["e_ceiling"] = ""
        self.hardware = hardware
        self._show_hardware()
        self._log("CPU information refreshed")

    def _lines(self, values):
        tr = self.app.tr
        return [f"{tr(label)}  {tr(str(value))}" for label, value in values]

    def _show_hardware(self):
        if self.hardware:
            hardware = self.hardware
            maxima = hardware.maxima
            if maxima:
                self.inputs["p_ceiling"] = str(maxima[-1])
                self.inputs["e_ceiling"] = str(min(maxima[:-1])) if hardware.hybrid else ""
            self._info_lines = self._lines([
                ("CPU Information", hardware.name),
                ("Device type", hardware.platform),
                ("Detected CPU Architecture", "Hybrid" if hardware.hybrid else
                 "Non-Hybrid" if hardware.classes else "Unsupported"),
                ("Detected P-Core Maximum Frequency", _format_mhz(maxima[-1] if maxima else None)),
                ("Detected E-Core Maximum Frequency",
                 _format_mhz(min(maxima[:-1]) if hardware.hybrid and maxima else None)),
                ("Automatically Calculated Target Frequency", _format_mhz(hardware.adaptive_target)),
            ])
        self._update_form()

    def _tick(self):
        if self.future is not None:
            return
        previous_plan = self.samples[1] if self.samples else None
        sensor_path = self.sensor_file.strip() or self.telemetry_path.strip()
        engine = self.engine
        self._submit(lambda: sample_stability(engine, previous_plan, sensor_path), self._render_sample,
                     operation=False)

    def _render_sample(self, result):
        hardware, usage, plan, limits, clocks, telemetry, source, state, backups = result
        if hardware != self.hardware:
            self._recalculated(hardware)
        if self.samples and plan != self.samples[1]:
            self._log("Active power plan changed")
        self.samples = (usage, plan, limits, clocks, telemetry, source)
        self.profile_entries = state.get("profiles", {})
        self._plans = list(backups)
        if self.selected_plan != "Active Power Plan" and self.selected_plan not in self._plans:
            self.selected_plan = "Active Power Plan"
        self.startup = bool(state.get("startup"))
        if not self.telemetry_path and state.get("last_telemetry_path"):
            self.telemetry_path = state["last_telemetry_path"]
        if not self.sensor_file and state.get("last_telemetry_path"):
            self.sensor_file = state["last_telemetry_path"]
        self._show_monitor()

    def _show_monitor(self):
        if not self.samples:
            self._publish()
            return
        tr = self.app.tr
        usage, plan, limits, clocks, telemetry, source = self.samples
        missing = tr("Not provided by MSI log" if telemetry else "Waiting for fresh MSI data")

        def sensor(key, unit):
            value = telemetry.get(key)
            return f"{value:.1f} {unit}" if value is not None else missing

        def flag(key):
            value = telemetry.get(key)
            return missing if value is None else "Yes" if value else "No"

        trim = self.engine.trim_snapshot()
        trim_lines = [
            ("Live Trim Initial Cap", f"{trim['initial_mhz']} MHz" if trim else "N/A"),
            ("Live Trim Current Cap", f"{trim['current_mhz']} MHz" if trim else "N/A"),
            ("Live Trim Minimum", f"{trim['minimum_mhz']} MHz" if trim else "N/A"),
            ("Stable clock windows", f"{trim['good_windows']}/1" if trim else "0/1"),
        ]
        for band, details in trim.get("classes", {}).items():
            trim_lines.append((f"CPU Class {band}",
                               f"{details['current_mhz']} / {details['maximum_mhz']} MHz | "
                               f"{tr('Stable clock windows')} {details['high']}/1 | {tr(details['decision'])}"))
            reference, observed = details.get("reference_mhz"), details.get("observed_mhz")
            if reference is not None and observed is not None:
                trim_lines.append(("Observed / reference clock", f"{observed / 1000:.1f} / {reference / 1000:.1f} GHz"))
            base = details.get("base_cap_mhz")
            if base is not None:
                trim_lines.append(("Base ceiling", f"{base / 1000:.1f} GHz"))
        self._monitor_lines = self._lines(trim_lines + [
            ("CPU Usage", sensor("cpu_usage_percent", "%")),
            ("Live trim status", self.engine.trim_status),
            ("Sensor source", source),
            ("P-Core Clock (MSI maximum thread)", _format_mhz(clocks[0]) if clocks[0] is not None else missing),
            ("E-Core Clock (MSI maximum thread)", _format_mhz(clocks[1]) if clocks[1] is not None else missing),
            ("Effective Clock", sensor("effective_clock_mhz", "MHz")),
            ("CPU Clock", sensor("cpu_clock_mhz", "MHz")),
            ("Median FPS", sensor("fps_median", "FPS")),
            ("P5 FPS", sensor("fps_p5", "FPS")),
            ("CPU Temperature", sensor("cpu_temperature_c", "°C")),
            ("CPU Package Power", sensor("cpu_package_power_w", "W")),
            ("Thermal Throttling", flag("thermal_throttling")),
            ("Power Limit Throttling", flag("power_limit_throttling")),
            ("Active Power Plan", plan or "N/A"),
            ("Windows AC Settings", "Available" if limits else "Unsupported"),
            ("Current AC Frequency Limit", " | ".join(
                f"{tr('Class')} {band}: {_format_mhz(value) if value else tr('Unlimited')}"
                for band, value in limits.items()) or "N/A"),
        ])
        self._publish()
