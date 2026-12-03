"""Read the current CPU readings published by HWiNFO's shared memory interface."""

import ctypes
import os
import struct
from ctypes import wintypes
from time import time

from .cpu_stability_telemetry import SAMPLE_MAX_AGE


HEADER = struct.Struct("<4sIIq6I")
MAX_BYTES = 8 * 1024 * 1024
MAPPING_NAME = r"Global\HWiNFO_SENS_SM2"


def _sections(header):
    signature, version, _, stamp, groups, group_size, group_count, rows, row_size, row_count = header
    if signature != b"HWiS" or version not in (1, 2) or not stamp:
        return None
    if groups < HEADER.size or group_size < 264 or row_size < 316 or not group_count or not row_count:
        return None
    if groups + group_size * group_count > rows:
        return None
    end = rows + row_size * row_count
    if end > MAX_BYTES:
        return None
    return end


def _string(buf, start, size):
    return buf[start:start + size].split(b"\0", 1)[0].decode("latin-1").strip().lower()


def parse_hwinfo_sensors(buf, now):
    if len(buf) < HEADER.size:
        return {}
    header = HEADER.unpack_from(buf)
    end = _sections(header)
    _, _, _, stamp, groups, group_size, group_count, rows, row_size, row_count = header
    if end is None or end > len(buf) or not 0 <= now - stamp <= SAMPLE_MAX_AGE:
        return {}
    names = [_string(buf, groups + i * group_size + 8, 128) for i in range(group_count)]
    metrics = {}
    flags = {}
    for i in range(row_count):
        pos = rows + i * row_size
        kind, group, _ = struct.unpack_from("<III", buf, pos)
        if group >= group_count:
            continue
        name = names[group]
        if not name.startswith("cpu [#0]:"):
            continue
        label = _string(buf, pos + 12, 128)
        unit = _string(buf, pos + 268, 16)
        value, = struct.unpack_from("<d", buf, pos + 284)
        if kind == 6 and label == "average effective clock" and unit == "mhz" and 0 <= value <= 20000:
            metrics["effective_clock_mhz"] = value
        elif kind == 1 and label == "cpu package" and unit in ("c", "°c") and -50 <= value <= 150:
            if name.endswith(": dts") or "cpu_temperature_c" not in metrics:
                metrics["cpu_temperature_c"] = value
        elif kind == 5 and label == "cpu package power" and unit == "w" and 0 <= value <= 2000:
            metrics["cpu_package_power_w"] = value
        elif kind == 8 and name.endswith(": dts") and unit == "yes/no" and value in (0, 1):
            if label in ("package/ring thermal throttling", "package/ring power limit exceeded"):
                flags[label] = bool(value)
    for label, key in (("package/ring thermal throttling", "thermal_throttling"),
                       ("package/ring power limit exceeded", "power_limit_throttling")):
        if label in flags:
            metrics[key] = flags[label]
    return metrics


def _shared_snapshot():
    if os.name != "nt":
        return b""
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.OpenFileMappingW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    api.OpenFileMappingW.restype = wintypes.HANDLE
    api.MapViewOfFile.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t)
    api.MapViewOfFile.restype = ctypes.c_void_p
    api.UnmapViewOfFile.argtypes = (ctypes.c_void_p,)
    api.CloseHandle.argtypes = (wintypes.HANDLE,)
    file_map_read = 4
    handle = api.OpenFileMappingW(file_map_read, False, MAPPING_NAME)
    if not handle:
        return b""

    def copy_view(length):
        ptr = api.MapViewOfFile(handle, file_map_read, 0, 0, length)
        if not ptr:
            return b""
        try:
            return ctypes.string_at(ptr, length)
        finally:
            api.UnmapViewOfFile(ptr)

    try:
        header = copy_view(HEADER.size)
        size = _sections(HEADER.unpack(header)) if len(header) == HEADER.size else None
        if size is None:
            return b""
        # Never create the section. Drop a changing snapshot if a poll races the copy.
        first = copy_view(size)
        if first.startswith(header) and first == copy_view(size):
            return first
        return b""
    finally:
        api.CloseHandle(handle)


def read_hwinfo_sensors():
    return parse_hwinfo_sensors(_shared_snapshot(), time())
