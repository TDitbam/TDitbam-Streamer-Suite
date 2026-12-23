"""Screen Share page: phone screen and phone sound on the PC.

A separate system from the Mobile Microphone: its own scrcpy process, its
own window ("TDitbam Phone Screen") and its own sound output. It uses the
phone connection made on the Mobile Microphone page (USB or Wi-Fi).
"""

import os
import threading
from dataclasses import replace
from tkinter import TclError, messagebox

import customtkinter as ctk

from core.app_logger import get_app_dir
from core.mobile_mic import audio_devices
from core.mobile_mic import camera as phone_camera
from core.mobile_mic import screen_share as share
from core.mobile_mic.adb import is_wireless_serial
from core.mobile_mic.follow import PhoneProcessFollower
from core.mobile_mic.camera import FAILED, RUNNING, STARTING

from .mobile_mic_frame import MobileMicFrame
from .ui_theme import COLORS, PAGE_PAD, page_header

DEFAULT_OUTPUT = "Windows default output"


def private_scrcpy_dir():
    base = os.environ.get("LOCALAPPDATA") or get_app_dir()
    return os.path.join(base, "TDitbam-Streamer-Suite", "scrcpy-screen-share")


class ScreenShareFrame(ctk.CTkFrame):
    # Same card, button and note styles as the Mobile Microphone page.
    _card = MobileMicFrame._card
    _info_grid = MobileMicFrame._info_grid
    _button = MobileMicFrame._button
    _button_grid = MobileMicFrame._button_grid
    _note = MobileMicFrame._note
    _commit = MobileMicFrame._commit
    _open_url = MobileMicFrame._open_url

    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.controller = app.mobile_mic
        self._after_id = None
        self._outputs = {}
        self._share = share.ScreenShare(self.controller.log, on_change=lambda: self.app.call_in_ui(self._render))
        voice = getattr(app, "mobile_voice", None)
        self._follow = PhoneProcessFollower(
            self._share, self._current_serial, self._start_on, voice.say if voice else (lambda key: None),
            ("share_started", "share_stopped", "share_error"), log=self.controller.log)
        self.setup_ui()
        self._fill_menus()
        self.refresh_outputs()
        self._render()
        self._schedule_tick(200)

    # ============================================================ layout
    def setup_ui(self):
        page_header(self, self.app, "Screen Share",
                    "Show the phone screen on the PC and play the phone's sound on the PC. "
                    "Separate from the Mobile Microphone.")
        scroll = ctk.CTkScrollableFrame(
            self, fg_color="transparent",
            scrollbar_button_color=COLORS["surface_alt"], scrollbar_button_hover_color=COLORS["surface_hover"],
        )
        scroll.pack(fill="both", expand=True, padx=PAGE_PAD - 5, pady=(0, 16))
        scroll.grid_columnconfigure((0, 1), weight=1, uniform="share")
        left = ctk.CTkFrame(scroll, fg_color="transparent")
        right = ctk.CTkFrame(scroll, fg_color="transparent")
        left.grid(row=0, column=0, sticky="new")
        right.grid(row=0, column=1, sticky="new")
        left.grid_columnconfigure(0, weight=1)
        right.grid_columnconfigure(0, weight=1)
        self._build_screen(left, 0)
        self._build_sound(right, 0)
        self._build_obs(right, 1)

    def _menu_grid(self, parent, rows, command):
        grid = ctk.CTkFrame(parent, fg_color="transparent")
        grid.pack(fill="x", pady=(10, 0))
        grid.grid_columnconfigure(1, weight=1)
        menus = {}
        for index, (key, title) in enumerate(rows):
            ctk.CTkLabel(grid, text=title, font=self.app.default_font).grid(row=index, column=0, sticky="w", pady=4)
            menu = ctk.CTkOptionMenu(grid, values=["—"], command=lambda _v: command(), height=32,
                                     font=self.app.default_font, dynamic_resizing=False)
            menu.grid(row=index, column=1, sticky="ew", padx=(12, 0), pady=4)
            menus[key] = menu
        return menus

    def _build_screen(self, parent, row):
        inner = self._card(parent, "Phone Screen", "Mirror the phone display into a window on the PC.", row, 0)
        self.info = self._info_grid(inner, (("device", "Device"), ("state", "Screen Share Status")), wrap=280)
        menus = self._menu_grid(inner, (("size", "Resolution"), ("fps", "Frame Rate"), ("bitrate", "Video Bit Rate")),
                                self._on_changed)
        self.size_menu, self.fps_menu, self.bitrate_menu = menus["size"], menus["fps"], menus["bitrate"]
        self.var_control = ctk.BooleanVar()
        self.var_awake = ctk.BooleanVar()
        self.var_screen_off = ctk.BooleanVar()
        boxes = ctk.CTkFrame(inner, fg_color="transparent")
        boxes.pack(fill="x", pady=(8, 0))
        for text, variable in (("Control the phone with mouse and keyboard", self.var_control),
                               ("Keep the phone awake (USB)", self.var_awake),
                               ("Turn the phone screen off while sharing", self.var_screen_off)):
            ctk.CTkCheckBox(boxes, text=text, variable=variable, command=self._on_changed, font=self.app.default_font,
                            checkbox_width=20, checkbox_height=20).pack(anchor="w", padx=4, pady=3)
        self.btn_start, self.btn_stop, self.btn_connect = self._button_grid(inner, (
            ("Start Screen Share", self.start_share, "success"),
            ("Stop Screen Share", self.stop_share, "danger"),
            ("Connect Phone (Mobile Microphone page)", lambda: self.app.show_frame("mobilemic"), "neutral"),
        ), pady=(10, 0))
        self._note(inner, "Connect the phone on the Mobile Microphone page first (USB or Wi-Fi). "
                          "Screen mirroring works on Android 5+; phone sound needs Android 11 or newer. "
                          "Keyboard shortcuts in the window: Alt+F full screen, Alt+H Home, Alt+B Back.")

    def _build_sound(self, parent, row):
        inner = self._card(parent, "Phone Sound on PC",
                           "Game, music and app sound from the phone plays on this PC.", row, 0)
        menus = self._menu_grid(inner, (("audio", "Sound"), ("output", "Play On")), self._on_changed)
        self.audio_menu, self.output_menu = menus["audio"], menus["output"]
        self.btn_apply, self.btn_refresh = self._button_grid(inner, (
            ("Apply Output Now", self.apply_output, "primary"),
            ("Refresh Audio Devices", self.refresh_outputs, "neutral"),
        ), pady=(10, 0))
        self.sound_info = self._info_grid(inner, (("output", "Sound Output"),), wrap=280)
        self._note(inner, "The Mobile Microphone keeps its own output (for example CABLE Input): Screen Share runs "
                          "its own copy of scrcpy so Windows keeps the two outputs apart. The default device of "
                          "Windows is never changed.")

    def _build_obs(self, parent, row):
        inner = self._card(parent, "Use in OBS", "Stream or record the phone screen with its sound.", row, 0)
        self.btn_obs, = self._button_grid(inner, (("Open OBS", self.open_obs, "primary"),), columns=1, pady=(10, 0))
        self._note(inner,
                   "1. Press Start Screen Share (a window titled \"TDitbam Phone Screen\" opens)\n"
                   "2. In OBS add Sources > Window Capture > [scrcpy.exe]: TDitbam Phone Screen\n"
                   "3. For the sound add Sources > Application Audio Capture > the same window, "
                   "or keep it on Desktop Audio\n"
                   "4. Keep the window open (it may be behind other windows, but not minimized)")
        self._note(inner, "OBS is optional: the window alone is enough to watch and control the phone.")

    # ========================================================== settings
    def _settings(self):
        s = self.controller.settings
        return share.ScreenShareSettings(max_size=s.share_max_size, max_fps=s.share_fps, bitrate=s.share_bitrate,
                                         audio=s.share_audio, control=s.share_control, stay_awake=s.share_stay_awake,
                                         screen_off=s.share_screen_off, output_id=s.share_output_id)

    def _fill_menus(self):
        tr = self.app.tr
        s = self.controller.settings
        self.size_menu.configure(values=[tr(label) for _v, label in share.SIZES])
        self.size_menu.set(tr(dict(share.SIZES)[s.share_max_size]))
        self.fps_menu.configure(values=[f"{fps} fps" for fps in share.FPS_CHOICES])
        self.fps_menu.set(f"{s.share_fps} fps")
        self.bitrate_menu.configure(values=[f"{rate} Mbps" for rate in share.BITRATES_MBPS])
        self.bitrate_menu.set(f"{s.share_bitrate} Mbps")
        self.audio_menu.configure(values=[tr(label) for _v, label in share.AUDIO_MODES])
        self.audio_menu.set(tr(dict(share.AUDIO_MODES)[s.share_audio]))
        self.var_control.set(s.share_control)
        self.var_awake.set(s.share_stay_awake)
        self.var_screen_off.set(s.share_screen_off)
        self._fill_outputs()

    def _fill_outputs(self):
        tr = self.app.tr
        choices = {tr(DEFAULT_OUTPUT): ""}
        choices.update(self._outputs)
        current_id = self.controller.settings.share_output_id
        if current_id and current_id not in choices.values():
            choices[tr("Saved device (not connected)")] = current_id
        self._output_choices = choices
        self.output_menu.configure(values=list(choices))
        self.output_menu.set(next(label for label, value in choices.items() if value == current_id))

    def _on_changed(self):
        tr = self.app.tr
        size = next(v for v, label in share.SIZES if tr(label) == self.size_menu.get())
        audio = next(v for v, label in share.AUDIO_MODES if tr(label) == self.audio_menu.get())
        control = bool(self.var_control.get())
        if not control and (self.var_awake.get() or self.var_screen_off.get()):
            # scrcpy needs control for --stay-awake and --turn-screen-off.
            self.var_awake.set(False)
            self.var_screen_off.set(False)
        output_id = self._output_choices.get(self.output_menu.get(), "")
        self._commit(replace(
            self.controller.settings, share_max_size=size, share_fps=int(self.fps_menu.get().split()[0]),
            share_bitrate=int(self.bitrate_menu.get().split()[0]), share_audio=audio, share_control=control,
            share_stay_awake=bool(self.var_awake.get()), share_screen_off=bool(self.var_screen_off.get()),
            share_output_id=output_id))
        if self._share.active:
            self.controller.log("info", "Screen Share settings changed: press Stop, then Start to apply them "
                                        "(Apply Output Now changes the sound output right away).")
        self._render()

    def refresh_outputs(self):
        def worker():
            try:
                endpoints = audio_devices.list_endpoints()
            except Exception as error:
                endpoints = []
                self.controller.log("warning", f"Could not list audio devices: {error}")
            outputs = {e.label: e.endpoint_id for e in endpoints if e.flow == "render" and e.endpoint_id}
            self.app.call_in_ui(lambda: self._outputs_listed(outputs))

        threading.Thread(target=worker, name="share-outputs", daemon=True).start()

    def _outputs_listed(self, outputs):
        self._outputs = outputs
        self._fill_outputs()
        self._render()

    # ============================================================ actions
    def _target(self):
        snap = self.controller.snapshot()
        device = snap.get("device") or {}
        return snap.get("scrcpy_path"), snap.get("adb_path"), device.get("serial"), device

    def _current_serial(self):
        return (self.controller.snapshot().get("device") or {}).get("serial")

    def phone_busy(self):
        return self._share.active

    def start_share(self):
        scrcpy_path, _adb_path, serial, _device = self._target()
        if not scrcpy_path or not serial:
            if messagebox.askyesno(self.app.tr("Screen Share"),
                                   self.app.tr("Connect the phone first. Open the Mobile Microphone page now?"),
                                   parent=self):
                self.app.show_frame("mobilemic")
            return
        self.btn_start.configure(state="disabled")
        self._follow.started()
        threading.Thread(target=lambda: self._start_on(serial), name="screen-share-start", daemon=True).start()

    def _start_on(self, serial):
        """Start on ``serial`` (helper thread). USB gets the USB audio buffer."""
        self.controller.prepare_standby()
        if not self._follow.want:
            return False  # stopped while the Wi-Fi backup was being prepared
        serial = self._current_serial() or serial
        scrcpy_path, adb_path, _serial, _device = self._target()
        if not scrcpy_path:
            return False
        settings = self._settings()
        if not is_wireless_serial(serial):
            settings = replace(settings, audio_buffer=self.controller.settings.usb_audio_buffer)
        path = share.private_scrcpy(scrcpy_path, private_scrcpy_dir())
        if path == scrcpy_path:
            self.controller.log("warning", "Screen Share uses the shared scrcpy.exe: its sound output may follow "
                                           "the microphone's output setting.")
        return self._share.start(path, adb_path, serial, settings, self.controller.capabilities)

    def stop_share(self):
        self._follow.stopped()
        threading.Thread(target=self._share.stop, name="screen-share-stop", daemon=True).start()

    def apply_output(self):
        if not self._share.active:
            messagebox.showinfo(self.app.tr("Screen Share"),
                                self.app.tr("Start Screen Share first: the output is applied while it plays sound."),
                                parent=self)
            return
        endpoint_id = self._output_choices.get(self.output_menu.get(), "")
        threading.Thread(target=lambda: self._share.route_output(endpoint_id), name="screen-share-route",
                         daemon=True).start()

    def open_obs(self):
        tr = self.app.tr
        path = phone_camera.obs_path()
        if not path:
            if messagebox.askyesno(tr("Screen Share"), tr("OBS Studio is not installed. Open the OBS download page?"),
                                   parent=self):
                self._open_url("https://obsproject.com/download")
            return
        if phone_camera.obs_running():
            messagebox.showinfo(tr("Screen Share"), tr("OBS is already running."), parent=self)
            return
        try:
            phone_camera.launch_obs(path, start_virtual_camera=False)
            self.controller.log("info", "Opened OBS")
        except OSError as error:
            self.controller.log("error", f"Could not open OBS: {error}")

    # ============================================================= render
    def _render(self):
        tr = self.app.tr
        _scrcpy, _adb, serial, device = self._target()
        if serial:
            name = device.get("name") or device.get("model") or serial
            self.info["device"].configure(text=f"{name} ({serial})", text_color=COLORS["text"])
        else:
            self.info["device"].configure(text=tr("No phone connected"), text_color=COLORS["warning"])
        state = self._share
        colors = {RUNNING: COLORS["success"], FAILED: COLORS["danger"], STARTING: COLORS["warning"]}
        text = tr(state.state) + (f"\n{tr(state.detail)}" if state.detail else "")
        self.info["state"].configure(text=text, text_color=colors.get(state.state, COLORS["text"]))
        active = state.active
        self.btn_start.configure(state="disabled" if active else "normal")
        self.btn_stop.configure(state="normal" if active else "disabled")
        s = self.controller.settings
        if s.share_audio == "off":
            output = tr("No sound")
        else:
            label = next((label for label, value in self._output_choices.items() if value == s.share_output_id),
                         tr(DEFAULT_OUTPUT))
            output = label + (" · " + tr("Applied") if active and state.output_route == s.share_output_id
                              and state.output_route else "")
        self.sound_info["output"].configure(text=output)

    def _schedule_tick(self, delay):
        if self.app.shutdown_event.is_set():
            return
        try:
            self._after_id = self.after(delay, self._tick)
        except (RuntimeError, TclError):
            self._after_id = None

    def _tick(self):
        self._after_id = None
        visible = self.app._current_page == "screenshare" and self.app._window_visible
        self._follow.poll()  # also while hidden: follow USB <-> Wi-Fi
        if visible:
            self._render()
        self._schedule_tick(1000)

    def apply_language(self):
        self._fill_menus()
        self._render()

    def shutdown(self):
        self._follow.stopped()
        self._share.stop()
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except (RuntimeError, TclError):
                pass
            self._after_id = None
