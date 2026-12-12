"""CPU Stability controls inside the Optimizer tab."""

from dataclasses import asdict
from pathlib import Path
from time import time
from tkinter import filedialog

import customtkinter as ctk

from optimizer.optimizer_core.cpu_stability import Profile
from optimizer.optimizer_core.cpu_power_windows import SETTINGS
from optimizer.optimizer_core.cpu_stability_telemetry import read_afterburner, class_clock_mhz

from .ui_theme import section_heading


MODES = ("Adaptive Stability", "Maximum Performance", "Custom")
AFFINITIES = ("All Available Cores", "Optimizer Rules", "Auto", "P-Core", "E-Core")


class CPUStabilityFrame(ctk.CTkScrollableFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.engine = app.cpu_stability
        self.future = None
        self.hardware = None
        self.profile_entries = {}
        self.samples = []
        self.grid_columnconfigure(1, weight=1)
        self._build()
        self._timer = self.after(250, self._tick)

    def _build(self):
        tr = self.app.tr
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=3, sticky="ew", padx=8, pady=8)
        section_heading(header, self.app, "CPU Stability Engine",
                        "AC frequency capping. Actual clocks remain dynamic.")
        self.info = ctk.CTkLabel(self, justify="left", anchor="w")
        self.info.grid(row=1, column=0, columnspan=3, sticky="ew", padx=8)

        self.mode = ctk.CTkOptionMenu(self, values=[tr(key) for key in MODES],
                                      command=lambda _: self._update_form())
        self.mode.grid(row=2, column=0, sticky="ew", padx=8, pady=6)
        self.affinity = ctk.CTkOptionMenu(self, values=[tr(key) for key in AFFINITIES])
        self.affinity.grid(row=2, column=1, sticky="ew", padx=8)
        self.sync = ctk.BooleanVar(value=False)
        self.sync_widget = ctk.CTkSwitch(self, text=tr("Synchronize P-Core and E-Core"),
                                         variable=self.sync, command=self._update_form)
        self.sync_widget.grid(row=2, column=2, sticky="w", padx=8)

        self.inputs = {}
        self.sliders = {}
        for row, (key, title, initial) in enumerate((
            ("p_mhz", "P-Core cap (MHz, 0 = Unlimited)", ""),
            ("e_mhz", "E-Core cap (MHz, 0 = Unlimited)", ""),
            ("p_ceiling", "P-Core verified maximum (MHz)", ""),
            ("e_ceiling", "E-Core verified maximum (MHz)", ""),
            ("min_state", "Minimum Processor State (%)", 100),
            ("max_state", "Maximum Processor State (%)", 100),
            ("epp", "Energy Performance Preference (%)", 0),
        ), start=3):
            ctk.CTkLabel(self, text=tr(title)).grid(row=row, column=0, sticky="w", padx=8)
            value = ctk.StringVar(value=str(initial))
            entry = ctk.CTkEntry(self, textvariable=value, width=100)
            entry.grid(row=row, column=1, sticky="w", padx=8, pady=2)
            self.inputs[key] = (value, entry)
            if key in ("p_mhz", "e_mhz"):
                slider = ctk.CTkSlider(self, from_=0, to=1, command=lambda n, v=value: v.set(str(round(n))))
                slider.grid(row=row, column=2, sticky="ew", padx=8)
                self.sliders[key] = slider
            value.trace_add("write", lambda *_, field=key: self._field_changed(field))

        self.saved = ctk.CTkComboBox(self, values=[], command=self._load_profile)
        self.saved.set(tr("Profile name"))
        self.saved.grid(row=10, column=0, sticky="ew", padx=8, pady=6)
        self.plan_list = ctk.CTkOptionMenu(self, values=[tr("Active Power Plan")])
        self.plan_list.grid(row=10, column=1, columnspan=2, sticky="ew", padx=8)
        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.grid(row=11, column=0, columnspan=3, sticky="w", padx=8, pady=6)
        self.buttons = []
        for title, action in (
            ("Recalculate Frequency", self._recalculate),
            ("Apply Settings", self._apply),
            ("Restore Settings", self._restore),
            ("Save Profile", self._save_profile),
        ):
            button = ctk.CTkButton(buttons, text=tr(title), command=action, width=95)
            button.pack(side="left", padx=(0, 6))
            self.buttons.append(button)

        reset_row = ctk.CTkFrame(self, fg_color="transparent")
        reset_row.grid(row=12, column=0, columnspan=3, sticky="ew", padx=8, pady=(2, 8))
        self.restore_all_button = ctk.CTkButton(
            reset_row, text=tr("Restore Windows defaults"), command=self._restore_windows_defaults,
        )
        self.restore_all_button.pack(side="left")
        self.manage_games = ctk.BooleanVar(value=self._game_management_enabled())
        self.manage_games_switch = ctk.CTkSwitch(
            reset_row, variable=self.manage_games, text=tr("Apply game core and priority rules"),
            command=self._set_game_management,
        )
        self.manage_games_switch.pack(side="left", padx=12)
        self.buttons.extend((self.restore_all_button, self.manage_games_switch))
        self.reset_status = ctk.CTkLabel(self, anchor="w", justify="left",
            text=tr("Restore CPU settings across all saved power plans and return game scheduling to Windows."))
        self.reset_status.grid(row=13, column=0, columnspan=3, sticky="w", padx=8)

        self.startup = ctk.BooleanVar(value=False)
        self.startup_switch = ctk.CTkSwitch(self, variable=self.startup, command=self._set_startup,
                                            text=tr("Auto Apply on Startup"))
        self.startup_switch.grid(row=14, column=0, columnspan=3, sticky="w", padx=8)
        saved_path = self.engine.load(self.engine.state_path).get("last_telemetry_path", "")
        if not saved_path and Path(r"D:\HardwareMonitoring.hml").is_file():
            saved_path = r"D:\HardwareMonitoring.hml"
        self.telemetry_path = ctk.StringVar(value=saved_path)
        self.sensor_file = ctk.StringVar(value=saved_path)
        ctk.CTkLabel(self, text=tr("MSI Afterburner log (.hml)")).grid(row=16, column=0, sticky="w", padx=8)
        self.sensor_entry = ctk.CTkEntry(
            self, textvariable=self.sensor_file,
            placeholder_text=tr("Select an MSI Afterburner HML log"),
        )
        self.sensor_entry.grid(row=16, column=1, sticky="ew", padx=8, pady=4)
        self.telemetry_browse = ctk.CTkButton(
            self, text=tr("Browse"), width=90, command=self._browse_telemetry,
        )
        self.telemetry_browse.grid(row=16, column=2, sticky="e", padx=8, pady=4)
        self.monitor = ctk.CTkLabel(self, justify="left", anchor="w")
        self.monitor.grid(row=17, column=0, columnspan=3, sticky="ew", padx=8)
        ctk.CTkLabel(self, text=tr("Operation Log")).grid(row=18, column=0, sticky="w", padx=8)
        self.log = ctk.CTkTextbox(self, height=90, state="disabled", wrap="word")
        self.log.grid(row=19, column=0, columnspan=3, sticky="ew", padx=8)
        self._update_form()

    def _browse_telemetry(self):
        path = filedialog.askopenfilename(
            title=self.app.tr("Select telemetry log"),
            filetypes=(
                ("MSI Afterburner HML", "*.hml"),
                ("CSV", "*.csv"),
            ),
        )
        if path:
            self.telemetry_path.set(path)
            self.sensor_file.set(path)

    @staticmethod
    def _number(value):
        return int(value.get().strip() or "0")

    def _field_changed(self, field):
        if field == "p_mhz" and self.sync.get():
            self.inputs["e_mhz"][0].set(self.inputs["p_mhz"][0].get())
        if field in self.sliders:
            try:
                self.sliders[field].set(self._number(self.inputs[field][0]))
            except ValueError:
                pass
        elif field.endswith("_ceiling"):
            self._update_sliders()

    def _update_sliders(self):
        for field, slider in self.sliders.items():
            ceiling = self.inputs[field[0] + "_ceiling"][0]
            try:
                maximum = max(1, min(self._number(ceiling), 0xffffffff))
            except ValueError:
                maximum = 1
            entry = self.inputs[field][1]
            slider.configure(to=maximum, state=entry.cget("state") if maximum > 1 else "disabled")
            self._field_changed(field)

    def _update_form(self):
        tr = self.app.tr
        mode = self.mode.get()
        custom = mode == tr("Custom")
        hybrid = bool(self.hardware and self.hardware.hybrid)
        known = bool(self.hardware and self.hardware.maxima)
        if not custom:
            self.affinity.set(tr(AFFINITIES[0]))
            for field, value in (("min_state", 100), ("max_state", 100), ("epp", 0)):
                self.inputs[field][0].set(str(value))
            target = self.hardware.adaptive_target if self.hardware and mode == tr(MODES[0]) else 0
            self.inputs["p_mhz"][0].set("" if target is None else str(target))
            self.inputs["e_mhz"][0].set(str(target) if hybrid and target is not None else "")
        for field, (_, entry) in self.inputs.items():
            enabled = custom and (hybrid or not field.startswith("e_"))
            if (field.endswith("_ceiling") and known) or (field == "e_mhz" and self.sync.get()):
                enabled = False
            entry.configure(state="normal" if enabled else "disabled")
        self.affinity.configure(state="normal" if custom else "disabled")
        self.sync_widget.configure(state="normal" if custom and hybrid else "disabled")
        self.sensor_entry.configure(state="normal")
        self._update_sliders()

    def _profile(self):
        path = self.sensor_file.get().strip() or self.telemetry_path.get().strip()
        if path and Path(path).suffix.lower() not in (".hml", ".csv"):
            raise ValueError(self.app.tr("Select an MSI Afterburner HML log"))
        mode = next(key for key in MODES if self.mode.get() == self.app.tr(key))
        if mode != "Custom":
            # Keep the selected MSI log independent of the frequency mode.
            # This prevents the field from being silently cleared on restart.
            path = self.sensor_file.get().strip() or self.telemetry_path.get().strip()
            return Profile(mode=mode, telemetry_path=path)
        affinity = next(key for key in AFFINITIES if self.affinity.get() == self.app.tr(key))
        return Profile(mode=mode, affinity=affinity, sync=self.sync.get(),
                       telemetry_path=self.sensor_file.get().strip() or self.telemetry_path.get().strip(),
                       **{key: self._number(value) for key, (value, _) in self.inputs.items()})

    def _load_profile(self, name):
        entry = self.profile_entries.get(name)
        if not entry:
            return
        if not self.hardware or self.hardware.fingerprint != entry["hardware"]:
            self._log("CPU hardware changed. Recalculate and review the profile.")
            return
        profile = Profile(**entry["profile"])
        self.mode.set(self.app.tr(profile.mode))
        self.affinity.set(self.app.tr(profile.affinity))
        self.sync.set(profile.sync)
        self.telemetry_path.set(profile.telemetry_path)
        self.sensor_file.set(profile.telemetry_path)
        values = asdict(profile)
        for key, (variable, _) in self.inputs.items():
            variable.set(str(values[key]))
        self._show_hardware()

    def _submit(self, work, done, operation=True, on_error=None):
        if self.future is not None:
            if self.future.done():
                self._finish()
            elif self.operation:
                return False
            else:
                self.future.cancel()
        self.future = self.app.cpu_stability_worker.submit(work)
        self.done = done
        self.on_error = on_error
        self.operation = operation
        if operation:
            self._set_busy(True)
        return True

    def _set_busy(self, busy):
        for control in (*self.buttons, self.startup_switch):
            control.configure(state="disabled" if busy else "normal")
        if not busy:
            self.manage_games.set(self._game_management_enabled())

    def _finish(self):
        future, self.future = self.future, None
        if self.operation:
            self._set_busy(False)
        try:
            self.done(future.result())
        except Exception as error:
            self.engine.logger.warning("CPU Stability: %s", error)
            self._log(str(error))
            if self.on_error is not None:
                self.on_error()

    def _log(self, message):
        self.log.configure(state="normal")
        self.log.insert("end", self.app.tr(message) + "\n")
        if int(self.log.index("end-1c").split(".")[0]) > 100:
            self.log.delete("1.0", "2.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _act(self, action):
        try:
            action()
        except (ValueError, OSError) as error:
            self._log(str(error))

    def _apply(self):
        if not self.app.ensure_admin("CPU Stability"):
            return
        def run():
            profile = self._profile()
            hardware = self.hardware.fingerprint if self.hardware else None
            plan = self.samples[1] if self.samples else None
            self._submit(lambda: self.engine.apply(profile, hardware, plan), self._log)
        self._act(run)

    def _restore(self):
        if not self.app.ensure_admin("CPU Stability"):
            return
        selected = self.plan_list.get()
        plan = None if selected == self.app.tr("Active Power Plan") else selected
        self._submit(lambda: self.engine.restore(plan), self._log)

    def _game_management_enabled(self):
        return self.app.opt_config.getboolean("Settings", "manage_game_cpu", fallback=True)

    def _set_game_management(self):
        enabled = self.manage_games.get()
        def finished(pending):
            text = ("Some settings still need restoring. See the operation log and retry." if pending
                    else "Game rules enabled." if enabled else "Windows manages game scheduling.")
            self.reset_status.configure(text=self.app.tr(text))
            self._show_pending_processes(pending)
        if not self._submit(lambda: self.app.logic.set_game_management(enabled), finished):
            self.manage_games.set(self._game_management_enabled())

    def _show_pending_processes(self, pending):
        if pending:
            self._log(self.app.tr("Processes still pending") + " " + ", ".join(map(str, pending)))

    def _restore_windows_defaults(self):
        if not self.app.ensure_admin("CPU Stability"):
            return
        def finished(result):
            restored, errors, pending = result
            text = self.app.tr("Power plans restored") + f"  {restored}"
            if errors or pending:
                text += "  •  " + self.app.tr("Some settings still need restoring. See the operation log and retry.")
            else:
                text += "  •  " + self.app.tr("Windows manages game scheduling.")
            self.reset_status.configure(text=text)
            self._log(text)
            for error in errors:
                self._log(error)
            self._show_pending_processes(pending)
            self.startup.set(False)
        def failed():
            self.reset_status.configure(text=self.app.tr("Some settings still need restoring. See the operation log and retry."))
        if self._submit(self.app.logic.restore_windows_defaults, finished, on_error=failed):
            self.reset_status.configure(text=self.app.tr("Restoring Windows settings…"))

    def _save_profile(self):
        def run():
            name = self.saved.get().strip()
            if not name or name == self.app.tr("Profile name"):
                raise ValueError("Enter a profile name")
            profile = self._profile()
            fingerprint = self.hardware.fingerprint if self.hardware else None
            self._submit(lambda: self.engine.save_profile(name, profile, fingerprint),
                         lambda _: self._log("Profile saved"))
        self._act(run)

    def _set_startup(self):
        enabled = self.startup.get()
        try:
            profile = self._profile() if enabled else None
        except ValueError as error:
            self.startup.set(not enabled)
            self._log(str(error))
            return
        fingerprint = self.hardware.fingerprint if self.hardware else None
        if not self._submit(lambda: self.engine.set_startup(enabled, profile, fingerprint),
                            lambda _: self._log("Startup preference saved")):
            self.startup.set(not enabled)

    def _recalculate(self):
        self._submit(self.engine.refresh, self._recalculated)

    def _recalculated(self, hardware):
        if self.hardware and self.hardware.fingerprint != hardware.fingerprint:
            for field in ("p_ceiling", "e_ceiling"):
                self.inputs[field][0].set("")
        self.hardware = hardware
        self._show_hardware()
        self._log("CPU information refreshed")

    def _show_hardware(self):
        if self.hardware:
            hardware = self.hardware
            maxima = hardware.maxima
            if maxima:
                self.inputs["p_ceiling"][0].set(str(maxima[-1]))
                self.inputs["e_ceiling"][0].set(str(min(maxima[:-1])) if hardware.hybrid else "")
            self.info.configure(text=self._lines([
                ("CPU Information", hardware.name),
                ("Device type", hardware.platform),
                ("Detected CPU Architecture", "Hybrid" if hardware.hybrid else
                 "Non-Hybrid" if hardware.classes else "Unsupported"),
                ("Detected P-Core Maximum Frequency", self._format_mhz(maxima[-1] if maxima else None)),
                ("Detected E-Core Maximum Frequency", self._format_mhz(min(maxima[:-1]) if hardware.hybrid and maxima else None)),
                ("Automatically Calculated Target Frequency", self._format_mhz(hardware.adaptive_target)),
            ]))
        self._update_form()

    @staticmethod
    def _format_mhz(value):
        return "N/A" if value is None else f"{value} MHz"

    def _lines(self, values):
        return "\n".join(f"{self.app.tr(label)}  {self.app.tr(str(value))}" for label, value in values)

    def _sample(self, previous_plan, sensor_path):
        engine = self.engine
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

    def _render_sample(self, result):
        hardware, usage, plan, limits, clocks, telemetry, source, state, backups = result
        if hardware != self.hardware:
            self._recalculated(hardware)
        if self.samples and plan != self.samples[1]:
            self._log("Active power plan changed")
        self.samples = (usage, plan, limits, clocks, telemetry, source)
        self._show_monitor()
        profiles = state.get("profiles", {})
        if profiles != self.profile_entries:
            self.profile_entries = profiles
            self.saved.configure(values=list(profiles))
        plans = [self.app.tr("Active Power Plan"), *backups]
        if self.plan_list.cget("values") != plans:
            if self.plan_list.get() not in plans:
                self.plan_list.set(plans[0])
            self.plan_list.configure(values=plans)
        self.startup.set(bool(state.get("startup")))
        if not self.telemetry_path.get() and state.get("last_telemetry_path"):
            self.telemetry_path.set(state["last_telemetry_path"])
        if not self.sensor_file.get() and state.get("last_telemetry_path"):
            self.sensor_file.set(state["last_telemetry_path"])
        self.manage_games.set(self._game_management_enabled())

    def _show_monitor(self):
        if not self.samples:
            return
        usage, plan, limits, clocks, telemetry, source = self.samples
        missing = self.app.tr("Not provided by MSI log" if telemetry else "Waiting for fresh MSI data")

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
                               f"{self.app.tr('Stable clock windows')} {details['high']}/1 | "
                               f"{self.app.tr(details['decision'])}"))
            reference = details.get("reference_mhz")
            observed = details.get("observed_mhz")
            if reference is not None and observed is not None:
                trim_lines.append(("Observed / reference clock", f"{observed / 1000:.1f} / {reference / 1000:.1f} GHz"))
            base = details.get("base_cap_mhz")
            if base is not None:
                trim_lines.append(("Base ceiling", f"{base / 1000:.1f} GHz"))

        self.monitor.configure(text=self._lines(trim_lines + [
            ("CPU Usage", sensor("cpu_usage_percent", "%")),
            ("Live trim status", self.engine.trim_status),
            ("Sensor source", source),
            ("P-Core Clock (MSI maximum thread)", self._format_mhz(clocks[0]) if clocks[0] is not None else missing),
            ("E-Core Clock (MSI maximum thread)", self._format_mhz(clocks[1]) if clocks[1] is not None else missing),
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
                f"{self.app.tr('Class')} {band}: {self._format_mhz(value) if value else self.app.tr('Unlimited')}"
                for band, value in limits.items()
            ) or "N/A"),
        ]))

    def _tick(self):
        if self.future is not None and self.future.done():
            self._finish()
        if self.future is None and self.winfo_ismapped():
            previous_plan = self.samples[1] if self.samples else None
            sensor_path = self.sensor_file.get().strip() or self.telemetry_path.get().strip()
            self._submit(lambda: self._sample(previous_plan, sensor_path), self._render_sample, operation=False)
        self._timer = self.after(100 if self.future is not None and self.operation else 1500, self._tick)

    def apply_language(self):
        tr = self.app.tr
        for widget, choices in ((self.mode, MODES), (self.affinity, AFFINITIES)):
            widget.set(tr(widget.get()))
            widget.configure(values=[tr(key) for key in choices])
        if self.saved.get() in ("Profile name", tr("Profile name")) or self.app.tr(self.saved.get()) == "Profile name":
            self.saved.set(tr("Profile name"))
        self.plan_list.set(tr(self.plan_list.get()))
        self._show_hardware()
        self._show_monitor()

    def shutdown(self):
        self.after_cancel(self._timer)
