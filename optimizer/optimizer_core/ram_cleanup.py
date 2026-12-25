"""Empty the standby list: memory that Windows keeps as a file cache, much of it
from programs that were closed. The same as "Empty Standby List" in Sysinternals
RAMMap. RAMMap does it when it lies in the program folder (RAMMap\\RAMMap64.exe)
and the user accepted its license; otherwise Windows is asked directly.

Memory in use by running programs and games is not touched.
``StreamerSuite.exe --free-ram`` (Windows Task Scheduler) ends in ``main``.
"""

import ctypes
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime

from .config_loader import get_opt_config_path

_MEMORY_LIST_INFORMATION = 80
_PURGE_STANDBY_LIST = 4
RAMMAP_TIMEOUT_S = 60
_PRIVILEGE = "SeProfileSingleProcessPrivilege"  # administrators have it, switched off


@dataclass(frozen=True)
class Memory:
    free: int
    standby: int


class _MemoryLists(ctypes.Structure):
    """SYSTEM_MEMORY_LIST_INFORMATION, in pages."""
    _fields_ = [(name, ctypes.c_size_t) for name in ("zeroed", "free", "modified", "modified_no_write", "bad")] + [
        ("standby", ctypes.c_size_t * 8), ("repurposed", ctypes.c_size_t * 8), ("modified_page_file", ctypes.c_size_t)]


class _Privileges(ctypes.Structure):
    _pack_ = 4
    _layout_ = "ms"
    _fields_ = [("count", ctypes.c_ulong), ("luid", ctypes.c_longlong), ("attributes", ctypes.c_ulong)]


def _enable_privilege():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    advapi32.OpenProcessToken.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p]
    advapi32.AdjustTokenPrivileges.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p]
    token = ctypes.c_void_p()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x20 | 0x8, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        luid = ctypes.c_longlong()
        if not advapi32.LookupPrivilegeValueW(None, _PRIVILEGE, ctypes.byref(luid)):
            raise ctypes.WinError(ctypes.get_last_error())
        wanted = _Privileges(1, luid.value, 2)  # SE_PRIVILEGE_ENABLED
        done = advapi32.AdjustTokenPrivileges(token, 0, ctypes.byref(wanted), 0, None, None)
        error = ctypes.get_last_error()  # also set on "success" when the privilege is missing
        if not done or error:
            raise ctypes.WinError(error)
    finally:
        kernel32.CloseHandle(token)


def _check(status):
    if status:
        raise OSError(f"Windows refused (0x{status & 0xFFFFFFFF:08X})")


def _read(ntdll):
    lists = _MemoryLists()
    _check(ntdll.NtQuerySystemInformation(_MEMORY_LIST_INFORMATION, ctypes.byref(lists), ctypes.sizeof(lists), None))
    page = 4096
    return Memory((lists.zeroed + lists.free) * page, sum(lists.standby) * page)


def find_rammap():
    """RAMMap64.exe, or "" when it is missing or its license was not accepted yet.

    Only the program folder is searched: this runs with admin rights, and other
    programs cannot replace a file there. Without the license RAMMap would wait
    for an answer in a window that nobody expects."""
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return ""
    import winreg

    path = os.path.join(os.path.dirname(sys.executable), "RAMMap", "RAMMap64.exe")
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Sysinternals\RamMap") as key:
            accepted = winreg.QueryValueEx(key, "EulaAccepted")[0]
    except OSError:
        return ""
    return path if accepted == 1 and os.path.isfile(path) else ""


def _run_rammap(path):
    try:
        return subprocess.run([path, "-Et"], timeout=RAMMAP_TIMEOUT_S, creationflags=0x08000000).returncode == 0
    except (OSError, subprocess.TimeoutExpired):  # run() ends it after the timeout
        return False


def purge_standby():
    """Empty the standby list. Returns (before, after, who did it); needs admin rights."""
    if os.name != "nt":
        raise OSError("Windows only")
    _enable_privilege()
    ntdll = ctypes.WinDLL("ntdll")
    before = _read(ntdll)
    rammap = find_rammap()
    if rammap and _run_rammap(rammap):
        return before, _read(ntdll), "RAMMap"
    command = ctypes.c_int(_PURGE_STANDBY_LIST)
    _check(ntdll.NtSetSystemInformation(_MEMORY_LIST_INFORMATION, ctypes.byref(command), ctypes.sizeof(command)))
    return before, _read(ntdll), "Windows"


# ---------------------------------------------------------------- report
def state_path():
    return os.path.join(os.path.dirname(get_opt_config_path()), "ram_cleanup_state.json")


def load_report():
    try:
        with open(state_path(), encoding="utf-8") as file:
            report = json.load(file)
    except (OSError, ValueError):
        return {}
    return report if isinstance(report, dict) else {}


def main():
    """One round. The Cleanup tab shows the saved report."""
    report = {"at": datetime.now().isoformat(timespec="seconds"), "freed": 0, "free": 0, "by": "", "error": ""}
    try:
        before, after, by = purge_standby()
        report.update(freed=max(0, before.standby - after.standby), free=after.free, by=by)
    except Exception as error:  # nobody sees this process: the tab must tell
        report["error"] = str(error) or type(error).__name__
    path = state_path()
    handle, partial = tempfile.mkstemp(prefix="ram_cleanup_", suffix=".tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(report, file, ensure_ascii=False)
        os.replace(partial, path)
    except OSError:
        os.remove(partial)
        raise
    return 1 if report["error"] else 0
