"""Application log routing with bounded, on-demand disk batches."""

import logging
import os
import sys
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
from threading import Lock, Timer


FILE_LOG_INTERVAL = 60.0
FILE_LOG_BUFFER_SIZE = 2048
MAX_LINE_CHARS = 8192
PLATFORMS = {"YouTube": "youtube.txt", "TikTok": "tiktok.txt", "Twitch": "twitch.txt"}


class BatchFileHandler(logging.Handler):
    """Buffer file logs in RAM while other handlers can display them immediately."""

    def __init__(self, directory, interval=FILE_LOG_INTERVAL, capacity=FILE_LOG_BUFFER_SIZE):
        super().__init__()
        self.directory = Path(directory)
        self.interval = interval
        self._pending = deque(maxlen=capacity)
        self._dropped = 0
        self._timer = None
        self._accepting = True
        self._pending_lock = Lock()
        self._write_lock = Lock()
        self._session_files = set()

    def emit(self, record):
        try:
            text = self.format(record)
        except Exception:
            self.handleError(record)
            return
        if len(text) > MAX_LINE_CHARS:
            text = text[:MAX_LINE_CHARS] + " [truncated]"

        with self._pending_lock:
            if not self._accepting:
                return
            if len(self._pending) == self._pending.maxlen:
                self._dropped += 1
            self._pending.append((record.created, record.name, record.levelno, text + "\n"))
            if self._timer is None:
                timer = Timer(self.interval, lambda: self._flush(timer))
                timer.daemon = True
                self._timer = timer
                timer.start()

    def flush(self):
        self._flush()

    def _flush(self, timer=None):
        # Writer and timer use separate locks from logging.Handler's lock.
        # Producers can append while the writer is blocked on disk.
        with self._write_lock:
            with self._pending_lock:
                if timer is not None and timer is not self._timer:
                    return
                if self._timer is not None:
                    self._timer.cancel()
                    self._timer = None
                if not self._pending:
                    return
                pending = list(self._pending)
                self._pending.clear()
                dropped, self._dropped = self._dropped, 0

            self._write_batch(pending, dropped)

    def _write_batch(self, pending, dropped):
        files = defaultdict(list)
        if dropped:
            created = pending[0][0]
            warning = f"[WARNING] File log buffer full; skipped {dropped} older entries.\n"
            files["log.txt"].append(warning)
            files[self._daily_file(created)].append(warning)

        for created, name, level, line in pending:
            files["log.txt"].append(line)
            if level >= logging.INFO:
                files[self._daily_file(created)].append(line)
            for platform, filename in PLATFORMS.items():
                if platform in name:
                    files[filename].append(line)
                    break

        try:
            self.directory.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self._report_error(error)
            return
        for filename, lines in files.items():
            session_file = filename.endswith(".txt")
            mode = "w" if session_file and filename not in self._session_files else "a"
            try:
                with (self.directory / filename).open(mode, encoding="utf-8", errors="backslashreplace") as stream:
                    stream.write("".join(lines))
                if session_file:
                    self._session_files.add(filename)
            except OSError as error:
                self._report_error(error)

    @staticmethod
    def _daily_file(created):
        return f"chat_tts_{datetime.fromtimestamp(created):%Y-%m-%d}.log"

    @staticmethod
    def _report_error(error):
        # Reporting via the application logger would schedule a recursive write.
        if sys.stderr is not None:
            print(f"TDitbam file log write failed: {error}", file=sys.stderr)

    def close(self):
        with self._pending_lock:
            self._accepting = False
        try:
            self.flush()
        finally:
            super().close()


def get_app_dir():
    if os.name == "nt":
        app_dir = os.path.join(os.environ["APPDATA"], "TDitbam-Streamer-Suite")
    else:
        app_dir = os.path.join(os.path.expanduser("~"), ".tditbam-streamer-suite")
    os.makedirs(app_dir, exist_ok=True)
    return app_dir


LOG_DIR = os.path.join(get_app_dir(), "logs")
logger = logging.getLogger("ChatTTS")
logger.setLevel(logging.DEBUG)

file_handler = BatchFileHandler(LOG_DIR)
file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
logger.addHandler(file_handler)


def get_config_path():
    return os.path.join(get_app_dir(), "config.ini")


def get_logger(name):
    return logger.getChild(name)
