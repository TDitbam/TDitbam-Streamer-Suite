"""Shared constants and formatters for the Mobile Microphone page."""

from core.mobile_mic import controller as ctl

from .ui_theme import COLORS

MODE_LABELS = (
    ("auto", "Auto Detect"),
    ("usb", "USB ADB"),
    ("usb_tcpip", "USB to Wireless TCP/IP"),
    ("pairing", "Wireless Debugging (Pairing)"),
    ("manual", "Manual IP Connection"),
)
BLUE = ("#153C5C", "#6CB6FF")
AMBER = ("#4A3A16", "#F2C66D")
STATE_STYLE = {
    ctl.DISCONNECTED: ("#2A2F3A", COLORS["muted"]),
    ctl.DETECTING: BLUE, ctl.DETECTING_IP: BLUE, ctl.ENABLING_TCPIP: BLUE, ctl.CONNECTING_WIRELESS: BLUE,
    ctl.USB_CONNECTED: BLUE, ctl.WIRELESS_CONNECTED: BLUE,
    ctl.WAITING_AUTH: AMBER, ctl.STARTING: AMBER, ctl.RECONNECTING: AMBER, ctl.USB_SETUP_REQUIRED: AMBER,
    ctl.STREAMING: ("#24452F", "#6BD58C"),
    ctl.ERROR: ("#542B2B", "#FF7B72"),
}
URI_VOLUME_MIXER = "ms-settings:apps-volume"
URI_SOUND_SETTINGS = "ms-settings:sound"
VB_CABLE_URL = "https://vb-audio.com/Cable/"
WRAP = 430


def _format_duration(seconds):
    if seconds is None:
        return "—"
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def _format_bytes(value):
    return "—" if value is None else f"{value / (1024 * 1024):.1f} MB"
