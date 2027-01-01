import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject

from gui.i18n import THAI
from gui.qt import settings_search as search
from gui.qt.backend import PAGES


class IndexTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = search.build_index()
        cls.tabs = {page: search.tab_names(search._read(os.path.join(search.QML_DIR, source)))
                    for page, source in search.page_sources().items()}

    def test_every_page_has_tabs_with_translated_names(self):
        self.assertEqual(set(self.tabs), set(PAGES))
        for page, names in self.tabs.items():
            self.assertGreaterEqual(len(names), 2, page)
            self.assertEqual([name for name in names if name not in THAI], [], page)

    def test_every_tab_has_settings_and_none_is_out_of_range(self):
        for page, names in self.tabs.items():
            used = {entry["tab"] for entry in self.index if entry["page"] == page and entry["text"] not in names}
            self.assertLessEqual(max(used), len(names) - 1, page)
            empty = {names[tab] for tab in range(len(names)) if tab not in used}
            self.assertLessEqual(empty, {"Logs", "How it works"}, page)  # these only show text

    def test_known_places(self):
        place = {(entry["page"], entry["text"]): entry["tab_name"] for entry in self.index}
        for page, text, tab in (("chat", "Filter Profanity", "Translate & Filter"), ("chat", "Text size", "Chat on Screen"),
                                ("mobilemic", "USB Picture Buffer", "Phone Screen"), ("mobilemic", "Pairing Code", "Connection"),
                                ("optimizer", "Cleanup Schedule", "Cleanup"), ("optimizer", "CPU Stability Engine", "CPU Stability"),
                                ("optimizer", "Live Trim P-Core ceiling (MHz, 0 = Turbo)", "CPU Stability"),
                                ("assistant", "Make voice", "Text to Voice"), ("settings", "Windows Notifications", "General"),
                                ("settings", "Shutdown timer", "System TTS"), ("shortcuts", "Clear RAM now", "Keys for every system")):
            self.assertEqual(place.get((page, text)), tab, text)


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.app = QObject()
        self.app.tr, self.app.showPage = (lambda text: THAI.get(text, text)), mock.Mock()
        self.search = search.SettingsSearch(self.app)

    def test_thai_and_english_words(self):
        for words in ("filter profanity", "กรองคำ", "profanity บอท"):
            self.assertIn("Filter Profanity", [item["text"] for item in self.search.find(words)], words)
        self.assertEqual(self.search.find("  "), [])
        self.assertEqual(self.search.find("zzzz"), [])
        self.assertEqual(self.search.find("text size")[0]["text"], "Text size")
        self.assertLessEqual(len(self.search.find("a")), search.MAX_RESULTS)

    def test_a_page_that_is_not_loaded_yet_gets_its_tab_later(self):
        seen = []
        self.search.found.connect(lambda *args: seen.append(args))
        self.search.go("chat", 2, "Filter Profanity")
        self.app.showPage.assert_called_once_with("chat")
        self.assertEqual(seen, [("chat", "Filter Profanity")])
        self.assertEqual((self.search.takeTab("chat"), self.search.takeTab("chat")), (2, -1))


if __name__ == "__main__":
    unittest.main()
