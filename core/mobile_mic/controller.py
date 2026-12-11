"""Mobile Microphone controller: one background worker, no busy loops.

All adb/scrcpy work runs on a single worker thread that sleeps on a command
queue with a timeout. The GUI only enqueues commands and reads
``snapshot()``; it never waits on a subprocess.

Connection modes
  usb        USB ADB.
  usb_tcpip  Legacy ``adb tcpip``: enabled over an authorized USB transport,
             then ``adb connect IP:5555``. Phones turn it off on reboot.
  pairing    Android 11+ Wireless debugging (pair once, port changes).
  manual     ``adb connect IP:PORT`` to an address the user typed.
  auto       USB first, then the remembered wireless device.
"""

import os
import queue
import subprocess
import threading
import time
from collections import deque
from dataclasses import replace

from .adb import (
    AdbClient, AdbError, classify_connect_error, format_address, is_wireless_serial,
    split_address, valid_host, valid_port,
)
from .audio_routing import route_process_output
from .dependencies import locate_adb, locate_scrcpy, verify_scrcpy_files
from .process_utils import CREATE_NO_WINDOW, run_hidden
from .scrcpy import WIRELESS_MODES, build_command, detect_capabilities, display_command, hint_for_line, validate_settings

# Modes that use USB ADB first and Wi-Fi only as the fallback.
USB_FIRST_MODES = ("usb", "auto", "usb_tcpip")

DISCONNECTED = "Disconnected"
DETECTING = "Detecting Device"
WAITING_AUTH = "Waiting for Authorization"
USB_CONNECTED = "USB Connected"
DETECTING_IP = "Detecting IP Address"
ENABLING_TCPIP = "Enabling TCP/IP"
CONNECTING_WIRELESS = "Connecting Wireless"
WIRELESS_CONNECTED = "Wireless Connected"
STARTING = "Starting Audio"
STREAMING = "Streaming"
RECONNECTING = "Reconnecting"
USB_SETUP_REQUIRED = "USB Setup Required"
ERROR = "Error"
CONNECTED_STATES = (USB_CONNECTED, WIRELESS_CONNECTED)
ALL_STATES = (DISCONNECTED, DETECTING, WAITING_AUTH, USB_CONNECTED, DETECTING_IP, ENABLING_TCPIP,
              CONNECTING_WIRELESS, WIRELESS_CONNECTED, STARTING, STREAMING, RECONNECTING,
              USB_SETUP_REQUIRED, ERROR)

# Failure reasons shown to the user (translated by the GUI).
NO_USB_DEVICE = "No USB Device Found"
USB_DEBUGGING_OFF = "USB Debugging Not Enabled"
AUTH_REQUIRED = "USB Authorization Required"
IP_NOT_FOUND = "Device IP Address Not Found"
TCPIP_FAILED = "TCP/IP Activation Failed"
MULTIPLE_DEVICES = "Multiple Devices Detected"
DEVICE_MISMATCH = "Different Device Detected"
ADB_UNAVAILABLE = "ADB Not Available"
CANCELLED = "Operation Cancelled"
RECONNECT_LIMIT = "Reconnect Limit Reached"

USB_TO_WIFI_STEPS = (
    "Detect USB Device",
    "Check USB Authorization",
    "Detect Device IP Address",
    "Enable ADB TCP/IP",
    "Wait for ADB Transport",
    "Connect via Wi-Fi",
    "Verify Wireless Connection",
    "Save Device Information",
    "Ready to Start Microphone",
)

STREAMING_GRACE_S = 3.0
FAILOVER_POLL_S = 1.0  # USB <-> Wi-Fi check while Wi-Fi backup is on
STANDBY_RETRY_S = 15.0  # how often a missing Wi-Fi standby is retried
TCPIP_SETTLE_S = 8.0  # adbd restarts after "adb tcpip": USB drops briefly
QUICK_CONNECT_S = 3
DEVICE_POLL_STREAMING_S = 5.0
DEVICE_POLL_IDLE_S = 10.0
METRICS_POLL_S = 2.0
WATCHDOG_MISSES = 2
BACKOFF_STEPS = (1, 2, 5, 10, 20, 30)
AUTH_WAIT_S = 60
LOG_LIMIT = 400


def backoff_delay(attempt):
    """Seconds before reconnect ``attempt`` (1-based): 1, 2, 5, ... max 30."""
    index = max(0, min(attempt - 1, len(BACKOFF_STEPS) - 1))
    return BACKOFF_STEPS[index]


class OperationFailed(Exception):
    def __init__(self, reason, detail=""):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


class MobileMicController:
    USER_INTENT = (
        "connect_usb", "connect_wireless", "pair", "enable_tcpip", "usb_to_wifi", "disable_tcpip",
        "start_mic", "restart_mic", "reconnect", "detect_ip", "open_settings", "auto_connect",
    )

    def __init__(self, app_dir, settings, logger, on_settings_changed=None,
                 runner=run_hidden, popen=subprocess.Popen, clock=time.monotonic,
                 adb_factory=AdbClient, sleep=None, router=route_process_output, announce=None):
        self.app_dir = app_dir
        # Spoken alerts (gTTS) are optional: the GUI passes VoiceAlerts.say.
        self.announce = announce or (lambda key: None)
        # True while Screen Share or the Phone Webcam use the phone, so the
        # Wi-Fi standby never restarts adbd under them.
        self.extra_activity = lambda: False
        self._route = router
        self.logger = logger
        self.on_settings_changed = on_settings_changed
        self._runner = runner
        self._popen = popen
        self._clock = clock
        self._adb_factory = adb_factory
        self._lock = threading.RLock()
        self._commands = queue.Queue()
        self._thread = None
        self._shutdown = threading.Event()
        self._cancel = threading.Event()
        # Injectable wait used inside operations (tests replace it).
        self._wait = sleep or (lambda seconds: self._cancel.wait(seconds))
        self._settings = settings
        self._logs = deque(maxlen=LOG_LIMIT)
        self._log_seq = 0
        self._version = 0

        self.adb = None
        self.capabilities = None
        self._process = None
        self._process_started_at = None
        self._ps_process = None
        self._want_connected = False
        self._want_stream = False
        self._reconnect_at = None
        self._reconnect_attempt = 0
        self._next_device_poll = 0.0
        self._next_metrics = 0.0
        self._next_failover = 0.0
        self._next_standby_try = 0.0
        self._failover_grace_until = 0.0
        self._standby_announced = ""
        self._watchdog_misses = 0
        self._selected_serial = ""

        self._state = {
            "state": DISCONNECTED,
            "message": "",
            "error_reason": "",
            "last_error": "",
            "operation": None,
            "busy": False,
            "adb_path": "",
            "adb_version": "",
            "adb_status": "Not checked",
            "scrcpy_path": "",
            "scrcpy_version": "",
            "scrcpy_files": "",
            "scrcpy_status": "Not running",
            "mdns": False,
            "devices": [],
            "device": {},
            "connection_type": "",
            "authorization": "",
            "usb_status": "Not connected",
            "wireless_status": "Not connected",
            "tcpip_status": "Unknown",
            "wifi_standby": "Off",
            "audio_codec": settings.audio_codec,
            "audio_buffer": settings.audio_buffer,
            "audio_source": settings.audio_source,
            "streaming_since": None,
            "reconnect_count": 0,
            "next_retry_in": None,
            "cpu": None,
            "ram": None,
            "pid": None,
            "command": "",
            "output_route": "",
            "audio_sources": (),
            "audio_codecs": (),
            "can_unplug_usb": False,
        }

    # ================================================================ API
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._shutdown.clear()
        self._thread = threading.Thread(target=self._run, name="mobile-mic", daemon=True)
        self._thread.start()
        self._enqueue("detect")

    def startup(self):
        """Called once at app launch: honour Auto Connect / Auto Start."""
        self.start()
        settings = self.settings
        if settings.enabled and (settings.auto_connect or settings.auto_start):
            self._enqueue("auto_connect")

    @property
    def settings(self):
        with self._lock:
            return self._settings

    def update_settings(self, settings):
        with self._lock:
            self._settings = settings
            if not self._process:
                self._state.update(audio_codec=settings.audio_codec, audio_buffer=settings.audio_buffer,
                                   audio_source=settings.audio_source)
            self._refresh_command()
            self._touch()

    def select_device(self, serial):
        with self._lock:
            self._selected_serial = serial or ""
            self._refresh_command()
            self._touch()

    def detect_dependencies(self):
        self._enqueue("detect")

    def refresh_devices(self):
        self._enqueue("refresh")

    def start_adb_server(self):
        self._enqueue("start_server")

    def connect_usb(self):
        self._enqueue("connect_usb")

    def enable_tcpip(self):
        self._enqueue("enable_tcpip")

    def usb_to_wifi(self):
        self._enqueue("usb_to_wifi")

    def disable_tcpip(self):
        self._cancel_reconnect()
        self._enqueue("disable_tcpip")

    def detect_ip(self):
        self._enqueue("detect_ip")

    def pair(self, host, pairing_port, code, connect_port=""):
        self._enqueue("pair", host, pairing_port, code, connect_port)

    def connect_wireless(self, host="", port=""):
        self._enqueue("connect_wireless", host, port)

    def reconnect(self):
        self._enqueue("reconnect")

    def open_android_settings(self, screen):
        self._enqueue("open_settings", screen)

    def route_output(self, endpoint_id, label):
        """Ask Windows to play scrcpy's audio on ``endpoint_id`` (per app)."""
        self._enqueue("route_output", endpoint_id, label)

    def disconnect(self):
        self._cancel.set()  # interrupt a running operation or reconnect at once
        self._cancel_reconnect(stop_stream=True)
        self._enqueue("disconnect")

    def cancel_operation(self):
        self._cancel.set()

    def start_mic(self):
        self._enqueue("start_mic")

    def stop_mic(self):
        self._cancel.set()
        with self._lock:
            self._want_stream = False
            self._reconnect_at = None
        self._enqueue("stop_mic")

    def restart_mic(self):
        self._enqueue("restart_mic")

    def toggle_mic(self):
        if self.is_mic_active():
            self.stop_mic()
        else:
            self.start_mic()

    def is_mic_active(self):
        with self._lock:
            return self._want_stream or self._process is not None

    def shutdown(self, timeout=3.0):
        self._cancel.set()
        with self._lock:
            self._want_stream = False
            self._want_connected = False
            self._reconnect_at = None
        self._shutdown.set()
        self._commands.put(("shutdown",))
        thread = self._thread
        if thread and getattr(thread, "join", None) and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout)
        self._kill_process()

    def snapshot(self):
        with self._lock:
            data = dict(self._state)
            data["devices"] = list(data["devices"])
            data["device"] = dict(data["device"])
            data["operation"] = dict(data["operation"]) if data["operation"] else None
            data["selected_serial"] = self._selected_serial
            data["version"] = self._version
            data["log_seq"] = self._log_seq
            since = data["streaming_since"]
            data["connected_seconds"] = max(0, int(self._clock() - since)) if since is not None else None
            if self._reconnect_at is not None:
                data["next_retry_in"] = max(0, int(round(self._reconnect_at - self._clock())))
            return data

    @property
    def version(self):
        with self._lock:
            return self._version

    def logs_since(self, seq):
        with self._lock:
            return [entry for entry in self._logs if entry[0] > seq]

    def log(self, level, message):
        """Add a line to the module log (thread-safe)."""
        self._log(level, message)

    def generated_command(self):
        with self._lock:
            return self._state["command"]

    # ============================================================= worker
    def _enqueue(self, *command):
        # Only a new user intent lifts a pending Stop/Disconnect/Cancel.
        if command[0] in self.USER_INTENT:
            self._cancel.clear()
        if command[0] != "detect" and not (self._thread and self._thread.is_alive()):
            self.start()
        self._commands.put(command)

    def _cancel_reconnect(self, stop_stream=False):
        with self._lock:
            self._reconnect_at = None
            self._want_connected = False
            if stop_stream:
                self._want_stream = False

    def _run(self):
        while not self._shutdown.is_set():
            try:
                command = self._commands.get(timeout=self._idle_timeout())
            except queue.Empty:
                command = None
            if self._shutdown.is_set():
                break
            try:
                if command is not None:
                    self._handle(command)
                self._tick()
            except Exception as error:  # Keep the worker alive whatever happens.
                self._log("error", f"Unexpected error: {error}")
                self._set(state=ERROR, last_error=str(error), busy=False, operation=None)
        self._kill_process()

    def _idle_timeout(self):
        now = self._clock()
        with self._lock:
            deadlines = []
            if self._process is not None:
                deadlines += [self._next_metrics, self._next_device_poll]
                if self._state["state"] == STARTING:
                    deadlines.append(self._process_started_at + STREAMING_GRACE_S)
            elif self._want_connected and self._state["state"] in CONNECTED_STATES:
                deadlines.append(self._next_device_poll)
            if self._reconnect_at is not None:
                deadlines.append(min(self._reconnect_at, now + 1.0))  # 1 s countdown updates
        if not deadlines:
            return 30.0
        return max(0.05, min(30.0, min(deadlines) - now))

    def _handle(self, command):
        name, args = command[0], command[1:]
        handler = getattr(self, f"_cmd_{name}", None)
        if handler is None:
            return
        try:
            handler(*args)
        except OperationFailed as failure:
            self._finish_failure(failure)

    def _finish_failure(self, failure):
        self._set(operation=None, busy=False)
        if failure.reason == CANCELLED:
            self._log("info", "Operation cancelled")
            self._set(state=self._resting_state(), message=CANCELLED, error_reason="", last_error="")
            return
        self._fail(failure.reason, failure.detail)

    def _tick(self):
        now = self._clock()
        if self._failover_active() and now >= self._next_failover and now >= self._failover_grace_until \
                and self._state["device"].get("serial") and self._reconnect_at is None:
            self._next_failover = now + FAILOVER_POLL_S
            self._failover_check()
        process = self._process
        if process is not None:
            if self._state["state"] == STARTING and now - self._process_started_at >= STREAMING_GRACE_S:
                if process.poll() is None:
                    self._reconnect_attempt = 0
                    self._set(state=STREAMING, streaming_since=self._state["streaming_since"] or now,
                              message="scrcpy is running; the audio signal itself is not measured",
                              next_retry_in=None)
                    self._log("info", "scrcpy audio session running")
                    self.announce("mic_started")
            if now >= self._next_metrics:
                self._sample_metrics()
                self._next_metrics = now + METRICS_POLL_S
            if now >= self._next_device_poll:
                self._next_device_poll = now + DEVICE_POLL_STREAMING_S
                self._watchdog()
        elif self._want_connected and self._state["state"] in CONNECTED_STATES and now >= self._next_device_poll:
            self._next_device_poll = now + DEVICE_POLL_IDLE_S
            self._watchdog()
        if self._reconnect_at is not None:
            if now >= self._reconnect_at:
                self._reconnect_at = None
                self._attempt_reconnect()
            else:
                self._touch()

    # ========================================================== commands
    def _cmd_shutdown(self):
        self._shutdown.set()

    def _cmd_detect(self):
        settings = self.settings
        scrcpy_path = locate_scrcpy(settings.scrcpy_path, self.app_dir)
        adb_path = locate_adb(settings.adb_path, scrcpy_path)
        updates = {"scrcpy_path": scrcpy_path or "", "adb_path": adb_path or ""}
        if adb_path:
            self.adb = self._adb_factory(adb_path, runner=self._runner)
            version = self.adb.version()
            if version:
                self.adb.start_server()  # no-op when a server already runs
                updates.update(adb_version=version, adb_status="Running")
            else:
                updates.update(adb_version="", adb_status="adb did not respond")
                self.adb = None
        else:
            self.adb = None
            updates.update(adb_version="", adb_status="Not found")
        if scrcpy_path:
            caps = detect_capabilities(scrcpy_path, runner=self._runner)
            self.capabilities = caps
            missing, verified = verify_scrcpy_files(scrcpy_path)
            updates.update(
                scrcpy_version=caps.version_text or "unknown",
                audio_sources=caps.audio_sources,
                audio_codecs=caps.audio_codecs,
                scrcpy_files=("Missing: " + ", ".join(missing)) if missing else ("Complete" if verified else "Not verifiable (shim)"),
            )
            if missing:
                self._log("error", "scrcpy files missing next to scrcpy.exe: " + ", ".join(missing))
            if not caps.supports_audio:
                updates["last_error"] = "scrcpy 2.0 or newer is required for audio"
                self._log("error", f"scrcpy {caps.version_text or '?'} does not support audio forwarding")
        else:
            self.capabilities = None
            updates.update(scrcpy_version="", audio_sources=(), audio_codecs=(), scrcpy_files="")
        self._set(**updates)
        if not adb_path:
            self._log("warning", "adb was not found. Choose adb.exe or download scrcpy (it includes adb).")
        if not scrcpy_path:
            self._log("warning", "scrcpy was not found. Choose scrcpy.exe or download it from GitHub.")
        if adb_path or scrcpy_path:
            self._log("info", f"adb: {adb_path or '-'} {updates.get('adb_version', '')} | "
                              f"scrcpy: {scrcpy_path or '-'} {updates.get('scrcpy_version', '')}")
        self._refresh_command()
        if self.adb:
            self._refresh_devices()

    def _cmd_start_server(self):
        if self.adb is None:
            self._cmd_detect()
            return
        result = self.adb.start_server()
        self._set(adb_status="Running" if result.ok else "Error")
        self._log("info" if result.ok else "error", "ADB server ready" if result.ok else f"adb start-server: {result.output}")
        self._refresh_devices()

    def _cmd_refresh(self):
        if self.adb is None:
            self._cmd_detect()
            return
        self._refresh_devices()

    def _cmd_auto_connect(self):
        """Startup: reconnect the remembered phone, or the only phone found
        (Auto Detect Device). Waits quietly when nothing is around."""
        settings = self.settings
        self._require_adb()
        self._want_connected = True
        if settings.auto_start:
            self._want_stream = True
        devices = self._refresh_devices()
        if not settings.has_remembered_device:
            ready = [d for d in devices if d.ready]
            if settings.auto_detect and len(ready) == 1:
                self._on_connected(ready[0])
                if self._want_stream:
                    self._cmd_start_mic()
                return
        if not self._try_reconnect():
            if settings.auto_reconnect:
                self._schedule_reconnect("Waiting for the phone")
            else:
                self._want_connected = False
                self._want_stream = False
        elif self._want_stream:
            self._cmd_start_mic()

    def _cmd_connect_usb(self):
        self._require_adb()
        self._set(busy=True, state=DETECTING, message="Looking for a USB device", error_reason="", last_error="")
        device = self._pick_usb_device(self._refresh_devices())
        device = self._await_authorization(device)
        self._want_connected = True
        self._on_connected(device)
        self._set(busy=False)

    def _cmd_enable_tcpip(self):
        self._tcpip_flow(connect=self.settings.auto_connect_after_tcpip, start_after=False, name="Enable ADB TCP/IP")

    def _cmd_usb_to_wifi(self):
        self._tcpip_flow(connect=True, start_after=self.settings.auto_start, name="USB to Wi-Fi (Automatic)")

    def _tcpip_flow(self, connect, start_after, name):
        """Legacy TCP/IP over an authorized USB transport.

        Success is never taken from an exit code: every stage re-reads
        ``adb devices`` and the final wireless transport must be in state
        ``device`` and report the same ``ro.serialno`` as the USB phone.
        """
        self._require_adb()
        settings = self.settings
        port = int(settings.tcpip_port)
        timeout = int(settings.connection_timeout)
        total = len(USB_TO_WIFI_STEPS) if connect else 5
        self._set(busy=True, error_reason="", last_error="", can_unplug_usb=False)
        self._want_stream = False
        self._kill_process()

        self._step(name, 1, total, DETECTING)
        usb_device = self._pick_usb_device(self._refresh_devices())

        self._step(name, 2, total, WAITING_AUTH if usb_device.state == "unauthorized" else DETECTING)
        usb_device = self._await_authorization(usb_device)
        usb_serial = usb_device.serial
        details = self.adb.device_details(usb_serial)
        serialno = details.get("serialno", "")

        self._step(name, 3, total, DETECTING_IP)
        if settings.auto_detect_ip or not valid_host(settings.last_device_ip):
            ip, iface = self.adb.detect_ip(usb_serial)
        else:
            ip, iface = settings.last_device_ip, "configured"
        self._check_cancel()
        if not ip:
            raise OperationFailed(IP_NOT_FOUND, "Connect the phone to the same Wi-Fi network as this PC, then try again.")
        self._log("info", f"Phone IP {ip} on {iface}")
        self._set(device=dict(self._state["device"], ip=ip), detected_ip=ip)

        self._step(name, 4, total, ENABLING_TCPIP)
        accepted, output = self.adb.tcpip(usb_serial, port)
        if not accepted:
            raise OperationFailed(TCPIP_FAILED, output.strip() or "adb tcpip gave no confirmation")
        self._log("info", f"adb tcpip {port}: {output.strip()}")

        self._step(name, 5, total, ENABLING_TCPIP)
        # adbd restarts: the USB transport drops and returns. Some phones keep
        # it down until replugged, which is not an error for Wi-Fi use.
        self._wait(1.0)
        returned = self._wait_for(lambda devs: any(d.serial == usb_serial and d.ready for d in devs), timeout)
        if not returned:
            self._log("info", "USB transport did not return yet (normal on some phones)")
        self._set(tcpip_status=f"Enabled on port {port} (not yet verified)")

        address = format_address(ip, port)
        self._remember(last_usb_serial=usb_serial, last_device_ip=ip, last_connection_port=str(port),
                       last_serialno=serialno, last_connection="usb_tcpip")
        if not connect:
            self._set(state=USB_CONNECTED if returned else DISCONNECTED, operation=None, busy=False,
                      message=f"TCP/IP enabled on port {port}. Press Connect Wireless to use {address}.")
            return

        self._step(name, 6, total, CONNECTING_WIRELESS)
        self._connect_address(address, timeout, attempts=3)

        self._step(name, 7, total, CONNECTING_WIRELESS)
        wifi_device = self._verify_transport(address, timeout, expected_serialno=serialno)
        self._set(tcpip_status=f"Enabled on port {port}")

        self._step(name, 8, total, WIRELESS_CONNECTED)
        with self._lock:
            self._selected_serial = address
            self._settings = replace(self._settings, connection_mode="usb_tcpip")
        self._want_connected = True
        self._on_connected(wifi_device)
        if self.on_settings_changed:
            self.on_settings_changed(self.settings)

        self._step(name, 9, total, WIRELESS_CONNECTED)
        self._set(operation=None, busy=False, can_unplug_usb=True,
                  message="Connected over Wi-Fi. You can unplug the USB cable.")
        self._log("info", f"Connected over Wi-Fi at {address}. The USB cable can be unplugged.")
        if start_after:
            self._cmd_start_mic()

    def _cmd_disable_tcpip(self):
        """Return adbd to USB mode (``adb usb``) and verify Wi-Fi is gone."""
        self._require_adb()
        timeout = int(self.settings.connection_timeout)
        self._kill_process()
        self._want_stream = False
        self._cancel_reconnect()
        self._set(busy=True, operation=None, error_reason="", last_error="", streaming_since=None)
        devices = self._refresh_devices()
        settings = self.settings
        remembered = (format_address(settings.last_device_ip, settings.last_connection_port)
                      if settings.last_device_ip and valid_port(settings.last_connection_port) else "")
        target = None
        for candidate in (self._state["device"].get("serial", ""), self._selected_serial, remembered,
                          settings.last_usb_serial):
            hit = next((d for d in devices if candidate and d.serial == candidate and d.ready), None)
            if hit:
                target = hit
                break
        if target is None:
            raise OperationFailed(ADB_UNAVAILABLE, "No authorized ADB transport to this phone. Plug in USB or connect Wi-Fi first.")
        wireless = [d.serial for d in devices if d.connection == "wireless" and split_address(d.serial)[0]
                    and (d.serial == target.serial or split_address(d.serial)[0] == settings.last_device_ip)]
        accepted, output = self.adb.usb(target.serial)
        if not accepted:
            raise OperationFailed("TCP/IP Disable Failed", output.strip() or "adb usb gave no confirmation")
        self._log("info", f"adb -s {target.serial} usb: {output.strip()}")
        gone = self._wait_for(lambda devs: not any(d.serial in wireless and d.ready for d in devs), timeout)
        for serial in wireless:
            self.adb.disconnect(serial)  # drop lingering "offline" entries
        if not gone:
            raise OperationFailed("TCP/IP Disable Failed", "The wireless transport is still connected.")
        self._set(tcpip_status="Disabled", can_unplug_usb=False, device={}, connection_type="", authorization="")
        with self._lock:
            self._selected_serial = ""
            if self._settings.connection_mode == "usb_tcpip":
                self._settings = replace(self._settings, connection_mode="auto")
        if self.on_settings_changed:
            self.on_settings_changed(self.settings)
        devices = self._refresh_devices()
        usb_back = [d for d in devices if d.connection == "usb" and d.ready]
        if usb_back:
            self._on_connected(usb_back[0])
        self._set(state=USB_CONNECTED if usb_back else DISCONNECTED, busy=False,
                  message="ADB TCP/IP is off. Plug in the USB cable to connect again.")
        self._log("info", "ADB TCP/IP disabled; the wireless transport is gone")

    def _cmd_detect_ip(self):
        self._require_adb()
        devices = self._refresh_devices()
        serial = self._state["device"].get("serial") or self._selected_serial
        device = next((d for d in devices if d.serial == serial and d.ready), None)
        if device is None:
            ready = [d for d in devices if d.ready]
            if len(ready) > 1:
                raise OperationFailed(MULTIPLE_DEVICES, "Select one device first.")
            if not ready:
                raise OperationFailed(NO_USB_DEVICE, "Connect the phone over USB to read its IP address.")
            device = ready[0]
        previous = self._state["state"]
        self._set(state=DETECTING_IP, busy=True)
        ip, iface = self.adb.detect_ip(device.serial)
        if not ip:
            raise OperationFailed(IP_NOT_FOUND, "The phone has no local network address. Connect it to Wi-Fi.")
        self._log("info", f"Detected IP {ip} on {iface}")
        self._set(device=dict(self._state["device"], ip=ip), detected_ip=ip, busy=False,
                  state=previous if previous != DETECTING_IP else DISCONNECTED)
        self._remember(last_device_ip=ip)

    def _cmd_pair(self, host, pairing_port, code, connect_port):
        self._require_adb()
        host = (host or "").strip()
        code = (code or "").strip()
        if not valid_host(host) or not valid_port(pairing_port):
            raise OperationFailed("Invalid Address", "Enter the phone's IP address and the pairing port shown on the phone.")
        if not code.isdigit() or len(code) != 6:
            raise OperationFailed("Invalid Pairing Code", "The pairing code is the 6-digit code shown on the phone.")
        if connect_port and str(connect_port).strip() == str(pairing_port).strip():
            raise OperationFailed("Invalid Address", "The pairing port and the connection port are different numbers.")
        self._set(state=CONNECTING_WIRELESS, message="Pairing...", busy=True, error_reason="", last_error="")
        address = format_address(host, pairing_port)
        self._log("info", f"Pairing with {address}")  # the code is never logged
        success, guid, output = self.adb.pair(address, code)
        del code
        if not success:
            raise OperationFailed("Pairing Failed", (output or "").strip() or "no response")
        self._log("info", f"Paired {guid}".strip())
        with self._lock:
            self._settings = replace(self._settings, connection_mode="pairing")
        self._remember(last_mdns_name=guid, last_device_ip=host, last_connection="pairing")
        if self.on_settings_changed:
            self.on_settings_changed(self.settings)
        self._cmd_connect_wireless(host, connect_port)

    def _cmd_connect_wireless(self, host="", port=""):
        """Manual IP / Wireless debugging connect. Wireless debugging never
        assumes port 5555; a missing port is looked up with mDNS."""
        self._require_adb()
        settings = self.settings
        host = (host or settings.last_device_ip or "").strip()
        port = str(port or "").strip()
        mode = settings.connection_mode
        if not port:
            if mode == "usb_tcpip":
                port = str(settings.tcpip_port)
            elif mode != "pairing":
                port = settings.last_connection_port
        self._set(state=CONNECTING_WIRELESS, busy=True, message="Connecting over Wi-Fi", error_reason="", last_error="")
        if host and valid_host(host) and valid_port(port):
            address = format_address(host, port)
        elif mode == "pairing":
            address = self._mdns_address()
            if address is None:
                raise OperationFailed("Connection Port Not Found",
                                      "Enter the connection port shown under Wireless debugging (it is not 5555).")
        else:
            raise OperationFailed("Invalid Address", "Enter a valid IP address and port.")
        timeout = int(settings.connection_timeout)
        self._connect_address(address, timeout, attempts=1)
        device = self._verify_transport(address, timeout, expected_serialno=self._expected_serialno(address))
        a_host, a_port = split_address(address)
        if mode not in WIRELESS_MODES:
            with self._lock:
                self._settings = replace(self._settings, connection_mode="manual")
            if self.on_settings_changed:
                self.on_settings_changed(self.settings)
        self._remember(last_device_ip=a_host, last_connection_port=str(a_port),
                       last_connection=self.settings.connection_mode)
        self._want_connected = True
        with self._lock:
            self._selected_serial = address
        self._on_connected(device)
        self._set(busy=False)
        if self._want_stream:
            self._cmd_start_mic()

    def _cmd_reconnect(self):
        self._want_connected = True
        self._reconnect_attempt = 0
        self._kill_process()
        self._set(state=RECONNECTING, message="Reconnecting", busy=True)
        connected = self._try_reconnect()
        self._set(busy=False)
        if not connected:
            if self._state["state"] == ERROR:
                return
            if self.settings.auto_reconnect:
                self._schedule_reconnect("Phone not reachable")
            elif self._state["state"] != USB_SETUP_REQUIRED:
                self._fail("Reconnect Failed", self._state["last_error"] or "Phone not reachable")
        elif self._want_stream:
            self._launch_scrcpy()

    def _cmd_open_settings(self, screen):
        self._require_adb()
        devices = self._refresh_devices()
        serial = self._state["device"].get("serial") or self._selected_serial
        device = next((d for d in devices if d.serial == serial and d.ready), None)
        if device is None:
            ready = [d for d in devices if d.ready]
            if len(ready) != 1:
                raise OperationFailed(MULTIPLE_DEVICES if ready else NO_USB_DEVICE,
                                      "Connect and select one authorized phone first.")
            device = ready[0]
        ok, detail = self.adb.open_settings(device.serial, screen)
        if ok:
            self._log("info", f"Opened {detail} on the phone")
        else:
            self._log("warning", f"The phone did not open that screen: {detail}. Open Settings > Developer options manually.")

    def _cmd_route_output(self, endpoint_id, label):
        process = self._process
        if process is None or process.poll() is not None:
            self._log("warning", "Start the microphone first: Windows only lists scrcpy while it plays audio.")
            self._set(output_route="Start the microphone first")
            return
        result = self._route(process.pid, endpoint_id)
        if result.ok:
            self._log("info", f"scrcpy output set to {label} ({result.detail})")
            self._set(output_route=label)
        else:
            self._log("error", f"Could not set scrcpy output to {label}: {result.detail}. "
                               "Set it in the Windows Volume Mixer instead.")
            self._set(output_route="Not set (use the Volume Mixer)")

    def _cmd_disconnect(self):
        self._kill_process()
        serial = self._state["device"].get("serial", "")
        if serial and is_wireless_serial(serial) and self.adb is not None and split_address(serial)[0]:
            ok, output = self.adb.disconnect(serial)
            self._log("info", f"Disconnected {serial}" if ok else f"adb disconnect: {output}")
            if self.settings.connection_mode == "usb_tcpip":
                self._log("info", "The phone still listens on its TCP/IP port. Use Disable ADB TCP/IP to turn it off.")
        self._set(state=DISCONNECTED, device={}, connection_type="", authorization="", message="", busy=False,
                  next_retry_in=None, streaming_since=None, operation=None, can_unplug_usb=False)
        self._cancel.clear()
        if self.adb is not None:
            try:
                self._refresh_devices()
            except OperationFailed:
                pass

    def _cmd_start_mic(self):
        if self._process is not None and self._process.poll() is None:
            self._log("info", "Microphone is already running")
            return
        self._require_adb()
        settings = self.settings
        problems = validate_settings(settings.audio(), self.capabilities)
        if problems:
            raise OperationFailed("Audio Settings Not Supported", "; ".join(problems))
        self._want_stream = True
        device = self._state["device"]
        if not device.get("serial") or not self._device_ready(device["serial"]):
            self._want_connected = True
            self._set(state=DETECTING, message="Looking for the phone", busy=True)
            connected = self._try_reconnect()
            self._set(busy=False)
            if not connected:
                if self._cancel.is_set() or self._state["state"] == ERROR:
                    return
                if settings.auto_reconnect:
                    self._schedule_reconnect("Waiting for the phone")
                else:
                    self._want_stream = False
                    if self._state["state"] != USB_SETUP_REQUIRED:
                        self._fail("No Device Connected", self._state["last_error"] or "Connect the phone first.")
                return
        self._launch_scrcpy()

    def _cmd_stop_mic(self):
        stopped = self._kill_process()
        self._want_stream = False
        self._reconnect_at = None
        self._set(state=self._resting_state(), message="Microphone stopped" if stopped else "", busy=False,
                  streaming_since=None, next_retry_in=None, operation=None)
        if stopped:
            self._log("info", "Microphone stopped")
            self.announce("mic_stopped")
        self._cancel.clear()

    def _cmd_restart_mic(self):
        self._kill_process()
        self._set(streaming_since=None)
        self._cmd_start_mic()

    def _cmd_process_exited(self, process, code):
        if process is not self._process:
            return  # an older process we already replaced or stopped
        with self._lock:
            self._process = None
            self._ps_process = None
        self._set(scrcpy_status=f"Exited (code {code})", pid=None, cpu=None, ram=None, streaming_since=None)
        if not self._want_stream:
            return
        self._log("warning", f"scrcpy stopped unexpectedly (exit code {code})")
        if self._failover_active() and self._failover_check():
            return  # USB unplugged: already running again over Wi-Fi
        self.announce("mic_error")
        if self.settings.auto_reconnect:
            self._want_connected = True
            self._schedule_reconnect("Audio stopped; reconnecting")
        else:
            self._want_stream = False
            self._fail("scrcpy Stopped", self._state["last_error"] or f"scrcpy exited with code {code}")

    # =========================================================== helpers
    def _require_adb(self):
        if self.adb is None:
            self._cmd_detect()
        if self.adb is None:
            raise OperationFailed(ADB_UNAVAILABLE, "Set the adb.exe location or download scrcpy (it includes adb).")

    def _check_cancel(self):
        if self._cancel.is_set() or self._shutdown.is_set():
            raise OperationFailed(CANCELLED)

    def _step(self, name, index, total, state):
        self._check_cancel()
        label = USB_TO_WIFI_STEPS[index - 1] if index <= len(USB_TO_WIFI_STEPS) else ""
        self._set(state=state, operation={"name": name, "step": index, "total": total, "label": label},
                  message=label)
        self._log("info", f"{name}: {index}/{total} {label}")

    def _devices(self):
        try:
            return self.adb.devices()
        except AdbError as error:
            self._set(adb_status="Error")
            raise OperationFailed(ADB_UNAVAILABLE, f"adb devices failed: {error}")

    def _refresh_devices(self):
        devices = self._devices()
        rows = [{"serial": d.serial, "state": d.state, "model": d.display_model, "connection": d.connection}
                for d in devices]
        current = self._state["device"].get("serial", "")
        usb = [d for d in devices if d.connection == "usb"]
        wifi = [d for d in devices if d.connection == "wireless"]
        updates = dict(
            devices=rows, adb_status="Running",
            usb_status=", ".join(f"{d.serial} ({d.state})" for d in usb) or "Not connected",
            wireless_status=", ".join(f"{d.serial} ({d.state})" for d in wifi) or "Not connected",
        )
        if current:
            hit = next((d for d in devices if d.serial == current), None)
            updates["authorization"] = self._authorization_label(hit.state if hit else "")
        self._set(**updates)
        with self._lock:
            if not self._selected_serial and self.settings.auto_detect:
                ready = [d for d in devices if d.ready]
                if len(ready) == 1:
                    self._selected_serial = ready[0].serial
        for device in devices:
            if device.state == "unauthorized":
                self._log("warning", f"{device.serial}: unlock the phone and allow USB debugging (RSA prompt).")
        self._refresh_command()
        return devices

    @staticmethod
    def _authorization_label(state):
        labels = {"device": "Authorized", "unauthorized": "Unauthorized", "authorizing": "Authorizing",
                  "offline": "Offline", "no permissions": "No permissions"}
        return labels.get(state, "Not connected" if not state else state)

    def _pick_usb_device(self, devices):
        usb = [d for d in devices if d.connection == "usb"]
        if self._selected_serial:
            chosen = next((d for d in usb if d.serial == self._selected_serial), None)
            if chosen:
                return chosen
        if not usb:
            raise OperationFailed(NO_USB_DEVICE, "Connect the phone with a USB data cable and turn on USB debugging "
                                                 "in Developer options.")
        usable = [d for d in usb if d.state in ("device", "unauthorized", "authorizing")]
        if not usable:
            states = ", ".join(sorted({d.state for d in usb}))
            raise OperationFailed(USB_DEBUGGING_OFF, f"The USB device is {states}. Re-plug the cable and check USB debugging.")
        remembered = self.settings.last_usb_serial
        hit = next((d for d in usable if remembered and d.serial == remembered), None)
        if hit:
            return hit
        if len(usable) > 1:
            raise OperationFailed(MULTIPLE_DEVICES, "Select the phone to use in the device list.")
        return usable[0]

    def _await_authorization(self, device):
        """Wait for the user to accept the RSA prompt. Never bypassed."""
        if device.ready:
            return device
        self._set(state=WAITING_AUTH, authorization="Unauthorized",
                  message="Unlock the phone and tap Allow on the USB debugging prompt")
        self.announce("auth_needed")
        self._log("info", "Waiting for USB debugging authorization on the phone")
        timeout = max(AUTH_WAIT_S, int(self.settings.connection_timeout))
        if not self._wait_for(lambda devs: any(d.serial == device.serial and d.ready for d in devs), timeout):
            raise OperationFailed(AUTH_REQUIRED, "Unlock the phone and allow USB debugging, then try again.")
        self._set(authorization="Authorized")
        return next(d for d in self._devices() if d.serial == device.serial)

    def _wait_for(self, predicate, timeout, interval=1.0):
        """Poll ``adb devices`` until ``predicate`` holds; cancellable."""
        deadline = self._clock() + timeout
        while True:
            self._check_cancel()
            try:
                if predicate(self.adb.devices()):
                    return True
            except AdbError:
                pass
            if self._clock() >= deadline:
                return False
            self._wait(interval)

    def _connect_address(self, address, timeout, attempts=1):
        """``adb connect`` with a few retries; failures carry a clear reason."""
        last_output = ""
        for attempt in range(1, attempts + 1):
            self._check_cancel()
            stale = next((d for d in self._devices() if d.serial == address and not d.ready), None)
            if stale is not None:
                self.adb.disconnect(address)  # an "offline" entry blocks a fresh connect
            self._log("info", f"Connecting to {address}")
            ok, output = self.adb.connect(address, timeout=timeout)
            if ok:
                return
            last_output = (output or "").strip()
            self._log("warning", f"adb connect {address}: {last_output or 'failed'}")
            if attempt < attempts:
                self._wait(1.0)
        self._check_cancel()
        raise OperationFailed(classify_connect_error(last_output), last_output or f"Could not connect to {address}")

    def _verify_transport(self, address, timeout, expected_serialno=""):
        """The wireless transport must be ``device`` and, when known, be the
        same phone (``ro.serialno``) the user chose."""
        ready = self._wait_for(
            lambda devs: any(d.serial == address and d.state in ("device", "unauthorized") for d in devs),
            timeout, interval=0.5)
        device = next((d for d in self._devices() if d.serial == address), None)
        if not ready or device is None:
            raise OperationFailed("Connection Timeout", f"{address} did not become ready.")
        if device.state == "unauthorized":
            raise OperationFailed("Authorization Required", "Allow the debugging prompt on the phone, then connect again.")
        if expected_serialno:
            actual = self.adb.getprop(address, "ro.serialno")
            if actual and actual != expected_serialno:
                self.adb.disconnect(address)
                raise OperationFailed(DEVICE_MISMATCH, f"{address} is a different phone. It was disconnected.")
        return device

    def _expected_serialno(self, address):
        settings = self.settings
        host = split_address(address)[0]
        if settings.last_serialno and host and host == settings.last_device_ip:
            return settings.last_serialno
        return ""

    def _mdns_address(self):
        """Find the remembered Wireless debugging phone's current port."""
        settings = self.settings
        services = self.adb.mdns_services()
        self._set(mdns=bool(services))
        for service in services:
            if not service.is_connect:
                continue
            if (settings.last_mdns_name and service.instance == settings.last_mdns_name) or \
                    (settings.last_serialno and service.device_serialno == settings.last_serialno) or \
                    (settings.last_device_ip and service.host == settings.last_device_ip):
                self._log("info", f"mDNS found {service.instance} at {service.address}")
                return service.address
        return None

    def _try_reconnect(self):
        """One reconnection pass for the remembered phone. Returns True when
        connected. Only addresses the user already used are contacted; the
        network is never scanned."""
        settings = self.settings
        mode = settings.connection_mode
        last = settings.last_connection
        self._set(error_reason="", last_error="")
        devices = self._refresh_devices()

        def ready(serial):
            return next((d for d in devices if serial and d.serial == serial and d.ready), None)

        usb_first = mode in USB_FIRST_MODES

        def already_connected():
            # adb or mDNS auto-connect brought it back.
            for serial in (self._selected_serial, settings.last_device_serial):
                hit = ready(serial)
                if hit and (mode == "auto" or (mode == "usb") == (hit.connection == "usb")):
                    return hit
            return None

        # 1. USB ADB first (USB, Auto and USB to Wi-Fi modes): a cable beats Wi-Fi.
        if usb_first:
            usb = [d for d in devices if d.connection == "usb"]
            usb_ready = [d for d in usb if d.ready]
            hit = self._usb_for_remembered_phone(usb_ready)
            known_phone = mode == "usb_tcpip" and (settings.last_usb_serial or settings.last_serialno)
            if hit is None and len(usb_ready) == 1 and not known_phone:
                hit = usb_ready[0]  # in USB to Wi-Fi mode only the remembered phone may take over
            if hit is not None:
                if mode == "usb_tcpip":
                    self._log("info", "USB cable found: using USB ADB first (Wi-Fi TCP/IP stays as the fallback)")
                self._on_connected(hit)
                return True
            if mode in ("usb", "auto"):
                if any(d.state == "unauthorized" for d in usb):
                    self._set(state=WAITING_AUTH, authorization="Unauthorized",
                              message="Unlock the phone and allow USB debugging")
                    return False
                if len(usb_ready) > 1:
                    self._fail(MULTIPLE_DEVICES, "Select the phone to use in the device list.")
                    return False
            if mode == "usb":
                self._set(last_error="Phone not found on USB")
                return False

        # 2. Already connected over Wi-Fi (or any transport in other modes).
        hit = already_connected()
        if hit is not None:
            self._on_connected(hit)
            return True

        # 3. Wireless: remembered address, then mDNS for Wireless debugging.
        effective = mode if mode != "auto" else (last if last in WIRELESS_MODES else "")
        if not effective:
            self._set(last_error="No remembered wireless phone")
            return False
        candidates = []
        if settings.last_device_ip:
            port = settings.last_connection_port or (str(settings.tcpip_port) if effective == "usb_tcpip" else "")
            if valid_port(port):
                candidates.append(format_address(settings.last_device_ip, port))
        if effective == "pairing":
            found = self._mdns_address()
            if found and found not in candidates:
                candidates.insert(0, found)
        timeout = int(settings.connection_timeout)
        refused = False
        for address in candidates:
            try:
                self._connect_address(address, timeout, attempts=1)
                device = self._verify_transport(address, timeout, expected_serialno=self._expected_serialno(address))
            except OperationFailed as failure:
                if failure.reason == CANCELLED:
                    return False
                if failure.reason == DEVICE_MISMATCH:
                    self._fail(failure.reason, failure.detail)
                    return False
                refused = refused or failure.reason == "Connection Refused"
                self._set(last_error=f"{failure.reason}: {failure.detail}")
                continue
            host, port = split_address(address)
            self._remember(last_device_ip=host, last_connection_port=str(port))
            with self._lock:
                self._selected_serial = address
            self._on_connected(device)
            return True
        if effective == "usb_tcpip" and refused:
            # Phones switch legacy TCP/IP off after a restart. Re-enabling
            # needs an authorized USB transport, so ask instead of guessing.
            self._set(state=USB_SETUP_REQUIRED, tcpip_status="Off (phone restarted?)",
                      message="Plug in USB and press USB to Wi-Fi (Automatic) to turn TCP/IP on again.")
            self._log("warning", "TCP/IP port refused: USB setup required")
        return False

    def _usb_for_remembered_phone(self, usb_ready):
        """The ready USB transport of the phone this app used before, if any.
        A USB serial is the phone's ro.serialno, so it also matches a phone
        that was last used over Wi-Fi."""
        settings = self.settings
        current = self._state["device"].get("serialno", "")
        for serial in (settings.last_usb_serial, settings.last_serialno, current):
            hit = next((d for d in usb_ready if serial and d.serial == serial), None)
            if hit is not None:
                return hit
        return None

    def _prefer_usb_when_idle(self, serial):
        """Connected over Wi-Fi and not streaming: move to USB once the same
        phone is plugged in. A running microphone is never interrupted."""
        if self._process is not None or self.settings.connection_mode not in USB_FIRST_MODES \
                or not is_wireless_serial(serial):
            return False
        try:
            usb_ready = [d for d in self.adb.devices() if d.connection == "usb" and d.ready]
        except AdbError:
            return False
        hit = self._usb_for_remembered_phone(usb_ready)
        if hit is None:
            return False
        self._log("info", f"USB cable found: switching from Wi-Fi ({serial}) to USB ADB ({hit.serial})")
        self._on_connected(hit)
        return True

    # ======================================================== USB / Wi-Fi
    def _failover_active(self):
        settings = self.settings
        return bool(settings.wifi_failover) and settings.connection_mode in USB_FIRST_MODES and self.adb is not None

    def _standby_address(self):
        settings = self.settings
        if not valid_host(settings.last_device_ip):
            return ""
        port = settings.last_connection_port if valid_port(settings.last_connection_port) else str(settings.tcpip_port)
        return format_address(settings.last_device_ip, port)

    def _phone_busy(self):
        try:
            extra = bool(self.extra_activity())
        except Exception:
            extra = False
        return self._process is not None or extra

    def _failover_check(self):
        """USB first, Wi-Fi as a ready standby. Returns True when it switched.

        - on USB and USB still there: keep the Wi-Fi standby connected
        - on USB and USB gone: move to Wi-Fi at once (the microphone restarts on it)
        - on Wi-Fi and the same phone is plugged in: move back to USB at once
        """
        serial = self._state["device"].get("serial", "")
        if not serial or self.adb is None:
            return False
        try:
            devices = self.adb.devices()
        except AdbError:
            return False
        address = self._standby_address()
        usb_ready = [d for d in devices if d.connection == "usb" and d.ready]
        usb = next((d for d in usb_ready if d.serial == serial), None) or self._usb_for_remembered_phone(usb_ready)
        wifi = next((d for d in devices if address and d.serial == address and d.ready), None)
        if not is_wireless_serial(serial):
            if usb is not None and usb.serial == serial:
                self._keep_standby(usb, wifi, address)
                return False
            if usb is not None:  # same phone, new USB serial form
                self._switch_to(usb, None, f"Using USB ADB ({usb.serial})")
                return True
            if wifi is None and address:
                wifi = self._quick_connect(address)
            if wifi is not None:
                self._switch_to(wifi, "usb_lost_wifi", f"USB unplugged: switched to Wi-Fi ({wifi.serial})")
                return True
            self._set(wifi_standby="Not available")
            self.announce("usb_lost_no_wifi")
            self._log("warning", "USB unplugged and the Wi-Fi backup is not available")
            return False
        if usb is not None:
            self._switch_to(usb, "usb_back", f"USB is back: switched to USB ADB ({usb.serial})")
            return True
        return False

    def _switch_to(self, device, alert, message):
        streaming = self._want_stream
        self._log("info", message)
        if streaming:
            self._kill_process()  # the old transport's scrcpy; the new one starts right away
        self._on_connected(device, announce=alert is None)
        if alert:
            self.announce(alert)
        self._reconnect_at = None
        self._reconnect_attempt = 0
        self._watchdog_misses = 0
        if streaming:
            self._launch_scrcpy()

    def _quick_connect(self, address):
        """``adb connect`` to the remembered address and check it is our phone."""
        try:
            ok, output = self.adb.connect(address, timeout=QUICK_CONNECT_S)
        except AdbError as error:
            ok, output = False, str(error)
        if not ok:
            self._log("debug", f"Wi-Fi standby {address}: {(output or '').strip() or 'no answer'}")
            return None
        device = next((d for d in self._devices() if d.serial == address and d.ready), None)
        if device is None:
            return None
        expected = self.settings.last_serialno
        if expected:
            actual = self.adb.getprop(address, "ro.serialno")
            if actual and actual != expected:
                self.adb.disconnect(address)
                self._log("warning", f"{address} is a different phone; it is not used as the Wi-Fi backup")
                return None
        return device

    def _keep_standby(self, usb, wifi, address):
        if wifi is not None:
            if self._standby_announced != wifi.serial:
                self._standby_announced = wifi.serial
                self._log("info", f"Wi-Fi backup ready at {wifi.serial}")
                self.announce("wifi_ready")
            self._set(wifi_standby=f"Ready ({wifi.serial})")
            return
        self._standby_announced = ""
        now = self._clock()
        if now < self._next_standby_try:
            return
        self._next_standby_try = now + STANDBY_RETRY_S
        if address and self._quick_connect(address) is not None:
            return  # reported as ready on the next check
        if self._phone_busy():
            # Turning TCP/IP on restarts adbd and would cut the running audio
            # or screen: wait until the phone is idle.
            self._set(wifi_standby="Waiting (phone in use)")
            return
        self._enable_standby(usb)

    def _enable_standby(self, usb):
        """Turn ADB TCP/IP on over the authorized USB cable (Wi-Fi backup is
        on, so the user asked for it) and remember the address."""
        settings = self.settings
        ip = settings.last_device_ip if (valid_host(settings.last_device_ip) and not settings.auto_detect_ip) else ""
        if not ip:
            ip, _iface = self.adb.detect_ip(usb.serial)
        if not ip:
            self._set(wifi_standby="No Wi-Fi on the phone")
            return
        port = int(settings.tcpip_port)
        accepted, output = self.adb.tcpip(usb.serial, port)
        if not accepted:
            self._set(wifi_standby="TCP/IP refused")
            self._log("warning", f"Wi-Fi backup: adb tcpip {port}: {(output or '').strip()}")
            return
        self._log("info", f"Wi-Fi backup: ADB TCP/IP enabled on {ip}:{port}")
        self._remember(last_device_ip=ip, last_connection_port=str(port), last_usb_serial=usb.serial)
        self._failover_grace_until = self._clock() + TCPIP_SETTLE_S
        self._next_standby_try = self._failover_grace_until  # connect right after adbd is back
        self._set(wifi_standby="Connecting", tcpip_status=f"Enabled on port {port}")

    def _device_ready(self, serial):
        try:
            return any(d.serial == serial and d.ready for d in self.adb.devices())
        except AdbError:
            return False

    def _on_connected(self, device, announce=True):
        details = self.adb.device_details(device.serial)
        host, port = split_address(device.serial)
        ip = host or details.get("ip", "")
        info = {
            "serial": device.serial,
            "state": device.state,
            "name": details.get("name") or details.get("model") or device.display_model,
            "manufacturer": details.get("manufacturer") or "",
            "model": details.get("model") or device.display_model,
            "serialno": details.get("serialno", ""),
            "android": details.get("android", ""),
            "ip": ip,
            "port": str(port or ""),
        }
        wireless = device.connection == "wireless"
        mode = self.settings.connection_mode
        connection_type = "USB ADB"
        if wireless:
            connection_type = {"usb_tcpip": "Wi-Fi (ADB TCP/IP)", "pairing": "Wi-Fi (Wireless debugging)"}.get(
                mode, "Wi-Fi (Manual IP)")
        with self._lock:
            self._selected_serial = device.serial
        self._set(state=WIRELESS_CONNECTED if wireless else USB_CONNECTED, device=info,
                  connection_type=connection_type, authorization=self._authorization_label(device.state),
                  message=f"Connected to {info['name'] or device.serial}", busy=False,
                  error_reason="", last_error="")
        if wireless and mode == "usb_tcpip" and port:
            self._set(tcpip_status=f"Enabled on port {port}")
        self._next_device_poll = self._clock() + DEVICE_POLL_IDLE_S
        self._watchdog_misses = 0
        self._log("info", f"Connected: {info['name']} ({device.serial}), Android {info['android'] or '?'}")
        if announce:
            self.announce("wifi_connected" if wireless else "usb_connected")
        try:
            if info["android"] and int(info["android"].split(".")[0]) < 11:
                self._log("warning", "Android 11 or newer is required for audio capture.")
        except ValueError:
            pass
        remember = dict(last_device_serial=device.serial, last_serialno=info["serialno"],
                        last_model=info["model"], last_name=info["name"], last_manufacturer=info["manufacturer"])
        if wireless:
            remember.update(last_device_ip=host, last_connection_port=str(port),
                            last_connection=mode if mode in WIRELESS_MODES else "manual")
        else:
            remember.update(last_usb_serial=device.serial, last_connection="usb")
            if ip:
                remember["last_device_ip"] = ip
        self._remember(**remember)
        self._refresh_command()

    def _resting_state(self):
        serial = self._state["device"].get("serial", "")
        if serial and (self._want_connected or self._state["state"] in CONNECTED_STATES + (STARTING, STREAMING)):
            return WIRELESS_CONNECTED if is_wireless_serial(serial) else USB_CONNECTED
        return DISCONNECTED

    def _launch_scrcpy(self):
        settings = self.settings
        device = self._state["device"]
        audio = settings.audio()
        on_usb = bool(device.get("serial")) and not is_wireless_serial(device["serial"])
        if on_usb:
            audio = replace(audio, audio_buffer=settings.usb_audio_buffer)  # a cable needs almost no buffer
        args = build_command(self._state["scrcpy_path"], audio, self.capabilities, serial=device.get("serial"))
        env = os.environ.copy()
        if self._state["adb_path"]:
            env["ADB"] = self._state["adb_path"]  # same adb as ours: no server restarts
        self._set(state=STARTING, message="Starting audio...", busy=False, command=display_command(args),
                  audio_codec=settings.audio_codec, audio_buffer=audio.audio_buffer,
                  audio_source=settings.audio_source, error_reason="", last_error="")
        self._log("info", "Starting: " + display_command(args))
        try:
            process = self._popen(
                args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", env=env, shell=False,
                creationflags=CREATE_NO_WINDOW,
            )
        except OSError as error:
            self._want_stream = False
            self._fail("scrcpy Start Failed", str(error))
            return
        now = self._clock()
        with self._lock:
            self._process = process
            self._process_started_at = now
            self._ps_process = None
        self._next_metrics = now
        self._next_device_poll = now + DEVICE_POLL_STREAMING_S
        self._watchdog_misses = 0
        self._set(pid=getattr(process, "pid", None), scrcpy_status=f"Running (PID {getattr(process, 'pid', '?')})")
        threading.Thread(target=self._read_output, args=(process,), name="scrcpy-output", daemon=True).start()

    def _read_output(self, process):
        """Read scrcpy's merged stdout/stderr off the worker thread."""
        try:
            for raw in process.stdout:
                line = raw.rstrip()
                if not line:
                    continue
                lowered = line.lower()
                level = "error" if ("error" in lowered or "fatal" in lowered) else (
                    "warning" if "warn" in lowered else "debug")
                self._log(level, f"scrcpy: {line}")
                hint = hint_for_line(line) if level in ("error", "warning") else None
                if hint:
                    self._set(last_error=hint)
        except (ValueError, OSError):
            pass
        code = process.wait()
        self._commands.put(("process_exited", process, code))

    def _schedule_reconnect(self, reason):
        if self._cancel.is_set() or self._shutdown.is_set():
            return
        self._reconnect_attempt += 1
        limit = self._settings.reconnect_max_attempts
        if limit and self._reconnect_attempt > limit:
            self._reconnect_at = None
            self._want_stream = False
            self._want_connected = False
            self._fail(RECONNECT_LIMIT, f"{reason}. Gave up after {limit} attempts; press Reconnect or Start "
                                        "Microphone to try again.")
            return
        delay = backoff_delay(self._reconnect_attempt)
        if self._reconnect_attempt == 1:
            self.announce("reconnecting")
        self._reconnect_at = self._clock() + delay
        self._log("info", f"{reason}. Retry {self._reconnect_attempt} in {delay} s")
        keep = self._state["state"] in (USB_SETUP_REQUIRED, WAITING_AUTH)
        self._set(state=self._state["state"] if keep else RECONNECTING,
                  message=self._state["message"] if keep else reason,
                  busy=False, operation=None, next_retry_in=delay)

    def _attempt_reconnect(self):
        if self._cancel.is_set() or not (self._want_stream or self._want_connected):
            return
        with self._lock:
            self._state["reconnect_count"] += 1
        if self._state["state"] not in (USB_SETUP_REQUIRED, WAITING_AUTH):
            self._set(state=RECONNECTING, message=f"Reconnecting (attempt {self._reconnect_attempt})", next_retry_in=None)
        if self.adb is None or self.adb.version() is None:
            self._cmd_detect()
            if self.adb is None:
                self._schedule_reconnect("adb is not available")
                return
        self.adb.start_server()  # no-op if running; never kill-server
        try:
            connected = self._try_reconnect()
        except OperationFailed as failure:
            self._set(last_error=f"{failure.reason}: {failure.detail}")
            connected = False
        if self._cancel.is_set():
            return
        if not connected:
            if self._state["state"] == ERROR:
                return  # e.g. a different phone answered: do not keep trying
            self._schedule_reconnect("Phone not reachable")
            return
        if self._want_stream:
            self._launch_scrcpy()  # same audio settings as before
        else:
            self._reconnect_attempt = 0

    def _watchdog(self):
        """Detect a silently dropped device (e.g. Wi-Fi lost) and recover."""
        serial = self._state["device"].get("serial")
        if not serial or self.adb is None:
            return
        if self._clock() < self._failover_grace_until:
            return  # adbd is restarting after "adb tcpip"
        if self._device_ready(serial):
            self._watchdog_misses = 0
            if not self._failover_active():
                self._prefer_usb_when_idle(serial)
            return
        self._watchdog_misses += 1
        if self._watchdog_misses < WATCHDOG_MISSES:
            return
        self._watchdog_misses = 0
        self._log("warning", f"Device {serial} is no longer available")
        self.announce("phone_lost")
        self._kill_process()
        self._set(authorization="Not connected")
        if self.settings.auto_reconnect and (self._want_stream or self._want_connected):
            self._schedule_reconnect("Device disconnected")
        else:
            self._want_stream = False
            self._want_connected = False
            self._set(state=DISCONNECTED, device={}, connection_type="", streaming_since=None,
                      message="Device disconnected")

    def _sample_metrics(self):
        process = self._process
        if process is None:
            return
        try:
            import psutil

            if self._ps_process is None:
                self._ps_process = psutil.Process(process.pid)
                self._ps_process.cpu_percent(None)
                return
            cpu = self._ps_process.cpu_percent(None) / (psutil.cpu_count() or 1)
            ram = self._ps_process.memory_info().rss
            self._set(cpu=round(cpu, 1), ram=ram)
        except Exception as error:
            self._log("debug", f"Process metrics unavailable: {error!r}")
            self._set(cpu=None, ram=None)

    def _kill_process(self):
        """Stop only the scrcpy process this module created (and its adb shell
        children), never the shared adb server or anyone else's scrcpy."""
        with self._lock:
            process, self._process = self._process, None
            self._ps_process = None
        if process is None:
            return False
        try:
            import psutil

            try:
                children = psutil.Process(process.pid).children(recursive=True)
            except psutil.Error:
                children = []
            for child in children:
                try:
                    cmdline = " ".join(child.cmdline()).lower()
                    if "fork-server" in cmdline or cmdline.endswith(" server") or "start-server" in cmdline:
                        continue
                    child.terminate()
                except psutil.Error:
                    pass
        except ImportError:
            pass
        try:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
        except Exception:
            pass
        self._set(scrcpy_status="Not running", pid=None, cpu=None, ram=None, streaming_since=None)
        return True

    def _remember(self, **values):
        values = {key: value for key, value in values.items() if value not in (None, "")}
        with self._lock:
            settings = self._settings
            if not settings.remember_device:
                values = {k: v for k, v in values.items() if k in ("last_device_ip", "last_connection_port")}
            if not settings.remember_ip:
                values.pop("last_device_ip", None)
                values.pop("last_connection_port", None)
            if not values or all(getattr(settings, key) == value for key, value in values.items()):
                return
            self._settings = replace(settings, **values)
            new = self._settings
        if self.on_settings_changed:
            self.on_settings_changed(new)

    def _refresh_command(self):
        with self._lock:
            settings = self._settings
            serial = self._selected_serial or self._state["device"].get("serial")
            args = build_command(self._state["scrcpy_path"] or "scrcpy", settings.audio(), self.capabilities, serial=serial)
            if not self._process:
                self._state["command"] = display_command(args)

    def _fail(self, reason, detail=""):
        message = f"{reason}: {detail}" if detail else reason
        self._log("error", message)
        self._set(state=ERROR, error_reason=reason, last_error=message, message=detail or reason,
                  busy=False, operation=None)

    def _log(self, level, message):
        stamp = time.strftime("%H:%M:%S")
        with self._lock:
            self._log_seq += 1
            self._logs.append((self._log_seq, stamp, level, message))
            self._version += 1
        log = getattr(self.logger, level, self.logger.info)
        try:
            log(message)
        except Exception:
            pass

    def _set(self, **values):
        with self._lock:
            self._state.update(values)
            self._version += 1

    def _touch(self):
        with self._lock:
            self._version += 1
