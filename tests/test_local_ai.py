import json
import os
import socket
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from core import local_ai
from core.thai_separator import translate_mixed_text
from core.tts_engine import ChatTTSEngine


class FakeOllama(BaseHTTPRequestHandler):
    """Answers like Ollama's /api/tags and /api/chat."""
    reject_think = False
    requests = []

    def log_message(self, *args):
        pass

    def _send(self, code, payload):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/api/tags":
            self._send(200, {"models": [{"name": "qwen3.5:4b"}, {"name": "gemma4:12b"}]})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeOllama.requests.append(body)
        if body.get("model") == "missing":
            self._send(404, {"error": 'model "missing" not found, try pulling it first'})
            return
        if "think" in body and FakeOllama.reject_think:
            self._send(400, {"error": '"fake" does not support thinking'})
            return
        text = body["messages"][-1]["content"]
        self._send(200, {"message": {"role": "assistant", "content": '"แปล:' + text + '"\nnote: done'}})


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class LocalAITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeOllama)
        cls.url = "http://127.0.0.1:%d" % cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        FakeOllama.requests = []
        FakeOllama.reject_think = False

    def test_list_models(self):
        self.assertEqual(local_ai.list_models(self.url), ["gemma4:12b", "qwen3.5:4b"])

    def test_translate_cleans_reply_caches_and_skips_thinking(self):
        tr = local_ai.OllamaTranslator("qwen3.5:4b", self.url)
        self.assertEqual(tr.translate(" hello "), "แปล:hello")
        self.assertEqual(tr.translate("hello"), "แปล:hello")
        self.assertEqual(len(FakeOllama.requests), 1)
        sent = FakeOllama.requests[0]
        self.assertIs(sent["think"], False)
        self.assertFalse(sent["stream"])
        self.assertEqual(sent["model"], "qwen3.5:4b")

    def test_model_without_thinking_option_is_retried_without_it(self):
        FakeOllama.reject_think = True
        tr = local_ai.OllamaTranslator("fake", self.url)
        self.assertEqual(tr.translate("hi"), "แปล:hi")
        self.assertEqual(tr.translate("yo"), "แปล:yo")
        self.assertEqual(["think" in r for r in FakeOllama.requests], [True, False, False])

    def test_missing_model_reports_ollama_error(self):
        tr = local_ai.OllamaTranslator("missing", self.url)
        with self.assertRaisesRegex(local_ai.LocalAIError, "not found"):
            tr.translate("hi")

    def test_unreachable_server_cools_down_and_mixed_text_keeps_original(self):
        tr = local_ai.OllamaTranslator("qwen3.5:4b", "http://127.0.0.1:%d" % free_port())
        with patch.object(local_ai, "_request", wraps=local_ai._request) as request:
            self.assertEqual(translate_mixed_text("Bob พูดว่า hello there", None, tr.translate),
                             "Bob พูดว่า hello there")
            with self.assertRaises(local_ai.LocalAIUnavailable):
                tr.translate("again")
        self.assertEqual(request.call_count, 1)

    def test_configure_resets_cache(self):
        tr = local_ai.OllamaTranslator("qwen3.5:4b", self.url)
        tr.translate("hi")
        tr.configure(model="gemma4:12b")
        tr.translate("hi")
        self.assertEqual([r["model"] for r in FakeOllama.requests], ["qwen3.5:4b", "gemma4:12b"])

    def test_normalize_url(self):
        self.assertEqual(local_ai.normalize_url(""), local_ai.DEFAULT_URL)
        self.assertEqual(local_ai.normalize_url("localhost:11434/"), "http://localhost:11434")
        with self.assertRaises(ValueError):
            local_ai.normalize_url("ftp://x")

    def test_clean_reply(self):
        self.assertEqual(local_ai.clean_reply("<think>x</think>\n สวัสดี "), "สวัสดี")
        self.assertEqual(local_ai.clean_reply("“สวัสดี”"), "สวัสดี")
        self.assertEqual(local_ai.clean_reply(""), "")

    def test_engine_uses_ollama_only_when_chosen(self):
        engine = ChatTTSEngine()
        engine.auto_translate = True
        engine.update_config({"translate_provider": "ollama", "ollama_model": "qwen3.5:4b",
                              "ollama_url": self.url})
        self.assertEqual(engine.translate_provider, "ollama")
        spoken = engine._process_message({"author": "Ann", "message": "nice stream"})
        self.assertEqual(spoken, "Ann พูดว่า แปล:nice stream")
        engine.update_config({"translate_provider": "google"})
        with patch.object(engine.translation_rate_limiter, "translate", return_value="แปลโดยกูเกิล") as google:
            spoken = engine._process_message({"author": "Ann", "message": "good game"})
        google.assert_called_once()
        self.assertEqual(spoken, "แปลโดยกูเกิล")
        self.assertEqual(len(FakeOllama.requests), 1)

    def test_engine_defaults_to_google(self):
        engine = ChatTTSEngine()
        self.assertEqual(engine.translate_provider, "google")
        engine.update_config({"translate_provider": "something else"})
        self.assertEqual(engine.translate_provider, "google")


@unittest.skipUnless(os.environ.get("STREAMER_SUITE_REAL_OLLAMA") == "1",
                     "set STREAMER_SUITE_REAL_OLLAMA=1 to test the real local Ollama")
class RealOllamaTests(unittest.TestCase):
    def test_real_model_translates_to_thai(self):
        models = local_ai.list_models()
        self.assertIn(local_ai.DEFAULT_MODEL, models)
        result = local_ai.OllamaTranslator().translate("hello everyone, nice stream today!")
        self.assertTrue(any("฀" <= ch <= "๿" for ch in result), result)


if __name__ == "__main__":
    unittest.main()
