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

import queue
import threading
import time
from collections import deque
from dataclasses import replace

from ..mic_cleaner import write_options
from .adb import AdbClient, AdbError, classify_connect_error, is_wireless_serial, split_address
from .audio_routing import route_process_output
from .detached import popen_outside_tree
from .process_utils import run_hidden
from .scrcpy import build_command, display_command

from .controller_commands import ConnectionCommandsMixin
from .controller_failover import FailoverMixin
from .controller_stream import StreamProcessMixin
from .states import (  # noqa: F401  (re-exported for the GUI and tests)
    USB_FIRST_MODES, DISCONNECTED, DETECTING, WAITING_AUTH, USB_CONNECTED, DETECTING_IP,
    ENABLING_TCPIP, CONNECTING_WIRELESS, WIRELESS_CONNECTED, STARTING, STREAMING, RECONNECTING,
    USB_SETUP_REQUIRED, ERROR, CONNECTED_STATES, ALL_STATES, NO_USB_DEVICE, USB_DEBUGGING_OFF,
    AUTH_REQUIRED, IP_NOT_FOUND, TCPIP_FAILED, MULTIPLE_DEVICES, DEVICE_MISMATCH, ADB_UNAVAILABLE,
    CANCELLED, RECONNECT_LIMIT, USB_TO_WIFI_STEPS, STREAMING_GRACE_S, FAILOVER_POLL_S,
    STANDBY_RETRY_S, TCPIP_SETTLE_S, QUICK_CONNECT_S, DEVICE_POLL_STREAMING_S, DEVICE_POLL_IDLE_S,
    USB_WATCH_S, METRICS_POLL_S, WATCHDOG_MISSES, BACKOFF_STEPS, AUTH_WAIT_S, LOG_LIMIT, backoff_delay,
    OperationFailed,
)


class MobileMicController(StreamProcessMixin, FailoverMixin, ConnectionCommandsMixin):
    USER_INTENT = (
        "connect_usb", "connect_wireless", "pair", "enable_tcpip", "usb_to_wifi", "disable_tcpip",
        "start_mic", "restart_mic", "reconnect", "detect_ip", "open_settings", "auto_connect",
        "connect_usb_start", "connect_wireless_start",
    )

    def __init__(self, app_dir, settings, logger, on_settings_changed=None,
                 runner=run_hidden, popen=popen_outside_tree, clock=time.monotonic,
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
        # After the reconnect limit: "connect" or "stream" = what to resume
        # when the USB cable is plugged in; "" = nothing to resume.
        self._resume_on_usb = ""
        self._usb_seen = frozenset()  # ready USB serials at the last look
        self._next_usb_watch = 0.0
        self._next_device_poll = 0.0
        self._next_metrics = 0.0
        self._next_failover = 0.0
        self._next_standby_try = 0.0
        self._failover_grace_until = 0.0
        self._standby_announced = ""
        self._usb_loss_announced = False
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
            "noise_filter": "off",  # of the running microphone: off | on | missing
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

    def connect_usb_and_start(self):
        """One-click USB microphone: connect the USB phone, then start audio."""
        self._enqueue("connect_usb_start")

    def connect_wireless_and_start(self, host="", port=""):
        """One-click Wi-Fi microphone: connect (the remembered phone when no
        address is given), then start audio."""
        self._enqueue("connect_wireless_start", host, port)

    def prepare_standby(self, timeout=30.0):
        """Get the Wi-Fi backup ready before Screen Share or the Phone Webcam
        starts on USB. Blocks, so call it from a helper thread."""
        if not self._failover_active() or not (self._thread and self._thread.is_alive()):
            return
        done = threading.Event()
        self._enqueue("prepare_standby", done)
        done.wait(timeout)

    def apply_buffer(self, wireless):
        """Use a changed USB or Wi-Fi buffer now: a microphone running on that
        transport restarts. Returns True when it does."""
        with self._lock:
            serial = self._state["device"].get("serial", "")
            running = self._process is not None
        if not running or not serial or is_wireless_serial(serial) != wireless:
            return False
        self.restart_mic()
        return True

    def apply_filter_options(self):
        """Filter, strength and volume: a running noise filter follows within half a second."""
        try:
            write_options("phone", self.settings.noise_strength, self.settings.mic_boost, self.settings.noise_engine)
        except OSError as error:
            self._log("warning", f"Could not save the noise filter options: {error}")

    def apply_noise_filter(self):
        """Use the changed switch now: a running microphone restarts."""
        with self._lock:
            running = self._process is not None
        if running:
            self.restart_mic()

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
            self._resume_on_usb = ""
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
                self.logger.debug("Mobile Microphone worker error", exc_info=True)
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
            if self._reconnect_at is None and self._state["device"].get("serial") \
                    and self._failover_active() and self._phone_busy():
                # Also with only Screen Share running: notice a pulled cable fast.
                deadlines.append(max(self._next_failover, self._failover_grace_until))
            if self._reconnect_at is not None:
                deadlines.append(min(self._reconnect_at, now + 1.0))  # 1 s countdown updates
            elif self._usb_watch_active():
                deadlines.append(self._next_usb_watch)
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
        if now >= self._next_usb_watch and self._usb_watch_active():
            self._next_usb_watch = now + USB_WATCH_S
            self._usb_watch()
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
        except Exception:  # logging must never break the microphone worker
            pass

    def _set(self, **values):
        with self._lock:
            self._state.update(values)
            self._version += 1

    def _touch(self):
        with self._lock:
            self._version += 1
