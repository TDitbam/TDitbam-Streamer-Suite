"""Mobile Microphone controller: the commands the worker thread runs (connect, pair, start, stop...).

Mixed into MobileMicController; runs only on its worker thread.
"""

from dataclasses import replace
from .adb import format_address, is_wireless_serial, split_address, valid_host, valid_port
from .dependencies import locate_adb, locate_scrcpy, verify_scrcpy_files
from .scrcpy import WIRELESS_MODES, detect_capabilities, validate_settings
from .states import (
    DISCONNECTED, DETECTING, WAITING_AUTH, USB_CONNECTED, DETECTING_IP, ENABLING_TCPIP,
    CONNECTING_WIRELESS, WIRELESS_CONNECTED, RECONNECTING, USB_SETUP_REQUIRED, ERROR, NO_USB_DEVICE,
    IP_NOT_FOUND, TCPIP_FAILED, MULTIPLE_DEVICES, ADB_UNAVAILABLE, USB_TO_WIFI_STEPS, OperationFailed,
)


class ConnectionCommandsMixin:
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

    def _cmd_connect_usb_start(self):
        # A failed connect raises OperationFailed, so audio never starts on
        # some other (remembered Wi-Fi) phone instead of the USB one.
        self._cmd_connect_usb()
        self._cmd_start_mic()

    def _cmd_connect_wireless_start(self, host="", port=""):
        self._cmd_connect_wireless(host, port)
        self._cmd_start_mic()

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
            self._prepare_standby()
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
        if self._state["noise_filter"] == "on":
            self._log("info", "The noise filter already plays into CABLE Input")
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
        self._resume_on_usb = ""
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
        self._prepare_standby()
        self._launch_scrcpy()

    def _cmd_prepare_standby(self, done):
        try:
            self._prepare_standby(show=False)
        except OperationFailed as failure:
            self._log("info", f"Wi-Fi backup: {failure.reason}")
        finally:
            done.set()

    def _cmd_stop_mic(self):
        stopped = self._kill_process()
        self._want_stream = False
        self._reconnect_at = None
        if self._resume_on_usb:
            self._resume_on_usb = "connect"  # plugging in USB may connect, but not start audio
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
