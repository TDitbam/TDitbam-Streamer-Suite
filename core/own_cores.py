"""Keep Streamer Suite itself off the cores games need: it runs on the E-Cores,
or on the first core when the CPU has no E-Cores.

Uses Windows CPU Sets instead of an affinity mask: a mask is inherited by every
program the app starts, so a game opened from a shortcut would be locked to the
same cores as well. No admin rights needed.
"""

import os
import struct

# SYSTEM_CPU_SET_INFORMATION: Size, Type, Id, Group, LogicalProcessorIndex,
# CoreIndex, LastLevelCacheIndex, NumaNodeIndex, EfficiencyClass
_CPU_SET = struct.Struct("<IIIHBBBBB")
E_CORES, FIRST_CORE = "E-Cores", "first core"


def pick_cores(data):
    """(which cores, their CPU Set IDs). The first core includes both of its
    threads when the CPU has SMT / Hyper-Threading."""
    found = []
    offset = 0
    while offset + _CPU_SET.size <= len(data):
        size, kind, cpu_id, group, logical, core, _cache, _node, efficiency = _CPU_SET.unpack_from(data, offset)
        if size == 0:
            break
        if kind == 0:  # CpuSetInformation
            found.append((group, logical, core, cpu_id, efficiency))
        offset += size
    if not found:
        return "", []
    fastest = max(entry[4] for entry in found)
    slower = [entry[3] for entry in found if entry[4] < fastest]
    if slower:
        return E_CORES, slower
    group, _logical, core, _id, _efficiency = min(found)
    return FIRST_CORE, [entry[3] for entry in found if (entry[0], entry[2]) == (group, core)]


def limit_own_cores():
    """Move this process to its cores. Returns a text for the log, "" when
    nothing was changed."""
    if os.name != "nt":
        return ""
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        query = kernel32.GetSystemCpuSetInformation
        query.argtypes = [ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG), wintypes.HANDLE,
                          wintypes.ULONG]
        apply = kernel32.SetProcessDefaultCpuSets
        apply.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.ULONG), wintypes.ULONG]
        apply.restype = wintypes.BOOL

        process = kernel32.GetCurrentProcess()
        length = wintypes.ULONG()
        query(None, 0, ctypes.byref(length), process, 0)
        buffer = ctypes.create_string_buffer(length.value)
        if not length.value or not query(buffer, length.value, ctypes.byref(length), process, 0):
            return ""
        name, ids = pick_cores(buffer.raw[:length.value])
        if not ids or not apply(process, (wintypes.ULONG * len(ids))(*ids), len(ids)):
            return ""
        return f"{name} ({len(ids)} logical cores)"
    except (AttributeError, OSError):  # Windows older than 10
        return ""
