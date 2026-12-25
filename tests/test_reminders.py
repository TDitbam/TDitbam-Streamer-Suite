import logging
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

from core import reminders
from core.mobile_mic import voice_alerts
from core.reminders import Reminder, ReminderBook, ReminderClock

NOON = datetime(2026, 12, 25, 12)  # a Friday
MIN = timedelta(minutes=1)


class ReminderTests(unittest.TestCase):
    def test_round_trip_and_damaged_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "reminders.json")
            self.assertEqual(reminders.load(path), ReminderBook())
            book = ReminderBook((Reminder(True, "weekly", "08:30", ("mon",), text="ดื่มน้ำ", every=5, duration=60),
                                 Reminder(False, "once", "09:00", date="2027-01-02", text="Call")), False, True)
            reminders.save(book, path)
            self.assertEqual(reminders.load(path), book)
            for text in ("{", "[]", '{"items": 3}', '{"items": [1, {"time": "10:00"}, {"text": "  "}]}'):
                with open(path, "w") as file:
                    file.write(text)
                self.assertEqual(reminders.load(path).items, (), text)
            with open(path, "w") as file:
                file.write('{"items": [' + ",".join(['{"text": "a", "every": 7, "duration": "x"}'] * 25) + "]}")
            items = reminders.load(path).items
            self.assertEqual((len(items), items[0].every, items[0].duration), (20, 0, 30))

    def fired(self, item, start, minutes, clock=None, step=timedelta(seconds=20)):
        """Minutes after noon at which it is said."""
        clock, now, result = clock or ReminderClock(start), start, []
        while now < start + minutes * MIN:
            now += step
            result += [int((now - NOON) / MIN) for _ in clock.due((item,), now)]
        return result

    def test_said_once(self):
        self.assertEqual(self.fired(Reminder(time="12:00", text="a"), NOON - 2 * MIN, 300), [0])
        self.assertEqual(self.fired(Reminder(False, time="12:00", text="a"), NOON - 2 * MIN, 10), [])
        self.assertEqual(self.fired(Reminder(mode="once", date="2026-12-25", time="12:00", text="a"), NOON - MIN, 10), [0])

    def test_repeats_for_the_duration(self):
        item = Reminder(time="12:00", text="a", every=10, duration=30)
        self.assertEqual(self.fired(item, NOON - 2 * MIN, 120), [0, 10, 20, 30])
        self.assertEqual(self.fired(item, NOON + 12 * MIN, 60), [20, 30], "Streamer Suite was opened in between")
        late = Reminder(time="23:50", text="a", every=10, duration=30)
        self.assertEqual(self.fired(late, NOON + 700 * MIN, 60), [710, 720, 730, 740], "over midnight")
        once = Reminder(mode="once", date="2026-12-25", time="12:00", text="a", every=5, duration=15)
        self.assertEqual(self.fired(once, NOON - MIN, 60), [0, 5, 10, 15], "also after its date has passed")

    def test_repeats_for_a_whole_day(self):
        item = Reminder(time="12:00", text="a", every=120, duration=1440)
        step = timedelta(minutes=1)
        self.assertEqual(self.fired(item, NOON - MIN, 2 * 1440, step=step), list(range(0, 2 * 1440 - 1, 120)),
                         "every day: the next one takes over, nothing is said twice")
        clock = ReminderClock(NOON - MIN)
        clock.acknowledge(NOON + 5 * MIN)
        self.assertEqual(self.fired(item, NOON + 5 * MIN, 1500, clock, step), [1440], "quiet until tomorrow")
        once = Reminder(mode="once", date="2026-12-25", time="12:00", text="a", every=60, duration=720)
        self.assertEqual(self.fired(once, NOON - MIN, 1440, step=step), list(range(0, 721, 60)))

    def test_acknowledge(self):
        item, clock = Reminder(time="12:00", text="a", every=5, duration=60), ReminderClock(NOON - MIN)
        self.assertEqual(clock.due((item,), NOON), [item])
        self.assertEqual(clock.repeating((item,), NOON), [item])
        clock.acknowledge(NOON + MIN)
        self.assertEqual(clock.repeating((item,), NOON + 2 * MIN), [])
        self.assertEqual(self.fired(item, NOON + 2 * MIN, 100, clock), [])
        self.assertEqual(clock.due((item,), NOON + timedelta(days=1)), [item], "tomorrow as usual")

    def test_new_reminder_does_not_join_an_earlier_time(self):
        item, clock = Reminder(time="12:00", text="a", every=5, duration=60), ReminderClock(NOON + 9 * MIN)
        clock.ignore_until(item, NOON + 9 * MIN)
        self.assertEqual(self.fired(item, NOON + 9 * MIN, 60, clock), [])

    def test_sleep_and_clock_changes(self):
        item = Reminder(time="12:00", text="a")
        self.assertEqual(ReminderClock(NOON - 60 * MIN).due((item,), NOON + 4 * MIN), [item])
        self.assertEqual(ReminderClock(NOON - 60 * MIN).due((item,), NOON + 6 * MIN), [], "too late")
        clock = ReminderClock(NOON + MIN)
        self.assertEqual(clock.due((item,), NOON - 60 * MIN), [], "set back")
        self.assertEqual(clock.due((item,), NOON), [item])

    def test_end_of_repeating(self):
        item, clock = Reminder(time="12:00", text="a", every=10, duration=30), ReminderClock(NOON - MIN)
        self.assertTrue(clock.repeating((item,), NOON + 29 * MIN))
        self.assertFalse(clock.repeating((item,), NOON + 30 * MIN), "that was the last one")


class VoiceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.on, self.made, self.played = folder.name, True, [], []

        def synth(text, language, path):
            self.made.append((text, language))
            open(path, "wb").close()

        self.voice = voice_alerts.VoiceAlerts(folder.name, enabled=lambda _text: self.on, synth=synth,
                                              play=lambda path, _stop: self.played.append(path))

    def test_text_language_and_cache(self):
        self.voice.prepare("ดื่มน้ำ OBS")
        self.voice.prepare("drink water")
        self.voice.speak_now("drink water")
        self.assertEqual(self.made, [("ดื่มน้ำ OBS", "th"), ("drink water", "en")])
        self.voice.prepare("mic_started")
        self.voice.forget_texts(["drink water"])
        self.assertEqual(sorted(name.split("-")[0] for name in os.listdir(self.folder)), ["mic_started", "reminder"])

    def test_switch_and_test_button(self):
        self.voice._ensure_thread = lambda: None
        self.on = False
        self.assertFalse(self.voice.say_text("a"))
        self.assertTrue(self.voice.say_text("a", force=True))
        self.on = True
        self.assertTrue(self.voice.say_text("a"))
        self.assertTrue(self.voice.say_text("a"), "a repeat is not dropped")


class ControllerTests(unittest.TestCase):
    def setUp(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtCore import QObject
            from PySide6.QtWidgets import QApplication
            from gui.qt.controllers import reminders as module
        except ImportError:
            self.skipTest("PySide6 is not installed")
        ControllerTests.qapp = QApplication.instance() or QApplication([])
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path, self.module = os.path.join(folder.name, "reminders.json"), module

        class Host(QObject):
            language_code = "en"

            def tr(self, text):
                return text

            def run_task(self, work, done=None, error=None):
                try:
                    work()
                except OSError as problem:
                    error(problem)

        self.host = Host()
        self.host.notify_windows, self.host.inform = mock.Mock(), mock.Mock()
        self.voice = mock.Mock()
        self.page = self.make()

    def make(self):
        page = self.module.RemindersController(self.host, self.path, self.voice)
        page._timer.stop()
        return page

    def add(self, text="water", **values):
        self.page.add()
        self.page.set("text", text)
        for key, value in values.items():
            self.page.set(key, value)
        self.page.save()

    def test_add_edit_and_limit(self):
        self.page.add()
        self.page.save()
        self.assertEqual(self.page.get("message"), "Write what to remind you about.")
        self.page.cancelEdit()
        self.add("  drink   water ", hour="09", minute="05", every="10", duration="15")
        self.assertEqual(self.page._saved, (Reminder(time="09:05", text="drink water", every=10, duration=15),))
        self.assertIn("Again every 10 min for 15 min", self.page.get("items")[0]["repeat"])
        self.voice.prepare.assert_called_with("drink water")
        self.assertEqual(self.make().get("items")[0]["text"], "drink water")
        for number in range(25):
            self.add(str(number))
        self.assertEqual(len(self.page._saved), 20)
        self.assertFalse(self.page.get("can_add"))

    def test_duration_always_covers_a_repeat(self):
        self.page.add()
        self.page.set("every", "60")
        self.assertEqual(self.page.get("duration"), "60")
        self.page.set("duration", "15")
        self.assertEqual(self.page.get("every"), "15")
        self.page.set("every", "7")
        self.assertEqual(self.page.get("every"), "15", "not a choice")

    def test_says_and_acknowledges(self):
        self.add(every="5")
        self.page._clock = mock.Mock()
        self.page._clock.due.return_value = self.page._clock.repeating.return_value = list(self.page._saved)
        self.page._tick()
        self.voice.say_text.assert_called_once_with("water")
        self.host.notify_windows.assert_called_once_with("Reminders", "water")
        self.assertEqual(self.page.get("ringing"), "water")
        self.page.acknowledge()
        self.page._clock.acknowledge.assert_called_once()
        self.assertEqual(self.page.get("ringing"), "")

    def test_own_switches(self):
        self.page = self.module.RemindersController(self.host, self.path)
        self.page._timer.stop()
        self.assertTrue(self.page.voice._enabled("a"))
        self.assertFalse(self.page.voice._to_mic("a"))
        self.page.setVoice("speak", False)
        with mock.patch.object(self.module.cable_output, "find_cable", return_value=None):
            self.page.setVoice("to_mic", True)
        self.host.inform.assert_called_once()
        self.assertEqual((self.page.voice._enabled("a"), self.page.voice._to_mic("a")), (False, True))
        self.assertEqual(reminders.load(self.path), ReminderBook((), False, True))

    def test_offline_and_unwritable(self):
        self.voice.prepare.side_effect = OSError("offline")
        with self.assertLogs(self.page.logger, logging.WARNING):
            self.add()
        self.assertEqual((len(self.page._saved), self.page.get("message_style")), (1, "warning"))
        with mock.patch.object(self.module.reminders, "save", side_effect=OSError("full")), self.assertLogs(self.page.logger):
            self.add("second")
        self.assertEqual((len(self.page._saved), self.page.get("editing")), (1, True))

    def test_every_text_has_a_translation(self):
        from gui.i18n import THAI

        asked = set()
        self.host.tr = lambda text: asked.add(text) or text
        for number in reminders.EVERY:
            self.page._every_text(number)
        for number in reminders.LASTS:
            self.page._lasts_text(number)
        self.add(every="5", mode="weekly")
        self.page.setDay("mon", True)
        self.page.save()
        self.assertEqual({text for text in asked if text} - set(THAI), set())


if __name__ == "__main__":
    unittest.main()
