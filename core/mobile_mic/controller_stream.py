"""Mobile Microphone controller: the scrcpy audio process (launch, watch, reconnect, stop).

Mixed into MobileMicController; runs only on its worker thread.
"""

import os
import subprocess
import threading
from dataclasses import replace
from ..mic_cleaner import phone_command
from .adb import AdbError, is_wireless_serial
from .process_utils import CREATE_NO_WINDOW
from .scrcpy import build_command, display_command, hint_for_line
from .states import (
    USB_FIRST_MODES, DISCONNECTED, WAITING_AUTH, STARTING, RECONNECTING, USB_SETUP_REQUIRED, ERROR,
    RECONNECT_LIMIT, DEVICE_POLL_STREAMING_S, WATCHDOG_MISSES, backoff_delay, OperationFailed,
)


class StreamProcessMixin:
    def _launch_scrcpy(self):
        settings = self.settings
        device = self._state["device"]
        audio = settings.audio()
        on_usb = bool(device.get("serial")) and not is_wireless_serial(device["serial"])
        if on_usb:
            audio = replace(audio, audio_buffer=settings.usb_audio_buffer)  # a cable needs almost no buffer
        args = build_command(self._state["scrcpy_path"], audio, self.capabilities, serial=device.get("serial"))
        args = self._filter_command(audio, device.get("serial")) or args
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

    def _filter_command(self, audio, serial):
        """Command with the noise filter, or [] to start scrcpy itself."""
        args = []
        if self.settings.noise_filter:
            self.apply_filter_options()
            args = phone_command(self._state["adb_path"], serial, self._state["scrcpy_path"],
                                 self.capabilities.version_text if self.capabilities else "",
                                 audio.audio_source, audio.audio_buffer)
            if not args:
                self._log("warning", "The noise filter is not installed: the phone microphone runs without it")
        if args:
            self._set(output_route="CABLE Input")
        elif self._state["noise_filter"] == "on":
            self._set(output_route="")  # Windows decides again where scrcpy plays
        self._set(noise_filter="on" if args else "missing" if self.settings.noise_filter else "off")
        return args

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
        self._resume_on_usb = ""
        # Only a cable plugged in from now on counts: a phone that stays on USB
        # while scrcpy keeps failing must still run into the limit.
        self._usb_seen = frozenset(row["serial"] for row in self._state["devices"]
                                   if row["connection"] == "usb" and row["state"] == "device")
        limit = self._settings.reconnect_max_attempts
        if limit and self._reconnect_attempt > limit:
            self._reconnect_at = None
            self._resume_on_usb = "stream" if self._want_stream else "connect"
            self._want_stream = False
            self._want_connected = False
            plug = "plug in the USB cable, or " if self._usb_watch_active() else ""
            self._fail(RECONNECT_LIMIT, f"{reason}. Gave up after {limit} attempts; {plug}press Reconnect or Start "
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

    def _usb_watch_active(self):
        """Waiting for a cable: between reconnect attempts or after giving up."""
        settings = self.settings
        return self.adb is not None and settings.auto_reconnect and settings.connection_mode in USB_FIRST_MODES \
            and (self._reconnect_at is not None or bool(self._resume_on_usb))

    def _usb_watch(self):
        """Reconnect at once when the phone is plugged in, instead of waiting
        for the next attempt (up to 30 s) or never after the limit."""
        if self._cancel.is_set():
            return
        try:
            usb_ready = [d for d in self.adb.devices() if d.connection == "usb" and d.ready]
        except AdbError:
            return
        seen, self._usb_seen = self._usb_seen, frozenset(d.serial for d in usb_ready)
        hit = self._usb_candidate(usb_ready)
        if hit is None or hit.serial in seen:
            return
        self._log("info", f"USB cable plugged in ({hit.serial}): connecting")
        if self._resume_on_usb:
            self._want_connected = True
            self._want_stream = self._resume_on_usb == "stream"
            self._resume_on_usb = ""
        self._reconnect_at = None
        self._reconnect_attempt = 0
        self._attempt_reconnect()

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
            try:
                self._prepare_standby()
            except OperationFailed:
                return  # cancelled: the queued Stop / Disconnect sets the state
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
        except OSError:
            pass  # already exited
        self._set(scrcpy_status="Not running", pid=None, cpu=None, ram=None, streaming_since=None)
        return True
