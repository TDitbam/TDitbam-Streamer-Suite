"""Noise filter of the phone microphone. The phone and its sound are simulated."""

import json
import os
import subprocess
import unittest
from dataclasses import replace
from unittest import mock

from core import mic_cleaner
from core.mobile_mic import controller_stream
from core.mobile_mic import settings as controller_settings
from tests import test_mobile_mic as phone_tests

PYTHON = mic_cleaner.find_python()
SERVER = os.path.join("third_party", "scrcpy", "scrcpy-server")
COMMAND = ["python.exe", "phone_cleaner_process.py"]


class CommandTests(unittest.TestCase):
    def test_needs_every_part(self):
        folder = os.path.dirname(os.path.abspath(__file__))
        scrcpy = os.path.join(folder, "scrcpy.exe")
        ask = lambda **change: mic_cleaner.phone_command(**{**dict(
            adb="adb.exe", serial="USB123", scrcpy=scrcpy, version="5.0.1", source="mic", buffer_ms=10), **change})
        with mock.patch.object(mic_cleaner, "find_python", return_value="python.exe"), \
                mock.patch.object(mic_cleaner.os.path, "isfile", return_value=True):
            args = ask()
            self.assertEqual(args[0], "python.exe")
            self.assertEqual(args[5:], ["adb.exe", "USB123", os.path.join(folder, "scrcpy-server"), "5.0.1", "mic", "10",
                                        mic_cleaner.options_path("phone")])
            for missing in ("adb", "serial", "version"):
                self.assertEqual(ask(**{missing: ""}), [], missing)
        with mock.patch.object(mic_cleaner, "find_python", return_value="python.exe"):
            self.assertEqual(ask(), [], "no scrcpy-server next to scrcpy.exe")
        with mock.patch.object(mic_cleaner, "find_python", return_value=""):
            self.assertEqual(ask(), [])


class PhoneMicTests(phone_tests.ControllerTestBase):
    def start(self, command=COMMAND, **settings):
        self.make(connection_mode="usb", noise_filter=True, **settings)
        patcher = mock.patch.object(controller_stream, "phone_command", return_value=list(command))
        self.asked = patcher.start()
        self.addCleanup(patcher.stop)
        self.run_cmd("start_mic")

    def test_filter_takes_the_place_of_scrcpy(self):
        self.start(usb_audio_buffer=20)
        self.assertEqual(self.processes[-1].args, COMMAND)
        self.assertEqual(self.asked.call_args.args[1], "USB123")
        self.assertEqual(self.asked.call_args.args[-2:], ("mic", 20))
        snap = self.c.snapshot()
        self.assertEqual((snap["noise_filter"], snap["output_route"]), ("on", "CABLE Input"))
        self.run_cmd("route_output", "{id}", "Speakers")
        self.assertEqual(self.routes, [], "the filter chooses CABLE Input itself")

    def options(self):
        with open(mic_cleaner.options_path("phone"), encoding="utf-8") as file:
            return json.load(file)

    def test_strength_and_boost_need_no_restart(self):
        self.start(noise_strength="medium", mic_boost=200)
        self.assertEqual(self.options(), {"strength": "medium", "boost": 200, "engine": "hush"})
        self.c.update_settings(replace(self.c.settings, mic_boost=350, noise_engine="deepfilternet"))
        self.c.apply_filter_options()
        self.assertEqual(self.options(), {"strength": "medium", "boost": 350, "engine": "deepfilternet"})
        self.assertEqual(len(self.processes), 1)
        self.assertTrue(self.c._commands.empty())

    def test_unusable_options_are_the_usual_ones(self):
        settings = replace(controller_settings.DEFAULTS,
                           noise_strength="loudest", mic_boost=-5, noise_engine="other").normalized()
        self.assertEqual((settings.noise_strength, settings.mic_boost, settings.noise_engine), ("full", 100, "hush"))

    def test_switch_off_restarts_plain_scrcpy(self):
        self.start()
        self.c.update_settings(replace(self.c.settings, noise_filter=False))
        self.c.apply_noise_filter()
        self.run_cmd(*self.c._commands.get(timeout=2))
        self.assertEqual(len(self.processes), 2)
        self.assertIsNotNone(self.processes[0].returncode, "the filter was stopped")
        self.assertIn("--no-video", self.processes[1].args)
        snap = self.c.snapshot()
        self.assertEqual((snap["noise_filter"], snap["output_route"]), ("off", ""))

    def test_microphone_works_without_the_filter_installed(self):
        self.start(command=[])
        self.assertIn("--no-video", self.processes[-1].args)
        self.assertEqual(self.c.snapshot()["noise_filter"], "missing")

    def test_switch_does_not_start_a_stopped_microphone(self):
        self.make(noise_filter=True)
        self.c.apply_noise_filter()
        self.assertTrue(self.c._commands.empty())

    def test_filter_that_ends_is_started_again(self):
        self.start()
        self.processes[-1].crash(1)
        self.drain_exit()
        self.assertIsNotNone(self.c.snapshot()["next_retry_in"])
        self.clock.sleep(60)
        self.c._tick()
        self.assertEqual([process.args for process in self.processes], [COMMAND, COMMAND])


@unittest.skipUnless(PYTHON, "third_party/denoise is not installed")
class FilterProcessTests(unittest.TestCase):
    def ask(self, code):
        folder = os.path.dirname(mic_cleaner.SCRIPT)
        script = ("import os, sys; sys.path.insert(0, %r); import phone_cleaner_process as p; "
                  "p.add_packages(os.path.dirname(os.path.dirname(os.path.abspath(sys.executable))))\n" % folder) + code
        done = subprocess.run([PYTHON, "-B", "-X", "utf8", "-c", script], stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=60, creationflags=mic_cleaner.CREATE_NO_WINDOW)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertNotIn(b"another thread", done.stderr)
        return json.loads(done.stdout.decode("utf-8").strip().splitlines()[-1])

    def test_program_starts_and_tells_what_is_wrong(self):
        """Run like the app does: the file itself, by its own Python."""
        done = subprocess.run([PYTHON, "-B", "-X", "utf8", mic_cleaner.PHONE_SCRIPT, "no-adb.exe", "USB123", SERVER, "5.0.1",
                               "mic", "10"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=60, creationflags=mic_cleaner.CREATE_NO_WINDOW)
        text = done.stdout.decode("utf-8", "replace")
        self.assertEqual(done.returncode, 1, text)
        self.assertIn("ERROR: ", text)
        self.assertNotIn("Traceback", text)

    def test_sound_of_the_phone_is_converted(self):
        answer = self.ask('''
import json, numpy as np
def level(hz, rate):
    convert, t = p.ToFilterRate(np, rate), np.arange(48000) / 48000
    tone = (np.sin(2 * np.pi * hz * t) * 16000).astype("<i2")
    data = np.repeat(tone, 2).tobytes()
    out = np.concatenate([convert(data[i:i + p.PHONE_BLOCK]) for i in range(0, len(data), p.PHONE_BLOCK)])
    middle = out[1000:-1000]
    jump = float(np.abs(np.diff(middle)).max())
    return len(out), float(np.abs(middle).max()), jump
print(json.dumps([level(1000, 16000), level(12000, 16000), level(12000, 48000)]))
''')
        (count, voice, jump), (_count, hiss, _jump), (whole, kept, _jump) = answer
        self.assertEqual(count, 16000)
        self.assertAlmostEqual(voice, 16000 / 32768, delta=0.02)
        self.assertLess(jump, 0.2, "no clicks between blocks")
        self.assertLess(hiss, 0.005)
        self.assertEqual(whole, 48000)
        self.assertGreater(kept, 0.45, "filters for 48 kHz get every sound")

    def test_another_filter_keeps_the_phone_connected(self):
        """Every filter gets whole blocks, also the sound that waited during the change."""
        phones, blocks, closed = self.ask('''
import json, tempfile, types, numpy as np
path = os.path.join(tempfile.mkdtemp(), "options.json")
def choose(engine):
    with open(path, "w") as file: json.dump({"strength": "full", "boost": 100, "engine": engine}, file)
choose("hush")
class Cable:
    def __init__(self, samplerate, **_): cables.append(samplerate)
    def __enter__(self): return self
    def __exit__(self, *_): closed.append(1)
cables, closed, opens, reads = [], [], [], []
sd = types.ModuleType("sounddevice")
sd.OutputStream, sd.PortAudioError, sd.WasapiSettings = Cable, OSError, lambda **_: None
sd.query_hostapis = lambda: [{"name": "Windows WASAPI"}]
sd.query_devices = lambda: [dict(name="CABLE Input", hostapi=0, max_output_channels=2)]
sys.modules["sounddevice"] = sd
import time
class Phone:
    def open(self, extra): opens.append(1); return bytes(100)
    def read(self):
        reads.append(1); time.sleep(.01)
        if len(cables) == 1: choose("rnnoise")
        elif len(cables) == 2: choose("deepfilternet")
        elif len(reads) > 400 or len(cables) > 3: return b""
        elif not hasattr(self, "late"): self.late = len(reads)
        elif len(reads) > self.late + 30: return b""
        return bytes(1000)
try: p.run(Phone(), 30, path)
except p.Problem: pass
print(json.dumps([len(opens), cables, len(closed)]))
''')
        self.assertEqual((phones, blocks, closed), (1, [16000, 48000, 48000], 3))

    def test_phone_connection(self):
        """Waits for the server, gives its first data, and leaves no forward behind."""
        answer = self.ask('''
import json, socket, subprocess, threading, time
calls = []
link = socket.create_server(("127.0.0.1", 0))
def serve():
    link.accept()[0].close()  # adb: the server is not listening yet
    client = link.accept()[0]
    client.sendall(b"sound"); time.sleep(.3); client.close()
threading.Thread(target=serve, daemon=True).start()
class Phone(p.Phone):
    def _run(self, *args):
        calls.append(args[:2])
        return str(link.getsockname()[1])
class Shell:
    stdout, returncode = [], None
    def __init__(self, args, **_): calls.append(["shell", args[-1]])
    def poll(self): return None
    def terminate(self): calls.append(["stopped", ""])
p.subprocess.Popen = Shell
phone = Phone("adb", "USB123", "server", "5.0.1", "mic")
first, rest = phone.open(), phone.read()
phone.close()
print(json.dumps([first.decode(), rest.decode(), calls]))
''')
        first, rest, calls = answer
        self.assertEqual((first, rest), ("sound", ""))
        self.assertEqual([call[0] for call in calls], ["push", "forward", "shell", "forward", "stopped"])
        self.assertEqual(calls[3][1], "--remove")


if __name__ == "__main__":
    unittest.main()
