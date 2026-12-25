import configparser
import os
import re
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication
except ImportError:
    raise unittest.SkipTest("PySide6 is not installed")

from core.system_tts import SYSTEMS, Switches
from gui.qt.backend import PAGES, translate
from gui.qt.tray_menu import PAGE_TITLES, TrayMenu

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class FakeBackend(QObject):
    dialogRequested = Signal(int, str, str, str)
    shortcutsChanged = Signal()

    def __init__(self):
        super().__init__()
        self.language = "en"
        self.ui_active = False
        self.app_settings = {}
        self.system_tts = Switches(configparser.ConfigParser())
        self.mobile_mic = mock.Mock()
        self.mobile_mic.is_mic_active.return_value = False
        self.showPage, self.requestExit = mock.Mock(), mock.Mock()
        share = mock.Mock(screen_active=False, sound_active=False)
        self.items = [{"id": "a1", "name": "Tom & Co"}]
        shortcuts = mock.Mock(stateChanged=self.shortcutsChanged)
        shortcuts.get = lambda key: self.items
        timer = mock.Mock()
        timer.get = lambda key: "Next shutdown: 23:30"
        self.controllers = {
            "dashboard": mock.Mock(chat=SimpleNamespace(running=False), optimizer=SimpleNamespace(running=True)),
            "mobilemic": mock.Mock(camera_active=False), "screenshare": share, "shortcuts": shortcuts,
            "reminders": mock.Mock(**{"get.return_value": ""}), "shutdowntimer": timer, "settings": mock.Mock(),
            "systemtts": mock.Mock(),
        }

    def tr(self, text):
        return translate(self.language, text)


class TrayMenuTests(unittest.TestCase):
    def setUp(self):
        self.qapp = QApplication.instance() or QApplication([])
        self.backend = FakeBackend()
        self.restore = mock.Mock()
        self.now = 100.0
        self.tray = TrayMenu(self.backend, self.restore, clock=lambda: self.now)

    def texts(self, menu=None):
        return [a.text() for a in (menu or self.tray.menu).actions() if not a.isSeparator()]

    def click(self, text, menu=None):
        next(a for a in (menu or self.tray.menu).actions() if a.text() == text).trigger()

    def test_starts_and_stops_every_system(self):
        share, mic = self.backend.controllers["screenshare"], self.backend.controllers["mobilemic"]
        self.assertIn("Stop Optimizer", self.texts(), "it is running")
        for text in ("Start Bot Live Chat", "Stop Optimizer", "Start Mobile Microphone", "Start Screen Share",
                     "Start Phone Sound", "Start Phone Webcam"):
            self.click(text)
        self.backend.controllers["dashboard"].toggleTts.assert_called_once()
        self.backend.controllers["dashboard"].toggleOptimizer.assert_called_once()
        self.backend.mobile_mic.toggle_mic.assert_called_once()
        share.start.assert_called_once()
        share.startSound.assert_called_once()
        mic.startCamera.assert_called_once()
        share.screen_active = True
        self.tray.refresh()
        self.click("Stop Screen Share")
        share.stop.assert_called_once()
        self.restore.assert_not_called()

    def test_system_tts_alerts_on_off(self):
        checked = lambda entries: [key for key, action in entries.items() if action.isChecked()]
        self.assertEqual((checked(self.tray._alerts), checked(self.tray._alerts_to_mic)), (list(SYSTEMS), []))
        self.tray._alerts["share"].trigger()
        self.tray._alerts_to_mic["mic"].trigger()
        self.assertEqual(self.backend.controllers["systemtts"].toggle.call_args_list,
                         [mock.call("share", False), mock.call("mic", True)])
        self.backend.system_tts.set(False, ["share"])
        self.backend.system_tts.set(True, ["mic"], to_mic=True)
        self.tray.refresh()
        self.assertEqual((checked(self.tray._alerts), checked(self.tray._alerts_to_mic)),
                         ([key for key in SYSTEMS if key != "share"], ["mic"]))

    def test_reminder_can_be_stopped_while_it_repeats(self):
        reminders = self.backend.controllers["reminders"]
        self.assertFalse(self.tray._reminder.isEnabled())
        reminders.get.return_value = "drink water"
        self.tray.refresh()
        self.click("Got it, stop reminding")
        reminders.acknowledge.assert_called_once()

    def test_shortcuts_and_pages(self):
        self.click("Tom && Co", self.tray._shortcuts)
        self.backend.controllers["shortcuts"].run.assert_called_once_with("a1")
        self.backend.items = []
        self.backend.shortcutsChanged.emit()
        self.assertEqual(self.texts(self.tray._shortcuts), ["No shortcuts yet"])
        self.click("Screen Share", self.tray._pages)
        self.backend.showPage.assert_called_once_with("screenshare")
        self.restore.assert_called_once()

    def test_opening_never_adds_or_removes_entries(self):
        """Removing entries of the native menu crashed the app (stack overflow)."""
        menus = (self.tray.menu, self.tray._pages, self.tray._shortcuts)
        before = [menu.actions() for menu in menus]
        self.backend.items = []
        self.tray.menu.aboutToShow.emit()
        self.assertEqual([menu.actions() for menu in menus], before)

    def test_app_does_not_use_native_menus(self):
        from gui.qt import app

        with mock.patch.dict(os.environ):
            os.environ.pop("QT_QPA_PLATFORM", None)
            self.assertEqual(app.platform_arguments(), ["-platform", "windows:menus=none"] if os.name == "nt" else [])

    def test_changed_shortcuts_get_a_new_menu(self):
        old, replaced = self.tray.menu, mock.Mock()
        self.tray.menuReplaced.connect(replaced)
        self.backend.shortcutsChanged.emit()
        self.assertIs(self.tray.menu, old, "same shortcuts, same menu")
        self.backend.items = [{"id": "b2", "name": "OBS"}]
        self.backend.shortcutsChanged.emit()
        replaced.assert_called_once()
        self.assertIsNot(self.tray.menu, old)
        self.assertEqual(self.texts(self.tray._shortcuts), ["OBS"])
        self.click("Start Bot Live Chat")
        self.backend.controllers["dashboard"].toggleTts.assert_called_once()

    def test_question_opens_the_hidden_window(self):
        self.backend.dialogRequested.emit(1, "question", "", "")
        self.restore.assert_not_called()
        self.click("Stop Optimizer")
        self.backend.dialogRequested.emit(2, "question", "", "")
        self.restore.assert_called_once()
        self.now += 60
        self.backend.dialogRequested.emit(3, "question", "", "")
        self.restore.assert_called_once()

    def test_thai_has_no_english_left_over(self):
        self.backend.language = "th"
        self.tray.refresh()
        words = {w for text in self.texts() + self.texts(self.tray._pages) for w in re.findall(r"[A-Za-z][A-Za-z-]+", text)}
        self.assertEqual(words - {"Streamer", "Suite", "System", "TTS", "USB", "Wi-Fi", "AI", "Windows",
                                  "Next", "shutdown"}, set())

    def test_pages_match_the_sidebar(self):
        self.assertEqual([page for page, _title in PAGE_TITLES], list(PAGES))
        with open(os.path.join(ROOT, "gui", "qt", "qml", "Main.qml"), encoding="utf-8") as file:
            self.assertEqual(list(PAGE_TITLES), re.findall(r'\{ page: "(\w+)", title: "([^"]+)"', file.read()))


if __name__ == "__main__":
    unittest.main()
