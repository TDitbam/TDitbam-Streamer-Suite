"""Read-only list of Windows audio endpoints (no extra packages, no changes).

Windows keeps every endpoint under ``MMDevices\\Audio``. Reading those keys
lets the page show what is installed (for example VB-CABLE) without touching
the default audio device.
"""

import os
from dataclasses import dataclass

MMDEVICES = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio"
PKEY_DEVICE_DESCRIPTION = "{a45c254e-df1c-4efd-8020-67d146a850e0},2"
PKEY_INTERFACE_NAME = "{b3f8fa53-0004-438e-9003-51a46e139bfc},6"
DEVICE_STATE_ACTIVE = 0x1


@dataclass
class AudioEndpoint:
    name: str
    adapter: str
    flow: str  # "render" (output) or "capture" (input)
    active: bool

    @property
    def label(self):
        return f"{self.name} ({self.adapter})" if self.adapter else self.name

    @property
    def is_virtual_cable(self):
        text = self.label.lower()
        return "cable" in text or "vb-audio" in text or "voicemeeter" in text


def _read_flow(winreg, flow):
    endpoints = []
    path = f"{MMDEVICES}\\{'Render' if flow == 'render' else 'Capture'}"
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path)
    except OSError:
        return endpoints
    with root:
        index = 0
        while True:
            try:
                device_id = winreg.EnumKey(root, index)
            except OSError:
                break
            index += 1
            try:
                with winreg.OpenKey(root, device_id) as device:
                    state, _ = winreg.QueryValueEx(device, "DeviceState")
                with winreg.OpenKey(root, device_id + r"\Properties") as props:
                    name = _value(winreg, props, PKEY_DEVICE_DESCRIPTION)
                    adapter = _value(winreg, props, PKEY_INTERFACE_NAME)
            except OSError:
                continue
            if name:
                endpoints.append(AudioEndpoint(name, adapter, flow, state == DEVICE_STATE_ACTIVE))
    return endpoints


def _value(winreg, key, name):
    try:
        value, _ = winreg.QueryValueEx(key, name)
    except OSError:
        return ""
    return str(value).strip()


def list_endpoints(active_only=True):
    if os.name != "nt":
        return []
    import winreg

    endpoints = _read_flow(winreg, "render") + _read_flow(winreg, "capture")
    if active_only:
        endpoints = [endpoint for endpoint in endpoints if endpoint.active]
    return sorted(endpoints, key=lambda e: (e.flow, e.label.lower()))


def find_virtual_cable(endpoints):
    """Return ``(output, input)`` virtual cable endpoints, if present."""
    output = next((e for e in endpoints if e.flow == "render" and e.is_virtual_cable), None)
    capture = next((e for e in endpoints if e.flow == "capture" and e.is_virtual_cable), None)
    return output, capture
