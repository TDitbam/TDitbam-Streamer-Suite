"""Phone Webcam: show an Android camera through scrcpy, for OBS Virtual Camera.

scrcpy (2.2+, Android 12+) streams a phone camera with
``--video-source=camera``. On Windows scrcpy can only show it in a window,
so the window gets a fixed title that OBS "Window Capture" can select; OBS
"Start Virtual Camera" then exposes it to Discord, Zoom, Meet and others.

Only options listed by ``scrcpy --help`` are used, audio stays off (the
Mobile Microphone has its own scrcpy process) and only the process started
here is ever stopped.
"""

import os
import re
import subprocess
import threading
import time

try:
    import winreg
except ImportError:  # not Windows; registry lookups report "not found"
    winreg = None
from dataclasses import dataclass

from .process_utils import CREATE_NO_WINDOW, run_hidden

WINDOW_TITLE = "TDitbam Phone Camera"
FACINGS = (("front", "Front Camera"), ("back", "Back Camera"))
SIZES = ((1280, "720p (1280)"), (1920, "1080p (1920)"), (2560, "1440p (2560)"))
ASPECTS = (("16:9", "16:9 (webcam)"), ("4:3", "4:3"), ("sensor", "Sensor"))
FPS_CHOICES = (15, 24, 30, 60)
DEFAULT_SIZE, DEFAULT_FPS, DEFAULT_ASPECT = 1920, 30, "16:9"
BITRATE_MBPS = 8
REQUIRED_OPTIONS = ("video-source", "camera-facing", "camera-id", "camera-fps", "camera-ar", "max-size",
                    "window-title", "no-audio", "no-control")

OBS_VIRTUALCAM_CLSID = r"CLSID\{A3FCE0F5-3493-419F-958A-ABA1250EC20B}"

STOPPED, STARTING, RUNNING, FAILED = "Stopped", "Starting", "Running", "Error"

ERROR_HINTS = (
    ("camera mirroring is not supported", "Camera mirroring needs Android 12 or newer."),
    ("android 12", "Camera mirroring needs Android 12 or newer."),
    ("no camera", "No camera matches the selection. Press Refresh Cameras and pick one from the list."),
    ("camera id", "That camera id does not exist on this phone. Press Refresh Cameras."),
    ("not available", "The camera is busy. Close the camera app on the phone and try again."),
    ("could not open", "The camera is busy. Close the camera app on the phone and try again."),
    ("fps", "The phone does not support this frame rate. Choose 30 fps or lower."),
)

_CAMERA_LINE = re.compile(r"--camera-id=(\S+)\s+\((\w+),\s*(\d+x\d+)(?:,\s*fps=\{([^}]*)\})?")


@dataclass(frozen=True)
class PhoneCameraInfo:
    camera_id: str
    facing: str
    size: str
    fps: tuple = ()

    @property
    def max_fps(self):
        return max(self.fps) if self.fps else 0

    @property
    def label(self):
        fps = f", {self.max_fps} fps" if self.fps else ""
        return f"#{self.camera_id} {self.facing} {self.size}{fps}"


@dataclass(frozen=True)
class CameraSettings:
    camera_id: str = ""  # empty: choose by facing
    facing: str = "front"
    max_size: int = DEFAULT_SIZE
    aspect: str = DEFAULT_ASPECT
    fps: int = DEFAULT_FPS


def parse_camera_list(output):
    cameras = []
    for match in _CAMERA_LINE.finditer(output or ""):
        fps = tuple(int(x) for x in re.findall(r"\d+", match.group(4) or ""))
        cameras.append(PhoneCameraInfo(match.group(1), match.group(2), match.group(3), fps))
    return cameras


def missing_options(capabilities):
    if capabilities is None:
        return []
    return [name for name in REQUIRED_OPTIONS if not capabilities.has(name)]


def build_camera_command(scrcpy_path, settings, serial=None):
    args = [scrcpy_path or "scrcpy"]
    if serial:
        args += ["-s", serial]
    args += ["--video-source=camera", "--no-audio", "--no-control"]
    if settings.camera_id:
        args.append(f"--camera-id={settings.camera_id}")
    else:
        args.append(f"--camera-facing={settings.facing}")
    if settings.aspect and settings.aspect != "sensor":
        args.append(f"--camera-ar={settings.aspect}")
    args += [
        f"--max-size={int(settings.max_size)}",
        f"--camera-fps={int(settings.fps)}",
        f"--video-bit-rate={BITRATE_MBPS}M",
        f"--window-title={WINDOW_TITLE}",
    ]
    return args


def hint_for_line(line):
    lowered = line.lower()
    if "error" not in lowered and "fatal" not in lowered and "exception" not in lowered:
        return None
    for needle, hint in ERROR_HINTS:
        if needle in lowered:
            return hint
    return None


def list_cameras(scrcpy_path, adb_path=None, serial=None, runner=run_hidden):
    args = [scrcpy_path or "scrcpy"]
    if serial:
        args += ["-s", serial]
    args.append("--list-cameras")
    env = os.environ.copy()
    if adb_path:
        env["ADB"] = adb_path
    result = runner(args, timeout=30, env=env)
    return parse_camera_list(result.output), result.output


def obs_path():
    """obs64.exe from the OBS Studio installer's registry entry, if installed."""
    if winreg is None:
        return ""
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\OBS Studio", 0,
                                winreg.KEY_READ | view) as key:
                folder = winreg.QueryValueEx(key, "")[0]
        except OSError:
            continue
        exe = os.path.join(folder, "bin", "64bit", "obs64.exe")
        if os.path.isfile(exe):
            return exe
    return ""


def obs_virtual_camera_registered():
    if winreg is None:
        return False
    try:
        winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, OBS_VIRTUALCAM_CLSID).Close()
        return True
    except OSError:
        return False


def obs_running():
    try:
        import psutil

        return any((p.info["name"] or "").lower() == "obs64.exe" for p in psutil.process_iter(["name"]))
    except Exception:
        return False


def launch_obs(path, start_virtual_camera=True, popen=subprocess.Popen):
    """Start OBS from its own folder (OBS needs that working directory).

    ``--startvirtualcam`` is an OBS Studio command-line option (26.1+).
    """
    args = [path] + (["--startvirtualcam"] if start_virtual_camera else [])
    return popen(args, cwd=os.path.dirname(path), close_fds=True)


class PhoneCamera:
    """Owns at most one scrcpy camera process.

    Subclasses (Screen Share) reuse the process handling and override
    ``NAME``, ``missing``, ``build`` and ``on_running``.
    """

    NAME = "camera"
    TITLE = "Phone camera"
    UNSUPPORTED = "This scrcpy cannot mirror cameras (needs scrcpy 2.2 or newer). Missing: "

    def __init__(self, log, on_change=None, popen=subprocess.Popen, clock=time.monotonic):
        self._log = log
        self._on_change = on_change or (lambda: None)
        self._popen = popen
        self._clock = clock
        self._lock = threading.Lock()
        self._start_lock = threading.Lock()  # a second click or the follower never opens two windows
        self._process = None
        self._stopping = False
        self.state = STOPPED
        self.detail = ""
        self.command = ""
        self.started_at = None
        self.serial = None  # the adb transport this process uses
        self.exit_code = None

    @property
    def active(self):
        with self._lock:
            return self._process is not None and self._process.poll() is None

    def _set(self, state, detail=""):
        self.state, self.detail = state, detail
        self._on_change()

    def start(self, scrcpy_path, adb_path, serial, settings, capabilities=None):
        with self._start_lock:
            return self._start(scrcpy_path, adb_path, serial, settings, capabilities)

    def _start(self, scrcpy_path, adb_path, serial, settings, capabilities):
        if self.active:
            return False
        if not scrcpy_path:
            self._set(FAILED, "scrcpy was not found.")
            return False
        missing = self.missing(capabilities, settings)
        if missing:
            self._set(FAILED, self.UNSUPPORTED + ", ".join("--" + m for m in missing))
            return False
        args = self.build(scrcpy_path, settings, serial)
        self.serial = serial
        self.exit_code = None
        env = os.environ.copy()
        if adb_path:
            env["ADB"] = adb_path  # same adb server as the microphone
        self.command = " ".join(f'"{a}"' if " " in a else a for a in args)
        self._log("info", f"Starting {self.NAME}: " + self.command)
        try:
            process = self._popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, encoding="utf-8", errors="replace", env=env, shell=False,
                                  creationflags=CREATE_NO_WINDOW)
        except OSError as error:
            self._set(FAILED, str(error))
            return False
        with self._lock:
            self._process = process
            self._stopping = False
        self.started_at = self._clock()
        self._set(STARTING, "")
        threading.Thread(target=self._read_output, args=(process,), name=f"phone-{self.NAME}", daemon=True).start()
        return True

    def missing(self, capabilities, _settings=None):
        return missing_options(capabilities)

    def build(self, scrcpy_path, settings, serial):
        return build_camera_command(scrcpy_path, settings, serial)

    def hint(self, line):
        return hint_for_line(line)

    def window_ready(self, line):
        """True for the (lowercase) scrcpy line printed once the video window is up."""
        return "texture:" in line or "renderer:" in line

    def on_running(self, process):
        """Called once on the reader thread when the window is up."""

    @property
    def pid(self):
        with self._lock:
            process = self._process
        return process.pid if process is not None and process.poll() is None else None

    def _read_output(self, process):
        hint = ""
        try:
            for raw in process.stdout:
                line = raw.rstrip()
                if not line:
                    continue
                lowered = line.lower()
                level = "error" if ("error" in lowered or "fatal" in lowered) else (
                    "warning" if "warn" in lowered else "debug")
                self._log(level, f"{self.NAME}: {line}")
                hint = self.hint(line) or hint
                if self.state == STARTING and self.window_ready(lowered):
                    self._set(RUNNING, "")
                    try:
                        self.on_running(process)
                    except Exception as error:  # never break the reader
                        self._log("warning", f"{self.TITLE}: {error}")
        except (ValueError, OSError):
            pass
        code = process.wait()
        self.exit_code = code
        with self._lock:
            stopping = self._stopping
            replaced = self._process is not None and self._process is not process
            if not replaced:
                self._process = None
        if replaced:
            return  # already restarted: the state belongs to the new process
        self.started_at = None
        if stopping or code == 0:
            self._log("info", f"{self.TITLE} stopped")
            self._set(STOPPED, "")
        else:
            message = hint or f"scrcpy {self.NAME} exited with code {code}. See the log for details."
            self._log("error", f"{self.TITLE} stopped: {message}")
            self._set(FAILED, message)

    def stop(self, timeout=3.0):
        with self._lock:
            process = self._process
            self._stopping = True
        if process is None:
            return False
        try:
            import psutil

            try:
                children = psutil.Process(process.pid).children(recursive=True)
            except psutil.Error:
                children = []
            for child in children:  # the adb shell running scrcpy-server, never the adb server
                try:
                    cmdline = " ".join(child.cmdline()).lower()
                    if "fork-server" in cmdline or cmdline.endswith(" server") or "start-server" in cmdline:
                        continue
                    child.terminate()
                except psutil.Error:
                    pass
        except ImportError:
            pass
        try:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    process.kill()
        except OSError:
            pass  # already exited
        return True
