"""Windows Core Audio (MMDevice API) and Configuration Manager via ctypes.

Used to find audio endpoints by Device ID and driver identity (not by
name), read their state and mix format, read the peak level of an
endpoint (IAudioMeterInformation) and the status of the PnP device that
owns it. No packages beyond the standard library are needed.

Every COM call happens on the calling thread, which must call
``init_com()`` first (``CoreAudio`` does this for you).
"""

import ctypes
import os
import struct
from ctypes import wintypes
from dataclasses import dataclass, field

E_RENDER, E_CAPTURE = 0, 1
DEVICE_STATE_ACTIVE = 0x1
DEVICE_STATE_DISABLED = 0x2
DEVICE_STATE_NOTPRESENT = 0x4
DEVICE_STATE_UNPLUGGED = 0x8
DEVICE_STATEMASK_ALL = 0xF
STATE_NAMES = {DEVICE_STATE_ACTIVE: "active", DEVICE_STATE_DISABLED: "disabled",
               DEVICE_STATE_NOTPRESENT: "not present", DEVICE_STATE_UNPLUGGED: "unplugged"}

CLSID_MMDEVICE_ENUMERATOR = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"
IID_IMMDEVICE_ENUMERATOR = "{A95664D2-9614-4F35-A746-DE8DB63617E6}"
IID_IAUDIO_METER_INFORMATION = "{C02216F6-8C67-4B5B-9D00-D008E73E0064}"
CLSCTX_ALL = 0x17
COINIT_MULTITHREADED = 0x0
RPC_E_CHANGED_MODE = -2147417850
VT_LPWSTR, VT_BLOB = 31, 65

# (fmtid, pid) property keys
PKEY_DEVICE_DESCRIPTION = ("{a45c254e-df1c-4efd-8020-67d146a850e0}", 2)   # "CABLE Input"
PKEY_DEVICE_FRIENDLY_NAME = ("{a45c254e-df1c-4efd-8020-67d146a850e0}", 14)  # "CABLE Input (VB-Audio ...)"
PKEY_INTERFACE_NAME = ("{b3f8fa53-0004-438e-9003-51a46e139bfc}", 6)        # "VB-Audio Virtual Cable"
PKEY_KS_DEVNODE = ("{b3f8fa53-0004-438e-9003-51a46e139bfc}", 2)            # "{1}.ROOT\MEDIA\0001"
PKEY_DRIVER_HARDWARE_ID = ("{a8b865dd-2e3d-4094-ad97-e593a70c75d6}", 8)    # matching hardware id
PKEY_ENGINE_DEVICE_FORMAT = ("{f19f064d-082c-4e27-bc73-6882a1bb8e4c}", 0)  # WAVEFORMATEX(EXTENSIBLE)
DEVPKEY_DRIVER_PROVIDER = ("{a8b865dd-2e3d-4094-ad97-e593a70c75d6}", 9)
DEVPKEY_DRIVER_VERSION = ("{a8b865dd-2e3d-4094-ad97-e593a70c75d6}", 3)

# Configuration Manager
CR_SUCCESS = 0
DN_NEED_RESTART = 0x00000100  # DN_LIAR
DN_HAS_PROBLEM = 0x00000400
CM_PROB_NEED_RESTART = 14
CM_PROB_DISABLED = 22
DEVPROP_TYPE_STRING = 0x12


class CoreAudioError(Exception):
    pass


@dataclass
class Endpoint:
    endpoint_id: str
    flow: str  # "render" (playback) or "capture" (recording)
    state: int
    name: str = ""
    friendly_name: str = ""
    interface_name: str = ""
    hardware_id: str = ""
    devnode: str = ""  # PnP instance id of the owning device, e.g. ROOT\MEDIA\0001
    sample_rate: int = 0
    channels: int = 0
    bits: int = 0

    @property
    def active(self):
        return self.state == DEVICE_STATE_ACTIVE

    @property
    def state_name(self):
        return STATE_NAMES.get(self.state, f"state {self.state}")


@dataclass
class DevNodeStatus:
    instance_id: str
    found: bool
    status: int = 0
    problem: int = 0
    provider: str = ""
    version: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def needs_restart(self):
        return bool(self.status & DN_NEED_RESTART) or self.problem == CM_PROB_NEED_RESTART

    @property
    def disabled(self):
        return self.problem == CM_PROB_DISABLED

    @property
    def has_problem(self):
        return bool(self.status & DN_HAS_PROBLEM) and self.problem != 0


def parse_wave_format(blob):
    """Return (sample_rate, channels, bits) from a WAVEFORMATEX blob."""
    if not blob or len(blob) < 16:
        return 0, 0, 0
    _tag, channels, rate, _bytes_per_sec, _align, bits = struct.unpack_from("<HHIIHH", blob, 0)
    return rate, channels, bits


def devnode_from_property(value):
    """``{1}.ROOT\\MEDIA\\0001`` -> ``ROOT\\MEDIA\\0001``."""
    if not value:
        return ""
    if value.startswith("{") and "}." in value:
        return value.split("}.", 1)[1]
    return value


class _Guid(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


class _PropertyKey(ctypes.Structure):
    _fields_ = [("fmtid", _Guid), ("pid", wintypes.DWORD)]


class _Blob(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.ULONG), ("pBlobData", ctypes.c_void_p)]


class _PropVariantUnion(ctypes.Union):
    _fields_ = [("pwszVal", ctypes.c_void_p), ("blob", _Blob), ("raw", ctypes.c_ubyte * 16)]


class _PropVariant(ctypes.Structure):
    _fields_ = [("vt", wintypes.USHORT), ("r1", wintypes.WORD), ("r2", wintypes.WORD), ("r3", wintypes.WORD),
                ("u", _PropVariantUnion)]


def _method(pointer, index, *argtypes):
    vtable = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(vtable[index])


def _check(result, what):
    if result < 0:
        raise CoreAudioError(f"{what} failed (0x{result & 0xFFFFFFFF:08X})")


class CoreAudio:
    """One instance per thread. Close it (or use ``with``) when done."""

    def __init__(self):
        if os.name != "nt":
            raise CoreAudioError("Windows Core Audio is only available on Windows")
        self.ole32 = ctypes.WinDLL("ole32")
        self.ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        self.ole32.CoInitializeEx.restype = ctypes.c_long
        self.ole32.CoCreateInstance.argtypes = [ctypes.POINTER(_Guid), ctypes.c_void_p, wintypes.DWORD,
                                                ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p)]
        self.ole32.CoCreateInstance.restype = ctypes.c_long
        self.ole32.CLSIDFromString.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(_Guid)]
        self.ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        self.ole32.PropVariantClear.argtypes = [ctypes.POINTER(_PropVariant)]
        result = self.ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
        if result < 0 and result != RPC_E_CHANGED_MODE:
            _check(result, "CoInitializeEx")
        self._enumerator = ctypes.c_void_p()
        _check(self.ole32.CoCreateInstance(ctypes.byref(self.guid(CLSID_MMDEVICE_ENUMERATOR)), None, CLSCTX_ALL,
                                           ctypes.byref(self.guid(IID_IMMDEVICE_ENUMERATOR)),
                                           ctypes.byref(self._enumerator)), "CoCreateInstance(MMDeviceEnumerator)")

    def guid(self, text):
        value = _Guid()
        self.ole32.CLSIDFromString(text, ctypes.byref(value))
        return value

    def close(self):
        if self._enumerator:
            _method(self._enumerator, 2)(self._enumerator)
            self._enumerator = None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    @staticmethod
    def _release(pointer):
        if pointer:
            _method(pointer, 2)(pointer)

    def _property(self, store, key):
        prop_key = _PropertyKey(self.guid(key[0]), key[1])
        value = _PropVariant()
        if _method(store, 5, ctypes.POINTER(_PropertyKey), ctypes.POINTER(_PropVariant))(
                store, ctypes.byref(prop_key), ctypes.byref(value)) < 0:
            return None
        try:
            if value.vt == VT_LPWSTR and value.u.pwszVal:
                return ctypes.wstring_at(value.u.pwszVal)
            if value.vt == VT_BLOB and value.u.blob.pBlobData:
                return ctypes.string_at(value.u.blob.pBlobData, value.u.blob.cbSize)
            return None
        finally:
            self.ole32.PropVariantClear(ctypes.byref(value))

    def _describe(self, device, flow):
        id_pointer = ctypes.c_void_p()
        _check(_method(device, 5, ctypes.POINTER(ctypes.c_void_p))(device, ctypes.byref(id_pointer)), "GetId")
        endpoint_id = ctypes.wstring_at(id_pointer.value)
        self.ole32.CoTaskMemFree(id_pointer)
        state = wintypes.DWORD()
        _method(device, 6, ctypes.POINTER(wintypes.DWORD))(device, ctypes.byref(state))
        endpoint = Endpoint(endpoint_id, flow, state.value)
        store = ctypes.c_void_p()
        if _method(device, 4, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))(device, 0, ctypes.byref(store)) >= 0:
            try:
                endpoint.name = self._property(store, PKEY_DEVICE_DESCRIPTION) or ""
                endpoint.friendly_name = self._property(store, PKEY_DEVICE_FRIENDLY_NAME) or ""
                endpoint.interface_name = self._property(store, PKEY_INTERFACE_NAME) or ""
                endpoint.hardware_id = self._property(store, PKEY_DRIVER_HARDWARE_ID) or ""
                endpoint.devnode = devnode_from_property(self._property(store, PKEY_KS_DEVNODE) or "")
                blob = self._property(store, PKEY_ENGINE_DEVICE_FORMAT)
                if isinstance(blob, bytes):
                    endpoint.sample_rate, endpoint.channels, endpoint.bits = parse_wave_format(blob)
            finally:
                self._release(store)
        return endpoint

    def endpoints(self, state_mask=DEVICE_STATEMASK_ALL):
        found = []
        for flow_value, flow in ((E_RENDER, "render"), (E_CAPTURE, "capture")):
            collection = ctypes.c_void_p()
            _check(_method(self._enumerator, 3, ctypes.c_int, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))(
                self._enumerator, flow_value, state_mask, ctypes.byref(collection)), "EnumAudioEndpoints")
            try:
                count = wintypes.UINT()
                _method(collection, 3, ctypes.POINTER(wintypes.UINT))(collection, ctypes.byref(count))
                for index in range(count.value):
                    device = ctypes.c_void_p()
                    if _method(collection, 4, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p))(
                            collection, index, ctypes.byref(device)) < 0:
                        continue
                    try:
                        found.append(self._describe(device, flow))
                    except CoreAudioError:
                        pass
                    finally:
                        self._release(device)
            finally:
                self._release(collection)
        return found

    def open_meter(self, endpoint_id):
        """Return a ``PeakMeter`` for an active endpoint (IAudioMeterInformation)."""
        device = ctypes.c_void_p()
        _check(_method(self._enumerator, 5, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p))(
            self._enumerator, endpoint_id, ctypes.byref(device)), "GetDevice")
        try:
            meter = ctypes.c_void_p()
            _check(_method(device, 3, ctypes.POINTER(_Guid), wintypes.DWORD, ctypes.c_void_p,
                           ctypes.POINTER(ctypes.c_void_p))(
                device, ctypes.byref(self.guid(IID_IAUDIO_METER_INFORMATION)), CLSCTX_ALL, None,
                ctypes.byref(meter)), "Activate(IAudioMeterInformation)")
        finally:
            self._release(device)
        return PeakMeter(meter)


class PeakMeter:
    def __init__(self, pointer):
        self._pointer = pointer

    def peak(self):
        value = ctypes.c_float()
        _check(_method(self._pointer, 3, ctypes.POINTER(ctypes.c_float))(self._pointer, ctypes.byref(value)),
               "GetPeakValue")
        return max(0.0, min(1.0, value.value))

    def close(self):
        if self._pointer:
            _method(self._pointer, 2)(self._pointer)
            self._pointer = None


def devnode_status(instance_id):
    """Status, problem code and driver provider of a PnP device (cfgmgr32)."""
    if os.name != "nt" or not instance_id:
        return DevNodeStatus(instance_id, False)
    cfg = ctypes.WinDLL("cfgmgr32")
    devinst = wintypes.DWORD()
    if cfg.CM_Locate_DevNodeW(ctypes.byref(devinst), wintypes.LPCWSTR(instance_id), 0) != CR_SUCCESS:
        return DevNodeStatus(instance_id, False)
    status, problem = wintypes.ULONG(), wintypes.ULONG()
    result = DevNodeStatus(instance_id, True)
    if cfg.CM_Get_DevNode_Status(ctypes.byref(status), ctypes.byref(problem), devinst, 0) == CR_SUCCESS:
        result.status, result.problem = status.value, problem.value
    result.provider = _devnode_string(cfg, devinst, DEVPKEY_DRIVER_PROVIDER)
    result.version = _devnode_string(cfg, devinst, DEVPKEY_DRIVER_VERSION)
    return result


def _devnode_string(cfg, devinst, key):
    ole32 = ctypes.WinDLL("ole32")
    prop_key = _PropertyKey()
    ole32.CLSIDFromString(wintypes.LPCWSTR(key[0]), ctypes.byref(prop_key.fmtid))
    prop_key.pid = key[1]
    prop_type = wintypes.ULONG()
    size = wintypes.ULONG(0)
    cfg.CM_Get_DevNode_PropertyW(devinst, ctypes.byref(prop_key), ctypes.byref(prop_type), None, ctypes.byref(size), 0)
    if not size.value:
        return ""
    buffer = ctypes.create_string_buffer(size.value)
    if cfg.CM_Get_DevNode_PropertyW(devinst, ctypes.byref(prop_key), ctypes.byref(prop_type), buffer,
                                    ctypes.byref(size), 0) != CR_SUCCESS or prop_type.value != DEVPROP_TYPE_STRING:
        return ""
    return buffer.raw.decode("utf-16-le").rstrip("\x00")
