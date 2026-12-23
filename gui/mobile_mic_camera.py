"""Mobile Microphone page: Phone Webcam and the microphone level test.

Mixed into gui.mobile_mic_frame.MobileMicFrame.
"""

import threading
from dataclasses import replace
from tkinter import messagebox
from core.mobile_mic import camera as phone_camera
from core.mobile_mic.meter import to_dbfs
from .ui_theme import COLORS


class PhoneCameraMixin:
    # ------------------------------------------------------- phone webcam
    def _camera_settings(self):
        s = self.controller.settings
        return phone_camera.CameraSettings(camera_id=s.camera_id, facing=s.camera_facing, max_size=s.camera_max_size,
                                           aspect=s.camera_aspect, fps=s.camera_fps)

    def _fill_camera_menus(self):
        tr = self.app.tr
        s = self.controller.settings
        choices = {tr(label): ("", facing) for facing, label in phone_camera.FACINGS}
        for info in self._cameras:
            choices[info.label] = (info.camera_id, info.facing if info.facing in ("front", "back") else "front")
        self._camera_choices = choices
        self.camera_menu.configure(values=list(choices))
        current = next((label for label, value in choices.items()
                        if (s.camera_id and value[0] == s.camera_id) or (not s.camera_id and value == ("", s.camera_facing))),
                       tr("Front Camera"))
        self.camera_menu.set(current)
        self.camera_size_menu.configure(values=[label for _v, label in phone_camera.SIZES])
        self.camera_size_menu.set(dict(phone_camera.SIZES)[s.camera_max_size])
        self.camera_aspect_menu.configure(values=[tr(label) for _v, label in phone_camera.ASPECTS])
        self.camera_aspect_menu.set(tr(dict(phone_camera.ASPECTS)[s.camera_aspect]))
        self.camera_fps_menu.configure(values=[f"{fps} fps" for fps in phone_camera.FPS_CHOICES])
        self.camera_fps_menu.set(f"{s.camera_fps} fps")

    def _on_camera_changed(self):
        tr = self.app.tr
        camera_id, facing = self._camera_choices.get(self.camera_menu.get(), ("", "front"))
        size = next(v for v, label in phone_camera.SIZES if label == self.camera_size_menu.get())
        aspect = next(v for v, label in phone_camera.ASPECTS if tr(label) == self.camera_aspect_menu.get())
        fps = int(self.camera_fps_menu.get().split()[0])
        self._commit(replace(self.controller.settings, camera_id=camera_id, camera_facing=facing,
                             camera_max_size=size, camera_aspect=aspect, camera_fps=fps))
        if self._camera.active:
            self.controller.log("info", "Camera settings changed: press Stop Camera, then Start Camera to apply them.")

    def _camera_target(self):
        snap = self.controller.snapshot()
        serial = (snap.get("device") or {}).get("serial")
        return snap.get("scrcpy_path"), snap.get("adb_path"), serial

    def refresh_cameras(self):
        scrcpy_path, adb_path, serial = self._camera_target()
        if not scrcpy_path or not serial:
            messagebox.showinfo(self.app.tr("Phone Webcam"), self.app.tr("Connect the phone first."), parent=self)
            return
        self.btn_camera_list.configure(state="disabled")

        def worker():
            try:
                cameras, output = phone_camera.list_cameras(scrcpy_path, adb_path, serial)
                error = "" if cameras else (output.strip().splitlines() or ["No cameras listed"])[-1]
            except Exception as failure:
                cameras, error = [], str(failure)
            self.app.call_in_ui(lambda: self._cameras_listed(cameras, error))

        threading.Thread(target=worker, name="phone-camera-list", daemon=True).start()

    def _cameras_listed(self, cameras, error):
        self.btn_camera_list.configure(state="normal")
        self._cameras = cameras
        if error:
            self.controller.log("warning", f"Could not list phone cameras: {error}")
        else:
            self.controller.log("info", "Phone cameras: " + "; ".join(c.label for c in cameras))
        self._fill_camera_menus()

    def start_camera(self):
        scrcpy_path, adb_path, serial = self._camera_target()
        if not scrcpy_path or not serial:
            messagebox.showinfo(self.app.tr("Phone Webcam"), self.app.tr("Connect the phone first."), parent=self)
            return
        self.btn_camera_start.configure(state="disabled")
        self._camera_follow.started()
        threading.Thread(target=lambda: self._start_camera_on(serial), name="phone-camera-start", daemon=True).start()

    def _start_camera_on(self, serial):
        self.controller.prepare_standby()
        if not self._camera_follow.want:
            return False  # stopped while the Wi-Fi backup was being prepared
        scrcpy_path, adb_path, current = self._camera_target()
        serial = current or serial
        return self._camera.start(scrcpy_path, adb_path, serial, self._camera_settings(), self.controller.capabilities)

    def phone_busy(self):
        return self._camera.active

    def stop_camera(self):
        self._camera_follow.stopped()
        threading.Thread(target=self._camera.stop, name="phone-camera-stop", daemon=True).start()

    def open_obs(self):
        tr = self.app.tr
        path = phone_camera.obs_path()
        if not path:
            if messagebox.askyesno(tr("Phone Webcam"), tr("OBS Studio is not installed. Open the OBS download page?"),
                                   parent=self):
                self._open_url("https://obsproject.com/download")
            return
        if phone_camera.obs_running():
            messagebox.showinfo(tr("Phone Webcam"),
                                tr("OBS is already running. Press Start Virtual Camera in OBS (Controls panel)."),
                                parent=self)
            return
        try:
            phone_camera.launch_obs(path, start_virtual_camera=True)
            self.controller.log("info", "Opened OBS with --startvirtualcam")
        except OSError as error:
            self.controller.log("error", f"Could not open OBS: {error}")
        self.after(3000, self._render_camera)

    def _render_camera(self):
        tr = self.app.tr
        camera = self._camera
        colors = {phone_camera.RUNNING: COLORS["success"], phone_camera.FAILED: COLORS["danger"],
                  phone_camera.STARTING: COLORS["warning"]}
        text = tr(camera.state) + (f"\n{tr(camera.detail)}" if camera.detail else "")
        self.camera_info["state"].configure(text=text, text_color=colors.get(camera.state, COLORS["text"]))
        active = camera.active
        self.btn_camera_start.configure(state="disabled" if active else "normal")
        self.btn_camera_stop.configure(state="normal" if active else "disabled")
        if not phone_camera.obs_path():
            obs = tr("OBS Studio is not installed")
        elif not phone_camera.obs_virtual_camera_registered():
            obs = tr("OBS is installed; Virtual Camera is not registered yet (start it once in OBS)")
        else:
            obs = tr("Available") + (" · " + tr("OBS is running") if phone_camera.obs_running() else "")
        self.camera_info["obs"].configure(text=obs)

    def _meter_endpoint(self):
        status = self._cable_status
        if status is None or status.playback is None or not status.playback.active:
            return ""
        return status.playback.endpoint_id

    def test_microphone(self):
        tr = self.app.tr
        endpoint = self._meter_endpoint()
        if not endpoint:
            messagebox.showinfo(tr("Test Microphone"), tr("VB-CABLE is not ready. Install or enable it first."),
                                parent=self)
            return
        if not self.controller.is_mic_active():
            messagebox.showinfo(tr("Test Microphone"), tr("Start the microphone first."), parent=self)
            return
        if self._testing:
            return
        self._testing = True
        self.btn_test.configure(state="disabled", text=tr("Speak into the phone… (5 s)"))

        def worker():
            peak = self._meter.measure(endpoint, 5.0, stop_event=self.app.shutdown_event)
            self.app.call_in_ui(lambda: self._test_done(peak))

        threading.Thread(target=worker, name="mobile-mic-test", daemon=True).start()

    def _test_done(self, peak):
        tr = self.app.tr
        self._testing = False
        self.btn_test.configure(state="normal", text=tr("Test Microphone"))
        level = to_dbfs(peak)
        if level > -50:
            message = tr("Signal received on CABLE Input") + f" (peak {level:.0f} dBFS). " + \
                tr("OBS and Discord receive it when CABLE Output is selected as their microphone.")
            self.controller.log("info", f"Microphone test: signal on CABLE Input, peak {level:.1f} dBFS")
            messagebox.showinfo(tr("Test Microphone"), message, parent=self)
        else:
            message = tr("No signal reached CABLE Input. Speak into the phone, then press Send scrcpy Audio to "
                         "CABLE Input or set scrcpy's output to CABLE Input in the Volume Mixer.")
            self.controller.log("warning", f"Microphone test: no signal on CABLE Input (peak {level:.1f} dBFS)")
            messagebox.showwarning(tr("Test Microphone"), message, parent=self)

    def _update_meter(self, running):
        endpoint = self._meter_endpoint() if running else ""
        if endpoint:
            self._meter.enable(endpoint)
            level = to_dbfs(self._meter.peak)
            self.level_bar.set((level + 60) / 60)
            self.level_value.configure(text=f"{level:.0f} dBFS" if level > -60 else "-∞ dBFS")
        else:
            if not self._testing:
                self._meter.disable()
            self.level_bar.set(0)
            self.level_value.configure(text="—")
        return bool(endpoint)
