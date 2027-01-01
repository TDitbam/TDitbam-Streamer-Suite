import configparser
import os
import queue
import re
import threading
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication

from core.chat_feed import ChatTap
from core.tts_engine import ChatTTSEngine
from gui.i18n import THAI
from gui.qt.controllers.chat_overlay import SECTION, ChatOverlayController, row_html

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TapTest(unittest.TestCase):
    def test_reports_even_when_the_voice_queue_is_full(self):
        seen, stop, target = [], threading.Event(), queue.Queue(maxsize=1)
        tap = ChatTap(target, "twitch", stop, lambda *args: seen.append(args))
        tap.put_nowait({"message": "a"})
        with self.assertRaises(queue.Full):
            tap.put_nowait({"message": "b"})
        self.assertEqual(seen, [("twitch", {"message": "a"}), ("twitch", {"message": "b"})])

    def test_a_collector_that_wakes_after_stop_shows_nothing(self):
        seen, stop = [], threading.Event()
        stop.set()
        ChatTap(queue.Queue(), "youtube", stop, lambda *args: seen.append(args)).put_nowait({"message": "late"})
        self.assertEqual(seen, [])


class EngineReportTest(unittest.TestCase):
    def setUp(self):
        with mock.patch.object(ChatTTSEngine, "_ensure_directories"), mock.patch.object(ChatTTSEngine, "_load_profanity_list"):
            self.engine = ChatTTSEngine()
        self.seen = []
        self.engine.on_chat = lambda *args: self.seen.append(args)

    def test_bad_words_stay_off_the_screen_when_the_filter_is_on(self):
        self.engine.profanity_list = ["badword"]
        self.engine._report_chat("youtube", {"author": "A", "message": "BadWord here"})
        self.assertEqual(len(self.seen), 1, "the filter is off")
        self.engine.profanity_enabled = True
        self.engine._report_chat("youtube", {"author": "A", "message": "BadWord here"})
        self.engine._report_chat("youtube", {"author": "A", "message": "hi"})
        self.assertEqual(self.seen[1:], [("youtube", "A", "hi")])

    def test_a_failing_listener_does_not_stop_the_chat(self):
        self.engine.on_chat = mock.Mock(side_effect=RuntimeError("x"))
        self.engine._report_chat("youtube", {"author": "A", "message": "hi"})
        self.engine.on_chat.assert_called_once()

    def test_every_platform_reports_through_its_own_tap(self):
        names = {}
        def collector(_name, tap, _running):
            names[tap.platform] = tap
        conf = {"yt_enabled": "True", "yt_id": "x", "tw_enabled": "True", "tw_channel": "x",
                "tk_enabled": "True", "tk_username": "x"}
        with mock.patch.multiple("core.tts_engine", youtube_collector=collector, twitch_collector=collector,
                                 tiktok_collector=collector), \
                mock.patch.multiple(self.engine, _init_mixer=mock.DEFAULT, _cleanup_temp_files=mock.DEFAULT,
                                    _load_profanity_list=mock.DEFAULT, player_loop=mock.DEFAULT):
            self.engine.start(conf)
            for thread in self.engine.threads[2:]:
                thread.join(2)
            self.engine.stop()
        self.assertEqual(set(names), {"youtube", "twitch", "tiktok"})


class ControllerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])

    def make(self, **saved):
        app = QObject()
        app.write_config = mock.Mock()
        app.config = configparser.ConfigParser(interpolation=None)
        app.config[SECTION] = {key: str(value) for key, value in saved.items()}
        app.call_in_ui = lambda callback: callback()
        self.now = 100.0
        self.app, self.service = app, mock.Mock()
        return ChatOverlayController(app, self.service, clock=lambda: self.now)

    def test_off_by_default_and_then_nothing_is_kept(self):
        overlay = self.make()
        self.assertFalse(overlay.get("enabled"))
        self.service.engine.on_chat("youtube", "A", "hi")
        self.assertEqual(overlay.get("rows"), [])

    def test_newest_rows_stay_and_old_ones_leave(self):
        overlay = self.make(enabled=True, max_rows=2, seconds=10)
        for number in range(3):
            self.service.engine.on_chat("youtube", "A", f"m{number}")
            self.now += 4
        self.assertEqual([row[-2:] for row in overlay.get("rows")], ["m1", "m2"])
        self.now = 115.0  # m1 came at 104, m2 at 108
        overlay._publish_rows()
        self.assertEqual([row[-2:] for row in overlay.get("rows")], ["m2"])
        overlay.set("seconds", 0)
        overlay.add("youtube", "A", "m3")
        self.now += 9999
        overlay._publish_rows()
        self.assertEqual([row[-2:] for row in overlay.get("rows")], ["m3"])

    def test_viewer_text_is_never_markup(self):
        row = row_html("twitch", "<b>x</b>", "<img src='http://a/b.png'> & hi")
        self.assertNotIn("<img", row)
        self.assertNotIn("<b>x", row)
        self.assertIn("&lt;img", row)

    def test_settings_are_saved_within_limits(self):
        overlay = self.make()
        overlay.set("font_size", 999)
        overlay.set("opacity", "nonsense")
        overlay.set("x", 5)
        overlay.toggle()
        self.assertEqual(dict(self.app.config[SECTION]), {"font_size": "40", "opacity": "45", "enabled": "True"})
        overlay.toggle()
        self.assertEqual(self.app.config[SECTION]["enabled"], "False")
        self.assertEqual(self.make(font_size="nan", seconds="inf").get("font_size"), 18)

    def test_a_place_outside_every_screen_is_not_used(self):
        overlay = self.make(x=99999, y=0, width=400, height=300)
        self.assertEqual(overlay._saved_place(), overlay._default_place())
        overlay = self.make(x=10, y=20, width=400, height=300)
        self.assertEqual(overlay._saved_place().getRect(), (10, 20, 400, 300))

    def test_moving_needs_the_overlay_on(self):
        overlay = self.make()
        overlay.setMoving(True)
        self.assertFalse(overlay.get("moving"))
        overlay.setEnabled(True)
        overlay.setMoving(True)
        self.assertTrue(overlay.get("moving"))
        overlay.setEnabled(False)
        self.assertFalse(overlay.get("moving"))

    def test_every_tab_of_the_chat_page_has_a_page_and_a_translation(self):
        with open(os.path.join(ROOT, "gui", "qt", "qml", "pages", "ChatPage.qml"), encoding="utf-8") as file:
            text = file.read()
        tabs = re.findall(r'"([^"]+)"', re.search(r"tabs: \[(.+)\]", text).group(1))
        self.assertEqual(len(tabs), text.count("ScrollPage {"))
        self.assertEqual([tab for tab in tabs if tab not in THAI], [])

    def test_every_text_has_a_thai_translation(self):
        folder = os.path.join(ROOT, "gui", "qt", "qml")
        with open(os.path.join(folder, "pages", "ChatPage.qml"), encoding="utf-8") as file:
            text = file.read().split('title: "Chat on Game Screen"')[1].split('// Chat on Screen')[0]
        with open(os.path.join(folder, "ChatOverlay.qml"), encoding="utf-8") as file:
            text += file.read()
        asked = set(re.findall(r'(?:tr\(|label: |subtitle: |\[)"([^"\n]+)"', text)) | {"Chat on Game Screen", "Done moving", "Move / resize"}
        self.assertGreater(len(asked), 8)
        self.assertEqual([item for item in asked if item not in THAI], [])


if __name__ == "__main__":
    unittest.main()
