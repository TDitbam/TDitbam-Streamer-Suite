"""Per-app audio output routing on Windows (no extra packages, no drivers).

Windows 10 1803+ lets each program use its own output device (Settings >
Sound > Volume mixer). This module talks to the same WinRT factory the
Settings page uses, ``Windows.Media.Internal.AudioPolicyConfig``, so scrcpy
can be sent to "CABLE Input" without changing the default device.

The factory is not a documented public API. Its interface GUID changed once
(Windows 10 21H2), so both known GUIDs are tried, and every change is read
back from Windows before it is reported as done.
"""

import ctypes
import os
from ctypes import wintypes
from dataclasses import dataclass

RUNTIME_CLASS = "Windows.Media.Internal.AudioPolicyConfig"
FACTORY_IIDS = (
    "{ab3d4648-e242-459f-b02f-541c70306324}",  # Windows 10 21H2 and later, Windows 11
    "{2a59116d-6c4f-45e0-a74f-707e3fef9258}",  # Windows 10 1803 - 21H1
)
DEVINTERFACE_AUDIO_RENDER = "{e6327cad-dcec-4949-ae8a-991e976a79d2}"
MMDEVAPI_PREFIX = "\\\\?\\SWD#MMDEVAPI#"
E_RENDER = 0
ROLES = (0, 1)  # eConsole, eMultimedia (what the Settings page sets)
# IUnknown (3) + IInspectable (3) + 19 methods this module does not use.
VTBL_SET_PERSISTED = 25
VTBL_GET_PERSISTED = 26
RO_INIT_MULTITHREADED = 1
RPC_E_CHANGED_MODE = -2147417850


class AudioRoutingError(Exception):
    """Per-app routing is not available on this Windows build."""


@dataclass(frozen=True)
class RouteResult:
    ok: bool
    detail: str


def render_device_path(endpoint_id):
    """``{0.0.0.00000000}.{guid}`` -> the device path the factory expects."""
    return f"{MMDEVAPI_PREFIX}{endpoint_id}#{DEVINTERFACE_AUDIO_RENDER}"


def same_endpoint(device_path, endpoint_id):
    """True when ``device_path`` (as Windows reports it) names ``endpoint_id``."""
    return bool(device_path and endpoint_id) and endpoint_id.lower() in device_path.lower()


class _Guid(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


class _Api:
    """Thin ctypes binding; created lazily so importing works off Windows."""

    def __init__(self):
        if os.name != "nt":
            raise AudioRoutingError("Per-app audio routing needs Windows 10 version 1803 or later")
        self.combase = ctypes.WinDLL("combase")
        self.ole32 = ctypes.WinDLL("ole32")
        c = self.combase
        c.WindowsCreateString.argtypes = [wintypes.LPCWSTR, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
        c.WindowsCreateString.restype = ctypes.c_long
        c.WindowsDeleteString.argtypes = [ctypes.c_void_p]
        c.WindowsDeleteString.restype = ctypes.c_long
        c.WindowsGetStringRawBuffer.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        c.WindowsGetStringRawBuffer.restype = ctypes.c_void_p
        c.RoGetActivationFactory.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p)]
        c.RoGetActivationFactory.restype = ctypes.c_long
        c.RoInitialize.argtypes = [ctypes.c_int]
        c.RoInitialize.restype = ctypes.c_long
        self.ole32.IIDFromString.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(_Guid)]
        self.ole32.IIDFromString.restype = ctypes.c_long

    def init_thread(self):
        result = self.combase.RoInitialize(RO_INIT_MULTITHREADED)
        if result < 0 and result != RPC_E_CHANGED_MODE:
            raise AudioRoutingError(f"RoInitialize failed (0x{result & 0xFFFFFFFF:08X})")

    def hstring(self, text):
        handle = ctypes.c_void_p()
        result = self.combase.WindowsCreateString(text, len(text), ctypes.byref(handle))
        if result < 0:
            raise AudioRoutingError(f"WindowsCreateString failed (0x{result & 0xFFFFFFFF:08X})")
        return handle

    def text(self, handle):
        if not handle:
            return ""
        length = ctypes.c_uint32()
        buffer = self.combase.WindowsGetStringRawBuffer(handle, ctypes.byref(length))
        return ctypes.wstring_at(buffer, length.value) if buffer else ""

    def factory(self):
        name = self.hstring(RUNTIME_CLASS)
        try:
            for iid_text in FACTORY_IIDS:
                iid = _Guid()
                self.ole32.IIDFromString(iid_text, ctypes.byref(iid))
                pointer = ctypes.c_void_p()
                if self.combase.RoGetActivationFactory(name, ctypes.byref(iid), ctypes.byref(pointer)) >= 0 and pointer:
                    return pointer
        finally:
            self.combase.WindowsDeleteString(name)
        raise AudioRoutingError("This Windows version does not offer per-app audio output selection")

    @staticmethod
    def method(pointer, index, *argtypes):
        vtable = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
        return prototype(vtable[index])

    def release(self, pointer):
        self.method(pointer, 2)(pointer)


class AudioPolicy:
    """Set and read the output device Windows uses for one process."""

    def __init__(self, api=None):
        self._api = api or _Api()
        self._api.init_thread()
        self._factory = self._api.factory()

    def close(self):
        if self._factory:
            self._api.release(self._factory)
            self._factory = None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def set_output(self, pid, endpoint_id):
        setter = self._api.method(self._factory, VTBL_SET_PERSISTED, wintypes.UINT, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_void_p)
        device = self._api.hstring(render_device_path(endpoint_id)) if endpoint_id else ctypes.c_void_p()
        try:
            for role in ROLES:
                result = setter(self._factory, pid, E_RENDER, role, device)
                if result < 0:
                    raise AudioRoutingError(f"Windows refused the change (0x{result & 0xFFFFFFFF:08X})")
        finally:
            if device:
                self._api.combase.WindowsDeleteString(device)

    def get_output(self, pid, role=ROLES[1]):
        getter = self._api.method(self._factory, VTBL_GET_PERSISTED, wintypes.UINT, ctypes.c_int, ctypes.c_int,
                                  ctypes.POINTER(ctypes.c_void_p))
        handle = ctypes.c_void_p()
        result = getter(self._factory, pid, E_RENDER, role, ctypes.byref(handle))
        if result < 0:
            raise AudioRoutingError(f"Windows did not report the device (0x{result & 0xFFFFFFFF:08X})")
        try:
            return self._api.text(handle)
        finally:
            if handle:
                self._api.combase.WindowsDeleteString(handle)


def route_process_output(pid, endpoint_id, policy_factory=AudioPolicy):
    """Send ``pid``'s audio to ``endpoint_id`` and confirm it by reading it back."""
    try:
        with policy_factory() as policy:
            policy.set_output(pid, endpoint_id)
            reported = policy.get_output(pid)
    except (AudioRoutingError, OSError) as error:
        return RouteResult(False, str(error))
    if same_endpoint(reported, endpoint_id):
        return RouteResult(True, "Windows confirmed the output device")
    if not endpoint_id and not reported:
        return RouteResult(True, "Windows confirmed the default output")
    return RouteResult(False, f"Windows reports a different device: {reported or 'default'}")
