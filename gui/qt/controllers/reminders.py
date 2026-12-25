"""Reminders page: up to 20 texts, spoken by System TTS at their time.

Their voice has its own switches, so the System TTS switches of the
other systems (page header, Dashboard, shortcut, tray) never silences a reminder.
"""

import os
from dataclasses import replace

from PySide6.QtCore import QTimer, Slot

from core import cable_output, reminders
from core.app_logger import get_app_dir
from core.mobile_mic.voice_alerts import VoiceAlerts

from ..base import as_bool, plain
from .time_list import TimeListController

TICK_MS = 1000


def _span(minutes):
    if minutes < 60:
        return f"{minutes} min"
    return "1 hour" if minutes == 60 else f"{minutes // 60} hours"


class RemindersController(TimeListController):
    NEXT_TEXT = "Next reminder:"
    NONE_TEXT = "No reminder is on."

    def __init__(self, app, path=None, voice=None):
        self._path = path
        self._book = reminders.load(path)
        super().__init__(app)
        self.update_state(ringing="")
        self.voice = voice or VoiceAlerts(
            os.path.join(get_app_dir(), "voice_alerts"), enabled=lambda _text: self._book.speak,
            log=lambda level, message: getattr(self.logger, level)(message), to_mic=lambda _text: self._book.to_mic)
        self._clock = reminders.ReminderClock()
        self._ringing = []
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(TICK_MS)

    def shutdown(self):
        self._timer.stop()
        self.voice.shutdown()

    def _read(self):
        return self._book.items

    def _new(self):
        return reminders.Reminder(time="12:00")

    def _problem(self, draft):
        return super()._problem(draft) if draft.text.strip() else "Write what to remind you about."

    def _row(self, reminder):
        row = {**super()._row(reminder), "text": reminder.text}
        if reminder.every:
            row["repeat"] += f" · {self._every_text(reminder.every)} {self._lasts_text(reminder.duration)}"
        return row

    def _every_text(self, minutes):
        return self.app.tr(f"Again every {_span(minutes)}" if minutes else "Say it once")

    def _lasts_text(self, minutes):
        return self.app.tr(f"for {_span(minutes)}")

    def _publish(self):
        super()._publish()
        self.update_state(speak=self._book.speak, to_mic=self._book.to_mic,
                          text=self._draft.text if self._draft is not None else "",
                          every=str(self._draft.every) if self._draft is not None else "0",
                          duration=str(self._draft.duration) if self._draft is not None else "",
                          every_items=[{"key": str(n), "label": self._every_text(n)} for n in reminders.EVERY],
                          duration_items=[{"key": str(n), "label": self._lasts_text(n)} for n in reminders.LASTS])

    # ------------------------------------------------------------ time
    def _tick(self):
        due = self._clock.due(self._saved)
        for reminder in due:
            self.logger.info(f"Reminder: {reminder.time}")
            self.voice.say_text(reminder.text)
            self.app.notify_windows(self.app.tr("Reminders"), reminder.text)
        if due:
            self._publish()
        ringing = self._clock.repeating(self._saved)
        if ringing != self._ringing:
            self._ringing = ringing
            self.update_state(ringing=" · ".join(item.text for item in ringing))

    @Slot()
    def acknowledge(self):
        """"Got it": what repeats now stays quiet until its next time."""
        self._clock.acknowledge()
        self._ringing = []
        self.update_state(ringing="")

    # ---------------------------------------------------------- changes
    @Slot(str, "QVariant")
    def set(self, key, value):
        if key == "text" and self._draft is not None:
            self._change(text=str(plain(value) or "")[:reminders.MAX_TEXT])
        elif key in ("every", "duration") and self._draft is not None:
            number = int(plain(value)) if str(plain(value)).isdigit() else -1
            if number not in (reminders.EVERY if key == "every" else reminders.LASTS):
                return
            draft = replace(self._draft, **{key: number})
            if draft.duration < draft.every:  # it would never be said again
                draft = (replace(draft, duration=min(n for n in reminders.LASTS if n >= draft.every)) if key == "every"
                         else replace(draft, every=max(n for n in reminders.EVERY if n <= draft.duration)))
            self._change(every=draft.every, duration=draft.duration)
        else:
            super().set(key, value)

    @Slot(int)
    def listen(self, index):
        if 0 <= index < len(self._saved):
            self.voice.say_text(self._saved[index].text, force=True)

    @Slot(str, "QVariant")
    def setVoice(self, key, on):
        if key not in ("speak", "to_mic"):
            return
        on = as_bool(on)
        if not self._store(replace(self._book, **{key: on})):
            return
        self._say("")
        if key == "to_mic" and on and cable_output.find_cable() is None:
            self.app.inform("System TTS", self.app.tr(
                "VB-CABLE (CABLE Input) was not found. Install VB-CABLE from the Mobile Microphone page."))

    def _store(self, book):
        try:
            reminders.save(book, self._path)
        except OSError as error:
            self.logger.error(f"The reminders could not be saved: {error}")
            self._say("The reminders could not be saved.", "danger")
            return False
        self._book = book
        return True

    def _apply(self, schedules, close_form=False):
        items = tuple(replace(item, text=reminders.clean_text(item.text)) for item in schedules)
        if not self._store(replace(self._book, items=items)):
            return
        for item in set(items) - set(self._saved):
            self._clock.ignore_until(item)
        self._saved = items
        if close_form:
            self._editing = self._draft = None
        self._say("Saved.", "success")

        def prepare():
            """Make the voice now: at the reminder it then plays at once, also offline."""
            texts = [item.text for item in items]
            self.voice.forget_texts(texts)
            for text in texts:
                self.voice.prepare(text)

        def failed(error):
            self.logger.warning(f"Reminder voice could not be prepared: {error}")
            self._say("Saved, but the voice could not be made yet (it needs the internet once). "
                      "It is tried again at the reminder.", "warning")

        self.app.run_task(prepare, None, failed)
