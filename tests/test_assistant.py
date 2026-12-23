import configparser
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication

from core import local_ai
from core.tts_engine import ChatTTSEngine


class StreamingOllama(BaseHTTPRequestHandler):
    pieces = ["สวัสดีครับ ", "**ผม**คือ", "ผู้ช่วย AI.", " ถามได้เลย"]
    received = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        StreamingOllama.received.append(body)
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        try:
            for piece in self.pieces:
                self.wfile.write((json.dumps({"message": {"content": piece}, "done": False}) + "\n").encode())
                self.wfile.flush()
            self.wfile.write((json.dumps({"message": {"content": ""}, "done": True}) + "\n").encode())
        except ConnectionError:
            pass  # the client stopped reading (Stop button test)


class LocalAssistantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), StreamingOllama)
        cls.url = "http://127.0.0.1:%d" % cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        StreamingOllama.received = []

    def test_stream_chat_collects_pieces(self):
        seen = []
        answer = local_ai.stream_chat([{"role": "user", "content": "hi"}], "m", self.url, seen.append)
        self.assertEqual(seen, StreamingOllama.pieces)
        self.assertEqual(answer, "".join(StreamingOllama.pieces).strip())
        sent = StreamingOllama.received[0]
        self.assertTrue(sent["stream"])
        self.assertIs(sent["think"], False)

    def test_stop_cancels_the_stream(self):
        with self.assertRaises(local_ai.Cancelled):
            local_ai.stream_chat([{"role": "user", "content": "hi"}], "m", self.url, None, lambda: True)

    def test_unreachable(self):
        with self.assertRaises(local_ai.LocalAIUnavailable):
            local_ai.stream_chat([], "m", "http://127.0.0.1:9", timeout=2)

    def test_history_is_trimmed_and_prompt_first(self):
        history = [{"role": "user" if i % 2 == 0 else "assistant", "text": str(i)} for i in range(30)]
        messages = local_ai.assistant_messages(history, "q")
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(len(messages), 1 + local_ai.ASSISTANT_HISTORY + 1)
        self.assertEqual(messages[-1], {"role": "user", "content": "q"})
        self.assertEqual(messages[-2]["content"], "29")

    def test_speakable_drops_markdown(self):
        text = "## หัวข้อ\n- **ข้อแรก** ดู [เว็บ](https://x.y) `code`\n```py\nprint(1)\n```\nจบ https://a.b"
        self.assertEqual(local_ai.speakable(text), "หัวข้อ\nข้อแรก ดู เว็บ code\n \nจบ")

    def test_sentence_splitter(self):
        splitter = local_ai.SentenceSplitter(min_chars=10, max_chars=40)
        out = []
        for piece in ["Version 3.5 is out", " now. Next", " line\nshort\nก" * 1, "ขคงจฉชซฌญฎฏฐฑฒณดตถทธนบปผฝพฟภมยรลวศษสหฬอฮ"]:
            out += splitter.feed(piece)
        out += splitter.flush()
        self.assertEqual(out[0], "Version 3.5 is out now.")
        flat = lambda text: text.replace(" ", "").replace("\n", "")
        self.assertEqual(flat("".join(out)), flat("Version 3.5 is out now. Next line\nshort\nก"
                                                  "ขคงจฉชซฌญฎฏฐฑฒณดตถทธนบปผฝพฟภมยรลวศษสหฬอฮ"))
        self.assertTrue(all(len(piece) <= 40 for piece in out))


class EngineSpeakAloudTests(unittest.TestCase):
    def test_speak_aloud_plays_on_speakers_not_cable(self):
        engine = ChatTTSEngine()
        done = threading.Event()
        played = []

        async def fake_generate(text, path):
            with open(path, "wb") as file:
                file.write(b"x")

        def on_speakers(path, generation):
            played.append(("speakers", os.path.exists(path)))
            done.set()

        with patch.object(engine, "_generate_audio", side_effect=fake_generate), \
                patch.object(engine, "_init_mixer"), \
                patch.object(engine, "_play_on_speakers", side_effect=on_speakers), \
                patch.object(engine, "_play_mic_clip", side_effect=AssertionError("cable used")):
            self.assertTrue(engine.speak_aloud("สวัสดี"))
            self.assertTrue(done.wait(5))
        self.assertEqual(played, [("speakers", True)])
        self.assertFalse(engine.speak_aloud("   "))


class AssistantControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])

    def setUp(self):
        from gui.qt.controllers.assistant import AssistantController

        test = self

        class FakeApp(QObject):
            def __init__(self):
                super().__init__()
                self.config = configparser.ConfigParser()
                self.writes = 0

            def tr(self, text):
                return text

            def write_config(self):
                self.writes += 1

            def run_task(self, work, done=None, error=None):
                try:
                    result = work()
                except Exception as failure:
                    if error:
                        error(failure)
                    return
                if done:
                    done(result)

        class FakeEngine:
            def __init__(self):
                self.spoken, self.configs, self.stops = [], [], 0

            def speak_aloud(self, text):
                self.spoken.append(text)
                return True

            def update_config(self, conf):
                self.configs.append(conf)

            def stop_mic_speech(self):
                self.stops += 1

            def mic_speech_busy(self):
                return False

        class FakeService:
            def __init__(self):
                from gui.qt.services import CHAT_DEFAULTS
                self.values = dict(CHAT_DEFAULTS, voice_provider="gtts")
                self.engine = FakeEngine()

        self.calls = []

        def stream(messages, model, url, on_text, should_stop):
            test.calls.append((messages, model, url))
            for piece in ["คำตอบแรกที่ยาวพอจะพูดได้เลยทันที. ", "**ส่วนที่สอง**"]:
                on_text(piece)
            return "คำตอบแรกที่ยาวพอจะพูดได้เลยทันที. **ส่วนที่สอง**"

        self.app = FakeApp()
        self.service = FakeService()
        self.ctl = AssistantController(self.app, self.service, stream=stream, models=lambda url: ["qwen3.5:4b"])

    def test_ask_shows_answer_and_speaks_with_chat_voice(self):
        self.assertTrue(self.ctl.ask("  สวัสดี  "))
        messages = self.ctl.get("messages")
        self.assertEqual([m["role"] for m in messages], ["user", "assistant"])
        self.assertEqual(messages[0]["text"], "สวัสดี")
        self.assertEqual(messages[1]["text"], "คำตอบแรกที่ยาวพอจะพูดได้เลยทันที. **ส่วนที่สอง**")
        self.assertFalse(self.ctl.get("busy"))
        engine = self.service.engine
        self.assertEqual(engine.configs[0]["voice_provider"], "gtts")
        self.assertEqual(engine.spoken, ["คำตอบแรกที่ยาวพอจะพูดได้เลยทันที. ส่วนที่สอง"])
        self.assertEqual(self.calls[0][1], local_ai.DEFAULT_MODEL)

    def test_history_goes_back_to_the_model(self):
        self.ctl.ask("one")
        self.ctl.ask("two")
        sent = [m["content"] for m in self.calls[1][0][1:]]
        self.assertEqual(sent[0], "one")
        self.assertEqual(sent[-1], "two")

    def test_speech_off_and_settings_saved(self):
        self.ctl.setSpeak(False)
        self.ctl.setModel("gemma4:12b")
        self.assertEqual(self.app.config.get("assistant", "speak"), "False")
        self.assertEqual(self.app.config.get("assistant", "model"), "gemma4:12b")
        self.ctl.ask("hi")
        self.assertEqual(self.service.engine.spoken, [])
        self.assertEqual(self.calls[0][1], "gemma4:12b")

    def test_errors_and_clear(self):
        def broken(*args):
            raise local_ai.LocalAIUnavailable("down")
        self.ctl._stream = broken
        self.ctl.ask("hi")
        self.assertIn("Ollama is not running", self.ctl.get("status"))
        self.assertEqual([m["role"] for m in self.ctl.get("messages")], ["user"])
        self.ctl.clear()
        self.assertEqual(self.ctl.get("messages"), [])

    def test_refresh_models(self):
        self.ctl.refreshModels()
        self.assertEqual(self.ctl.get("models"), ["qwen3.5:4b"])


class AssistantPageRegisteredTest(unittest.TestCase):
    def test_page_registered(self):
        from gui.qt.backend import PAGES
        self.assertIn("assistant", PAGES)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "gui", "qt", "qml", "Main.qml"), encoding="utf-8") as file:
            self.assertIn("pages/AssistantPage.qml", file.read())


if __name__ == "__main__":
    unittest.main()
