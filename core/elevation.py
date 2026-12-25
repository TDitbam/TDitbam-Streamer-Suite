"""Administrator privileges on demand.

Streamer Suite starts as a normal user. Bot Live Chat, the phone microphone,
screen sharing and the dashboard work without admin rights. Only features that
change other programs or Windows itself (Optimizer, CPU Stability, the
elevated startup task) ask Windows for admin rights, by restarting the app
through the UAC prompt.

The app still starts elevated right away when the user has a feature that
must work from launch: "Always run as administrator", "Auto Start Optimizer"
or a CPU Stability profile applied on startup.
"""

import configparser
import ctypes
import json
import os
import sys
import time

# Passed to the elevated copy so it waits for this process to release the
# single-instance lock instead of exiting as a duplicate launch.
ELEVATED_RELAUNCH_FLAG = "--elevated-relaunch"
RELAUNCH_LOCK_TIMEOUT_S = 15.0


def is_windows():
    return os.name == "nt"


def is_admin():
    """True when this process has admin rights (always True off Windows).

    Off Windows there is no UAC, so features are never blocked in
    development runs.
    """
    if not is_windows():
        return True
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def relaunch_command(argv=None, frozen=None, executable=None):
    """Return (program, parameters) that start this app again elevated."""
    argv = list(sys.argv if argv is None else argv)
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    executable = executable or sys.executable
    extra = [arg for arg in argv[1:] if arg != ELEVATED_RELAUNCH_FLAG]
    extra.append(ELEVATED_RELAUNCH_FLAG)
    if frozen:
        args = extra
    else:
        args = [os.path.abspath(argv[0]), *extra]
    return executable, " ".join(_quote(arg) for arg in args)


def _quote(arg):
    if arg and not any(ch in arg for ch in ' \t"'):
        return arg
    return '"' + arg.replace('"', '\\"') + '"'


def relaunch_as_admin(argv=None):
    """Ask Windows (UAC) to start an elevated copy of the app.

    Returns True when the elevated copy was started. Returns False when the
    user declined the UAC prompt or Windows refused, so the caller keeps
    running as a normal user.
    """
    if not is_windows():
        return False
    program, params = relaunch_command(argv)
    try:
        result = ctypes.windll.shell32.ShellExecuteW(None, "runas", program, params, None, 1)
    except (AttributeError, OSError):
        return False
    # ShellExecuteW returns a value greater than 32 on success.
    return int(result) > 32


class _ShellExecuteInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_ulong), ("fMask", ctypes.c_ulong), ("hwnd", ctypes.c_void_p),
        ("lpVerb", ctypes.c_wchar_p), ("lpFile", ctypes.c_wchar_p), ("lpParameters", ctypes.c_wchar_p),
        ("lpDirectory", ctypes.c_wchar_p), ("nShow", ctypes.c_int), ("hInstApp", ctypes.c_void_p),
        ("lpIDList", ctypes.c_void_p), ("lpClass", ctypes.c_wchar_p), ("hkeyClass", ctypes.c_void_p),
        ("dwHotKey", ctypes.c_ulong), ("hIcon", ctypes.c_void_p), ("hProcess", ctypes.c_void_p),
    ]


def run_elevated(program, arguments, timeout_s=60):
    """Run one hidden command through the UAC prompt and wait for it (worker thread).

    Returns its exit code, or None when the user declined or it did not end."""
    if not is_windows():
        return None
    info = _ShellExecuteInfo(
        cbSize=ctypes.sizeof(_ShellExecuteInfo), fMask=0x40 | 0x100,  # keep the process handle, no async
        lpVerb="runas", lpFile=program, lpParameters=" ".join(_quote(arg) for arg in arguments), nShow=0)
    kernel32 = ctypes.windll.kernel32
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)) or not info.hProcess:
        return None
    process = ctypes.c_void_p(info.hProcess)
    try:
        if kernel32.WaitForSingleObject(process, int(timeout_s * 1000)) != 0:
            return None
        code = ctypes.c_ulong()
        return code.value if kernel32.GetExitCodeProcess(process, ctypes.byref(code)) else None
    finally:
        kernel32.CloseHandle(process)


def is_elevated_relaunch(argv=None):
    return ELEVATED_RELAUNCH_FLAG in (sys.argv if argv is None else argv)


def acquire_after_relaunch(instance, timeout=RELAUNCH_LOCK_TIMEOUT_S, sleep=time.sleep,
                           clock=time.monotonic):
    """Acquire the single-instance lock, waiting for the old copy to exit."""
    deadline = clock() + timeout
    while True:
        if instance.acquire():
            return True
        if clock() >= deadline:
            return False
        sleep(0.25)


def startup_needs_admin(config_path, cpu_state_path):
    """True when a setting needs admin rights from the moment the app starts."""
    config = configparser.ConfigParser()
    try:
        config.read(config_path, encoding="utf-8")
    except (OSError, configparser.Error):
        config = configparser.ConfigParser()
    for key in ("run_as_admin", "auto_start_optimizer"):
        try:
            if config.getboolean("settings", key, fallback=False):
                return True
        except ValueError:
            continue
    try:
        with open(cpu_state_path, encoding="utf-8") as handle:
            state = json.load(handle)
    except (OSError, ValueError):
        return False
    return isinstance(state, dict) and isinstance(state.get("startup"), dict)
