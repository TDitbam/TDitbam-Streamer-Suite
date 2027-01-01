import io
import os
import queue
import tempfile
import threading
import time
import unittest
import wave
from unittest import mock

from core import chime, tts_engine
from core.tts_engine import ChatTTSEngine


def until(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        time.sleep(0.01)
    return predicate()


class EngineTest(unittest.TestCase):
    def setUp(self):
        with mock.patch.object(ChatTTSEngine, "_ensure_directories"), mock.patch.object(ChatTTSEngine, "_load_profanity_list"):
            self.engine = engine = ChatTTSEngine()
        self.rings, self.played = [], []
        engine._ring = lambda: self.rings.append(1)
        engine._play_chat_clip = lambda path, active, waiter: self.played.append(os.path.basename(path))
        engine.delay_per_char = engine.speaker_change_delay = 0.0
        engine.update_config({"ask_before_reading": "True"})
        engine.is_running, engine.current_session_id = True, 1
        self.stop = threading.Event()
        self.folder = tempfile.mkdtemp()
        self.thread = threading.Thread(target=engine.player_loop, args=(1, self.stop, engine.audio_queue), daemon=True)
        self.thread.start()
        self.addCleanup(self.finish)

    def finish(self):
        self.stop.set()
        self.thread.join(2)
        self.assertFalse(self.thread.is_alive())

    def message(self, name):
        path = os.path.join(self.folder, name)
        open(path, "wb").close()
        self.engine.audio_queue.put((path, 5, False))

    def test_one_press_reads_one_message(self):
        self.assertFalse(self.engine.approve_next(), "nothing waits: a later message must still ask")
        self.message("a")
        self.message("b")
        self.assertTrue(until(lambda: self.rings == [1]))
        time.sleep(0.3)
        self.assertEqual((self.played, self.rings, self.engine.waiting_count()), ([], [1], 2))
        self.assertTrue(self.engine.approve_next())
        self.assertTrue(until(lambda: len(self.rings) == 2), "the next one asks again")
        self.assertEqual((self.played, self.engine.waiting_count()), (["a"], 1))
        self.assertTrue(self.engine.approve_next())
        self.assertTrue(until(lambda: self.played == ["a", "b"]))
        self.assertTrue(until(lambda: self.engine.waiting_count() == 0))

    def test_new_message_rings_again_only_after_a_while(self):
        self.message("a")
        self.assertTrue(until(lambda: self.rings == [1]))
        self.message("b")
        time.sleep(0.3)
        self.assertEqual(self.rings, [1])
        with mock.patch.object(tts_engine, "ASK_AGAIN_S", 0.0):
            time.sleep(0.3)
            self.assertEqual(self.rings, [1], "no new message, no sound")
            self.message("c")
            self.assertTrue(until(lambda: self.rings == [1, 1]))

    def test_switching_off_reads_what_waits(self):
        self.message("a")
        self.message("b")
        self.assertTrue(until(lambda: self.rings))
        self.engine.update_config({"ask_before_reading": "False"})
        self.assertTrue(until(lambda: self.played == ["a", "b"]))

    def test_reading_off_drops_what_waits_and_silences_the_current_one(self):
        self.message("a")
        self.message("b")
        self.assertTrue(until(lambda: self.rings))
        self.engine.update_config({"read_chat_aloud": "False"})
        self.assertTrue(until(lambda: not os.listdir(self.folder)))
        self.assertEqual((self.played, self.rings), ([], [1]))
        cut = threading.Event()

        def play(path, active, waiter):
            self.engine.update_config({"read_chat_aloud": "False"})
            if not active():
                cut.set()

        self.engine._play_chat_clip = play
        self.engine.update_config({"read_chat_aloud": "True", "ask_before_reading": "False"})
        self.message("c")
        self.assertTrue(cut.wait(3))

    def test_reading_off_still_shows_the_chat(self):
        import asyncio
        from core.chat_feed import ChatTap

        shown, made = [], []

        async def make(text, path):
            made.append(text)

        self.engine._generate_audio = make
        self.engine.on_chat = lambda *row: shown.append(row)
        self.engine.update_config({"read_chat_aloud": "False", "ask_before_reading": "False"})
        messages = self.engine.msg_queue
        worker = threading.Thread(target=lambda: asyncio.run(
            self.engine.generator_task(1, self.stop, messages, queue.Queue())), daemon=True)
        worker.start()
        tap = ChatTap(messages, "twitch", self.stop, self.engine._report_chat)
        tap.put_nowait({"author": "A", "message": "hello"})
        self.assertTrue(until(messages.empty))
        time.sleep(0.1)
        self.assertEqual((shown, made), ([("twitch", "A", "hello")], []))
        self.engine.update_config({"read_chat_aloud": "True"})
        tap.put_nowait({"author": "A", "message": "again"})
        self.assertTrue(until(lambda: len(made) == 1))
        self.stop.set()
        worker.join(2)

    def test_stop_ends_the_wait_without_reading(self):
        self.message("a")
        self.assertTrue(until(lambda: self.rings))
        self.stop.set()
        self.thread.join(2)
        self.assertEqual((self.played, os.listdir(self.folder)), ([], []))


class ChimeTest(unittest.TestCase):
    def test_sound_is_valid_and_not_clipped(self):
        with wave.open(io.BytesIO(chime.wav_bytes())) as file:
            samples = memoryview(file.readframes(file.getnframes())).cast("h")
        self.assertGreater(max(samples), 3000)
        self.assertLess(max(map(abs, samples)), 16000)


class ControllerTest(unittest.TestCase):
    def setUp(self):
        import configparser
        from PySide6.QtCore import QObject
        from gui.qt.controllers import chat, shortcuts
        from gui.qt.services import ChatService, load_chat_values
        from tests.test_qt_ui import qt_app

        self.qt = qt_app()
        config = configparser.ConfigParser()

        class Host(QObject):
            tr = staticmethod(lambda text: text)
            write_config = staticmethod(lambda: True)
            controllers = {}

        self.host, self.config, test = Host(), config, self
        self.host.config = config
        self.host.mobile_mic = mock.Mock()  # on the object: a Mock in a Qt class crashes PySide
        self.engine = mock.Mock(is_running=False)
        self.engine.waiting_count.return_value = 2
        service = ChatService.__new__(ChatService)
        service.app, service.engine, service.logger = self.host, self.engine, mock.Mock()
        service.values, service.filter_text = load_chat_values(config), ""
        self.registered = []

        class Listener:
            refuse = False

            def set(self, wanted):
                test.registered.append(wanted)
                return set(wanted) if self.refuse else set()

        self.listener = Listener()
        self.keys = shortcuts.ShortcutsController(
            self.host, path=os.path.join(tempfile.mkdtemp(), "s.json"), runner=mock.Mock(), listener=self.listener)
        with mock.patch.object(chat.cable_output, "find_cable", return_value=None):
            self.chat = chat.ChatController(self.host, service)
        self.host.controllers = {"chat": self.chat, "shortcuts": self.keys}
        self.chat.sync_asking()

    def test_key_is_taken_only_while_the_bot_asks(self):
        self.assertEqual(self.registered, [], "off by default")
        self.chat.set("ask_before_reading", True)
        self.assertEqual(self.config.get("settings", "ask_before_reading"), "True")
        self.assertEqual(self.registered, [], "the bot is stopped")
        self.engine.is_running = True
        self.chat.sync_asking()
        self.assertEqual(self.registered[-1], {"action:chat_next": "F8"})
        self.assertEqual(self.chat.get("waiting"), 2)
        self.keys.run_by_key("action:chat_next")
        self.engine.approve_next.assert_called_once()
        self.keys.setCapturing(True)
        self.keys.run_by_key("action:chat_next")
        self.engine.approve_next.assert_called_once()
        self.keys.setCapturing(False)
        self.engine.is_running = False
        self.chat.sync_asking()
        self.assertEqual((self.registered[-1], self.chat.get("waiting")), ({}, 0))

    def test_reading_off_is_saved_and_gives_the_key_back(self):
        self.assertEqual(self.chat.get("read_chat_aloud"), "True")
        self.host.notify_windows = mock.Mock()
        self.engine.is_running = True
        self.chat.set("ask_before_reading", True)
        self.keys._actions()["chat_voice_toggle"]()
        self.assertEqual(self.config.get("settings", "read_chat_aloud"), "False")
        self.assertEqual(self.engine.update_config.call_args.args[0]["read_chat_aloud"], "False")
        self.assertEqual(self.registered[-1], {})
        self.chat.toggleReadingByKey()
        self.assertEqual(self.registered[-1], {"action:chat_next": "F8"})

    def test_keys_do_not_clash(self):
        save = lambda keys: self.keys.save({"kind": "url", "name": keys, "target": "a.com", "hotkey": keys})
        self.assertEqual(save("F9"), "")
        self.assertIn("F9", self.chat.setNextKey("F9"))
        self.assertIn("alone", self.chat.setNextKey("A"))
        self.assertEqual(self.chat.get("next_key"), "F8")
        self.assertEqual(self.chat.setNextKey("ctrl+alt+n"), "")
        self.assertEqual(self.config.get("settings", "next_key"), "Ctrl+Alt+N")
        self.chat.set("ask_before_reading", True)
        self.assertIn("read the next message", save("Ctrl+Alt+N"))
        self.assertEqual(self.chat.setNextKey(""), "")
        self.assertEqual(save("Ctrl+Alt+N"), "")

    def test_refused_key_is_shown(self):
        self.listener.refuse = True
        self.engine.is_running = True
        self.chat.set("ask_before_reading", True)
        self.assertEqual(self.keys.get("refused_actions"), ["chat_next"])


class TextTest(unittest.TestCase):
    def test_card_is_translated(self):
        import re
        from gui.i18n import THAI

        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "gui", "qt", "qml", "pages", "ChatPage.qml"), encoding="utf-8") as file:
            card = file.read().split('title: "Ask Before Reading"')[1].split('ScrollPage {')[0]
        asked = set(re.findall(r'(?:tr\(|label: |subtitle: )"([^"]+)"', card)) | {"Ask Before Reading"}
        self.assertGreater(len(asked), 6)
        self.assertEqual(asked - set(THAI), set())


if __name__ == "__main__":
    unittest.main()
