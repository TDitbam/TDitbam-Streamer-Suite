import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from core import cable_output
from core import tts_engine
from core.tts_engine import ChatTTSEngine


class FakeClip:
    def __init__(self, polls=2):
        self.polls = polls
        self.closed = False

    def done(self):
        self.polls -= 1
        return self.polls <= 0

    def close(self):
        self.closed = True


class FakeMusic:
    def __init__(self):
        self.played = []
        self.busy_polls = 0

    def load(self, path):
        self.played.append(path)

    def play(self):
        self.busy_polls = 2

    def get_busy(self):
        self.busy_polls -= 1
        return self.busy_polls > 0

    def stop(self):
        pass

    def unload(self):
        pass


class FakeMixer:
    def __init__(self):
        self.music = FakeMusic()


class Waiter:
    def wait(self, _seconds):
        return False


def make_engine():
    with patch.object(ChatTTSEngine, "_ensure_directories"), patch.object(ChatTTSEngine, "_load_profanity_list"):
        return ChatTTSEngine()


class CableDeviceTest(unittest.TestCase):
    def test_finds_cable_input_by_name(self):
        devices = ["Headset Earphone (AB17X USB Aud", "CABLE Input (VB-Audio Virtual C", "Speaker"]
        self.assertEqual(cable_output.find_cable(devices), 1)
        self.assertIsNone(cable_output.find_cable(["Speaker", "CABLE Output"]))

    def test_mixer_formats(self):
        self.assertEqual(cable_output.pcm_format((44100, -16, 2)), (cable_output.WAVE_FORMAT_PCM, 16))
        self.assertEqual(cable_output.pcm_format((48000, 32, 2)), (cable_output.WAVE_FORMAT_IEEE_FLOAT, 32))
        with self.assertRaises(cable_output.CableOutputError):
            cable_output.pcm_format((44100, -8, 2))

    def test_missing_cable_raises(self):
        with patch.object(cable_output, "find_cable", return_value=None):
            with self.assertRaises(cable_output.CableOutputError):
                cable_output.play_on_cable("x.mp3", FakeMixer())


class ChatClipRoutingTest(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.mixer = FakeMixer()
        patcher = patch.object(tts_engine, "mixer", self.mixer)
        patcher.start()
        self.addCleanup(patcher.stop)

    def play(self):
        self.engine._play_chat_clip("clip.mp3", lambda: True, Waiter())

    def test_off_plays_on_speakers_only(self):
        with patch.object(cable_output, "play_on_cable") as cable:
            self.play()
        cable.assert_not_called()
        self.assertEqual(self.mixer.music.played, ["clip.mp3"])

    def test_mic_and_speakers(self):
        self.engine.tts_to_mic = True
        clip = FakeClip()
        with patch.object(cable_output, "play_on_cable", return_value=clip):
            self.play()
        self.assertTrue(clip.closed)
        self.assertEqual(self.mixer.music.played, ["clip.mp3"])

    def test_mic_only(self):
        self.engine.tts_to_mic = True
        self.engine.tts_mic_monitor = False
        clip = FakeClip()
        with patch.object(cable_output, "play_on_cable", return_value=clip):
            self.play()
        self.assertTrue(clip.closed)
        self.assertEqual(self.mixer.music.played, [])

    def test_missing_cable_still_plays_on_speakers(self):
        self.engine.tts_to_mic = True
        self.engine.tts_mic_monitor = False
        with patch.object(cable_output, "play_on_cable", side_effect=cable_output.CableOutputError("missing")):
            self.play()
            self.play()
        self.assertEqual(self.mixer.music.played, ["clip.mp3", "clip.mp3"])

    def test_config_keys(self):
        self.engine.update_config({"tts_to_mic": "True", "tts_mic_monitor": "False"})
        self.assertTrue(self.engine.tts_to_mic)
        self.assertFalse(self.engine.tts_mic_monitor)


class TypedTextTest(unittest.TestCase):
    def setUp(self):
        self.engine = make_engine()
        self.engine.mic_audio_dir = tempfile.mkdtemp()
        self.engine.tts_mic_monitor = False
        self.spoken = []

        async def fake_generate(text, path):
            self.spoken.append(text)
            with open(path, "wb") as file:
                file.write(b"x")

        self.engine._generate_audio = fake_generate
        self.engine._init_mixer = lambda: None

    def wait_idle(self, timeout=3.0):
        deadline = time.monotonic() + timeout
        while self.engine.mic_speech_busy() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertFalse(self.engine.mic_speech_busy())

    def test_speaks_in_order_and_removes_files(self):
        clips = []

        def play(path, _mixer):
            self.assertTrue(os.path.exists(path))
            clips.append(FakeClip())
            return clips[-1]

        with patch.object(cable_output, "play_on_cable", side_effect=play):
            self.assertTrue(self.engine.speak_to_mic("one"))
            self.assertTrue(self.engine.speak_to_mic("two"))
            self.assertFalse(self.engine.speak_to_mic("   "))
            self.wait_idle()
        self.assertEqual(self.spoken, ["one", "two"])
        self.assertTrue(all(clip.closed for clip in clips))
        self.assertEqual(os.listdir(self.engine.mic_audio_dir), [])

    def test_stop_drops_waiting_messages(self):
        gate = threading.Event()

        class SlowClip(FakeClip):
            def done(self):
                return gate.is_set()

        with patch.object(cable_output, "play_on_cable", side_effect=lambda *a: SlowClip()):
            self.engine.speak_to_mic("first")
            self.engine.speak_to_mic("second")
            deadline = time.monotonic() + 2
            while self.engine._mic_clip is None and time.monotonic() < deadline:
                time.sleep(0.01)
            self.engine.stop_mic_speech()
            gate.set()
            self.wait_idle()
        self.assertEqual(self.spoken, ["first"])


if __name__ == "__main__":
    unittest.main()


class VoiceMicPageTest(unittest.TestCase):
    def test_page_is_registered(self):
        from gui.qt.backend import PAGES

        self.assertIn("voicemic", PAGES)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "gui", "qt", "qml", "Main.qml"), encoding="utf-8") as file:
            self.assertIn("pages/VoiceMicPage.qml", file.read())
        self.assertTrue(os.path.exists(os.path.join(root, "gui", "qt", "qml", "pages", "VoiceMicPage.qml")))

    def test_chat_into_the_microphone_button(self):
        from unittest import mock
        from gui.qt.controllers import chat
        from gui.qt.services import CHAT_DEFAULTS
        from tests.test_qt_ui import qt_app
        from PySide6.QtCore import QObject

        qt_app()
        app, service = mock.Mock(), mock.Mock()
        app.tr = lambda text: text
        service.values, service.filter_text = dict(CHAT_DEFAULTS, translate_provider="google"), ""

        class Host(QObject):
            def __getattr__(self, name):
                return getattr(app, name)

        host = Host()
        with patch.object(cable_output, "find_cable", return_value=None):
            page = chat.ChatController(host, service)
            page.toggleMic()
            self.assertEqual(page.get("tts_to_mic"), "True")
            service.save_keys.assert_called_once_with(["tts_to_mic"])
            service.apply_realtime_config.assert_called_once()  # a running bot follows at once
            app.inform.assert_called_once()
            page.toggleMicByKey()
        self.assertEqual(page.get("tts_to_mic"), "False")
        app.inform.assert_called_once()
        app.notify_windows.assert_called_once_with("Bot Live Chat", "Chat voice no longer goes into the microphone")

    def test_switches_save_only_their_key(self):
        import configparser
        from types import SimpleNamespace
        from gui.qt.services import ChatService

        config = configparser.ConfigParser()
        writes = []
        service = ChatService.__new__(ChatService)
        service.app = SimpleNamespace(config=config, write_config=lambda: writes.append(1))
        service.values = {"tts_to_mic": "True", "voice": "unsaved-edit"}
        service.save_keys(["tts_to_mic"])
        self.assertEqual(config.get("settings", "tts_to_mic"), "True")
        self.assertFalse(config.has_option("settings", "voice"))
        self.assertEqual(writes, [1])
