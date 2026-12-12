"""Mobile Microphone page: VB-CABLE, scrcpy download, audio outputs and other helper actions.

Mixed into gui.mobile_mic_frame.MobileMicFrame.
"""

import os
import subprocess
import webbrowser
import threading
from dataclasses import replace
from tkinter import filedialog, messagebox
from core.app_logger import get_app_dir
from core.mobile_mic import audio_devices
from core.mobile_mic import vbcable
from core.mobile_mic.dependencies import DependencyError, download_scrcpy, fetch_latest_asset
from core.mobile_mic.process_utils import CREATE_NO_WINDOW
from .ui_theme import COLORS
from .mobile_mic_common import VB_CABLE_URL


class MobileMicToolsMixin:
    def route_to_cable(self):
        status = self._cable_status
        if status is not None and status.playback is not None and status.playback.active:
            if not self.controller.is_mic_active():
                messagebox.showinfo(self.app.tr("Send scrcpy Audio to CABLE Input"),
                                    self.app.tr("Start the microphone first: Windows only lists scrcpy while it plays audio."),
                                    parent=self)
                return
            self.controller.route_output(status.playback.endpoint_id, status.playback.friendly_name or "CABLE Input")
            return
        if status is not None and status.state == vbcable.NOT_INSTALLED:
            if messagebox.askyesno("VB-CABLE", self.app.tr("VB-CABLE is not installed. Install it now?"), parent=self):
                self.install_vbcable()
                return
        cable = self._cable_out
        if cable is None or not cable.endpoint_id:
            self.controller.log("warning", f"No virtual audio cable found. Opening {VB_CABLE_URL}")
            try:
                webbrowser.open(VB_CABLE_URL)
            except Exception as error:
                self.controller.log("error", f"Could not open {VB_CABLE_URL}: {error}")
            messagebox.showinfo(
                "VB-CABLE",
                self.app.tr("VB-CABLE is not installed. Install it from the page that just opened, restart Windows "
                            "if the installer asks, then press Refresh Audio Devices."),
                parent=self)
            return
        if not self.controller.is_mic_active():
            messagebox.showinfo(self.app.tr("Send scrcpy Audio to CABLE Input"),
                                self.app.tr("Start the microphone first: Windows only lists scrcpy while it plays audio."),
                                parent=self)
            return
        self.controller.route_output(cable.endpoint_id, cable.label)

    def _open_url(self, url):
        try:
            webbrowser.open(url)
        except Exception as error:
            self.controller.log("error", f"Could not open {url}: {error}")

    @staticmethod
    def _boot_time():
        try:
            import psutil

            return int(psutil.boot_time())
        except Exception:
            return 0

    def refresh_vbcable(self):
        pending = bool(self.controller.settings.vbcable_pending_boot) and \
            self.controller.settings.vbcable_pending_boot == self._boot_time()

        def worker():
            try:
                status = vbcable.detect(pending_reboot=pending)
            except Exception as error:
                status = vbcable.CableStatus(vbcable.INSTALL_FAILED, detail=str(error))
            self.app.call_in_ui(lambda: self._show_vbcable(status))

        threading.Thread(target=worker, name="vbcable-detect", daemon=True).start()

    def _show_vbcable(self, status):
        if self._vb_busy:
            return
        self._cable_status = status
        tr = self.app.tr
        colors = {vbcable.READY: COLORS["success"], vbcable.RESTART_REQUIRED: COLORS["warning"],
                  vbcable.DEVICE_DISABLED: COLORS["warning"], vbcable.INSTALL_FAILED: COLORS["danger"],
                  vbcable.NOT_INSTALLED: COLORS["danger"]}
        self.vb["state"].configure(text=tr(status.state) + (f"\n{tr(status.detail)}" if status.detail else ""),
                                   text_color=colors.get(status.state, COLORS["text"]))

        def describe(endpoint):
            if endpoint is None:
                return "—"
            text = f"{endpoint.friendly_name or endpoint.name}\n{tr(endpoint.state_name.capitalize())}"
            if endpoint.sample_rate:
                text += f" · {endpoint.sample_rate / 1000:g} kHz {endpoint.bits}-bit"
            return text

        self.vb["playback"].configure(text=describe(status.playback))
        self.vb["recording"].configure(text=describe(status.recording))
        self.vb["driver"].configure(text=" ".join(x for x in (status.provider, status.version) if x) or "—")
        installed = status.state in (vbcable.READY, vbcable.DEVICE_DISABLED, vbcable.RESTART_REQUIRED)
        self.btn_install_vb.configure(state="disabled" if installed else "normal")
        if status.state == vbcable.READY and self.controller.settings.vbcable_pending_boot:
            self._commit(replace(self.controller.settings, vbcable_pending_boot=0))

    def install_vbcable(self):
        if self._vb_busy:
            return
        if not messagebox.askyesno(
                self.app.tr("Install VB-CABLE"),
                self.app.tr("Install VB-CABLE Virtual Audio Driver by VB-Audio Software (donationware, "
                            "www.vb-cable.com)?\n\nWindows will ask for administrator permission and to trust the "
                            "VB-Audio driver. A restart may be needed. Streamer Suite runs the original VB-Audio "
                            "setup and never changes Windows security settings."),
                parent=self):
            return
        self._vb_busy = True
        self.btn_install_vb.configure(state="disabled")
        self.vb["state"].configure(text=self.app.tr(vbcable.INSTALLING), text_color=COLORS["text"])
        app_dir = get_app_dir()

        def progress(received, total):
            text = f"{received / 1024:.0f} / {total / 1024:.0f} KB" if total else f"{received / 1024:.0f} KB"
            self.app.call_in_ui(lambda: self.vb_progress.configure(text=self.app.tr("Downloading") + f" {text}"))

        def worker():
            try:
                status = vbcable.install(app_dir, progress=progress, cancel_event=self.app.shutdown_event,
                                         log=self.controller.log)
                error = None
            except vbcable.VbCableError as failure:
                status, error = None, failure
            except Exception as failure:
                status, error = None, vbcable.VbCableError(str(failure))
            self.app.call_in_ui(lambda: self._install_done(status, error))

        threading.Thread(target=worker, name="vbcable-install", daemon=True).start()

    def _install_done(self, status, error):
        self._vb_busy = False
        self.vb_progress.configure(text="")
        tr = self.app.tr
        if error is not None:
            self.controller.log("error", f"VB-CABLE installation failed: {error}")
            self._show_vbcable(vbcable.CableStatus(vbcable.INSTALL_FAILED, detail=str(error)))
            messagebox.showerror(tr("Install VB-CABLE"),
                                 f"{tr(str(error))}\n\n{tr(error.fix)}" if error.fix else tr(str(error)), parent=self)
            return
        self._show_vbcable(status)
        if status.state == vbcable.RESTART_REQUIRED:
            self._commit(replace(self.controller.settings, vbcable_pending_boot=self._boot_time()))
            self.controller.log("warning", "VB-CABLE installed; restart Windows to finish.")
            messagebox.showinfo(tr("Install VB-CABLE"),
                                tr("VB-CABLE was installed. Restart Windows to finish, then open Mobile Microphone "
                                   "again. Streamer Suite will not restart Windows for you."), parent=self)
        elif status.state == vbcable.READY:
            self.controller.log("info", "VB-CABLE is ready: CABLE Input and CABLE Output are available.")
            self.refresh_audio_outputs()

    def open_recording_devices(self):
        try:
            subprocess.Popen(["control.exe", "mmsys.cpl,,1"], shell=False, creationflags=CREATE_NO_WINDOW)
        except OSError as error:
            self.controller.log("error", f"Could not open Recording devices: {error}")

    def copy_command(self):
        command = self.controller.generated_command()
        if not command:
            return
        self.clipboard_clear()
        self.clipboard_append(command)
        self.app.notify_windows("Mobile Microphone", self.app.tr("Command copied to clipboard"))
        self.controller.log("info", "Generated command copied to clipboard")

    def _browse(self, tool):
        path = filedialog.askopenfilename(parent=self, title=f"{tool}.exe",
                                          filetypes=[(f"{tool}.exe", f"{tool}.exe"), ("Programs", "*.exe")])
        if not path:
            return
        if os.path.basename(path).lower() != f"{tool}.exe":
            if not messagebox.askyesno(tool, self.app.tr("The selected file is not named as expected. Use it anyway?"),
                                       parent=self):
                return
        field = "adb_path" if tool == "adb" else "scrcpy_path"
        self._commit(replace(self.controller.settings, **{field: os.path.abspath(path)}))
        self.controller.detect_dependencies()

    def download_scrcpy(self):
        if self._downloading:
            return
        self._downloading = True
        self.download_label.configure(text=self.app.tr("Checking the latest official release..."), text_color=COLORS["muted"])

        def lookup():
            try:
                asset = fetch_latest_asset()
            except Exception as error:
                message = str(error)
                self.app.call_in_ui(lambda: self._download_done(None, message))
                return
            self.app.call_in_ui(lambda: self._confirm_download(asset))

        threading.Thread(target=lookup, name="scrcpy-release", daemon=True).start()

    def _confirm_download(self, asset):
        size_mb = asset.size / (1024 * 1024) if asset.size else 0
        question = (f"{self.app.tr('Download scrcpy from the official GitHub release?')}\n\n"
                    f"{asset.name} ({asset.tag}, {size_mb:.1f} MB)\n{asset.url}\n\n"
                    f"SHA-256: {asset.sha256[:16]}…\n{self.app.tr('The file is verified before it is extracted.')}")
        if not messagebox.askyesno("scrcpy", question, parent=self):
            self._download_done(None, None)
            return
        app_dir = get_app_dir()

        def progress(received, total):
            text = f"{received / 1048576:.1f} / {total / 1048576:.1f} MB" if total else f"{received / 1048576:.1f} MB"
            self.app.call_in_ui(lambda: self.download_label.configure(text=self.app.tr("Downloading") + f" {text}"))

        def worker():
            try:
                path = download_scrcpy(asset, app_dir, progress=progress, cancel_event=self.app.shutdown_event)
            except (DependencyError, OSError, ValueError) as error:
                message = str(error)
                self.app.call_in_ui(lambda: self._download_done(None, message))
                return
            except Exception as error:
                message = str(error)
                self.app.call_in_ui(lambda: self._download_done(None, message))
                return
            self.app.call_in_ui(lambda: self._download_done(path, None))

        threading.Thread(target=worker, name="scrcpy-download", daemon=True).start()

    def _download_done(self, path, error):
        self._downloading = False
        if path:
            self.download_label.configure(text=self.app.tr("Installed") + f": {path}", text_color=COLORS["success"])
            self._commit(replace(self.controller.settings, scrcpy_path=path))
            self.controller.detect_dependencies()
        elif error:
            self.download_label.configure(text=self.app.tr("Download failed") + f": {error}", text_color=COLORS["danger"])
            self.controller.log("error", f"scrcpy download failed: {error}")
        else:
            self.download_label.configure(text="")

    def refresh_audio_outputs(self):
        def worker():
            try:
                endpoints, failure = audio_devices.list_endpoints(), None
            except Exception as error:
                endpoints, failure = [], str(error)
            self.app.call_in_ui(lambda: self._show_audio_outputs(endpoints, failure))

        threading.Thread(target=worker, name="audio-endpoints", daemon=True).start()

    def _show_audio_outputs(self, endpoints, failure):
        lines = []
        for flow, title in (("render", "Output"), ("capture", "Input")):
            items = [e for e in endpoints if e.flow == flow]
            lines.append(f"[{self.app.tr(title)}]")
            lines += [f"  {e.label}" for e in items] or ["  —"]
        if failure:
            lines.append(failure)
        self.output_box.configure(state="normal")
        self.output_box.delete("1.0", "end")
        self.output_box.insert("1.0", "\n".join(lines))
        self.output_box.configure(state="disabled")
        cable_out, cable_in = audio_devices.find_virtual_cable(endpoints)
        self._cable_out = cable_out
        if cable_out:
            self.cable_hint.configure(
                text=self.app.tr("Virtual cable found") + f": {cable_out.label}" + (f" → {cable_in.label}" if cable_in else ""),
                text_color=COLORS["success"])
        else:
            self.cable_hint.configure(
                text=self.app.tr("No virtual audio cable found. The phone's microphone will play on the current output. "
                                 "Use VB-CABLE or another audio routing tool if apps should receive it as a microphone."),
                text_color=COLORS["warning"])
