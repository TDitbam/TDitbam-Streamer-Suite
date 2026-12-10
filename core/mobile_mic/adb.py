"""Android Debug Bridge helpers: parsing and a thin command client.

The client never runs ``adb kill-server``: other programs (Android Studio,
other mirroring tools) may share the same ADB server.
"""

import ipaddress
import re
from dataclasses import dataclass, field

from .process_utils import run_hidden

WIRELESS_SERIAL = re.compile(r"^(?P<host>[^\s:]+|\[[0-9a-fA-F:]+\]):(?P<port>\d{1,5})$")
MDNS_SERIAL = re.compile(r"\._adb(-tls-connect)?\._tcp\.?$")
ADDRESS = re.compile(r"(?P<host>\d{1,3}(?:\.\d{1,3}){3}|\[[0-9a-fA-F:]+\]):(?P<port>\d{1,5})")
PAIR_GUID = re.compile(r"\[guid=(?P<guid>[^\]]+)\]")


@dataclass
class AdbDevice:
    serial: str
    state: str
    model: str = ""
    product: str = ""
    device: str = ""
    transport_id: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def connection(self):
        return "wireless" if is_wireless_serial(self.serial) else "usb"

    @property
    def ready(self):
        return self.state == "device"

    @property
    def display_model(self):
        return self.model.replace("_", " ") if self.model else ""


@dataclass
class MdnsService:
    instance: str
    service: str
    host: str
    port: int

    @property
    def address(self):
        return f"{self.host}:{self.port}"

    @property
    def is_connect(self):
        return "adb-tls-connect" in self.service

    @property
    def is_pairing(self):
        return "adb-tls-pairing" in self.service

    @property
    def device_serialno(self):
        """``adb-<ro.serialno>-<random>`` -> ``<ro.serialno>`` when present."""
        match = re.match(r"^adb-(?P<serial>.+)-[^-]+$", self.instance)
        return match.group("serial") if match else ""


def is_wireless_serial(serial):
    serial = (serial or "").strip()
    return bool(WIRELESS_SERIAL.match(serial) or MDNS_SERIAL.search(serial))


def split_address(serial):
    match = WIRELESS_SERIAL.match((serial or "").strip())
    if not match:
        return None, None
    return match.group("host").strip("[]"), int(match.group("port"))


def valid_host(host):
    host = (host or "").strip().strip("[]")
    if not host:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return bool(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?", host))


def valid_port(port):
    try:
        value = int(str(port).strip())
    except (TypeError, ValueError):
        return False
    return 1 <= value <= 65535


def format_address(host, port):
    host = host.strip().strip("[]")
    if ":" in host:
        host = f"[{host}]"
    return f"{host}:{int(port)}"


def parse_devices(output):
    """Parse ``adb devices -l`` output."""
    devices = []
    for raw in (output or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        rest = parts[2:]
        # "no permissions (...)" spans several words; keep the state compact.
        if state == "no" and rest[:1] == ["permissions"]:
            state = "no permissions"
            rest = [part for part in rest[1:] if ":" in part]
        info = {}
        for token in rest:
            if ":" in token:
                key, value = token.split(":", 1)
                info[key] = value
        devices.append(
            AdbDevice(
                serial=serial,
                state=state,
                model=info.pop("model", ""),
                product=info.pop("product", ""),
                device=info.pop("device", ""),
                transport_id=info.pop("transport_id", ""),
                extra=info,
            )
        )
    return devices


def parse_mdns_services(output):
    """Parse ``adb mdns services`` output."""
    services = []
    for raw in (output or "").splitlines():
        line = raw.strip()
        if not line or line.lower().startswith("list of discovered"):
            continue
        parts = line.split()
        if len(parts) < 3:
            continue
        match = ADDRESS.fullmatch(parts[-1])
        if not match:
            continue
        services.append(
            MdnsService(
                instance=parts[0],
                service=parts[1].rstrip("."),
                host=match.group("host").strip("[]"),
                port=int(match.group("port")),
            )
        )
    return services


def parse_pair_result(output):
    """Return ``(success, guid)`` for ``adb pair`` output."""
    text = output or ""
    success = "successfully paired" in text.lower()
    match = PAIR_GUID.search(text)
    return success, (match.group("guid") if match else "")


# Interfaces that are never reachable from the PC's local network.
NON_LAN_INTERFACES = re.compile(r"^(lo|rmnet|ccmni|v4-rmnet|tun|ppp|dummy|ifb|sit|ip6tnl|clat|ipsec|r_rmnet|seth)", re.IGNORECASE)
LAN_PREFERENCE = ("wlan", "swlan", "ap", "eth", "usb", "rndis")
IFACE_HEADER = re.compile(r"^\d+:\s+(?P<iface>[^:@\s]+)")
ROUTE_SRC = re.compile(r"(?:^|\s)dev\s+(?P<iface>\S+).*?\ssrc\s+(?P<ip>\d{1,3}(?:\.\d{1,3}){3})")


def parse_ip_addresses(output):
    """Parse ``ip -4 addr show`` into ``[(interface, ip), ...]``."""
    found = []
    current = ""
    for line in (output or "").splitlines():
        header = IFACE_HEADER.match(line)
        if header:
            current = header.group("iface")
            continue
        match = re.match(r"^\s*inet\s+(\d{1,3}(?:\.\d{1,3}){3})/\d+", line)
        if match and current:
            found.append((current, match.group(1)))
    return found


def parse_routes(output):
    """Parse ``ip -4 route`` into ``[(interface, src_ip), ...]``."""
    return [(m.group("iface"), m.group("ip")) for m in map(ROUTE_SRC.search, (output or "").splitlines()) if m]


def _is_lan_ipv4(ip):
    try:
        address = ipaddress.IPv4Address(ip)
    except ValueError:
        return False
    return address.is_private and not address.is_loopback and not address.is_link_local


def choose_device_ip(addresses, routes=()):
    """Pick the phone's LAN address without assuming the interface is wlan0.

    Cellular and tunnel interfaces are skipped; Wi-Fi-like names win, and an
    address that also owns a kernel route is preferred.
    """
    routed = {ip for _iface, ip in routes}
    candidates = [
        (iface, ip) for iface, ip in list(addresses) + list(routes)
        if not NON_LAN_INTERFACES.match(iface) and _is_lan_ipv4(ip)
    ]
    if not candidates:
        return "", ""

    def rank(item):
        iface, ip = item
        kind = next((index for index, prefix in enumerate(LAN_PREFERENCE) if iface.lower().startswith(prefix)), len(LAN_PREFERENCE))
        return (kind, 0 if ip in routed else 1)

    iface, ip = sorted(candidates, key=rank)[0]
    return ip, iface


CONNECT_ERRORS = (
    ("refused", "Connection Refused"),
    ("timed out", "Connection Timeout"),
    ("timeout", "Connection Timeout"),
    ("unreachable", "Network Unreachable"),
    ("no route to host", "Network Unreachable"),
    ("authenticate", "Authorization Required"),
)


def classify_connect_error(output):
    text = (output or "").lower()
    for needle, reason in CONNECT_ERRORS:
        if needle in text:
            return reason
    return "Connection Failed"


def parse_connect_result(output):
    text = (output or "").lower()
    if "cannot" in text or "failed" in text or "unable" in text or "error" in text:
        return False
    return "connected to" in text


class AdbClient:
    """Run adb commands. ``runner`` is injectable for tests."""

    def __init__(self, adb_path, runner=run_hidden):
        self.adb_path = adb_path
        self._runner = runner

    def _run(self, *args, timeout=15.0, input_text=None):
        return self._runner([self.adb_path, *args], timeout=timeout, input_text=input_text)

    def version(self):
        result = self._run("version", timeout=10)
        match = re.search(r"Android Debug Bridge version ([\d.]+)", result.stdout)
        tools = re.search(r"Version ([\w.\-]+)", result.stdout)
        if not result.ok or not match:
            return None
        return f"{match.group(1)}" + (f" ({tools.group(1)})" if tools else "")

    def start_server(self):
        # Starting an already running server is a no-op; never kill it.
        return self._run("start-server", timeout=20)

    def devices(self):
        result = self._run("devices", "-l", timeout=15)
        if not result.ok:
            raise AdbError(result.output or "adb devices failed")
        return parse_devices(result.stdout)

    def mdns_services(self):
        result = self._run("mdns", "services", timeout=5)
        if not result.ok:
            return []
        return parse_mdns_services(result.stdout)

    def pair(self, address, code):
        # The pairing code is passed to adb only and never stored or logged.
        result = self._run("pair", address, code, timeout=30)
        success, guid = parse_pair_result(result.output)
        return success, guid, result.output

    def connect(self, address, timeout=20):
        result = self._run("connect", address, timeout=timeout)
        return parse_connect_result(result.output), result.output

    def disconnect(self, address):
        result = self._run("disconnect", address, timeout=10)
        return result.ok, result.output

    def getprop(self, serial, name):
        result = self._run("-s", serial, "shell", "getprop", name, timeout=10)
        return result.stdout.strip() if result.ok else ""

    def device_name(self, serial):
        result = self._run("-s", serial, "shell", "settings", "get", "global", "device_name", timeout=10)
        name = result.stdout.strip() if result.ok else ""
        return "" if name in ("", "null") else name

    def device_details(self, serial):
        return {
            "name": self.device_name(serial),
            "model": self.getprop(serial, "ro.product.model"),
            "manufacturer": self.getprop(serial, "ro.product.manufacturer"),
            "serialno": self.getprop(serial, "ro.serialno"),
            "android": self.getprop(serial, "ro.build.version.release"),
            "sdk": self.getprop(serial, "ro.build.version.sdk"),
            "ip": self.wifi_ip(serial),
        }

    def wifi_ip(self, serial):
        return self.detect_ip(serial)[0]

    def detect_ip(self, serial):
        """Return ``(ip, interface)``: wlan0 first, then every interface and
        the routing table, because not every phone names Wi-Fi ``wlan0``."""
        first = self._run("-s", serial, "shell", "ip", "-4", "addr", "show", "wlan0", timeout=10)
        ip, iface = choose_device_ip(parse_ip_addresses(first.stdout) if first.ok else [])
        if ip:
            return ip, iface
        addresses = self._run("-s", serial, "shell", "ip", "-4", "addr", "show", timeout=10)
        routes = self._run("-s", serial, "shell", "ip", "-4", "route", timeout=10)
        return choose_device_ip(
            parse_ip_addresses(addresses.stdout) if addresses.ok else [],
            parse_routes(routes.stdout) if routes.ok else [],
        )

    def tcpip(self, serial, port):
        result = self._run("-s", serial, "tcpip", str(int(port)), timeout=20)
        accepted = "restarting in tcp mode" in result.output.lower()
        return accepted, result.output

    def usb(self, serial):
        result = self._run("-s", serial, "usb", timeout=20)
        accepted = "restarting in usb mode" in result.output.lower()
        return accepted, result.output

    SETTINGS_SCREENS = {
        "developer": (
            ("-a", "android.settings.APPLICATION_DEVELOPMENT_SETTINGS"),
        ),
        "wireless_debugging": (
            ("-n", "com.android.settings/.Settings$WirelessDebuggingActivity"),
            ("-a", "android.settings.APPLICATION_DEVELOPMENT_SETTINGS"),
        ),
    }

    def open_settings(self, serial, screen):
        """Open an Android Settings screen over an authorized transport."""
        for flag, target in self.SETTINGS_SCREENS[screen]:
            result = self._run("-s", serial, "shell", "am", "start", flag, target, timeout=10)
            text = result.output.lower()
            if result.ok and "error" not in text and "exception" not in text:
                return True, target
        return False, result.output


class AdbError(RuntimeError):
    pass
