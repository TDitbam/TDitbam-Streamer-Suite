import unittest
from types import SimpleNamespace

from core.chat_emoji import strip_emoji, strip_tiktok_emoji, youtube_text


class ChatEmojiTests(unittest.TestCase):
    def test_removes_emoji(self):
        for text, expected in (
            (":face-red-heart-shape::face-red-heart-shape:", ""),
            ("555:face-red-heart-shape::smile:", "555"),
            ("สวัสดี:smile:ครับ", "สวัสดี ครับ"),
            (":หัวใจ: ไป :+1: กัน", "ไป กัน"),
            ("เก่งมาก😂😂👍🏽", "เก่งมาก"),
            ("รัก❤️ 👨‍👩‍👧 🇹🇭 1️⃣ ✨", "รัก"),
        ):
            with self.subTest(text=text):
                self.assertEqual(expected, strip_emoji(text))

    def test_keeps_text(self):
        for text in ("12:30:45", "เจอกัน 12:30:45 นะ", "https://example.com:80/a", "a:b:c",
                     "ราคา 50% + 20 = 70 #1 *", "น้ำใจ ผู้ใหญ่ กี่โมง", "score 3:2", "こんにちは 你好"):
            with self.subTest(text=text):
                self.assertEqual(text, strip_emoji(text))

    def test_tiktok_names(self):
        self.assertEqual("ฮา", strip_emoji(strip_tiktok_emoji("ฮา[laughwithtears][heart]")))
        self.assertEqual("[1] ก", strip_emoji(strip_tiktok_emoji("[1] ก")))
        self.assertEqual("", strip_tiktok_emoji(None))

    def test_youtube_uses_only_typed_parts(self):
        item = SimpleNamespace(message="ดีabc:x y:", messageEx=["ดี", {"txt": ":x y:"}, "จัง"])
        self.assertEqual("ดี จัง", youtube_text(item))
        self.assertEqual("ดี", youtube_text(SimpleNamespace(message="ดี")))


if __name__ == "__main__":
    unittest.main()
