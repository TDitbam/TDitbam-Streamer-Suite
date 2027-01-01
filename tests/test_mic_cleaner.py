"""Clean microphone: the filter process, its watcher and the page controller."""

import configparser
import io
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from unittest import mock

from core import mic_cleaner
from gui.qt.controllers import mic_cleaner as page_module

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYTHON = mic_cleaner.find_python()


class MicrophoneListTests(unittest.TestCase):
    def test_sounds_of_this_pc_are_no_microphones(self):
        names = ["Microphone (NVIDIA Broadcast)", "Stereo Mix (Realtek(R) Audio)", "CABLE Output (VB-Audio Virtual Cable)",
                 "Headset (USB)"]
        self.assertEqual(mic_cleaner.pick_microphones(names), ["Headset (USB)", "Microphone (NVIDIA Broadcast)"])

    def test_thai_names_arrive_whole(self):
        answer = mock.Mock(stdout=(json.dumps({"event": "inputs", "names": ["ไมโครโฟน (USB)"]}) + "\r\n").encode())
        with mock.patch.object(mic_cleaner, "find_python", return_value="python.exe"):
            self.assertEqual(mic_cleaner.microphones(run=lambda *a, **k: answer), ["ไมโครโฟน (USB)"])


class FakeProcess:
    def __init__(self, lines=b""):
        self.stdout, self.stdin, self.killed = io.BytesIO(lines), mock.Mock(), False

    def wait(self):
        return 0

    def kill(self):
        self.killed = True


class WatcherTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(mic_cleaner, "find_python", return_value="python.exe")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.events, self.ended = [], threading.Event()

    def on_event(self, event):
        self.events.append(event)
        if event["event"] == "exit":
            self.ended.set()

    def test_events_then_exit_with_the_python_error(self):
        process = FakeProcess(b'{"event": "ready", "latency_ms": 78}\r\nImportError: numpy\r\n')
        cleaner = mic_cleaner.MicCleaner(self.on_event, popen=lambda *a, **k: process)
        cleaner.start("Headset")
        self.assertTrue(self.ended.wait(3))
        self.assertEqual(self.events, [{"event": "ready", "latency_ms": 78}, {"event": "exit", "detail": "ImportError: numpy"}])
        self.assertFalse(cleaner.running)

    def test_stop_ends_the_process_and_its_events(self):
        gate, process = threading.Event(), FakeProcess()

        def lines():
            gate.wait(3)
            yield b'{"event": "level", "mic": 0, "out": 0}\n'

        process.stdout = lines()
        cleaner = mic_cleaner.MicCleaner(self.on_event, popen=lambda *a, **k: process)
        cleaner.start("Headset")
        cleaner.stop()
        gate.set()
        time.sleep(0.05)
        self.assertTrue(process.killed)
        self.assertEqual(self.events, [])


@unittest.skipUnless(PYTHON, "run tools/fetch_third_party.py first")
class FilterProcessTests(unittest.TestCase):
    def python(self, code):
        script = ("import os, sys; sys.path.insert(0, %r); import mic_cleaner_process as m; "
                  "m.add_packages(os.path.dirname(os.path.dirname(sys.executable)))\n" % os.path.join(ROOT, "core")) + code
        done = subprocess.run([PYTHON, "-B", "-X", "utf8", "-c", script], capture_output=True, timeout=60,
                              creationflags=mic_cleaner.CREATE_NO_WINDOW)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return json.loads(done.stdout)

    def test_hush_removes_noise(self):
        before, after = self.python("""
import json, numpy as np
from deepfilternet_rs import Hush
model = Hush(compensate_delay=False)
assert (model.sample_rate, model.frame_length) == (m.RATE, m.BLOCK)
noise = (np.random.default_rng(1).standard_normal(m.RATE * 3) * 0.03).astype(np.float32)
out = np.concatenate([model.process_chunk(noise[i:i + m.BLOCK]) for i in range(0, len(noise), m.BLOCK)])
print(json.dumps([float(noise[m.RATE:].std()), float(out[m.RATE:].std())]))
""")
        self.assertLess(after, before / 10)  # at least 20 dB

    def test_strength_boost_and_limiter(self):
        """Also changes the options while the filter runs."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        light, full, quiet, loudest, step, live = self.python("path = %r" % os.path.join(folder.name, "options.json") + """
import json, time, numpy as np
def choose(strength, boost):
    with open(path, "w") as file: json.dump({"strength": strength, "boost": boost}, file)
def play(voice, sound):
    return np.concatenate([voice(sound[i:i + m.BLOCK]) for i in range(0, len(sound), m.BLOCK)])
noise = (np.random.default_rng(1).standard_normal(m.RATE * 2) * 0.03).astype(np.float32)
tone = np.sin(2 * np.pi * 200 * np.arange(m.RATE) / m.RATE).astype(np.float32)
result = []
for strength in ("light", "full"):
    choose(strength, 100)
    result.append(float(play(m.Voice(np, path), noise)[m.RATE:].std() / noise.std()))
choose("none", 300)
voice = m.Voice(np, path)
result.append(float(np.abs(play(voice, tone * 0.1)).max()))
out = play(voice, np.concatenate((tone * 0.1, tone * 0.9)))[m.RATE + 2 * m.BLOCK:]  # the sound is one block late, the limiter needs 1 ms
result += [float(np.abs(out).max()), float(np.abs(np.diff(out)).max())]
choose("full", 100)
time.sleep(1.5)
result.append(float(play(voice, noise)[m.RATE:].std() / noise.std()))
print(json.dumps(result))
""")
        self.assertTrue(0.15 < light < 0.5, light)  # 12 dB quieter, then the usual volume correction
        self.assertLess(full, 0.1)
        self.assertAlmostEqual(quiet, 0.3, delta=0.01)
        self.assertLessEqual(loudest, 0.91)
        self.assertLess(step, 0.1, "no clicks")
        self.assertLess(live, 0.1, "the running filter follows the file")

    def test_unusable_options_are_the_usual_ones(self):
        from core import mic_cleaner_process as process

        self.assertEqual(process.tidy_options("loudest", "x"), ("full", 100))
        self.assertEqual(process.tidy_options("light", 9999), ("light", 500))
        self.assertEqual(process.read_options("no such file", ("none", 200)), ("none", 200))

    def test_waiting_sound_stays_short_and_gaps_are_silent(self):
        result = self.python("""
import json, numpy as np
loud, silent = np.full(m.BLOCK, 0.5, np.float32), np.zeros(m.BLOCK, np.float32)
fifo = m.Fifo(np)
fifo.push(loud)
early = float(fifo.pop(m.BLOCK).max())        # not enough yet: silence
fifo.push(loud); fifo.push(loud)
ready = float(fifo.pop(m.BLOCK).min())
for _ in range(4): fifo.push(loud)
full = len(fifo)
fifo.push(silent)                             # left out
same = len(fifo) == full
most = 0
for _ in range(50): fifo.push(loud); most = max(most, len(fifo))
while len(fifo): last = fifo.pop(m.BLOCK * 2)
print(json.dumps([early, ready, same, most <= 4 * m.Fifo.TARGET, len(last) == m.BLOCK * 2, float(fifo.pop(8).max())]))
""")
        self.assertEqual(result, [0.0, 0.5, True, True, True, 0.0])

    def test_unknown_microphone_is_reported(self):
        events, ended = [], threading.Event()

        def on_event(event):
            events.append(event)
            if event["event"] == "exit":
                ended.set()

        mic_cleaner.MicCleaner(on_event).start("ไม่มีไมค์นี้")
        self.assertTrue(ended.wait(30))
        self.assertEqual(events[0], {"event": "error", "code": "mic_missing", "detail": "ไม่มีไมค์นี้"})


class FakeCleaner:
    def __init__(self):
        self.started, self.stops, self.error = [], 0, None

    def start(self, mic):
        if self.error:
            raise self.error
        self.started.append(mic)

    def stop(self):
        self.stops += 1


class ControllerTests(unittest.TestCase):
    def setUp(self):
        from PySide6.QtCore import QObject
        from tests.test_qt_ui import qt_app

        qt_app()

        class Host(QObject):
            def __init__(self):
                super().__init__()
                self.config, self.notes, self.writes = configparser.ConfigParser(), [], 0

            def tr(self, text):
                return text

            def write_config(self):
                self.writes += 1

            def page_active(self, page):
                return page == "voicemic"

            def notify_windows(self, title, text):
                self.notes.append(text)

            def run_task(self, work, done=None, error=None):
                try:
                    result = work()
                except Exception as problem:
                    error(problem)
                else:
                    done(result)

        self.host, self.cleaner = Host(), FakeCleaner()
        for target, name, value in ((page_module, "microphones", ["Headset (USB)", "Desk mic"]), (page_module, "find_python", "p"),
                                    (page_module.cable_output, "find_cable", 1)):
            patcher = mock.patch.object(target, name, return_value=value)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)
        self.page = self.make()
        self.addCleanup(lambda: self.page.shutdown())

    def make(self):
        return page_module.MicCleanerController(self.host, self.cleaner)

    def test_off_at_first_and_remembered(self):
        self.page.startup()
        self.assertEqual(self.cleaner.started, [])
        self.page.setOn(True)
        self.assertEqual(self.cleaner.started, ["Headset (USB)"])
        again = self.make()
        again.startup()  # next start of the app: on, with the same microphone
        self.assertEqual(self.cleaner.started, ["Headset (USB)"] * 2)
        again.shutdown()
        self.page.setOn(False)
        self.assertEqual(self.page.get("status"), "off")
        self.assertEqual(self.host.config.get("settings", "mic_clean"), "False")

    def test_changing_the_microphone_restarts(self):
        self.page.setMic("Desk mic")
        self.assertEqual(self.cleaner.started, [])
        self.page.setOn(True)
        self.page.setMic("100% mic")  # % is special in config.ini
        self.assertEqual(self.cleaner.started, ["Desk mic", "100% mic"])
        self.assertEqual(self.make().get("mic"), "100% mic")

    def test_strength_and_boost_need_no_restart(self):
        self.page.setOn(True)
        self.page.setStrength("light")
        self.page.setBoost(260.0)
        self.assertEqual(self.cleaner.started, ["Headset (USB)"])
        with open(mic_cleaner.options_path("pc"), encoding="utf-8") as file:
            self.assertEqual(json.load(file), {"strength": "light", "boost": 260})
        again = self.make()
        self.assertEqual((again.get("strength"), again.get("boost")), ("light", 260))
        again.shutdown()

    def test_running_then_unplugged_then_again(self):
        self.page.setOn(True)
        self.page._handle({"event": "ready", "latency_ms": 78})
        self.page._handle({"event": "level", "mic": 0.5, "out": 0.25})
        self.assertEqual([self.page.get(key) for key in ("status", "latency_ms", "level_in", "level_out")], ["running", 78, 0.5, 0.25])
        self.page._handle({"event": "error", "code": "mic_lost", "detail": ""})
        self.assertEqual(self.page.get("status"), "problem")
        self.page._handle({"event": "exit", "detail": ""})  # follows every error
        self.assertIn(page_module.PROBLEMS["mic_lost"] + " Headset (USB)", self.page.get("problem"))
        self.assertTrue(self.page._retry.isActive())
        self.page._start()
        self.assertEqual(len(self.cleaner.started), 2)

    def test_off_wins_over_late_events(self):
        self.page.setOn(True)
        self.page.setOn(False)
        self.page._handle({"event": "ready", "latency_ms": 78})
        self.page._handle({"event": "exit", "detail": ""})
        self.assertEqual(self.page.get("status"), "off")
        self.assertFalse(self.page._retry.isActive())

    def test_missing_parts_are_explained(self):
        self.find_cable.return_value = None
        self.page.setOn(True)
        self.assertEqual(self.page.get("problem"), page_module.PROBLEMS["cable_missing"])
        self.find_python.return_value = ""
        self.page._start()
        self.assertEqual(self.page.get("problem"), page_module.PROBLEMS["not_installed"])
        self.assertEqual(self.cleaner.started, [])

    def test_no_microphone_at_all(self):
        self.microphones.return_value = []
        self.page.setOn(True)
        self.assertEqual(self.page.get("problem"), page_module.PROBLEMS["no_mic"])

    def test_shortcut_says_the_result(self):
        self.page.toggleByKey()
        self.page.toggleByKey()
        self.assertEqual(self.host.notes, ["Clean microphone is on", "Clean microphone is off"])

    def test_every_problem_is_in_thai(self):
        from gui.i18n import THAI

        self.assertEqual([text for text in page_module.PROBLEMS.values() if text not in THAI], [])


if __name__ == "__main__":
    unittest.main()
