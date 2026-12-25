import os
import configparser
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from gui.qt import ai_tools
    from gui.qt.ai_tools import FEATURES, TOOLS, AppTools, Confirm, ToolError
except ImportError:
    ai_tools = None

from core.system_tts import Switches
from core import reminders, shutdown_schedule as sched

NOW = datetime(2026, 12, 25, 14, 20, 30)


class Page:
    """Stands for a TimeListController."""

    def __init__(self):
        self._saved, self.full = (), ""

    def get(self, key, default=None):
        return [self._row(entry) for entry in self._saved] if key == "items" else default

    def _row(self, entry):
        return {"time": entry.time, "repeat": entry.mode, "enabled": entry.enabled, "text": getattr(entry, "text", "")}

    def cannot_append(self, _entry):
        return self.full

    def append(self, entry):
        self._saved += (entry,)

    def remove(self, index):
        self._saved = self._saved[:index] + self._saved[index + 1:]

    def all_off(self):
        self._saved = ()
        return True


@unittest.skipIf(ai_tools is None, "PySide6 is not installed")
class AppToolsTests(unittest.TestCase):
    def setUp(self):
        self.reminders, self.shutdown = Page(), Page()
        dashboard = mock.Mock(chat=SimpleNamespace(running=False), optimizer=SimpleNamespace(running=True))
        self.shortcuts = mock.Mock()
        self.shortcuts.get.return_value = [{"id": "a1", "name": "OBS"}]
        self.pages = {"dashboard": dashboard, "mobilemic": mock.Mock(camera_active=False), "settings": mock.Mock(),
                      "screenshare": mock.Mock(screen_active=False, sound_active=False), "chat": mock.Mock(),
                      "reminders": self.reminders, "shutdowntimer": self.shutdown, "ramcleanup": mock.Mock(), "systemtts": mock.Mock(),
                      "shortcuts": self.shortcuts, "optimizer": mock.Mock()}
        self.app = mock.Mock(controllers=self.pages, app_settings={"ram_cleanup": False})
        self.app.tr = lambda text: text
        self.app.mobile_mic.is_mic_active.return_value = False
        self.app.system_tts = Switches(configparser.ConfigParser())
        self.tools = AppTools(self.app)

    def test_every_tool_is_implemented_and_everything_but_the_status_asks(self):
        self.reminders._saved = (reminders.Reminder(True, text="a"),)
        self.shutdown._saved = (sched.ShutdownSchedule(True),)
        self.reminders.get = lambda key, default=None: "a" if key == "ringing" else None
        arguments = {"set_feature": {"feature": "bot_live_chat", "on": True}, "start_phone_microphone": {"connection": "usb"},
                     "open_page": {"page": "chat"}, "add_reminder": {"text": "x", "time": "10:00"}, "remove_reminder": {"number": 1},
                     "add_shutdown_time": {"time": "10:00"}, "run_shortcut": {"name": "obs"}, "say_into_microphone": {"text": "hi"},
                     "set_system_tts": {"system": "all", "on": False}}
        for tool in TOOLS:
            name = tool["function"]["name"]
            result = self.tools.run(name, arguments.get(name, {}))
            if name == "get_status":
                self.assertIsNone(result[0])
                continue
            self.assertIsInstance(result, Confirm, name)
            self.assertTrue(result.action and result.warning, name)
        for page in (self.pages["dashboard"].toggleTts, self.app.showPage, self.shortcuts.run, self.pages["chat"].speakToMic,
                     self.pages["ramcleanup"].clearNow, self.pages["optimizer"].runCleanup, self.app.mobile_mic.connect_usb_and_start):
            page.assert_not_called()
        self.assertEqual((len(self.reminders._saved), len(self.shutdown._saved)), (1, 1))

    def test_features(self):
        self.assertEqual(set(self.tools._switches()), set(FEATURES))
        self.tools.run("set_feature", {"feature": "bot_live_chat", "on": "true"}).run()
        self.pages["dashboard"].toggleTts.assert_called_once()
        self.assertIsNone(self.tools.run("set_feature", {"feature": "optimizer", "on": True})[0], "it runs already")
        stop = self.tools.run("set_feature", {"feature": "optimizer", "on": False})
        self.pages["dashboard"].optimizer.running = False
        stop.run()
        self.pages["dashboard"].toggleOptimizer.assert_not_called()  # stopped meanwhile: must not start it
        for wrong in ({}, {"feature": "x", "on": True}, {"feature": "optimizer"}, {"feature": "optimizer", "on": "maybe"}):
            with self.assertRaises(ToolError):
                self.tools.run("set_feature", wrong)

    def test_system_tts_of_one_system(self):
        page = self.pages["systemtts"]
        question = self.tools.run("set_system_tts", {"system": "share", "on": "false"})
        self.assertEqual(question.action, "Turn System TTS alerts off: Screen Share")
        question.run()
        page.setOn.assert_called_once_with("share", False)
        self.tools.run("set_system_tts", {"system": "mic", "on": True, "where": "microphone"}).run()
        page.setMic.assert_called_once_with("mic", True)
        self.tools.run("set_system_tts", {"system": "all", "on": False}).run()
        page.setAll.assert_called_once_with(False)
        self.assertIsNone(self.tools.run("set_system_tts", {"system": "all", "on": True})[0], "all are on already")
        for wrong in ({}, {"system": "x", "on": True}, {"system": "mic"}, {"system": "mic", "on": True, "where": "x"}):
            with self.assertRaises(ToolError):
                self.tools.run("set_system_tts", wrong)

    def test_times(self):
        when = lambda **arguments: AppTools._when(arguments, NOW)
        self.assertEqual(when(time="15:00"), {"mode": "once", "time": "15:00", "date": "2026-12-25"})
        self.assertEqual(when(time="02:00")["date"], "2026-12-26")
        self.assertEqual(when(time="14:20")["date"], "2026-12-26")
        self.assertEqual(when(time="02:00", date="2026-12-25")["date"], "2026-12-26", "tonight at two")
        self.assertEqual(when(in_minutes="30"), {"mode": "once", "time": "14:51", "date": "2026-12-25"})
        self.assertEqual(when(time="9:00", repeat="weekly", days=["wed", "mon", "x"]),
                         {"mode": "weekly", "time": "09:00", "days": ("mon", "wed")})
        self.assertEqual(when(time="9:00", repeat="daily", date="2020-01-01"), {"mode": "daily", "time": "09:00"})
        for wrong in ({}, {"time": "25:00"}, {"time": "09:00", "date": "2026-12-24"}, {"time": "09:00", "date": "soon"},
                      {"time": "09:00", "repeat": "weekly"}, {"time": "09:00", "repeat": "yearly"},
                      {"in_minutes": "soon"}, {"in_minutes": -5}):
            with self.assertRaises(ToolError, msg=wrong):
                when(**wrong)

    def test_reminders(self):
        self.tools.run("add_reminder", {"text": " drink  water ", "time": "10:00", "repeat": "daily",
                                        "again_every_minutes": 7, "for_minutes": 100}).run()
        entry = self.reminders._saved[0]
        self.assertEqual((entry.text, entry.every, entry.duration, entry.enabled), ("drink water", 5, 60, True))
        self.tools.run("add_reminder", {"text": "b", "time": "10:00", "again_every_minutes": 60, "for_minutes": 5}).run()
        self.assertEqual((self.reminders._saved[1].every, self.reminders._saved[1].duration), (60, 60))
        self.tools.run("remove_reminder", {"number": 1}).run()
        self.assertEqual([entry.text for entry in self.reminders._saved], ["b"])
        for number in (0, 2, None):
            with self.assertRaises(ToolError):
                self.tools.run("remove_reminder", {"number": number})
        self.reminders.full = "The list is full (20)."
        with self.assertRaises(ToolError):
            self.tools.run("add_reminder", {"text": "c", "time": "10:00"})

    def test_thai_clock_times_are_worked_out_for_the_model(self):
        self.assertEqual(ai_tools.with_clock_times("เตือนกินยา 2 ทุ่ม"), "เตือนกินยา 2 ทุ่ม\n[Clock times: 2 ทุ่ม = 20:00]")
        self.assertEqual(ai_tools.with_clock_times("hello"), "hello")

    def test_unknown_requests(self):
        for name, arguments in (("format_disk", {}), ("run", {}), ("page", {}), ("open_page", "chat"),
                                ("open_page", {"page": "x"}), ("run_shortcut", {"name": "nope"}), ("add_reminder", {"time": "10:00"})):
            with self.assertRaises(ToolError):
                self.tools.run(name, arguments)

    def test_texts_have_a_translation(self):
        from gui.i18n import THAI

        texts = {text for pair in FEATURES.values() for action in pair for text in action}
        self.assertEqual(texts - set(THAI), set())


if __name__ == "__main__":
    unittest.main()
