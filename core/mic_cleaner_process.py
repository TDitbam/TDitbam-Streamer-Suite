"""Microphone -> Hush noise filter -> CABLE Input, as a program of its own.

Arguments: the name of the microphone and the options file, or --list for the names there are.

Started by core/mic_cleaner.py with the Python 3.12 in third_party/denoise: the
filter has no build for the Python of Streamer Suite. It writes one JSON object
per line to stdout and ends when its stdin closes, so it never outlives the app.
Nothing is recorded to a file.
"""

import json
import os
import queue
import sys
import threading
import time

RATE = 16000  # Hush works at 16 kHz; Windows converts for both devices
BLOCK = 160  # 10 ms, one step of the model
BOOST = 1.4  # Hush makes the voice about 3 dB quieter
SILENT = 0.003
# How much quieter the noise may become, in dB.
STRENGTHS = {"none": 0, "light": 12, "medium": 24, "full": 100}
BOOST_MIN, BOOST_MAX = 100, 500  # volume in percent
LOUDEST = 0.9  # louder sound is turned down instead of crackling
LOST_AFTER = 3.0  # seconds without sound data: the microphone is gone


class Problem(Exception):
    """``code`` is shown by the app in the user's language."""

    def __init__(self, code, detail=""):
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


def tidy_options(strength, boost):
    try:
        boost = int(float(boost))
    except (TypeError, ValueError, OverflowError):
        boost = BOOST_MIN
    return strength if strength in STRENGTHS else "full", max(BOOST_MIN, min(BOOST_MAX, boost))


def read_options(path, otherwise=("full", BOOST_MIN)):
    """(strength, boost) from the file the app writes. It may be half written: then ``otherwise``."""
    try:
        with open(path, encoding="utf-8") as file:
            data = json.load(file)
        return tidy_options(data["strength"], data["boost"])
    except (OSError, ValueError, KeyError, TypeError):
        return otherwise


class Voice:
    """Noise filter, volume and limiter. Follows the options file while it runs."""

    def __init__(self, np, path=""):
        self._np, self._path = np, path
        self._newest = read_options(path)
        from deepfilternet_rs import Hush

        self._model = Hush(compensate_delay=False)
        if (self._model.sample_rate, self._model.frame_length) != (RATE, BLOCK):
            raise Problem("failed", "unexpected model")
        self._before = np.zeros(BLOCK, np.float32)
        self._shares = self._wanted_shares()
        self._held = 1.0  # what the limiter leaves of the volume
        if path:
            threading.Thread(target=self._watch, daemon=True).start()

    def _wanted_shares(self):
        """Volume of the clean and of the original sound. Together they are what Hush's own
        ``atten_lim`` gives, which needs a new model and a gap in the sound for every change."""
        strength, boost = self._newest
        original = 10 ** (-STRENGTHS[strength] / 20)
        volume = boost / 100 * (1.0 if strength == "none" else BOOST)
        return (1 - original) * volume, original * volume

    def _watch(self):
        while True:
            time.sleep(0.3)
            self._newest = read_options(self._path, self._newest)

    def __call__(self, block):
        """10 ms in, 10 ms out. Only on the thread that made the model: it works on no other."""
        np = self._np
        clean, original = self._model.process_chunk(block), self._before  # the model is one block late
        self._before = block
        # Slide to changed options: a jump would click.
        old, self._shares = self._shares, self._wanted_shares()
        sound = sum(part * np.linspace(a, b, BLOCK, dtype=np.float32)
                    for part, a, b in zip((clean, original), old, self._shares))
        allowed = min(1.0, LOUDEST / max(float(np.abs(sound).max()), 1e-6))
        before = self._held
        self._held = allowed if allowed < before else min(allowed, before + 0.02)  # back within half a second
        hold = np.full(len(sound), self._held, np.float32)
        slide = min(len(sound), 16 if self._held < before else len(sound))  # down within 1 ms
        hold[:slide] = np.linspace(before, self._held, slide)
        return np.clip(sound * hold, -1.0, 1.0).astype(np.float32)


class Fifo:
    """Samples between two devices whose clocks are never exactly equal."""

    TARGET = 3 * BLOCK

    def __init__(self, np, target=TARGET):
        self._np = np
        self._target, self._high, self._limit = target, 2 * target, 4 * target
        self._data = np.zeros(0, np.float32)
        self._filling = True
        self._lock = threading.Lock()

    def __len__(self):
        return len(self._data)

    def push(self, block):
        np = self._np
        with self._lock:
            # Too much is waiting: leave out a silent block, which nobody hears.
            if len(self._data) >= self._high and (not len(block) or np.abs(block).max() < SILENT):
                return
            data = np.concatenate((self._data, block))
            self._data = data[-self._target:] if len(data) > self._limit else data

    def pop(self, count):
        np = self._np
        with self._lock:
            if self._filling and len(self._data) < self._target:
                return np.zeros(count, np.float32)
            self._filling = False
            part, self._data = self._data[:count], self._data[count:]
        if len(part) < count:
            self._filling = True
            part = np.concatenate((part, np.zeros(count - len(part), np.float32)))
        return part


def add_packages(folder):
    """Every package has its own folder next to the one of python.exe."""
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if os.path.isdir(path):
            sys.path.insert(0, path)


def say(**event):
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def find_device(devices, apis, flow, matches):
    """Index of the first WASAPI device whose lower-case name ``matches`` accepts."""
    for index, device in enumerate(devices):
        if "WASAPI" in apis[device["hostapi"]]["name"] and device[f"max_{flow}_channels"] and matches(device["name"].lower()):
            return index
    return None


def list_inputs():
    import sounddevice as sd

    apis = sd.query_hostapis()
    say(event="inputs", names=[device["name"] for device in sd.query_devices()
                               if device["max_input_channels"] and "WASAPI" in apis[device["hostapi"]]["name"]])


def run(mic, options=""):
    import numpy as np
    import sounddevice as sd

    devices, apis = list(sd.query_devices()), sd.query_hostapis()
    source = find_device(devices, apis, "input", lambda name: name == mic.lower())
    if source is None:
        raise Problem("mic_missing", mic)
    target = find_device(devices, apis, "output", lambda name: name.startswith("cable input"))
    if target is None:
        raise Problem("cable_missing")

    voice = Voice(np, options)
    incoming, fifo = queue.Queue(maxsize=50), Fifo(np)

    def heard(data, _frames, _when, _status):
        try:
            incoming.put_nowait(data[:, 0].copy())
        except queue.Full:
            pass

    def wanted(data, frames, _when, _status):
        data[:] = fifo.pop(frames)[:, None]

    def stream(kind, **options):
        try:
            return kind(samplerate=RATE, blocksize=BLOCK, channels=1, dtype="float32", latency="low",
                        extra_settings=sd.WasapiSettings(auto_convert=True), **options)
        except sd.PortAudioError as error:
            raise Problem("mic_open" if kind is sd.InputStream else "cable_open", str(error)) from error

    with stream(sd.InputStream, device=source, callback=heard) as microphone, \
            stream(sd.OutputStream, device=target, callback=wanted) as cable:
        say(event="ready", latency_ms=round(1000 * (microphone.latency + cable.latency + Fifo.TARGET / RATE)))
        level_in = level_out = busy = 0.0
        shown = time.perf_counter()
        while True:
            try:
                block = incoming.get(timeout=LOST_AFTER)
            except queue.Empty:
                raise Problem("mic_lost", mic) from None
            started = time.perf_counter()
            clean = voice(block)
            fifo.push(clean)
            now = time.perf_counter()
            busy += now - started
            level_in = max(level_in, float(np.abs(block).max()))
            level_out = max(level_out, float(np.abs(clean).max()) if len(clean) else 0.0)
            if now - shown >= 0.25:
                say(event="level", mic=round(level_in, 4), out=round(level_out, 4), load=round(busy / (now - shown), 3))
                level_in = level_out = busy = 0.0
                shown = now


def leave_with_parent():
    """The app holds the other end of stdin: it closes when the app stops or crashes."""
    try:
        while sys.stdin.buffer.read(1024):
            pass
    finally:
        os._exit(0)


def main(argv):
    add_packages(os.path.dirname(os.path.dirname(os.path.abspath(sys.executable))))
    try:
        if argv[0] == "--list":
            list_inputs()
            return 0
        threading.Thread(target=leave_with_parent, daemon=True).start()
        run(*argv[:2])
    except Problem as problem:
        say(event="error", code=problem.code, detail=problem.detail)
    except Exception as error:  # the app logs it and tries again
        say(event="error", code="failed", detail=f"{type(error).__name__}: {error}")
    return 1


if __name__ == "__main__":
    code = main(sys.argv[1:])
    sys.stdout.flush()
    os._exit(code)  # the stdin thread would keep a normal exit waiting
