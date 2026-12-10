"""VB-CABLE Virtual Audio Driver: detection and installation.

VB-CABLE is developed by VB-Audio Software (Vincent Burel), donationware,
https://vb-audio.com/Cable/ . Streamer Suite only runs the original,
unmodified VB-Audio setup program; it never builds, patches or re-signs a
driver and never touches Driver Signature Enforcement, Secure Boot or
Memory Integrity. Only the standard VB-CABLE is used (never A+B or C+D).

Detection uses the Windows Core Audio API: an endpoint counts as VB-CABLE
only when its driver Hardware ID is ``VBAudioVACWDM``; the owning PnP
device's status, problem code and driver provider are read with cfgmgr32.
"""

import ctypes
import hashlib
import os
import subprocess
import time
import urllib.request
import zipfile
from ctypes import wintypes
from dataclasses import dataclass, field

from .core_audio import CoreAudio, CoreAudioError, devnode_status
from .process_utils import CREATE_NO_WINDOW

HARDWARE_ID = "VBAudioVACWDM"
SERVICE_KEY = r"SYSTEM\CurrentControlSet\Services\VBAudioVACMME"
DRIVER_PROVIDER = "VB-Audio Software"
SIGNER_MARK = "BUREL VINCENT"  # Authenticode subject of VB-Audio's setup programs
WEBSITE = "https://vb-audio.com/Cable/"
LICENSING_URL = "https://vb-audio.com/Services/licensing.htm"
DONATE_URL = "https://shop.vb-audio.com/en/win-apps/11-vb-cable.html"
PACK_NAME = "VBCABLE_Driver_Pack46.zip"
PACK_URL = "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip"
PACK_SHA256 = "bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90"
PACK_HOSTS = ("download.vb-audio.com", "vb-audio.com")
SETUP_X64 = "VBCABLE_Setup_x64.exe"
SILENT_ARGS = "-i -h"  # install, hidden (VB-Audio setup); Windows still asks to trust the driver
SETUP_TIMEOUT_S = 300
ERROR_CANCELLED = 1223

INSTALLED = "Installed"
NOT_INSTALLED = "Not Installed"
INSTALLING = "Installing"
RESTART_REQUIRED = "Restart Required"
DEVICE_DISABLED = "Device Disabled"
INSTALL_FAILED = "Installation Failed"
READY = "Ready"

NOTICE = ("VB-CABLE Virtual Audio Driver is developed by VB-Audio Software (www.vb-cable.com). "
          "VB-CABLE is a donationware, all participations are welcome.")


class VbCableError(Exception):
    def __init__(self, message, fix=""):
        super().__init__(message)
        self.fix = fix


@dataclass
class CableStatus:
    state: str
    playback: object = None   # core_audio.Endpoint for CABLE Input
    recording: object = None  # core_audio.Endpoint for CABLE Output
    provider: str = ""
    version: str = ""
    detail: str = ""
    endpoints: list = field(default_factory=list)

    @property
    def ready(self):
        return self.state == READY


def _pick(endpoints, flow, preferred):
    items = [e for e in endpoints if e.flow == flow]
    items.sort(key=lambda e: (not e.active, not e.name.lower().startswith(preferred), e.name))
    return items[0] if items else None


def evaluate(endpoints, devnode=None, service_present=False, pending_reboot=False):
    """Pure decision logic: Core Audio endpoints + PnP status -> CableStatus."""
    cable = [e for e in endpoints if e.hardware_id.upper() == HARDWARE_ID.upper()]
    playback = _pick(cable, "render", "cable input")
    recording = _pick(cable, "capture", "cable output")
    status = CableStatus(NOT_INSTALLED, playback, recording, endpoints=cable)
    if devnode is not None and devnode.found:
        status.provider, status.version = devnode.provider, devnode.version
    if not cable:
        if devnode is not None and devnode.found and devnode.needs_restart or pending_reboot:
            status.state, status.detail = RESTART_REQUIRED, "Restart Windows to finish installing VB-CABLE."
        elif service_present:
            status.state, status.detail = INSTALLED, "The driver is installed but Windows shows no CABLE devices."
        return status
    if devnode is not None and devnode.found:
        if devnode.needs_restart:
            status.state, status.detail = RESTART_REQUIRED, "Restart Windows to finish installing VB-CABLE."
            return status
        if devnode.disabled:
            status.state, status.detail = DEVICE_DISABLED, "The VB-Audio Virtual Cable device is disabled in Device Manager."
            return status
        if devnode.provider and devnode.provider != DRIVER_PROVIDER:
            status.state, status.detail = INSTALLED, f"Unexpected driver provider: {devnode.provider}"
            return status
    if playback is None or recording is None:
        status.state, status.detail = INSTALLED, "CABLE Input or CABLE Output is missing."
    elif not playback.active or not recording.active:
        status.state = DEVICE_DISABLED
        off = [e.name for e in (playback, recording) if not e.active]
        status.detail = f"{', '.join(off)} is {'/'.join(e.state_name for e in (playback, recording) if not e.active)} " \
                        "in Windows Sound settings."
    else:
        status.state = READY
    return status


def _service_present():
    if os.name != "nt":
        return False
    import winreg

    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SERVICE_KEY))
        return True
    except OSError:
        return False


def detect(pending_reboot=False):
    """Detect VB-CABLE on this PC (call off the UI thread)."""
    try:
        with CoreAudio() as audio:
            endpoints = audio.endpoints()
    except (CoreAudioError, OSError) as error:
        return CableStatus(INSTALL_FAILED if pending_reboot else NOT_INSTALLED, detail=f"Core Audio: {error}")
    devnodes = {e.devnode for e in endpoints if e.hardware_id.upper() == HARDWARE_ID.upper() and e.devnode}
    devnode = devnode_status(sorted(devnodes)[0]) if devnodes else None
    return evaluate(endpoints, devnode, _service_present(), pending_reboot)


# ----------------------------------------------------------------- package
def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_signature(path, runner=None):
    """Check the Authenticode signature with Windows (Get-AuthenticodeSignature).

    Returns ``(ok, detail)``; ok only for a Valid signature from VB-Audio.
    """
    script = ("$s = Get-AuthenticodeSignature -LiteralPath $env:VB_SETUP; "
              "Write-Output ($s.Status.ToString() + '|' + $s.SignerCertificate.Subject)")
    # A PSModulePath inherited from PowerShell 7 makes Windows PowerShell 5.1
    # load the wrong Microsoft.PowerShell.Security module; let it use its own.
    env = {key: value for key, value in os.environ.items() if key.upper() != "PSMODULEPATH"}
    env["VB_SETUP"] = path
    run = runner or (lambda: subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True,
        env=env, timeout=60, shell=False, creationflags=CREATE_NO_WINDOW))
    try:
        result = run()
    except (OSError, subprocess.SubprocessError) as error:
        return False, f"Signature check could not run: {error}"
    status, _sep, subject = (result.stdout or "").strip().partition("|")
    if status != "Valid":
        reason = status or (getattr(result, "stderr", "") or "").strip().splitlines()[0:1]
        return False, f"Signature status: {reason or 'unknown'}"
    if SIGNER_MARK not in subject.upper():
        return False, f"Unexpected signer: {subject}"
    return True, subject


def bundled_pack_dirs(app_dir):
    """Where an installed copy of the VB-CABLE pack may already be."""
    import sys

    roots = []
    if getattr(sys, "frozen", False):
        roots.append(os.path.join(os.path.dirname(sys.executable), "third_party", "vbcable"))
    roots.append(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                              "third_party", "vbcable"))
    roots.append(os.path.join(app_dir, "tools", "vbcable", "pack46"))
    return roots


def find_setup(app_dir):
    for folder in bundled_pack_dirs(app_dir):
        candidate = os.path.join(folder, SETUP_X64)
        if os.path.isfile(candidate):
            return candidate
    return ""


def download_pack(app_dir, progress=None, cancel_event=None, opener=urllib.request.urlopen):
    """Download the official pack, check its pinned SHA-256 and extract it."""
    target = os.path.join(app_dir, "tools", "vbcable", "pack46")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    archive = os.path.join(os.path.dirname(target), PACK_NAME + ".part")
    request = urllib.request.Request(PACK_URL, headers={"User-Agent": "TDitbam-Streamer-Suite"})
    with opener(request, timeout=60) as response:
        final_host = urllib.request.urlparse(response.geturl()).hostname or ""
        if final_host not in PACK_HOSTS:
            raise VbCableError(f"Download was redirected to an unexpected host: {final_host}")
        total = int(response.headers.get("Content-Length") or 0) if hasattr(response, "headers") else 0
        received = 0
        with open(archive, "wb") as out:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise VbCableError("Download cancelled")
                chunk = response.read(1 << 16)
                if not chunk:
                    break
                out.write(chunk)
                received += len(chunk)
                if progress:
                    progress(received, total)
    if sha256_file(archive) != PACK_SHA256:
        os.remove(archive)
        raise VbCableError("The downloaded VB-CABLE package does not match the expected SHA-256.",
                           "VB-Audio may have published a new package. Download it from " + WEBSITE)
    with zipfile.ZipFile(archive) as package:
        for member in package.namelist():
            resolved = os.path.realpath(os.path.join(target, member))
            if not resolved.startswith(os.path.realpath(target) + os.sep):
                raise VbCableError("The VB-CABLE package contains an unsafe path.")
        package.extractall(target)
    os.remove(archive)
    return os.path.join(target, SETUP_X64)


# ----------------------------------------------------------------- install
class _ShellExecuteInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


def run_elevated(path, arguments, timeout=SETUP_TIMEOUT_S, cancel_event=None):
    """Start ``path`` with a UAC prompt and wait. Returns the exit code.

    Raises VbCableError when the user declines the prompt.
    """
    SEE_MASK_NOCLOSEPROCESS = 0x40
    SEE_MASK_NOASYNC = 0x100
    info = _ShellExecuteInfo()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC
    info.lpVerb = "runas"
    info.lpFile = path
    info.lpParameters = arguments
    info.lpDirectory = os.path.dirname(path)
    info.nShow = 0
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        error = ctypes.get_last_error()
        if error == ERROR_CANCELLED:
            raise VbCableError("Administrator permission was declined.",
                               "Press Install VB-CABLE again and choose Yes in the Windows prompt.")
        raise VbCableError(f"Could not start the VB-CABLE setup (Windows error {error}).")
    try:
        deadline = time.monotonic() + timeout
        while kernel32.WaitForSingleObject(info.hProcess, 500) == 0x102:  # WAIT_TIMEOUT
            if time.monotonic() > deadline:
                raise VbCableError("The VB-CABLE setup did not finish in time.",
                                   "Check for a Windows Security prompt behind other windows, then try again.")
            if cancel_event is not None and cancel_event.is_set():
                raise VbCableError("Installation was interrupted.")
        code = wintypes.DWORD()
        kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
        return code.value
    finally:
        kernel32.CloseHandle(info.hProcess)


def install(app_dir, progress=None, cancel_event=None, log=None, elevate=run_elevated,
            signature_check=verify_signature, detector=detect):
    """Install VB-CABLE when it is missing. Returns the CableStatus afterwards."""
    log = log or (lambda _level, _message: None)
    before = detector()
    if before.state in (READY, DEVICE_DISABLED, RESTART_REQUIRED):
        log("info", f"VB-CABLE is already installed ({before.state}); skipping installation.")
        return before
    setup = find_setup(app_dir)
    if setup:
        log("info", f"Using the VB-CABLE package included with Streamer Suite: {setup}")
    else:
        log("info", f"Downloading VB-CABLE from {PACK_URL}")
        setup = download_pack(app_dir, progress=progress, cancel_event=cancel_event)
    ok, detail = signature_check(setup)
    if not ok:
        raise VbCableError(f"The VB-CABLE setup failed the digital signature check: {detail}",
                           "Do not run it. Download VB-CABLE again from " + WEBSITE)
    log("info", f"Signature verified: {detail}")
    log("info", "Starting the VB-Audio setup (administrator permission and the Windows driver prompt are required)")
    code = elevate(setup, SILENT_ARGS, cancel_event=cancel_event)
    log("info", f"VB-CABLE setup finished (exit code {code})")
    after = detector(pending_reboot=True)
    if after.state == READY:
        return after
    if after.state in (RESTART_REQUIRED, INSTALLED):
        after.state = RESTART_REQUIRED
        after.detail = "Restart Windows to finish installing VB-CABLE."
        return after
    raise VbCableError("VB-CABLE was not installed (no CABLE devices appeared).",
                       "Approve the Windows Security driver prompt, make sure no other installer is running, "
                       "then try again. If it still fails, run VBCABLE_Setup_x64.exe from "
                       + os.path.dirname(setup) + " as administrator.")
