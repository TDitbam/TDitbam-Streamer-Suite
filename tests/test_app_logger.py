import logging
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from core.app_logger import BatchFileHandler


class ManualTimer:
    def __init__(self, interval, target):
        self.interval = interval
        self.target = target
        self.cancelled = False

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True

    def fire(self):
        self.target()


class BatchFileHandlerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.log_dir = Path(directory.name) / "logs"
        timers = patch("core.app_logger.Timer", side_effect=ManualTimer)
        self.timer_factory = timers.start()
        self.addCleanup(timers.stop)
        self.handler = BatchFileHandler(self.log_dir, capacity=3)
        self.addCleanup(self.handler.close)

    def log(self, message, name="ChatTTS.App", level=logging.INFO, created=None):
        record = logging.LogRecord(name, level, __file__, 1, message, (), None)
        if created is not None:
            record.created = created.timestamp()
        self.handler.handle(record)

    def contents(self, name):
        return (self.log_dir / name).read_text(encoding="utf-8")

    def test_idle_has_no_files_or_schedule_and_burst_writes_once_per_destination(self):
        self.handler.flush()
        self.assertFalse(self.log_dir.exists())
        self.timer_factory.assert_not_called()
        self.log("first")
        self.log("second")
        self.assertFalse(self.log_dir.exists())
        self.timer_factory.assert_called_once()
        timer = self.handler._timer
        self.assertEqual(60.0, timer.interval)
        with patch.object(self.handler, "_write_batch", wraps=self.handler._write_batch) as write:
            timer.fire()
            timer.fire()
            self.handler.flush()
        write.assert_called_once()
        self.assertEqual("first\nsecond\n", self.contents("log.txt"))
        self.assertIsNone(self.handler._timer)
        self.timer_factory.assert_called_once()

    def test_platform_and_daily_routing_uses_each_records_date_and_level(self):
        self.log("debug", "ChatTTS.YouTube", logging.DEBUG, datetime(2026, 12, 2, 23, 59))
        self.log("before midnight", "ChatTTS.YouTube", created=datetime(2026, 12, 2, 23, 59))
        self.log("after midnight", "ChatTTS.Twitch", created=datetime(2026, 12, 3, 0, 1))
        self.handler.flush()
        self.assertEqual("debug\nbefore midnight\n", self.contents("youtube.txt"))
        self.assertEqual("after midnight\n", self.contents("twitch.txt"))
        self.assertEqual("before midnight\n", self.contents("chat_tts_2026-12-02.log"))
        self.assertEqual("after midnight\n", self.contents("chat_tts_2026-12-03.log"))

    def test_explicit_close_flushes_pending_and_cancels_timer(self):
        self.log("before exit")
        timer = self.handler._timer
        self.handler.close()
        self.assertTrue(timer.cancelled)
        timer.fire()
        self.log("after exit")
        self.assertEqual("before exit\n", self.contents("log.txt"))
        self.timer_factory.assert_called_once()

    def test_overflow_keeps_latest_entries_and_records_the_drop(self):
        for index in range(5):
            self.log(f"entry {index}")
        self.handler.flush()
        self.assertEqual(
            "[WARNING] File log buffer full; skipped 2 older entries.\nentry 2\nentry 3\nentry 4\n",
            self.contents("log.txt"),
        )

    def test_old_timer_cannot_flush_a_new_batch(self):
        self.log("first")
        previous = self.handler._timer
        self.handler.flush()
        self.log("second")
        previous.fire()
        self.assertEqual("first\n", self.contents("log.txt"))
        self.handler._timer.fire()
        self.assertEqual("first\nsecond\n", self.contents("log.txt"))

    def test_file_error_does_not_reschedule_or_discard_other_destinations(self):
        self.log_dir.mkdir()
        (self.log_dir / "log.txt").mkdir()
        self.log("youtube survives", "ChatTTS.YouTube")
        with patch.object(self.handler, "_report_error") as report:
            self.handler._timer.fire()
        report.assert_called_once()
        self.assertEqual("youtube survives\n", self.contents("youtube.txt"))
        self.assertIsNone(self.handler._timer)


if __name__ == "__main__":
    unittest.main()
