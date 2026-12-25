"""Reminders: a list of times, each with a text that is spoken and shown.

They run inside Streamer Suite (also from the tray), not in Task Scheduler:
the voice needs the running program.
"""

import json
import os
import tempfile
from dataclasses import asdict, dataclass, fields
from datetime import datetime, timedelta

from .app_logger import get_app_dir
from .shutdown_schedule import MAX_SCHEDULES, ShutdownSchedule

FILE_NAME = "reminders.json"
MAX_REMINDERS = MAX_SCHEDULES  # 20
MAX_TEXT = 200
EVERY = (0, 1, 2, 3, 5, 10, 15, 30, 60, 120)       # minutes between repeats; 0: said once
LASTS = (5, 10, 15, 30, 60, 120, 240, 360, 480, 720, 1440)         # minutes the repeats go on
LATE = timedelta(minutes=5)    # after sleep or a busy moment; older ones are skipped


def clean_text(text):
    return " ".join(str(text or "").split())[:MAX_TEXT]


@dataclass(frozen=True)
class Reminder(ShutdownSchedule):
    """When: like a shutdown time. ``text``: what is said."""
    text: str = ""
    every: int = 0
    duration: int = 30

    @property
    def lasts(self):
        return self.duration if self.every else 0

    @classmethod
    def from_dict(cls, data):
        when = ShutdownSchedule.from_dict(data)
        every, duration = data.get("every"), data.get("duration")
        return cls(**{field.name: getattr(when, field.name) for field in fields(when)},
                   text=clean_text(data.get("text")), every=every if every in EVERY else 0,
                   duration=duration if duration in LASTS else 30)


@dataclass(frozen=True)
class ReminderBook:
    items: tuple = ()
    speak: bool = True      # reminders have their own System TTS switches
    to_mic: bool = False


def _path(path=None):
    return path or os.path.join(get_app_dir(), FILE_NAME)


def load(path=None):
    try:
        with open(_path(path), encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError):
        return ReminderBook()
    if not isinstance(data, dict):
        return ReminderBook()
    entries = data.get("items")
    items = [Reminder.from_dict(entry) for entry in entries if isinstance(entry, dict)] if isinstance(entries, list) else []
    return ReminderBook(tuple(item for item in items if item.text)[:MAX_REMINDERS],
                        data.get("speak") is not False, data.get("to_mic") is True)


def save(book, path=None):
    path = _path(path)
    handle, partial = tempfile.mkstemp(prefix="reminders_", suffix=".tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(asdict(book), file, ensure_ascii=False, indent=2)
        os.replace(partial, path)
    except OSError:
        os.remove(partial)
        raise


class ReminderClock:
    """Which reminders to say now, and which are still repeating."""

    def __init__(self, now=None):
        self._seen = now or datetime.now()
        self._ignored = {}                # reminder -> starts up to here do not repeat
        self._acknowledged = datetime.min

    def ignore_until(self, item, now=None):
        """Just added, changed or switched on: a start before that is not its business."""
        self._ignored[item] = now or datetime.now()

    def acknowledge(self, now=None):
        """The user got the message: stop everything that repeats at the moment."""
        self._acknowledged = now or datetime.now()

    def _start(self, item, now):
        """The start whose repeats cover ``now``, or None."""
        if not item.enabled:
            return None
        silent = max(self._acknowledged, self._ignored.get(item, datetime.min))
        look, found = now - timedelta(minutes=item.lasts) - LATE, None
        while (moment := item.next_run(look)) is not None and moment <= now:
            look = found = moment
        return found if found is not None and found > silent else None

    def due(self, items, now=None):
        now = now or datetime.now()
        since = max(self._seen, now - LATE)
        self._seen = now
        result = []
        for item in items:
            start = self._start(item, now)
            if start is None:
                continue
            passed = min(now - start, timedelta(minutes=item.lasts))
            step = timedelta(minutes=item.every)
            latest = start + (passed // step * step if step else timedelta())
            if since < latest <= now:
                result.append(item)
        return result

    def repeating(self, items, now=None):
        """Reminders that will be said again unless they are acknowledged."""
        now = now or datetime.now()
        result = []
        for item in items:
            start = self._start(item, now) if item.every else None
            if start is not None and now < start + timedelta(minutes=item.lasts // item.every * item.every):
                result.append(item)
        return result
