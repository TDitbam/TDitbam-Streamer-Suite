import configparser
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from core.chat_filter import parse_filter, save_filter
from core.tts_engine import ChatTTSEngine
from gui.qt.services import ChatService


class ChatFilterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for module in ("core.chat_filter", "core.tts_engine"):
            mock = patch(module + ".get_app_dir", return_value=temp.name)
            mock.start()
            self.addCleanup(mock.stop)

    def service(self):
        app = Mock(config=configparser.ConfigParser(), engine=ChatTTSEngine())
        return ChatService(app, lambda: None)

    def test_mixed_separators_and_empty_items(self):
        self.assertEqual(parse_filter(" A,  ,b\r\nคำแรก\rคำสอง,a,\n"), ["a", "b", "คำแรก", "คำสอง"])

    def test_legacy_reload_while_running_and_intentional_clear(self):
        old = self.root / "resources" / "bad_words.txt"
        old.parent.mkdir()
        old.write_text("old", encoding="utf-8-sig")
        svc = self.service()
        self.assertEqual(svc.filter_text, "old")
        self.assertEqual(svc.engine.profanity_list, ["old"])
        svc.engine.is_running = True
        svc.values["profanity_enabled"] = "True"
        svc.filter_text = "คำแรก, SECOND\nคำสาม"
        self.assertTrue(svc.save())
        self.assertEqual(self.service().filter_text, svc.filter_text)
        with self.assertLogs("ChatTTS", level="WARNING") as logs:
            for text in ("ลองคำแรก", "Second", "คำสาม"):
                self.assertIsNone(svc.engine._process_message(dict(author="tester", message=text)))
        self.assertEqual(sum("blocked by profanity" in line for line in logs.output), 3)
        self.assertIsNotNone(svc.engine._process_message(dict(author="tester", message="hello")))
        svc.filter_text = ""
        svc.save()
        self.assertEqual(self.service().engine.profanity_list, [])
        self.assertEqual(old.read_text(encoding="utf-8-sig"), "old")

    def test_failed_replace_preserves_list_and_blocks_start(self):
        save_filter("existing")
        svc = self.service()
        svc.filter_text = "replacement"
        with patch("core.chat_filter.os.replace", side_effect=PermissionError("locked")):
            svc.toggle()
        svc.app.inform.assert_called_once()
        self.assertFalse(svc.running)
        self.assertEqual(self.service().filter_text, "existing")

    def test_unreadable_list_is_not_overwritten_on_start(self):
        path = self.root / "bad_words.txt"
        path.write_bytes(b"\xff")
        svc = self.service()
        svc.toggle()
        self.assertFalse(svc.running)
        self.assertEqual(path.read_bytes(), b"\xff")
