"""Phone page: Android phone -> scrcpy (audio only) -> Windows.

Ported from ``gui/mobile_mic_frame.py``. Like before, the page only reads the
``MobileMicController`` snapshot and enqueues commands; adb/scrcpy/VB-CABLE
work never runs on the GUI thread.

Refresh policy: 300 ms while the page is visible (100 ms while the level
meter runs), 1.5 s otherwise only to keep the webcam follower and the
microphone meter state correct. The full snapshot is pushed to QML only when
the controller version changed or once per second.
"""

import os
import subprocess
import threading
import time
from dataclasses import replace

from PySide6.QtCore import QObject, Property, QTimer, Slot

from core.app_logger import get_app_dir
from core.mobile_mic import audio_devices
from core.mobile_mic import camera as phone_camera
from core.mobile_mic import controller as ctl
from core.mobile_mic import vbcable
from core.mobile_mic.adb import valid_host, valid_port
from core.mobile_mic.dependencies import SCRCPY_REPOSITORY_URL, DependencyError, download_scrcpy, fetch_latest_asset
from core.mobile_mic.follow import PhoneProcessFollower
from core.mobile_mic.meter import AudioMeter, to_dbfs
from core.mobile_mic.process_utils import CREATE_NO_WINDOW
from core.mobile_mic.scrcpy import (
    AUDIO_CODECS, AUDIO_SOURCES, BITRATE_CODECS, BITRATE_MAX_KBPS, BITRATE_MIN_KBPS, BUFFER_MAX_MS, BUFFER_MIN_MS,
    BUFFER_STEP_MS, OUTPUT_BUFFER_MAX_MS, OUTPUT_BUFFER_MIN_MS, PRESETS, clamp_bitrate, clamp_buffer,
    clamp_output_buffer, usb_buffer_choices,
)
from core.mobile_mic.settings import DEFAULTS, TIMEOUT_MAX_S, TIMEOUT_MIN_S

from ..base import StateObject, as_bool, plain
from ..models import LogModel

MODE_LABELS = (
    ("auto", "Auto Detect"),
    ("usb", "USB ADB"),
    ("usb_tcpip", "USB to Wireless TCP/IP"),
    ("pairing", "Wireless Debugging (Pairing)"),
    ("manual", "Manual IP Connection"),
)
MODE_HINTS = {
    "auto": "Uses a USB phone when one is plugged in, otherwise the remembered Wi-Fi phone.",
    "usb": "Keep the phone plugged in with USB debugging on.",
    "usb_tcpip": "Plug in USB once and press USB to Wi-Fi (Automatic). A plugged-in USB cable is always used "
                 "first; Wi-Fi is the fallback. Phones turn TCP/IP off after a restart.",
    "pairing": "Pair once with the 6-digit code; more secure than legacy TCP/IP.",
    "manual": "Connect to an IP and port you enter (the phone must already listen on it).",
}
BLUE, AMBER = "blue", "amber"
STATE_STYLE = {
    ctl.DISCONNECTED: "muted",
    ctl.DETECTING: BLUE, ctl.DETECTING_IP: BLUE, ctl.ENABLING_TCPIP: BLUE, ctl.CONNECTING_WIRELESS: BLUE,
    ctl.USB_CONNECTED: BLUE, ctl.WIRELESS_CONNECTED: BLUE,
    ctl.WAITING_AUTH: AMBER, ctl.STARTING: AMBER, ctl.RECONNECTING: AMBER, ctl.USB_SETUP_REQUIRED: AMBER,
    ctl.STREAMING: "green",
    ctl.ERROR: "red",
}
URI_VOLUME_MIXER = "ms-settings:apps-volume"
URI_SOUND_SETTINGS = "ms-settings:sound"
VB_CABLE_URL = "https://vb-audio.com/Cable/"
BOOL_SETTINGS = ("auto_detect", "auto_connect", "auto_reconnect", "auto_start", "auto_connect_after_tcpip",
                 "remember_device", "remember_ip", "auto_detect_ip")


def format_duration(seconds):
    if seconds is None:
        return "—"
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def format_bytes(value):
    return "—" if value is None else f"{value / (1024 * 1024):.1f} MB"


def boot_time():
    try:
        import psutil

        return int(psutil.boot_time())
    except Exception:
        return 0


class MobileMicPageController(StateObject):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.controller = app.mobile_mic
        self._seen_version = -1
        self._log_seq = 0
        self._last_full = 0.0
        self._device_choices = []
        self._downloading = False
        self._cable_out = None
        self._cable_status = None
        self._vb_busy = False
        self._testing = False
        self._meter = AudioMeter()
        self._cameras = []
        self._applied_detected_ip = None
        self.log = LogModel(capacity=1500, trim_to=1200, parent=self)
        self._camera = phone_camera.PhoneCamera(self.controller.log,
                                                on_change=lambda: app.call_in_ui(self._render_camera))
        self._camera_follow = PhoneProcessFollower(
            self._camera, lambda: (self.controller.snapshot().get("device") or {}).get("serial"),
            self._start_camera_on, app.mobile_voice.say,
            ("camera_started", "camera_stopped", "camera_error"), log=self.controller.log)
        app.add_phone_busy_check(lambda: self._camera.active)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._fields = {}
        self._started = False
        self._load_settings()

    def _ensure_started(self):
        # Like the Tk page, device/VB-CABLE queries start on the first visit.
        if self._started:
            return
        self._started = True
        self.refresh_audio_outputs()
        self.refresh_vbcable()
        self._render_camera()
        self._timer.start(100)

    def _get_log(self):
        return self.log

    logModel = Property(QObject, _get_log, constant=True)

    # ------------------------------------------------------- settings
    def _load_settings(self):
        tr = self.app.tr
        s = self.controller.settings
        fields = {
            "ip": s.last_device_ip, "tcpip_port": str(s.tcpip_port), "timeout": str(s.connection_timeout),
            "reconnect_limit": str(s.reconnect_max_attempts),
            "buffer": str(s.audio_buffer), "output_buffer": str(s.audio_output_buffer),
            "pair_ip": s.last_device_ip,
            "pair_conn_port": s.last_connection_port if s.connection_mode == "pairing" else "",
        }
        for key, value in fields.items():
            self._fields.setdefault(key, value)
            if key not in ("pair_conn_port",) or value:
                self._fields[key] = value
        self.update_state(
            fields=dict(self._fields),
            modes=[{"key": k, "label": tr(v)} for k, v in MODE_LABELS],
            mode=s.connection_mode, mode_hint=tr(MODE_HINTS.get(s.connection_mode, "")),
            buffer=s.audio_buffer, buffer_min=BUFFER_MIN_MS, buffer_max=BUFFER_MAX_MS, buffer_step=BUFFER_STEP_MS,
            output_buffer_min=OUTPUT_BUFFER_MIN_MS, output_buffer_max=OUTPUT_BUFFER_MAX_MS,
            bitrate=s.audio_bitrate, bitrate_min=BITRATE_MIN_KBPS, bitrate_max=BITRATE_MAX_KBPS,
            require_audio=s.require_audio, wifi_failover=s.wifi_failover, noise_filter=s.noise_filter,
            noise_strength=s.noise_strength, mic_boost=s.mic_boost, noise_engine=s.noise_engine,
            presets=[{"label": label, "value": value} for label, value in PRESETS],
            show_bitrate=s.audio_codec in BITRATE_CODECS,
            **{key: getattr(s, key) for key in BOOL_SETTINGS},
        )
        self._wifi_buffer = s.audio_buffer
        self._publish_buffers()
        self._fill_camera_menus()
        self._refresh_option_lists(force=True)

    def _commit(self, settings):
        settings = settings.normalized()
        self.controller.update_settings(settings)
        self.app.save_mobile_mic_settings(settings)

    def apply_language(self):
        self._seen_version = -1
        self._load_settings()
        if self._cable_status is not None:
            self._show_vbcable(self._cable_status)
        if self._started:
            self._render_camera()

    @Slot(str, str)
    def setField(self, key, value):
        """Text fields are kept here and validated on commit (Enter / focus-out)."""
        self._fields[key] = value or ""
        self.update_state(fields=dict(self._fields))

    def _set_field(self, key, value):
        self._fields[key] = "" if value is None else str(value)
        self.update_state(fields=dict(self._fields))

    @Slot(str)
    def setMode(self, mode):
        if mode not in dict(MODE_LABELS):
            mode = "auto"
        self.update_state(mode=mode, mode_hint=self.app.tr(MODE_HINTS.get(mode, "")))
        self._commit(replace(self.controller.settings, connection_mode=mode))

    @Slot()
    def commitTcpipFields(self):
        current = self.controller.settings
        ip = self._fields.get("ip", "").strip()
        port_text = self._fields.get("tcpip_port", "").strip() or "5555"
        timeout_text = self._fields.get("timeout", "").strip() or "10"
        tr = self.app.tr
        problems = []
        if ip and not valid_host(ip):
            problems.append(tr("Device IP Address is not valid."))
        if not port_text.isdigit() or not 1024 <= int(port_text) <= 65535:
            problems.append(tr("TCP/IP Port must be 1024–65535."))
        if not timeout_text.isdigit() or not TIMEOUT_MIN_S <= int(timeout_text) <= TIMEOUT_MAX_S:
            problems.append(tr("Connection Timeout must be 3–60 seconds."))
        if problems:
            self.controller.log("warning", " ".join(problems))
            self._set_field("tcpip_port", current.tcpip_port)
            self._set_field("timeout", current.connection_timeout)
            if ip and not valid_host(ip):
                self._set_field("ip", current.last_device_ip)
            return
        updated = replace(current, tcpip_port=int(port_text), connection_timeout=int(timeout_text),
                          last_device_ip=ip or current.last_device_ip)
        if updated != current:
            self._commit(updated)

    @Slot(str, bool)
    def setToggle(self, key, value):
        if key not in BOOL_SETTINGS:
            return
        self.update_state({key: bool(value)})
        settings = replace(self.controller.settings, **{key: bool(value)})
        self._commit(settings.privacy_filtered())

    @Slot(bool)
    def setFailover(self, enabled):
        def commit():
            self._commit(replace(self.controller.settings, wifi_failover=enabled))
            self.update_state(wifi_failover=enabled)
            if enabled:
                self.controller.log("info", "Wi-Fi backup on: USB first, Wi-Fi when the cable is unplugged.")

        if enabled:
            self._confirm_tcpip_security(commit, on_no=lambda: self.update_state(wifi_failover=False))
        else:
            commit()

    @Slot(int)
    def setUsbBuffer(self, value):
        """USB buffer shared by the microphone and Screen Share; a microphone
        that runs on USB restarts with it right away."""
        value = clamp_buffer(value)
        if value == self.controller.settings.usb_audio_buffer:
            return
        self._commit(replace(self.controller.settings, usb_audio_buffer=value))
        self._publish_buffers()
        self.controller.apply_buffer(wireless=False)

    @Slot(bool)
    def setNoiseFilter(self, on):
        on = bool(on)
        if on == self.controller.settings.noise_filter:
            return
        self._commit(replace(self.controller.settings, noise_filter=on))
        self.update_state(noise_filter=on)
        self.controller.log("info", "Noise filter of the phone microphone is " + ("on" if on else "off"))
        self.controller.apply_noise_filter()

    @Slot(str)
    def setNoiseEngine(self, engine):
        self._set_filter_options(noise_engine=engine)

    @Slot(str)
    def setNoiseStrength(self, strength):
        self._set_filter_options(noise_strength=strength)

    @Slot(float)
    def setMicBoost(self, percent):
        self._set_filter_options(mic_boost=percent)

    def _set_filter_options(self, **change):
        settings = replace(self.controller.settings, **change).normalized()
        if settings != self.controller.settings:
            self._commit(settings)
            self.controller.apply_filter_options()
        self.update_state(noise_strength=settings.noise_strength, mic_boost=settings.mic_boost,
                          noise_engine=settings.noise_engine)

    def toggleNoiseFilterByKey(self):
        """Shortcut: the window may be hidden, so say the result."""
        self.setNoiseFilter(not self.controller.settings.noise_filter)
        self.app.notify_windows("Phone", self.app.tr("Phone microphone noise filter is on" if self.controller.settings.noise_filter
                                                     else "Phone microphone noise filter is off"))

    def _publish_buffers(self):
        """Both buffers can also change on the Screen Share page."""
        s = self.controller.settings
        self.update_state(usb_buffer=s.usb_audio_buffer, usb_buffers=usb_buffer_choices(s.usb_audio_buffer))
        if s.audio_buffer != self._wifi_buffer:  # leave a slider being dragged alone
            self._wifi_buffer = s.audio_buffer
            self._set_field("buffer", s.audio_buffer)
            self.update_state(buffer=s.audio_buffer)

    @Slot()
    def commitReconnectLimit(self):
        text = self._fields.get("reconnect_limit", "").strip()
        current = self.controller.settings
        if not text.isdigit() or int(text) > 100:
            self._set_field("reconnect_limit", current.reconnect_max_attempts)
            self.controller.log("warning", "Max Reconnect Attempts must be 0-100.")
            return
        if int(text) != current.reconnect_max_attempts:
            self._commit(replace(current, reconnect_max_attempts=int(text)))

    # ------------------------------------------------------- audio
    @Slot(float)
    def setBufferPreview(self, value):
        self._set_field("buffer", clamp_buffer(value))
        self.update_state(buffer=clamp_buffer(value))

    @Slot()
    def commitBufferEntry(self):
        value = clamp_buffer(self._fields.get("buffer") or self.controller.settings.audio_buffer)
        self.update_state(buffer=value)
        self._set_field("buffer", value)
        self._audio_changed()

    @Slot(int)
    def applyPreset(self, value):
        self.update_state(buffer=clamp_buffer(value))
        self._set_field("buffer", clamp_buffer(value))
        self._audio_changed()

    @Slot(str)
    def setSource(self, value):
        self.update_state(source=value)
        self._audio_changed()

    @Slot(str)
    def setCodec(self, value):
        self.update_state(codec=value)
        self._audio_changed()

    @Slot(float)
    def setBitrate(self, value):
        self.update_state(bitrate=clamp_bitrate(value))

    @Slot()
    def commitAudio(self):
        self._audio_changed()

    @Slot(bool)
    def setRequireAudio(self, value):
        self.update_state(require_audio=bool(value))
        self._audio_changed()

    def _audio_changed(self):
        current = self.controller.settings
        source = self.get("source") or current.audio_source
        codec = self.get("codec") or current.audio_codec
        updated = replace(
            current, audio_source=source, audio_codec=codec,
            audio_buffer=clamp_buffer(self.get("buffer", current.audio_buffer)),
            audio_output_buffer=clamp_output_buffer(self._fields.get("output_buffer") or current.audio_output_buffer),
            audio_bitrate=clamp_bitrate(self.get("bitrate", current.audio_bitrate)),
            require_audio=bool(self.get("require_audio", current.require_audio)),
        )
        self._set_field("output_buffer", updated.audio_output_buffer)
        self.update_state(show_bitrate=codec in BITRATE_CODECS)
        if updated == current:
            return
        self._commit(updated)
        self._wifi_buffer = self.controller.settings.audio_buffer
        if updated.audio_buffer != current.audio_buffer and self.controller.apply_buffer(wireless=True):
            return  # a microphone on Wi-Fi restarts with the new buffer (and any other change)
        if replace(updated, audio_buffer=current.audio_buffer) != current and self.controller.is_mic_active():
            self.controller.log("info", "Audio settings changed: press Restart Microphone to apply them.")

    def _option_label(self, value, text):
        label = self.app.tr(text)
        if value in ("mic", "raw"):
            label += " — " + self.app.tr("Default")
        return label

    def _refresh_option_lists(self, force=False, snapshot=None):
        snapshot = snapshot or self.controller.snapshot()
        settings = self.controller.settings
        sources = tuple(snapshot["audio_sources"]) or (settings.audio_source,)
        codecs = tuple(snapshot["audio_codecs"]) or (settings.audio_codec,)
        if not force and (sources, codecs) == getattr(self, "_option_values", None):
            return
        self._option_values = (sources, codecs)
        source_items = [(v, t) for v, t in AUDIO_SOURCES if v in sources]
        codec_items = [(v, t) for v, t in AUDIO_CODECS if v in codecs]
        chosen_source = settings.audio_source if settings.audio_source in sources else source_items[0][0]
        chosen_codec = settings.audio_codec if settings.audio_codec in codecs else codec_items[0][0]
        self.update_state(
            sources=[{"key": v, "label": self._option_label(v, t)} for v, t in source_items],
            codecs=[{"key": v, "label": self._option_label(v, t)} for v, t in codec_items],
            source=chosen_source, codec=chosen_codec, show_bitrate=chosen_codec in BITRATE_CODECS,
        )
        if snapshot["audio_sources"] and (chosen_source, chosen_codec) != (settings.audio_source, settings.audio_codec):
            self.controller.log("warning", "Saved audio option is not supported by this scrcpy; using a supported one.")
            self._commit(replace(settings, audio_source=chosen_source, audio_codec=chosen_codec))

    @Slot()
    def resetAudio(self):
        self._commit(self.controller.settings.reset_audio())
        self._fields.clear()
        self._load_settings()

    @Slot()
    def resetSettings(self):
        def confirmed():
            current = self.controller.settings
            keep = {name: getattr(current, name) for name in (
                "adb_path", "scrcpy_path", "tcpip_warning_ack", "vbcable_pending_boot", "last_device_serial",
                "last_usb_serial", "last_connection", "last_device_ip", "last_connection_port", "last_mdns_name",
                "last_serialno", "last_manufacturer", "last_model", "last_name")}
            self._commit(replace(DEFAULTS, **keep))
            self._fields.clear()
            self._load_settings()

        self.app.ask("Reset Settings", "Reset Mobile Microphone settings to their defaults? Tool locations and the "
                                       "remembered device are kept.", confirmed)

    # ------------------------------------------------------ actions
    def _confirm_tcpip_security(self, then, on_no=None):
        settings = self.controller.settings
        if settings.tcpip_warning_ack:
            then()
            return

        def accepted():
            self._commit(replace(self.controller.settings, tcpip_warning_ack=True))
            then()

        self.app.ask("Enable ADB TCP/IP",
                     "Legacy ADB TCP/IP lets any device on the same network try to connect to the phone's debugging "
                     "port until you disable it or restart the phone. Use it only on a private, trusted network. "
                     "Wireless debugging with pairing is more secure.\n\nContinue?",
                     accepted, on_no, kind="warning")

    @Slot(str)
    def command(self, name):
        """Plain controller commands (no arguments, no confirmation)."""
        actions = {
            "refresh_devices": self.controller.refresh_devices,
            "start_adb_server": self.controller.start_adb_server,
            "connect_usb": self.controller.connect_usb,
            "disconnect": self.controller.disconnect,
            "reconnect": self.controller.reconnect,
            "detect_ip": self.controller.detect_ip,
            "disable_tcpip": self.controller.disable_tcpip,
            "cancel": self.controller.cancel_operation,
            "start_mic": self.controller.start_mic,
            "stop_mic": self.controller.stop_mic,
            "restart_mic": self.controller.restart_mic,
            "detect_dependencies": self.controller.detect_dependencies,
            "developer_options": lambda: self.controller.open_android_settings("developer"),
            "wireless_debugging": lambda: self.controller.open_android_settings("wireless_debugging"),
            "volume_mixer": lambda: self._open_uri(URI_VOLUME_MIXER),
            "sound_settings": lambda: self._open_uri(URI_SOUND_SETTINGS),
            "recording_devices": self.open_recording_devices,
            "refresh_audio": lambda: (self.refresh_audio_outputs(), self.refresh_vbcable()),
            "vbcable_site": lambda: self.app.openUrl(vbcable.WEBSITE),
            "vbcable_donate": lambda: self.app.openUrl(vbcable.DONATE_URL),
        }
        action = actions.get(name)
        if action is not None:
            action()

    def _open_uri(self, uri):
        self.app.open_uri(uri, lambda error: self.controller.log("error", f"Could not open {uri}: {error}"))

    @Slot()
    def usbToWifi(self):
        self.commitTcpipFields()
        self._confirm_tcpip_security(self.controller.usb_to_wifi)

    @Slot()
    def enableTcpip(self):
        self.commitTcpipFields()
        self._confirm_tcpip_security(self.controller.enable_tcpip)

    @Slot()
    def pair(self):
        f = self._fields
        self.controller.pair(f.get("pair_ip", "").strip(), f.get("pair_port", "").strip(),
                             f.get("pair_code", "").strip(), f.get("pair_conn_port", "").strip())
        self._set_field("pair_code", "")  # single use: not kept in the UI either

    @Slot()
    def connectWireless(self):
        f = self._fields
        if self.controller.settings.connection_mode == "usb_tcpip":
            host, port = f.get("ip", "").strip(), f.get("tcpip_port", "").strip()
        else:
            host, port = f.get("pair_ip", "").strip(), f.get("pair_conn_port", "").strip()
            if not host:
                host = f.get("ip", "").strip()
        if host and not valid_host(host) or port and not valid_port(port):
            self.app.inform("Connect Wireless", self.app.tr("Enter a valid IP address and port."), kind="warning")
            return
        self.controller.connect_wireless(host, port)

    @Slot(str)
    def selectDevice(self, serial):
        self.controller.select_device(serial or "")

    @Slot()
    def copyCommand(self):
        command = self.controller.generated_command()
        if not command:
            return
        self.app.copyText(command)
        self.app.notify_windows("Mobile Microphone", self.app.tr("Command copied to clipboard"))
        self.controller.log("info", "Generated command copied to clipboard")

    def open_recording_devices(self):
        try:
            subprocess.Popen(["control.exe", "mmsys.cpl,,1"], shell=False, creationflags=CREATE_NO_WINDOW)
        except OSError as error:
            self.controller.log("error", f"Could not open Recording devices: {error}")

    @Slot()
    def routeToCable(self):
        tr = self.app.tr
        title = "Send scrcpy Audio to CABLE Input"
        status = self._cable_status
        if status is not None and status.playback is not None and status.playback.active:
            if not self.controller.is_mic_active():
                self.app.inform(title, tr("Start the microphone first: Windows only lists scrcpy while it plays audio."))
                return
            self.controller.route_output(status.playback.endpoint_id, status.playback.friendly_name or "CABLE Input")
            return
        if status is not None and status.state == vbcable.NOT_INSTALLED:
            self.app.ask("VB-CABLE", "VB-CABLE is not installed. Install it now?", self.installVbcable)
            return
        cable = self._cable_out
        if cable is None or not cable.endpoint_id:
            self.controller.log("warning", f"No virtual audio cable found. Opening {VB_CABLE_URL}")
            self.app.openUrl(VB_CABLE_URL)
            self.app.inform("VB-CABLE", tr("VB-CABLE is not installed. Install it from the page that just opened, "
                                           "restart Windows if the installer asks, then press Refresh Audio Devices."))
            return
        if not self.controller.is_mic_active():
            self.app.inform(title, tr("Start the microphone first: Windows only lists scrcpy while it plays audio."))
            return
        self.controller.route_output(cable.endpoint_id, cable.label)

    # ------------------------------------------------------ VB-CABLE
    def refresh_vbcable(self):
        settings = self.controller.settings
        pending = bool(settings.vbcable_pending_boot) and settings.vbcable_pending_boot == boot_time()

        def work():
            try:
                return vbcable.detect(pending_reboot=pending)
            except Exception as error:
                return vbcable.CableStatus(vbcable.INSTALL_FAILED, detail=str(error))

        self.app.run_task(work, self._show_vbcable)

    def _show_vbcable(self, status):
        if self._vb_busy:
            return
        self._cable_status = status
        tr = self.app.tr
        styles = {vbcable.READY: "success", vbcable.RESTART_REQUIRED: "warning", vbcable.DEVICE_DISABLED: "warning",
                  vbcable.INSTALL_FAILED: "danger", vbcable.NOT_INSTALLED: "danger"}

        def describe(endpoint):
            if endpoint is None:
                return "—"
            text = f"{endpoint.friendly_name or endpoint.name}\n{tr(endpoint.state_name.capitalize())}"
            if endpoint.sample_rate:
                text += f" · {endpoint.sample_rate / 1000:g} kHz {endpoint.bits}-bit"
            return text

        installed = status.state in (vbcable.READY, vbcable.DEVICE_DISABLED, vbcable.RESTART_REQUIRED)
        self.update_state(vb={
            "state": tr(status.state) + (f"\n{tr(status.detail)}" if status.detail else ""),
            "style": styles.get(status.state, "text"),
            "playback": describe(status.playback), "recording": describe(status.recording),
            "driver": " ".join(x for x in (status.provider, status.version) if x) or "—",
            "can_install": not installed, "progress": "",
        })
        if status.state == vbcable.READY and self.controller.settings.vbcable_pending_boot:
            self._commit(replace(self.controller.settings, vbcable_pending_boot=0))

    @Slot()
    def installVbcable(self):
        if self._vb_busy:
            return
        self.app.ask("Install VB-CABLE",
                     "Install VB-CABLE Virtual Audio Driver by VB-Audio Software (donationware, www.vb-cable.com)?"
                     "\n\nWindows will ask for administrator permission and to trust the VB-Audio driver. A restart "
                     "may be needed. Streamer Suite runs the original VB-Audio setup and never changes Windows "
                     "security settings.", self._install_vbcable_confirmed)

    def _install_vbcable_confirmed(self):
        self._vb_busy = True
        vb = dict(self.get("vb") or {})
        vb.update(state=self.app.tr(vbcable.INSTALLING), style="text", can_install=False)
        self.update_state(vb=vb)
        app_dir = get_app_dir()

        def progress(received, total):
            text = f"{received / 1024:.0f} / {total / 1024:.0f} KB" if total else f"{received / 1024:.0f} KB"
            self.app.call_in_ui(lambda: self._vb_progress(self.app.tr("Downloading") + f" {text}"))

        def work():
            try:
                return vbcable.install(app_dir, progress=progress, cancel_event=self.app.shutdown_event,
                                       log=self.controller.log), None
            except vbcable.VbCableError as failure:
                return None, failure
            except Exception as failure:
                return None, vbcable.VbCableError(str(failure))

        self.app.run_task(work, lambda result: self._install_done(*result))

    def _vb_progress(self, text):
        vb = dict(self.get("vb") or {})
        vb["progress"] = text
        self.update_state(vb=vb)

    def _install_done(self, status, error):
        self._vb_busy = False
        tr = self.app.tr
        if error is not None:
            self.controller.log("error", f"VB-CABLE installation failed: {error}")
            self._show_vbcable(vbcable.CableStatus(vbcable.INSTALL_FAILED, detail=str(error)))
            message = f"{tr(str(error))}\n\n{tr(error.fix)}" if getattr(error, "fix", None) else tr(str(error))
            self.app.inform("Install VB-CABLE", message, kind="error")
            return
        self._show_vbcable(status)
        if status.state == vbcable.RESTART_REQUIRED:
            self._commit(replace(self.controller.settings, vbcable_pending_boot=boot_time()))
            self.controller.log("warning", "VB-CABLE installed; restart Windows to finish.")
            self.app.inform("Install VB-CABLE", tr("VB-CABLE was installed. Restart Windows to finish, then open "
                                                   "Mobile Microphone again. Streamer Suite will not restart Windows "
                                                   "for you."))
        elif status.state == vbcable.READY:
            self.controller.log("info", "VB-CABLE is ready: CABLE Input and CABLE Output are available.")
            self.refresh_audio_outputs()

    # ---------------------------------------------------- phone webcam
    def _camera_settings(self):
        s = self.controller.settings
        return phone_camera.CameraSettings(camera_id=s.camera_id, facing=s.camera_facing, max_size=s.camera_max_size,
                                           aspect=s.camera_aspect, fps=s.camera_fps)

    def _fill_camera_menus(self):
        tr = self.app.tr
        s = self.controller.settings
        cameras = [{"key": f"facing:{facing}", "label": tr(label), "id": "", "facing": facing}
                   for facing, label in phone_camera.FACINGS]
        for info in self._cameras:
            facing = info.facing if info.facing in ("front", "back") else "front"
            cameras.append({"key": f"id:{info.camera_id}", "label": info.label, "id": info.camera_id,
                            "facing": facing})
        current = next((c["key"] for c in cameras if (s.camera_id and c["id"] == s.camera_id)
                        or (not s.camera_id and not c["id"] and c["facing"] == s.camera_facing)), "facing:front")
        self.update_state(camera={
            "cameras": cameras, "camera": current,
            "sizes": [{"key": v, "label": label} for v, label in phone_camera.SIZES], "size": s.camera_max_size,
            "aspects": [{"key": v, "label": tr(label)} for v, label in phone_camera.ASPECTS], "aspect": s.camera_aspect,
            "fps_choices": [{"key": fps, "label": f"{fps} fps"} for fps in phone_camera.FPS_CHOICES], "fps": s.camera_fps,
        })

    @Slot(str, "QVariant")
    def setCamera(self, key, value):
        value = plain(value)
        s = self.controller.settings
        camera = dict(self.get("camera") or {})
        if key == "camera":
            entry = next((c for c in camera.get("cameras", []) if c["key"] == value), None)
            if entry is None:
                return
            updated = replace(s, camera_id=entry["id"], camera_facing=entry["facing"])
        elif key == "size":
            updated = replace(s, camera_max_size=int(value))
        elif key == "aspect":
            updated = replace(s, camera_aspect=str(value))
        elif key == "fps":
            updated = replace(s, camera_fps=int(value))
        else:
            return
        self._commit(updated)
        self._fill_camera_menus()
        if self._camera.active:
            self.controller.log("info", "Camera settings changed: press Stop Camera, then Start Camera to apply them.")

    def _camera_target(self):
        snap = self.controller.snapshot()
        serial = (snap.get("device") or {}).get("serial")
        return snap.get("scrcpy_path"), snap.get("adb_path"), serial

    @Slot()
    def refreshCameras(self):
        scrcpy_path, adb_path, serial = self._camera_target()
        if not scrcpy_path or not serial:
            self.app.inform("Phone Webcam", self.app.tr("Connect the phone first."))
            return
        self.update_state(camera_listing=True)

        def work():
            try:
                cameras, output = phone_camera.list_cameras(scrcpy_path, adb_path, serial)
                error = "" if cameras else (output.strip().splitlines() or ["No cameras listed"])[-1]
            except Exception as failure:
                cameras, error = [], str(failure)
            return cameras, error

        self.app.run_task(work, lambda result: self._cameras_listed(*result))

    def _cameras_listed(self, cameras, error):
        self.update_state(camera_listing=False)
        self._cameras = cameras
        if error:
            self.controller.log("warning", f"Could not list phone cameras: {error}")
        else:
            self.controller.log("info", "Phone cameras: " + "; ".join(c.label for c in cameras))
        self._fill_camera_menus()

    @property
    def camera_active(self):
        return self._camera.active or bool(self.get("camera_starting"))

    @Slot()
    def startCamera(self):
        self._ensure_started()  # the tray menu can start it before the page was opened
        scrcpy_path, _adb, serial = self._camera_target()
        if not scrcpy_path or not serial:
            self.app.inform("Phone Webcam", self.app.tr("Connect the phone first."))
            return
        self.update_state(camera_starting=True)
        self._camera_follow.started()
        threading.Thread(target=lambda: self._start_camera_on(serial), name="phone-camera-start", daemon=True).start()

    def _start_camera_on(self, serial):
        self.controller.prepare_standby()
        if not self._camera_follow.want:
            return False  # stopped while the Wi-Fi backup was being prepared
        scrcpy_path, adb_path, current = self._camera_target()
        serial = current or serial
        return self._camera.start(scrcpy_path, adb_path, serial, self._camera_settings(), self.controller.capabilities)

    @Slot()
    def stopCamera(self):
        self._camera_follow.stopped()
        threading.Thread(target=self._camera.stop, name="phone-camera-stop", daemon=True).start()

    @Slot()
    def openObs(self):
        tr = self.app.tr
        path = phone_camera.obs_path()
        if not path:
            self.app.ask("Phone Webcam", "OBS Studio is not installed. Open the OBS download page?",
                         lambda: self.app.openUrl("https://obsproject.com/download"))
            return
        if phone_camera.obs_running():
            self.app.inform("Phone Webcam", tr("OBS is already running. Press Start Virtual Camera in OBS "
                                               "(Controls panel)."))
            return
        try:
            phone_camera.launch_obs(path, start_virtual_camera=True)
            self.controller.log("info", "Opened OBS with --startvirtualcam")
        except OSError as error:
            self.controller.log("error", f"Could not open OBS: {error}")
        QTimer.singleShot(3000, self._render_camera)

    def _render_camera(self):
        tr = self.app.tr
        camera = self._camera
        styles = {phone_camera.RUNNING: "success", phone_camera.FAILED: "danger", phone_camera.STARTING: "warning"}

        def obs_status():
            if not phone_camera.obs_path():
                return tr("OBS Studio is not installed")
            if not phone_camera.obs_virtual_camera_registered():
                return tr("OBS is installed; Virtual Camera is not registered yet (start it once in OBS)")
            return tr("Available") + (" · " + tr("OBS is running") if phone_camera.obs_running() else "")

        self.update_state(camera_state={
            "text": tr(camera.state) + (f"\n{tr(camera.detail)}" if camera.detail else ""),
            "style": styles.get(camera.state, "text"), "active": camera.active,
        }, camera_starting=False)
        # obs_* helpers read the registry / process list: keep them off the GUI thread.
        self.app.run_task(obs_status, lambda text: self.update_state(camera_obs=text))

    # -------------------------------------------------- mic test/meter
    def _meter_endpoint(self):
        status = self._cable_status
        if status is None or status.playback is None or not status.playback.active:
            return ""
        return status.playback.endpoint_id

    @Slot()
    def testMicrophone(self):
        tr = self.app.tr
        endpoint = self._meter_endpoint()
        if not endpoint:
            self.app.inform("Test Microphone", tr("VB-CABLE is not ready. Install or enable it first."))
            return
        if not self.controller.is_mic_active():
            self.app.inform("Test Microphone", tr("Start the microphone first."))
            return
        if self._testing:
            return
        self._testing = True
        self.update_state(testing=True)
        self.app.run_task(lambda: self._meter.measure(endpoint, 5.0, stop_event=self.app.shutdown_event),
                          self._test_done)

    def _test_done(self, peak):
        tr = self.app.tr
        self._testing = False
        self.update_state(testing=False)
        level = to_dbfs(peak)
        if level > -50:
            message = (tr("Signal received on CABLE Input") + f" (peak {level:.0f} dBFS). "
                       + tr("OBS and Discord receive it when CABLE Output is selected as their microphone."))
            self.controller.log("info", f"Microphone test: signal on CABLE Input, peak {level:.1f} dBFS")
            self.app.inform("Test Microphone", message)
        else:
            message = tr("No signal reached CABLE Input. Speak into the phone, then press Send scrcpy Audio to "
                         "CABLE Input or set scrcpy's output to CABLE Input in the Volume Mixer.")
            self.controller.log("warning", f"Microphone test: no signal on CABLE Input (peak {level:.1f} dBFS)")
            self.app.inform("Test Microphone", message, kind="warning")

    def _update_meter(self, running):
        endpoint = self._meter_endpoint() if running else ""
        if endpoint:
            self._meter.enable(endpoint)
            level = to_dbfs(self._meter.peak)
            self.update_state(level=max(0.0, min(1.0, (level + 60) / 60)),
                              level_text=f"{level:.0f} dBFS" if level > -60 else "-∞ dBFS")
        else:
            if not self._testing:
                self._meter.disable()
            self.update_state(level=0.0, level_text="—")
        return bool(endpoint)

    # ------------------------------------------------- dependencies
    @Slot(str)
    def browseTool(self, tool):
        if tool not in ("adb", "scrcpy"):
            return

        def chosen(path):
            def use():
                field = "adb_path" if tool == "adb" else "scrcpy_path"
                self._commit(replace(self.controller.settings, **{field: os.path.abspath(path)}))
                self.controller.detect_dependencies()

            if os.path.basename(path).lower() != f"{tool}.exe":
                self.app.ask(tool, "The selected file is not named as expected. Use it anyway?", use)
            else:
                use()

        self.app.pick_file(f"{tool}.exe", [f"{tool}.exe ({tool}.exe)", "Programs (*.exe)"], chosen)

    @Slot()
    def downloadScrcpy(self):
        if self._downloading:
            return
        self._downloading = True
        self.update_state(download={"text": self.app.tr("Checking the latest official release..."), "style": "muted"})
        self.app.run_task(fetch_latest_asset, self._confirm_download,
                          lambda error: self._download_done(None, str(error)))

    def _confirm_download(self, asset):
        tr = self.app.tr
        size_mb = asset.size / (1024 * 1024) if asset.size else 0
        question = (f"{tr('Download scrcpy from the official GitHub release?')}\n\n"
                    f"{asset.name} ({asset.tag}, {size_mb:.1f} MB)\n{asset.url}\n\n"
                    f"SHA-256: {asset.sha256[:16]}…\n{tr('The file is verified before it is extracted.')}")
        app_dir = get_app_dir()

        def progress(received, total):
            text = f"{received / 1048576:.1f} / {total / 1048576:.1f} MB" if total else f"{received / 1048576:.1f} MB"
            self.app.call_in_ui(lambda: self.update_state(
                download={"text": tr("Downloading") + f" {text}", "style": "muted"}))

        def work():
            return download_scrcpy(asset, app_dir, progress=progress, cancel_event=self.app.shutdown_event)

        def start():
            self.app.run_task(work, lambda path: self._download_done(path, None),
                              lambda error: self._download_done(None, str(error)))

        self.app.ask("scrcpy", question, start, lambda: self._download_done(None, None))

    def _download_done(self, path, error):
        self._downloading = False
        tr = self.app.tr
        if path:
            self.update_state(download={"text": tr("Installed") + f": {path}", "style": "success"})
            self._commit(replace(self.controller.settings, scrcpy_path=path))
            self.controller.detect_dependencies()
        elif error:
            self.update_state(download={"text": tr("Download failed") + f": {error}", "style": "danger"})
            self.controller.log("error", f"scrcpy download failed: {error}")
        else:
            self.update_state(download={"text": "", "style": "muted"})

    def _get_repo(self):
        return SCRCPY_REPOSITORY_URL

    scrcpyRepository = Property(str, _get_repo, constant=True)

    # -------------------------------------------------- audio devices
    def refresh_audio_outputs(self):
        def work():
            try:
                return audio_devices.list_endpoints(), None
            except Exception as error:
                return [], str(error)

        self.app.run_task(work, lambda result: self._show_audio_outputs(*result))

    def _show_audio_outputs(self, endpoints, failure):
        tr = self.app.tr
        lines = []
        for flow, title in (("render", "Output"), ("capture", "Input")):
            items = [e for e in endpoints if e.flow == flow]
            lines.append(f"[{tr(title)}]")
            lines += [f"  {e.label}" for e in items] or ["  —"]
        if failure:
            lines.append(failure)
        cable_out, cable_in = audio_devices.find_virtual_cable(endpoints)
        self._cable_out = cable_out
        if cable_out:
            hint = {"text": tr("Virtual cable found") + f": {cable_out.label}"
                    + (f" → {cable_in.label}" if cable_in else ""), "style": "success"}
        else:
            hint = {"text": tr("No virtual audio cable found. The phone's microphone will play on the current output. "
                               "Use VB-CABLE or another audio routing tool if apps should receive it as a microphone."),
                    "style": "warning"}
        self.update_state(audio_devices="\n".join(lines), cable_hint=hint)

    # ---------------------------------------------------------- tick
    def ui_active_changed(self, _active):
        if self._started:
            self._reschedule()

    def page_shown(self, _first):
        self._ensure_started()
        self._seen_version = -1
        self._reschedule()

    def _visible(self):
        return self.app.page_active("mobilemic")

    def _reschedule(self):
        if self._visible():
            self._timer.start(0)

    @Slot()
    def _tick(self):
        if self.app.shutdown_event.is_set():
            self._timer.stop()
            return
        visible = self._visible()
        self._camera_follow.poll()  # also while hidden: follow USB <-> Wi-Fi
        metering = self._update_meter(visible and self.controller.is_mic_active())
        if visible:
            now = time.monotonic()
            version = self.controller.version
            if version != self._seen_version or now - self._last_full >= 1.0:
                self._seen_version = version
                self._last_full = now
                self._render(self.controller.snapshot())
                self._append_logs()
        self._timer.setInterval((100 if metering else 300) if visible else 1500)

    def _append_logs(self):
        entries = self.controller.logs_since(self._log_seq)
        if not entries:
            return
        self._log_seq = entries[-1][0]
        lines = [f"{stamp} [{level.upper()}] {message}" for _seq, stamp, level, message in entries if level != "debug"]
        if lines:
            self.log.append_lines(lines)

    @Slot()
    def clearLog(self):
        self.log.clear()

    def _standby_text(self, value):
        if value.startswith("Ready ("):
            return self.app.tr("Wi-Fi backup ready") + value[5:]
        return self.app.tr(value)

    def _render(self, s):
        tr = self.app.tr
        self._publish_buffers()
        state = s["state"]
        badge = tr(state)
        if state == ctl.RECONNECTING and s.get("next_retry_in") is not None:
            badge += f" ({s['next_retry_in']}s)"
        device = s["device"]
        status_text = tr(state)
        if s["message"] and state not in (ctl.STREAMING,):
            status_text += " · " + tr(s["message"])
        info = {
            "name": device.get("name"), "manufacturer": device.get("manufacturer"), "model": device.get("model"),
            "android": device.get("android"), "serial": device.get("serial"), "ip": device.get("ip"),
            "port": device.get("port"), "connection": tr(s["connection_type"]) if s["connection_type"] else "",
            "status": status_text, "authorization": tr(s["authorization"]) if s["authorization"] else "",
            "adb_version": s["adb_version"], "scrcpy_version": s["scrcpy_version"],
        }
        info = {key: (str(value) if value else "—") for key, value in info.items()}

        devices = []
        seen = set()
        for row in s["devices"]:
            label = f"{row['model'] or row['serial']} · {row['connection'].upper()} · {row['state']}"
            if label in seen:
                label += f" ({row['serial']})"
            seen.add(label)
            devices.append({"key": row["serial"], "label": label})
        selected = s["selected_serial"] if any(d["key"] == s["selected_serial"] for d in devices) else \
            (devices[0]["key"] if devices else "")

        operation = s["operation"]
        if operation:
            progress = operation["step"] / max(1, operation["total"])
            progress_text = {"text": f"{tr(operation['name'])}: {operation['step']}/{operation['total']} "
                                     f"{tr(operation['label'])}", "style": "text"}
        else:
            progress = 1.0 if s["can_unplug_usb"] else 0.0
            if s["can_unplug_usb"]:
                progress_text = {"text": tr("Connected over Wi-Fi. You can unplug the USB cable."), "style": "success"}
            elif state == ctl.USB_SETUP_REQUIRED:
                progress_text = {"text": tr(s["message"]), "style": "warning"}
            elif state == ctl.ERROR and s["error_reason"]:
                progress_text = {"text": tr(s["error_reason"]) + (f" — {s['message']}" if s["message"] else ""),
                                 "style": "danger"}
            else:
                progress_text = {"text": "", "style": "muted"}
        busy = bool(s["busy"] or operation)
        running = s["pid"] is not None
        active = state in (ctl.STARTING, ctl.STREAMING, ctl.RECONNECTING) or running
        codec = dict(AUDIO_CODECS).get(s["audio_codec"], s["audio_codec"])
        source = dict(AUDIO_SOURCES).get(s["audio_source"], s["audio_source"])
        cable = self._cable_status
        status = [
            ("ADB Server Status", tr(s["adb_status"])),
            ("Device Authorization", tr(s["authorization"]) if s["authorization"] else "—"),
            ("USB Connection Status", tr(s["usb_status"])),
            ("Wireless Connection Status", tr(s["wireless_status"])),
            ("TCP/IP Activation Status", tr(s["tcpip_status"])),
            ("Wi-Fi Backup", self._standby_text(s.get("wifi_standby", "Off"))),
            ("Device IP Address", device.get("ip") or "—"), ("Connection Port", device.get("port") or "—"),
            ("scrcpy Process Status", tr(s["scrcpy_status"])),
            ("scrcpy Output Device", tr(s["output_route"]) if s["output_route"] else tr("Not set by Streamer Suite")),
            ("Audio Signal", tr("Not measured (process running)") if running else "—"),
            ("VB-CABLE Status", tr(cable.state) if cable else "—"),
            ("Audio Output Device", cable.playback.friendly_name if cable and cable.playback else "—"),
            ("Audio Input Device", cable.recording.friendly_name if cable and cable.recording else "—"),
            ("Audio Source", tr(source)), ("Audio Codec", codec), ("Configured Audio Buffer", f"{s['audio_buffer']} ms"),
            ("Connected Duration", format_duration(s["connected_seconds"])),
            ("Reconnection Count", str(s["reconnect_count"])),
            ("Process CPU Usage", f"{s['cpu']:.1f} %" if s["cpu"] is not None else "—"),
            ("Process RAM Usage", format_bytes(s["ram"])),
        ]
        self.update_state(
            badge=badge, badge_style=STATE_STYLE.get(state, "muted"), info=info,
            devices=devices, selected_device=selected, progress=progress, progress_text=progress_text,
            busy=busy, can_cancel=busy or state in (ctl.RECONNECTING, ctl.WAITING_AUTH),
            can_start=not (active or busy), can_stop=active, can_restart=running or state == ctl.STREAMING,
            status=[{"label": tr(label), "value": str(value)} for label, value in status],
            last_error=s["last_error"] or "",
            deps={
                "adb": (s["adb_path"] or tr("Not found")) + (f"\n{s['adb_version']}" if s["adb_version"] else ""),
                "scrcpy": (s["scrcpy_path"] or tr("Not found"))
                + (f"\nscrcpy {s['scrcpy_version']}" if s["scrcpy_version"] else ""),
                "files": tr(s["scrcpy_files"]) if s["scrcpy_files"] else "—",
            },
            command_text=s["command"],
            filter_running=s["noise_filter"] if running else "off",
        )
        self._refresh_option_lists(snapshot=s)
        if device.get("ip") and not self._fields.get("ip", "").strip():
            self._set_field("ip", device["ip"])
        detected = s.get("detected_ip")
        if detected and detected != self._applied_detected_ip:
            self._applied_detected_ip = detected
            self._set_field("ip", detected)
            if not self._fields.get("pair_ip", "").strip():
                self._set_field("pair_ip", detected)

    def shutdown(self):
        self._timer.stop()
        self._meter.shutdown()
        self._camera_follow.stopped()
        self._camera.stop()
