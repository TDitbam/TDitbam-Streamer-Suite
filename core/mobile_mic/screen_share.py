"""Screen Share: show the phone screen on the PC and play the phone's sound.

This is a separate system from the Mobile Microphone and the Phone Webcam:
its own scrcpy process mirrors the display (``--video-source`` default) and
forwards the phone's audio output (``--audio-source=output`` or
``playback``). The window gets a fixed title so OBS "Window Capture" and
"Application Audio Capture" can pick it.

The phone sound plays on the Windows default output unless the user picks
another device; that choice is applied with the same per-app routing the
microphone uses (no default-device change). Windows remembers that choice
per program path, so the microphone's scrcpy.exe and this one would share
it: Screen Share therefore runs scrcpy from its own copied folder
(``private_scrcpy``), which keeps "CABLE Input" for the microphone and the
speakers for the phone sound apart.

``PhoneSound`` is the sound on its own: an audio-only scrcpy with its own
start/stop, so the screen and the sound can run separately. It keeps a small
window ("TDitbam Phone Sound") because OBS Application Audio Capture picks
programs by window.

Only options listed by ``scrcpy --help`` (5.x) are used and only the process
started here is ever stopped.
"""

import os
import shutil
import threading
import time
from dataclasses import dataclass

from .audio_routing import route_process_output
from .detached import popen_outside_tree
from .camera import RUNNING, STARTING, PhoneCamera

WINDOW_TITLE = "TDitbam Phone Screen"
SOUND_WINDOW_TITLE = "TDitbam Phone Sound"
SOUND_SETTLE_S = 2.0  # audio-only scrcpy prints no "ready" line: running after this long
# (value, label). 0 = keep the phone's own resolution (no --max-size).
SIZES = ((0, "Original"), (1280, "720p (1280)"), (1920, "1080p (1920)"), (2560, "1440p (2560)"))
FPS_CHOICES = (30, 60, 90, 120)
BITRATES_MBPS = (4, 8, 16, 24)
AUDIO_MODES = (
    ("output", "Phone sound on PC only (phone muted)"),
    ("playback", "Phone sound on PC only (apps can opt out)"),
    ("dup", "Phone sound on PC and phone (Android 13+)"),
    ("off", "No sound (screen only)"),
)
VIDEO_BUFFERS = (0, 20, 30, 50, 80, 100, 150, 200, 300, 500)  # ms
DEFAULT_SIZE, DEFAULT_FPS, DEFAULT_BITRATE, DEFAULT_AUDIO = 1920, 60, 8, "output"

ERROR_HINTS = (
    ("audio-dup", "Playing on both needs Android 13 or newer. Choose another sound option."),
    ("audio capture", "The phone refused to share its sound (Android 11+ is needed). Try another sound option."),
    ("could not open audio device", "Windows could not open the selected audio output device."),
    ("unauthorized", "Allow USB debugging on the phone, then try again."),
    ("could not find any adb device", "Connect the phone first."),
    ("encoder", "The phone cannot encode this size. Choose a lower resolution."),
)


def _scrcpy_files(folder):
    """scrcpy.exe, its DLLs, scrcpy-server and its window icons; never adb (the shared adb is used)."""
    names = []
    for name in sorted(os.listdir(folder)):
        lowered = name.lower()
        if lowered in ("scrcpy.exe", "scrcpy-server") or lowered.endswith(".png") or (
                lowered.endswith(".dll") and not lowered.startswith("adb")):
            names.append(name)
    return names


def private_scrcpy(scrcpy_path, target_dir):
    """Return a scrcpy.exe in ``target_dir`` copied from ``scrcpy_path``'s folder.

    Copies only files that are missing or differ in size or time, so a new
    scrcpy version is picked up. Falls back to ``scrcpy_path`` on any error.
    """
    if not scrcpy_path or not os.path.isfile(scrcpy_path):
        return scrcpy_path
    source = os.path.dirname(os.path.abspath(scrcpy_path))
    if os.path.normcase(source) == os.path.normcase(os.path.abspath(target_dir)):
        return scrcpy_path
    try:
        os.makedirs(target_dir, exist_ok=True)
        for name in _scrcpy_files(source):
            src, dst = os.path.join(source, name), os.path.join(target_dir, name)
            info = os.stat(src)
            try:
                existing = os.stat(dst)
                if existing.st_size == info.st_size and int(existing.st_mtime) == int(info.st_mtime):
                    continue
            except OSError:
                pass
            shutil.copy2(src, dst)
        copied = os.path.join(target_dir, "scrcpy.exe")
        return copied if os.path.isfile(copied) else scrcpy_path
    except OSError:
        return scrcpy_path


@dataclass(frozen=True)
class ScreenShareSettings:
    max_size: int = DEFAULT_SIZE
    max_fps: int = DEFAULT_FPS
    bitrate: int = DEFAULT_BITRATE
    audio: str = DEFAULT_AUDIO
    control: bool = True  # mouse and keyboard control of the phone from the window
    stay_awake: bool = True
    screen_off: bool = False
    output_id: str = ""  # Windows render endpoint id, "" = Windows default
    audio_buffer: int = 0  # ms; 0 = scrcpy's default (USB uses a small buffer)
    video_buffer: int = 0  # ms; 0 = show every frame as soon as it arrives


def required_options(settings):
    names = ["max-fps", "video-bit-rate", "window-title"]
    if settings.max_size:
        names.append("max-size")
    if settings.video_buffer:
        names.append("video-buffer")
    if settings.audio == "off":
        names.append("no-audio")
    else:
        names.append("audio-source")
        if settings.audio_buffer:
            names.append("audio-buffer")
        if settings.audio == "dup":
            names.append("audio-dup")
    if not settings.control:
        names.append("no-control")
    else:
        if settings.stay_awake:
            names.append("stay-awake")
        if settings.screen_off:
            names.append("turn-screen-off")
    return names


def missing_options(capabilities, settings):
    if capabilities is None:
        return []
    return [name for name in required_options(settings) if not capabilities.has(name)]


def _audio_args(settings):
    if settings.audio == "output":
        args = ["--audio-source=output"]
    else:
        args = ["--audio-source=playback"]
        if settings.audio == "dup":
            args.append("--audio-dup")
    if settings.audio_buffer:
        args.append(f"--audio-buffer={int(settings.audio_buffer)}")
    return args


def build_sound_command(scrcpy_path, settings, serial=None):
    """Audio-only scrcpy that plays the phone's sound."""
    args = [scrcpy_path or "scrcpy"]
    if serial:
        args += ["-s", serial]
    args += ["--no-video", "--no-control"] + _audio_args(settings)
    # --require-audio: stop with an error instead of running silently.
    return args + ["--require-audio", f"--window-title={SOUND_WINDOW_TITLE}"]


def missing_sound_options(capabilities, settings):
    if capabilities is None:
        return []
    used = [arg[2:].split("=")[0] for arg in build_sound_command("", settings) if arg.startswith("--")]
    return [name for name in used if not capabilities.has(name)]


def build_share_command(scrcpy_path, settings, serial=None):
    args = [scrcpy_path or "scrcpy"]
    if serial:
        args += ["-s", serial]
    if settings.max_size:
        args.append(f"--max-size={int(settings.max_size)}")
    args += [f"--max-fps={int(settings.max_fps)}", f"--video-bit-rate={int(settings.bitrate)}M"]
    if settings.video_buffer:
        args.append(f"--video-buffer={int(settings.video_buffer)}")
    args += ["--no-audio"] if settings.audio == "off" else _audio_args(settings)
    if not settings.control:
        args.append("--no-control")  # --stay-awake and --turn-screen-off need control
    else:
        if settings.stay_awake:
            args.append("--stay-awake")
        if settings.screen_off:
            args.append("--turn-screen-off")
    args.append(f"--window-title={WINDOW_TITLE}")
    return args


def hint_for_line(line):
    lowered = line.lower()
    if "error" not in lowered and "fatal" not in lowered and "exception" not in lowered:
        return None
    for needle, hint in ERROR_HINTS:
        if needle in lowered:
            return hint
    return None


class ScreenShare(PhoneCamera):
    """Owns at most one scrcpy screen-mirroring process."""

    NAME = "screen share"
    TITLE = "Screen Share"
    UNSUPPORTED = "This scrcpy cannot share the screen with these options (update scrcpy). Missing: "

    def __init__(self, log, on_change=None, router=route_process_output, sleep=time.sleep, **kwargs):
        # Phone sound plays from scrcpy: keep it out of StreamerSuite.exe's
        # process tree so OBS Application Audio Capture does not record it.
        kwargs.setdefault("popen", popen_outside_tree)
        super().__init__(log, on_change, **kwargs)
        self._route = router
        self._sleep = sleep
        self._settings = ScreenShareSettings()
        self.output_route = ""

    def start(self, scrcpy_path, adb_path, serial, settings, capabilities=None):
        self._settings = settings
        self.output_route = ""
        return super().start(scrcpy_path, adb_path, serial, settings, capabilities)

    @property
    def settings(self):
        """The settings of the last start."""
        return self._settings

    def missing(self, capabilities, settings=None):
        return missing_options(capabilities, settings or self._settings)

    def build(self, scrcpy_path, settings, serial):
        return build_share_command(scrcpy_path, settings, serial)

    def hint(self, line):
        return hint_for_line(line)

    def on_running(self, process):
        if self._settings.audio == "off":
            return
        # Windows only accepts the change once scrcpy has opened its audio
        # stream, which can be a moment after the window appears.
        threading.Thread(target=self._route_when_ready, args=(process, self._settings.output_id),
                         name="screen-share-route", daemon=True).start()

    def _route_when_ready(self, process, endpoint_id, attempts=20, delay=0.5):
        last = None
        for _ in range(attempts):
            if process.poll() is not None:
                return False
            last = self._route(process.pid, endpoint_id)
            if last.ok:
                return self._routed(endpoint_id, last)
            self._sleep(delay)
        if endpoint_id:
            self._log("error", f"Could not set the {self.TITLE} output: {last.detail}. "
                               "Set it in the Windows Volume Mixer instead.")
        else:
            self._log("debug", f"{self.TITLE} uses the Windows default output ({last.detail})")
        return False

    def _routed(self, endpoint_id, result):
        self.output_route = endpoint_id
        target = "the selected device" if endpoint_id else "the Windows default output"
        self._log("info", f"{self.TITLE} plays on {target} ({result.detail})")
        self._on_change()
        return True

    def route_output(self, endpoint_id):
        """Send the running share's sound to ``endpoint_id`` ("" = Windows default)."""
        pid = self.pid
        if pid is None:
            return False
        result = self._route(pid, endpoint_id)
        if result.ok:
            return self._routed(endpoint_id, result)
        self._log("error", f"Could not set the {self.TITLE} output: {result.detail}. "
                           "Set it in the Windows Volume Mixer instead.")
        return False


class PhoneSound(ScreenShare):
    """Owns at most one audio-only scrcpy process playing the phone's sound."""

    NAME = "phone sound"
    TITLE = "Phone Sound"
    UNSUPPORTED = "This scrcpy cannot play the phone sound with these options (update scrcpy). Missing: "

    def missing(self, capabilities, settings=None):
        return missing_sound_options(capabilities, settings or self._settings)

    def build(self, scrcpy_path, settings, serial):
        return build_sound_command(scrcpy_path, settings, serial)

    def window_ready(self, line):
        return False  # see _settle

    def start(self, *args, **kwargs):
        if not super().start(*args, **kwargs):
            return False
        with self._lock:
            process = self._process
        if process is not None:
            threading.Thread(target=self._settle, args=(process,), name="phone-sound-settle", daemon=True).start()
        return True

    def _settle(self, process):
        deadline = self._clock() + SOUND_SETTLE_S
        while self._clock() < deadline:
            if process.poll() is not None:
                return
            self._sleep(0.1)
        with self._lock:
            current = self._process is process
        if current and process.poll() is None and self.state == STARTING:
            self._set(RUNNING, "")
            self.on_running(process)
