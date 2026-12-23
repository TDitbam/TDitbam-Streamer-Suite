"""Screen Share page: phone screen and phone sound on the PC.

Ported from ``gui/screen_share_frame.py``: its own scrcpy process and window
("TDitbam Phone Screen") using the phone connection made on the Mobile
Microphone page. The follower is polled every second, also while the page is
hidden, so sharing keeps following USB <-> Wi-Fi changes.
"""

import os
import threading
from dataclasses import replace

from PySide6.QtCore import QTimer, Slot

from core.app_logger import get_app_dir
from core.mobile_mic import audio_devices
from core.mobile_mic import camera as phone_camera
from core.mobile_mic import screen_share as share
from core.mobile_mic.adb import is_wireless_serial
from core.mobile_mic.camera import FAILED, RUNNING, STARTING
from core.mobile_mic.follow import PhoneProcessFollower
from core.mobile_mic.scrcpy import clamp_buffer, usb_buffer_choices

from ..base import StateObject, as_bool, plain

DEFAULT_OUTPUT = "Windows default output"


def private_scrcpy_dir():
    base = os.environ.get("LOCALAPPDATA") or get_app_dir()
    return os.path.join(base, "TDitbam-Streamer-Suite", "scrcpy-screen-share")


class ScreenShareController(StateObject):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.controller = app.mobile_mic
        self._outputs = {}
        self._output_choices = {}
        self._share = share.ScreenShare(self.controller.log, on_change=lambda: app.call_in_ui(self._render))
        self._follow = PhoneProcessFollower(
            self._share, self._current_serial, self._start_on, app.mobile_voice.say,
            ("share_started", "share_stopped", "share_error"), log=self.controller.log)
        app.add_phone_busy_check(lambda: self._share.active)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._started = False
        self._starting = False

    def _ensure_started(self):
        if self._started:
            return
        self._started = True
        self._fill_menus()
        self.refresh_outputs()
        self._render()
        self._timer.start()

    def page_shown(self, _first):
        self._ensure_started()
        self._fill_menus()  # the USB buffer can also be changed on the microphone page
        self._render()

    def ui_active_changed(self, active):
        if active and self._started and self.app.page_active("screenshare"):
            self._render()

    def apply_language(self):
        if self._started:
            self._fill_menus()
            self._render()

    # -------------------------------------------------------- settings
    def _settings(self):
        s = self.controller.settings
        return share.ScreenShareSettings(max_size=s.share_max_size, max_fps=s.share_fps, bitrate=s.share_bitrate,
                                         audio=s.share_audio, control=s.share_control, stay_awake=s.share_stay_awake,
                                         screen_off=s.share_screen_off, output_id=s.share_output_id)

    def _fill_menus(self):
        tr = self.app.tr
        s = self.controller.settings
        self.update_state(
            sizes=[{"key": v, "label": tr(label)} for v, label in share.SIZES], size=s.share_max_size,
            fps_choices=[{"key": fps, "label": f"{fps} fps"} for fps in share.FPS_CHOICES], fps=s.share_fps,
            bitrates=[{"key": rate, "label": f"{rate} Mbps"} for rate in share.BITRATES_MBPS], bitrate=s.share_bitrate,
            audio_modes=[{"key": v, "label": tr(label)} for v, label in share.AUDIO_MODES], audio=s.share_audio,
            usb_buffers=usb_buffer_choices(s.usb_audio_buffer), usb_buffer=s.usb_audio_buffer,
            control=s.share_control, stay_awake=s.share_stay_awake, screen_off=s.share_screen_off,
        )
        self._fill_outputs()

    def _fill_outputs(self):
        tr = self.app.tr
        choices = {tr(DEFAULT_OUTPUT): ""}
        choices.update(self._outputs)
        current_id = self.controller.settings.share_output_id
        if current_id and current_id not in choices.values():
            choices[tr("Saved device (not connected)")] = current_id
        self._output_choices = choices
        self.update_state(outputs=[{"key": value, "label": label} for label, value in choices.items()],
                          output=current_id)

    @Slot(str, "QVariant")
    def set(self, key, value):
        value = plain(value)
        s = self.controller.settings
        changes = {}
        if key == "size":
            changes["share_max_size"] = int(value)
        elif key == "fps":
            changes["share_fps"] = int(value)
        elif key == "bitrate":
            changes["share_bitrate"] = int(value)
        elif key == "audio":
            changes["share_audio"] = str(value)
        elif key == "output":
            changes["share_output_id"] = str(value or "")
        elif key == "usb_buffer":
            changes["usb_audio_buffer"] = clamp_buffer(value)
        elif key in ("control", "stay_awake", "screen_off"):
            changes["share_" + key] = as_bool(value)
        else:
            return
        merged = replace(s, **changes)
        if not merged.share_control and (merged.share_stay_awake or merged.share_screen_off):
            # scrcpy needs control for --stay-awake and --turn-screen-off.
            merged = replace(merged, share_stay_awake=False, share_screen_off=False)
        self._commit(merged)
        self._fill_menus()
        if merged.usb_audio_buffer != s.usb_audio_buffer:
            self.controller.apply_usb_buffer()  # the microphone uses the same value
        if self._share.active:
            self.controller.log("info", "Screen Share settings changed: press Stop, then Start to apply them "
                                        "(Apply Output Now changes the sound output right away).")
        self._render()

    def _commit(self, settings):
        settings = settings.normalized()
        self.controller.update_settings(settings)
        self.app.save_mobile_mic_settings(settings)

    @Slot()
    def refreshOutputs(self):
        self.refresh_outputs()

    def refresh_outputs(self):
        def work():
            try:
                endpoints = audio_devices.list_endpoints()
            except Exception as error:
                endpoints = []
                self.controller.log("warning", f"Could not list audio devices: {error}")
            return {e.label: e.endpoint_id for e in endpoints if e.flow == "render" and e.endpoint_id}

        def done(outputs):
            self._outputs = outputs
            self._fill_outputs()
            self._render()

        self.app.run_task(work, done)

    # --------------------------------------------------------- actions
    def _target(self):
        snap = self.controller.snapshot()
        device = snap.get("device") or {}
        return snap.get("scrcpy_path"), snap.get("adb_path"), device.get("serial"), device

    def _current_serial(self):
        return (self.controller.snapshot().get("device") or {}).get("serial")

    @Slot()
    def start(self):
        scrcpy_path, _adb, serial, _device = self._target()
        if not scrcpy_path or not serial:
            self.app.ask("Screen Share", "Connect the phone first. Open the Mobile Microphone page now?",
                         lambda: self.app.showPage("mobilemic"))
            return
        if self._starting:
            return
        self._starting = True  # preparing the Wi-Fi backup can take a few seconds
        self.update_state(starting=True)
        self._follow.started()

        def run():
            try:
                self._start_on(serial)
            finally:
                self._starting = False

        threading.Thread(target=run, name="screen-share-start", daemon=True).start()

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

    @Slot()
    def stop(self):
        self._follow.stopped()
        threading.Thread(target=self._share.stop, name="screen-share-stop", daemon=True).start()

    @Slot()
    def applyOutput(self):
        if not self._share.active:
            self.app.inform("Screen Share", self.app.tr(
                "Start Screen Share first: the output is applied while it plays sound."))
            return
        endpoint_id = self.controller.settings.share_output_id
        threading.Thread(target=lambda: self._share.route_output(endpoint_id), name="screen-share-route",
                         daemon=True).start()

    @Slot()
    def openObs(self):
        tr = self.app.tr
        path = phone_camera.obs_path()
        if not path:
            self.app.ask("Screen Share", "OBS Studio is not installed. Open the OBS download page?",
                         lambda: self.app.openUrl("https://obsproject.com/download"))
            return
        if phone_camera.obs_running():
            self.app.inform("Screen Share", tr("OBS is already running."))
            return
        try:
            phone_camera.launch_obs(path, start_virtual_camera=False)
            self.controller.log("info", "Opened OBS")
        except OSError as error:
            self.controller.log("error", f"Could not open OBS: {error}")

    # ---------------------------------------------------------- render
    def _render(self):
        if not self._started:
            return
        tr = self.app.tr
        _scrcpy, _adb, serial, device = self._target()
        if serial:
            name = device.get("name") or device.get("model") or serial
            device_info = {"text": f"{name} ({serial})", "style": "text"}
        else:
            device_info = {"text": tr("No phone connected"), "style": "warning"}
        state = self._share
        styles = {RUNNING: "success", FAILED: "danger", STARTING: "warning"}
        s = self.controller.settings
        if s.share_audio == "off":
            output = tr("No sound")
        else:
            label = next((label for label, value in self._output_choices.items() if value == s.share_output_id),
                         tr(DEFAULT_OUTPUT))
            output = label + (" · " + tr("Applied") if state.active and state.output_route == s.share_output_id
                              and state.output_route else "")
        self.update_state(
            device=device_info,
            share_state={"text": tr(state.state) + (f"\n{tr(state.detail)}" if state.detail else ""),
                         "style": styles.get(state.state, "text")},
            active=state.active, starting=self._starting, sound_output=output,
        )

    @Slot()
    def _tick(self):
        if self.app.shutdown_event.is_set():
            self._timer.stop()
            return
        self._follow.poll()  # also while hidden: follow USB <-> Wi-Fi
        if self.app.page_active("screenshare"):
            self._render()

    def shutdown(self):
        self._timer.stop()
        self._follow.stopped()
        self._share.stop()
