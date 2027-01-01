"""Screen Share page: phone screen, and separately the phone sound, on the PC.

Ported from ``gui/screen_share_frame.py``: its own scrcpy process and window
("TDitbam Phone Screen"), and a second one with only the sound
("TDitbam Phone Sound"), each with its own start/stop. Both use the phone connection made on the Mobile
Microphone page. The follower is polled every second, also while the page is
hidden, so sharing keeps following USB <-> Wi-Fi changes.
"""

import os
import threading
import time
from dataclasses import replace

from PySide6.QtCore import QTimer, Slot

from core.app_logger import get_app_dir
from core.mobile_mic import audio_devices
from core.mobile_mic import camera as phone_camera
from core.mobile_mic import screen_share as share
from core.mobile_mic.adb import is_wireless_serial
from core.mobile_mic.camera import FAILED, RUNNING, STARTING
from core.mobile_mic.follow import PhoneProcessFollower
from core.mobile_mic.scrcpy import clamp_buffer, clamp_video_buffer, usb_buffer_choices, wifi_buffer_choices

from ..base import StateObject, as_bool, plain

DEFAULT_OUTPUT = "Windows default output"
SCREEN_KEYS = ("size", "fps", "bitrate", "control", "stay_awake", "screen_off")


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
        self._sound = share.PhoneSound(self.controller.log, on_change=lambda: app.call_in_ui(self._render))
        self._sound_follow = PhoneProcessFollower(
            self._sound, self._current_serial, self._start_sound_on, app.mobile_voice.say,
            ("sound_started", "sound_stopped", "sound_error"), log=self.controller.log)
        app.add_phone_busy_check(lambda: self._share.active or self._sound.active)
        self._launch_lock = threading.Lock()
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._started = False
        self._starting = False
        self._sound_starting = False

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
        self._fill_menus()  # linked buffers can also be changed on the microphone page
        self._render()

    def ui_active_changed(self, active):
        if active and self._started and self.app.page_active("mobilemic"):
            self._render()

    def apply_language(self):
        if self._started:
            self._fill_menus()
            self._render()

    # -------------------------------------------------------- settings
    def _settings(self, serial):
        s = self.controller.settings
        return share.ScreenShareSettings(max_size=s.share_max_size, max_fps=s.share_fps, bitrate=s.share_bitrate,
                                         audio="off", control=s.share_control, stay_awake=s.share_stay_awake,
                                         screen_off=s.share_screen_off,
                                         video_buffer=s.video_buffer(is_wireless_serial(serial)))

    def _video_buffer_choices(self, current):
        return [{"key": ms, "label": f"{ms} ms" if ms else self.app.tr("No buffer (fastest)")}
                for ms in sorted({*share.VIDEO_BUFFERS, current})]

    @staticmethod
    def _sound_mode(s):
        # "off" was saved when the sound was part of the screen share.
        return s.share_audio if s.share_audio != "off" else share.DEFAULT_AUDIO

    def _sound_settings(self, serial):
        s = self.controller.settings
        return share.ScreenShareSettings(audio=self._sound_mode(s), output_id=s.share_output_id,
                                         audio_buffer=s.sound_buffer(is_wireless_serial(serial)))

    def _fill_menus(self):
        tr = self.app.tr
        s = self.controller.settings
        self.update_state(
            sizes=[{"key": v, "label": tr(label)} for v, label in share.SIZES], size=s.share_max_size,
            fps_choices=[{"key": fps, "label": f"{fps} fps"} for fps in share.FPS_CHOICES], fps=s.share_fps,
            bitrates=[{"key": rate, "label": f"{rate} Mbps"} for rate in share.BITRATES_MBPS], bitrate=s.share_bitrate,
            audio_modes=[{"key": v, "label": tr(label)} for v, label in share.AUDIO_MODES if v != "off"],
            audio=self._sound_mode(s), same_buffer=s.share_same_buffer,
            usb_buffers=usb_buffer_choices(s.sound_buffer(False)), usb_buffer=s.sound_buffer(False),
            wifi_buffers=wifi_buffer_choices(s.sound_buffer(True)), wifi_buffer=s.sound_buffer(True),
            usb_video_buffers=self._video_buffer_choices(s.share_usb_video_buffer),
            usb_video_buffer=s.share_usb_video_buffer,
            wifi_video_buffers=self._video_buffer_choices(s.share_wifi_video_buffer),
            wifi_video_buffer=s.share_wifi_video_buffer,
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
        elif key in ("usb_video_buffer", "wifi_video_buffer"):
            changes["share_" + key] = clamp_video_buffer(value)
        elif key == "usb_buffer":
            changes["usb_audio_buffer" if s.share_same_buffer else "share_usb_buffer"] = clamp_buffer(value)
        elif key == "wifi_buffer":
            changes["audio_buffer" if s.share_same_buffer else "share_wifi_buffer"] = clamp_buffer(value)
        elif key == "same_buffer":
            changes["share_same_buffer"] = as_bool(value)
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
            self.controller.apply_buffer(wireless=False)  # linked: the microphone uses the same value
        if merged.audio_buffer != s.audio_buffer:
            self.controller.apply_buffer(wireless=True)
        if key in SCREEN_KEYS and self._share.active:
            self.controller.log("info", "Screen Share settings changed: press Stop, then Start to apply them.")
        self._apply_screen_buffer()
        self._apply_sound_changes()
        self._render()

    def _apply_screen_buffer(self):
        """Restart a running screen share whose picture buffer was changed."""
        screen = self._share
        if self._starting or screen.state != RUNNING or not screen.serial:
            return
        wanted = self._settings(screen.serial).video_buffer
        if wanted != screen.settings.video_buffer:
            self._follow.restart(f"applying {wanted} ms picture buffer")

    def _apply_sound_changes(self):
        """Restart a running phone sound whose mode or buffer was changed, here
        or (linked buffers) on the microphone page."""
        sound = self._sound
        if self._sound_starting or sound.state != RUNNING or not sound.serial:
            return
        wanted, used = self._sound_settings(sound.serial), sound.settings
        if (wanted.audio, wanted.audio_buffer) != (used.audio, used.audio_buffer):
            self._sound_follow.restart(f"applying {wanted.audio_buffer} ms buffer, sound mode {wanted.audio}")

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
    @property
    def screen_active(self):
        return self._share.active or self._starting

    @property
    def sound_active(self):
        return self._sound.active or self._sound_starting

    def _target(self):
        snap = self.controller.snapshot()
        device = snap.get("device") or {}
        return snap.get("scrcpy_path"), snap.get("adb_path"), device.get("serial"), device

    def _current_serial(self):
        return (self.controller.snapshot().get("device") or {}).get("serial")

    def _ready_serial(self):
        scrcpy_path, _adb, serial, _device = self._target()
        if scrcpy_path and serial:
            return serial
        self.app.ask("Screen Share", "Connect the phone first. Open the Phone page now?",
                     lambda: self.app.controllers["search"].go("mobilemic", 1, "Connection Mode"))
        return None

    @Slot()
    def start(self):
        if self._starting:
            return
        self._ensure_started()  # the tray menu can start it before the page was opened
        serial = self._ready_serial()
        if not serial:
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

    @Slot()
    def startSound(self):
        if self._sound_starting:
            return
        self._ensure_started()
        serial = self._ready_serial()
        if not serial:
            return
        self._sound_starting = True
        self.update_state(sound_starting=True)
        self._sound_follow.started()

        def run():
            try:
                self._start_sound_on(serial)
            finally:
                self._sound_starting = False

        threading.Thread(target=run, name="phone-sound-start", daemon=True).start()

    def _start_on(self, serial):
        """Start the screen on ``serial`` (helper thread)."""
        return self._launch(self._share, self._follow, serial, self._settings)

    def _start_sound_on(self, serial):
        """Start the sound on ``serial`` (helper thread) with that transport's buffer."""
        return self._launch(self._sound, self._sound_follow, serial, self._sound_settings)

    def _launch(self, process, follow, serial, settings_for):
        self.controller.prepare_standby()
        # One at a time: every scrcpy pushes the same server file to the phone
        # and deletes it once running, so two starts at once can break each other.
        with self._launch_lock:
            if not follow.want:
                return False  # stopped while waiting
            serial = self._current_serial() or serial
            scrcpy_path, adb_path, _serial, _device = self._target()
            if not scrcpy_path:
                return False
            path = share.private_scrcpy(scrcpy_path, private_scrcpy_dir())
            if path == scrcpy_path:
                self.controller.log("warning", f"{process.TITLE} uses the shared scrcpy.exe: its sound output may "
                                               "follow the microphone's output setting.")
            if not process.start(path, adb_path, serial, settings_for(serial), self.controller.capabilities):
                return False
            deadline = time.monotonic() + 5.0
            while process.state == STARTING and process.active and time.monotonic() < deadline:
                time.sleep(0.05)
            return True

    @Slot()
    def stop(self):
        self._follow.stopped()
        threading.Thread(target=self._share.stop, name="screen-share-stop", daemon=True).start()

    @Slot()
    def stopSound(self):
        self._sound_follow.stopped()
        threading.Thread(target=self._sound.stop, name="phone-sound-stop", daemon=True).start()

    @Slot()
    def applyOutput(self):
        if not self._sound.active:
            self.app.inform("Screen Share", self.app.tr(
                "Start Phone Sound first: the output is applied while it plays."))
            return
        endpoint_id = self.controller.settings.share_output_id
        threading.Thread(target=lambda: self._sound.route_output(endpoint_id), name="screen-share-route",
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
        state, sound = self._share, self._sound
        styles = {RUNNING: "success", FAILED: "danger", STARTING: "warning"}
        s = self.controller.settings
        label = next((label for label, value in self._output_choices.items() if value == s.share_output_id),
                     tr(DEFAULT_OUTPUT))
        output = label + (" · " + tr("Applied") if sound.active and sound.output_route == s.share_output_id
                          and sound.output_route else "")

        def status(process):
            return {"text": tr(process.state) + (f"\n{tr(process.detail)}" if process.detail else ""),
                    "style": styles.get(process.state, "text")}

        self.update_state(
            device=device_info,
            share_state=status(state), active=state.active, starting=self._starting,
            sound_state=status(sound), sound_active=sound.active, sound_starting=self._sound_starting,
            sound_output=output,
        )

    @Slot()
    def _tick(self):
        if self.app.shutdown_event.is_set():
            self._timer.stop()
            return
        self._follow.poll()  # also while hidden: follow USB <-> Wi-Fi
        self._sound_follow.poll()
        self._apply_screen_buffer()  # changed while it was still starting
        self._apply_sound_changes()
        if self.app.page_active("mobilemic"):
            self._render()

    def shutdown(self):
        self._timer.stop()
        self._follow.stopped()
        self._sound_follow.stopped()
        self._share.stop()
        self._sound.stop()
