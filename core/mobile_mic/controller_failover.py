"""Mobile Microphone controller: reconnecting and USB <-> Wi-Fi failover.

Mixed into MobileMicController; runs only on its worker thread.
"""

from .adb import AdbError, format_address, is_wireless_serial, split_address, valid_host, valid_port
from .scrcpy import WIRELESS_MODES
from .states import (
    USB_FIRST_MODES, DISCONNECTED, WAITING_AUTH, USB_CONNECTED, ENABLING_TCPIP, WIRELESS_CONNECTED, STARTING,
    STREAMING, USB_SETUP_REQUIRED, CONNECTED_STATES, MULTIPLE_DEVICES, DEVICE_MISMATCH, CANCELLED,
    STANDBY_RETRY_S, TCPIP_SETTLE_S, USB_RETURN_S, QUICK_CONNECT_S, DEVICE_POLL_IDLE_S, OperationFailed,
)


class FailoverMixin:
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
            hit = self._usb_candidate(usb_ready)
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
            if mode == "usb" and not self._failover_active():
                self._set(last_error="Phone not found on USB")
                return False

        # 2. Already connected over Wi-Fi (or any transport in other modes).
        hit = already_connected()
        if hit is not None:
            self._on_connected(hit)
            return True

        # 3. Wireless: remembered address, then mDNS for Wireless debugging.
        effective = mode if mode != "auto" else (last if last in WIRELESS_MODES else "")
        if self._failover_active() and effective in ("", "usb"):
            effective = "usb_tcpip"  # the Wi-Fi backup that was set up over USB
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

    def _usb_candidate(self, usb_ready):
        """The USB phone a reconnect may use: the remembered one, or the only
        one plugged in."""
        settings = self.settings
        hit = self._usb_for_remembered_phone(usb_ready)
        known_phone = settings.connection_mode == "usb_tcpip" and (settings.last_usb_serial or settings.last_serialno)
        if hit is None and len(usb_ready) == 1 and not known_phone:
            hit = usb_ready[0]  # in USB to Wi-Fi mode only the remembered phone may take over
        return hit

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
        except Exception as error:
            self._log("debug", f"Activity check failed: {error!r}")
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
                self._usb_loss_announced = False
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
            if not self._usb_loss_announced:
                self._usb_loss_announced = True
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
        self._usb_loss_announced = False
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

    def _prepare_standby(self, show=True):
        """Have the Wi-Fi backup connected before audio or video starts on USB.

        Turning TCP/IP on restarts adbd and cuts everything that runs over the
        cable. Once the microphone or Screen Share runs it is too late, so
        without this step a pulled cable had no Wi-Fi to move to.
        """
        serial = self._state["device"].get("serial", "")
        if not serial or is_wireless_serial(serial) or not self._failover_active():
            return
        try:
            devices = self.adb.devices()
        except AdbError:
            return
        settling = self._clock() < self._failover_grace_until  # TCP/IP was turned on a moment ago
        usb = next((d for d in devices if d.serial == serial and d.ready), None)
        if usb is None and not settling:
            return
        address = self._standby_address()
        wifi = next((d for d in devices if address and d.serial == address and d.ready), None)
        usb_back = True
        self._next_standby_try = self._clock() + STANDBY_RETRY_S  # keep this attempt's result visible
        try:
            if wifi is None and not settling and address:
                wifi = self._quick_connect(address)
            if wifi is None:
                if not settling:
                    if self._phone_busy():
                        self._set(wifi_standby="Waiting (phone in use)")
                        self._log("warning", "Wi-Fi backup is off: stop Screen Share, the Phone Webcam and the "
                                             "microphone, then start them again to turn it on")
                        return
                    if show:
                        self._set(state=ENABLING_TCPIP, message="Preparing the Wi-Fi backup", busy=True)
                    if not self._enable_standby(usb):
                        return
                    self._wait(1.0)  # adbd restarts: USB drops and returns
                usb_back = self._wait_for(lambda devs: any(d.serial == serial and d.ready for d in devs), USB_RETURN_S)
                address = self._standby_address()
                for attempt in range(3):
                    self._check_cancel()
                    wifi = self._quick_connect(address)
                    if wifi is not None:
                        break
                    self._wait(1.0)
        except OperationFailed as failure:
            if failure.reason == CANCELLED:
                raise
            self._log("warning", f"Wi-Fi backup: {failure.reason}: {failure.detail}")
        finally:
            if show:
                self._set(busy=False)
        now = self._clock()
        self._failover_grace_until = now
        self._next_standby_try = now + STANDBY_RETRY_S
        if wifi is None:
            self._set(wifi_standby="Not available")
            self._log("warning", "The Wi-Fi backup did not connect: check that the phone and this PC use the same Wi-Fi")
            return
        self._keep_standby(usb, wifi, address)
        if not usb_back:
            self._log("info", "USB did not come back after turning TCP/IP on: using Wi-Fi until it does")
            self._on_connected(wifi)

    def _enable_standby(self, usb):
        """Turn ADB TCP/IP on over the authorized USB cable (Wi-Fi backup is
        on, so the user asked for it) and remember the address. Returns True
        when the phone accepted."""
        settings = self.settings
        ip = settings.last_device_ip if (valid_host(settings.last_device_ip) and not settings.auto_detect_ip) else ""
        if not ip:
            ip, _iface = self.adb.detect_ip(usb.serial)
        if not ip:
            self._set(wifi_standby="No Wi-Fi on the phone")
            return False
        port = int(settings.tcpip_port)
        accepted, output = self.adb.tcpip(usb.serial, port)
        if not accepted:
            self._set(wifi_standby="TCP/IP refused")
            self._log("warning", f"Wi-Fi backup: adb tcpip {port}: {(output or '').strip()}")
            return False
        self._log("info", f"Wi-Fi backup: ADB TCP/IP enabled on {ip}:{port}")
        self._remember(last_device_ip=ip, last_connection_port=str(port), last_usb_serial=usb.serial)
        self._failover_grace_until = self._clock() + TCPIP_SETTLE_S
        self._next_standby_try = self._failover_grace_until  # connect right after adbd is back
        self._set(wifi_standby="Connecting", tcpip_status=f"Enabled on port {port}")
        return True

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
