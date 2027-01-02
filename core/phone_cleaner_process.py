"""Phone microphone -> noise filter -> CABLE Input, as a program of its own.

Arguments: adb.exe, phone serial, scrcpy-server file, its version, audio source, buffer in ms, options file.

Takes the place of scrcpy.exe while the noise filter of the phone microphone is on:
the same scrcpy server runs on the phone, but its sound comes here instead of going
to Windows. core/mobile_mic/controller_stream.py starts it with the Python 3.12 in
third_party/denoise, shows what it prints, and starts it again when it ends.
Nothing is recorded to a file.
"""

import os
import random
import socket
import subprocess
import sys
import threading
import time

# This Python does not look in the folder of the script by itself.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mic_cleaner_process import Fifo, Problem, Voice, add_packages, find_device  # noqa: E402

PHONE_RATE, CHANNELS = 48000, 2  # what scrcpy sends: 16-bit samples
PHONE_BLOCK = PHONE_RATE // 100 * CHANNELS * 2  # bytes in 10 ms
# Not the file name of scrcpy: it deletes its own when it ends.
ON_PHONE = "/data/local/tmp/streamer-suite-mic.jar"
MIN_BUFFER_MS = 30
CONNECT_WITHIN, LOST_AFTER = 10.0, 5.0  # seconds
CREATE_NO_WINDOW = 0x08000000


def say(text):
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


class ToFilterRate:
    """48 kHz stereo bytes -> mono for the filter. At 16 kHz a low-pass keeps hiss above
    8 kHz from turning into noise that the filter would hear as voice."""

    TAPS = 95

    def __init__(self, np, rate):
        self._np, self._step = np, PHONE_RATE // rate  # 3 or 1
        middle = np.arange(self.TAPS) - (self.TAPS - 1) / 2
        taps = np.sinc(2 * 7200 / PHONE_RATE * middle) * np.hamming(self.TAPS)
        self._taps = (taps / taps.sum()).astype(np.float32)
        self._before = np.zeros(self.TAPS - 1, np.float32)

    def __call__(self, data):
        np = self._np
        mono = np.frombuffer(data, "<i2").reshape(-1, CHANNELS).mean(axis=1, dtype=np.float32) / 32768
        if self._step == 1:
            return mono
        joined = np.concatenate((self._before, mono))
        self._before = joined[-(self.TAPS - 1):]
        return np.convolve(joined, self._taps, "valid")[::self._step].astype(np.float32)


class Phone:
    """The scrcpy server on the phone and the connection its sound comes through."""

    def __init__(self, adb, serial, server, version, source):
        self._adb = [adb, "-s", serial]
        self._server, self._version, self._source = server, version, source
        self._shell = self._socket = None

    def _run(self, *args):
        done = subprocess.run([*self._adb, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=20, creationflags=CREATE_NO_WINDOW)
        text = done.stdout.decode("utf-8", "replace").strip()
        if done.returncode:
            raise Problem("adb " + args[0], text)
        return text

    def open(self, extra=()):
        """Returns the first sound data."""
        self._run("push", self._server, ON_PHONE)
        scid = f"{random.randrange(1, 0x7fffffff):08x}"
        port = int(self._run("forward", "tcp:0", f"localabstract:scrcpy_{scid}"))
        try:
            self._shell = subprocess.Popen(
                [*self._adb, "shell", f"CLASSPATH={ON_PHONE}", "app_process", "/", "com.genymobile.scrcpy.Server",
                 self._version, f"scid={scid}", "log_level=info", "tunnel_forward=true", "video=false", "control=false",
                 "power_on=false", f"audio_source={self._source}", "audio_codec=raw", "raw_stream=true", *extra],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=CREATE_NO_WINDOW)
            threading.Thread(target=self._relay, daemon=True).start()
            return self._connect(port)
        finally:
            try:
                self._run("forward", "--remove", f"tcp:{port}")  # an open connection stays open
            except (Problem, subprocess.SubprocessError):
                pass

    def _relay(self):
        for raw in self._shell.stdout:
            text = raw.decode("utf-8", "replace").strip()
            if text:
                say(text)

    def _connect(self, port):
        """adb accepts at once, and hangs up while the server is not listening yet."""
        until = time.monotonic() + CONNECT_WITHIN
        while time.monotonic() < until:
            if self._shell.poll() is not None:
                raise Problem("the program on the phone stopped", f"exit code {self._shell.returncode}")
            link = None
            try:
                link = socket.create_connection(("127.0.0.1", port), timeout=CONNECT_WITHIN)
                data = link.recv(PHONE_BLOCK)
                if data:
                    link.settimeout(LOST_AFTER)
                    self._socket = link
                    return data
            except OSError:
                pass
            if link is not None:
                link.close()
            time.sleep(0.1)
        raise Problem("no sound from the phone", f"waited {CONNECT_WITHIN:.0f} s")

    def read(self):
        try:
            return self._socket.recv(65536)
        except OSError:
            return b""

    def close(self):
        for end in (self._socket and self._socket.close, self._shell and self._shell.terminate):
            try:
                if end:
                    end()
            except OSError:
                pass


def stay_while_read(phone):
    """The app reads what this program prints. When the app is gone, writing fails.
    The app leaves out empty lines."""
    while True:
        time.sleep(1)
        try:
            say("")
        except OSError:
            phone.close()
            os._exit(1)


def run(phone, buffer_ms, options="", extra=()):
    import numpy as np
    import sounddevice as sd

    target = find_device(list(sd.query_devices()), sd.query_hostapis(), "output",
                         lambda name: name.startswith("cable input"))
    if target is None:
        raise Problem("CABLE Input was not found", "install VB-CABLE")
    buffer_ms = max(MIN_BUFFER_MS, buffer_ms)
    voice = Voice(np, options)
    waiting = bytearray(phone.open(extra))
    while True:
        play(np, sd, target, phone, waiting, buffer_ms, voice)
        voice = Voice(np, options)  # another filter was chosen; the phone stays connected


def play(np, sd, target, phone, waiting, buffer_ms, voice):
    """Returns when another noise filter was chosen."""
    fifo, convert = Fifo(np, buffer_ms * voice.rate // 1000), ToFilterRate(np, voice.rate)

    def wanted(data, frames, _when, _status):
        data[:] = fifo.pop(frames)[:, None]

    try:
        cable = sd.OutputStream(device=target, samplerate=voice.rate, blocksize=voice.block, channels=1, dtype="float32", latency="low",
                                callback=wanted, extra_settings=sd.WasapiSettings(auto_convert=True))
    except sd.PortAudioError as problem:
        raise Problem("Windows did not open CABLE Input", str(problem)) from problem
    with cable:
        say(f"Noise filter is on: phone -> {voice.name} -> CABLE Input, buffer {buffer_ms} ms")
        while not voice.replaced:
            while len(waiting) >= PHONE_BLOCK:
                clean = voice(convert(bytes(waiting[:PHONE_BLOCK])))
                del waiting[:PHONE_BLOCK]
                fifo.push(clean)
            data = phone.read()
            if not data:
                raise Problem("the phone stopped sending sound")
            waiting += data


def main(argv):
    adb, serial, server, version, source, buffer_ms, *options = argv
    add_packages(os.path.dirname(os.path.dirname(os.path.abspath(sys.executable))))
    phone = Phone(adb, serial, server, version, source)
    threading.Thread(target=stay_while_read, args=(phone,), daemon=True).start()
    try:
        run(phone, int(buffer_ms), *options)
    except Problem as problem:
        say(f"ERROR: {problem}")
    except Exception as error:  # the app shows it and tries again
        say(f"ERROR: {type(error).__name__}: {error}")
    finally:
        phone.close()
    return 1


if __name__ == "__main__":
    os._exit(main(sys.argv[1:]))
