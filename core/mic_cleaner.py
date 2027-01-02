"""Starts and watches core/mic_cleaner_process.py (microphone noise filter)."""

import json
import os
import subprocess
import threading

from .app_logger import get_app_dir
from .mic_cleaner_process import tidy_options
from .mobile_mic.dependencies import bundled_tool_dirs

CREATE_NO_WINDOW = 0x08000000
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mic_cleaner_process.py")
PHONE_SCRIPT = os.path.join(os.path.dirname(SCRIPT), "phone_cleaner_process.py")
# Sounds of this PC: they would send the cleaned voice round in circles.
NO_MICROPHONE = ("cable", "vb-audio", "voicemeeter", "stereo mix")
# Taken as the first choice only when there is no other microphone.
LAST_CHOICE = ("broadcast", "wo mic", "virtual")


def find_python():
    """The Python of the filter, or "" when it is not installed."""
    for root in bundled_tool_dirs():
        path = os.path.join(root, "denoise", "python", "python.exe")
        if os.path.isfile(path):
            return path
    return ""


def options_path(which):
    """File with the filter, strength and volume of the ``pc`` or ``phone`` microphone; its filter follows it."""
    return os.path.join(get_app_dir(), f"noise_filter_{which}.json")


def write_options(which, strength, boost, engine):
    """Raises OSError."""
    strength, boost, engine = tidy_options(strength, boost, engine)
    with open(options_path(which), "w", encoding="utf-8") as file:
        json.dump({"strength": strength, "boost": boost, "engine": engine}, file)


def phone_command(adb, serial, scrcpy, version, source, buffer_ms):
    """What to start instead of scrcpy to clean the phone microphone, or [] when a part is missing."""
    python, server = find_python(), os.path.join(os.path.dirname(scrcpy or ""), "scrcpy-server")
    if not (python and adb and serial and version and os.path.isfile(server)):
        return []
    return [python, "-B", "-X", "utf8", PHONE_SCRIPT, adb, serial, server, version, source, str(buffer_ms),
            options_path("phone")]


def pick_microphones(names):
    """The ones to choose from, the likeliest first."""
    names = [name for name in names if not any(word in name.lower() for word in NO_MICROPHONE)]
    return sorted(names, key=lambda name: any(word in name.lower() for word in LAST_CHOICE))


def microphones(run=subprocess.run):
    """Takes about a second: call it on a worker thread. Asks the filter itself, because
    the names in the registry differ from the ones Windows gives to programs."""
    python = find_python()
    if not python:
        return []
    done = run([python, "-B", "-X", "utf8", SCRIPT, "--list"], stdin=subprocess.DEVNULL, capture_output=True,
               timeout=30, creationflags=CREATE_NO_WINDOW)
    answer = json.loads(done.stdout.decode("utf-8", "replace").strip().splitlines()[-1])
    return pick_microphones(answer.get("names", []))


class MicCleaner:
    """``on_event(dict)`` is called from a reader thread, never after stop()."""

    def __init__(self, on_event, popen=subprocess.Popen):
        self._on_event, self._popen = on_event, popen
        self._process = None

    @property
    def running(self):
        return self._process is not None

    def start(self, mic):
        """Raises OSError when the filter cannot be started."""
        self.stop()
        python = find_python()
        if not python:
            raise FileNotFoundError("third_party\\denoise\\python\\python.exe")
        process = self._popen([python, "-B", "-X", "utf8", SCRIPT, mic, options_path("pc")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, creationflags=CREATE_NO_WINDOW)
        self._process = process
        threading.Thread(target=self._read, args=(process,), name="mic-cleaner", daemon=True).start()

    def _read(self, process):
        last = ""
        for raw in process.stdout:
            text = raw.decode("utf-8", "replace").strip()
            try:
                event = json.loads(text)
            except ValueError:
                event = None
            if not isinstance(event, dict):
                last = text or last  # for example a Python error
            elif self._process is process:
                self._on_event(event)
        process.wait()
        if self._process is process:
            self._process = None
            self._on_event({"event": "exit", "detail": last})

    def stop(self):
        process, self._process = self._process, None
        if process is not None:
            process.kill()
            try:
                process.stdin.close()
            except OSError:
                pass
