"""Spoken alerts for things that happen without a button: the planned shutdown,
cleanups that Windows runs by itself, and Live Trim giving up."""

from datetime import datetime, timedelta

from PySide6.QtCore import QObject, QTimer

from core.shutdown_schedule import load_schedules, next_shutdown
from optimizer.optimizer_core import cleanup_run, ram_cleanup

INTERVAL_MS = 5000
REPORTS_EVERY = 6  # the cleanup reports are files: read them every 30 s
WARN_MINUTES = (10, 5, 1)
LATE = timedelta(seconds=30)  # after sleep or a hang, an old warning would be wrong


class AlertWatcher(QObject):
    def __init__(self, app, now=datetime.now):
        super().__init__(app)
        self.app = app
        self._now = now
        self._planned = None  # the next shutdown
        self._warned = set()  # minutes already spoken for it
        self._trim_on = False
        self._checks = 0
        self._junk_seen, self._ram_seen = self._junk().get("at"), ram_cleanup.load_report().get("at")
        self._timer = QTimer(self)
        self._timer.setInterval(INTERVAL_MS)
        self._timer.timeout.connect(self.check)

    def start(self):
        self._timer.start()

    @staticmethod
    def _junk():
        return cleanup_run.load_state().get("last_run") or {}

    def check(self):
        if self.app.shutdown_event.is_set():
            self._timer.stop()
            return
        self._check_shutdown()
        self._check_trim()
        self._checks += 1
        if self._checks % REPORTS_EVERY == 0:
            self._check_reports()

    def _check_shutdown(self):
        now, say = self._now(), self.app.mobile_voice.say
        if self._planned is not None and self._planned <= now < self._planned + LATE:
            say("timer_now")
        moment = next_shutdown(load_schedules(self.app.opt_config["Settings"]), now)
        if moment != self._planned:
            self._planned, self._warned = moment, set()
        if moment is None:
            return
        for minutes in WARN_MINUTES:
            at = moment - timedelta(minutes=minutes)
            if at <= now < at + LATE and minutes not in self._warned:
                self._warned.add(minutes)
                say(f"timer_{minutes}")

    def _check_trim(self):
        engine = self.app.cpu_stability
        active = engine.trim_active
        # "Live trim is off" is the user's own choice and stays silent.
        if self._trim_on and not active and engine.trim_status.startswith("Live trim stopped"):
            self.app.mobile_voice.say("optimizer_trim_stopped")
        self._trim_on = active

    def _check_reports(self):
        junk, ram = self._junk(), ram_cleanup.load_report()
        if junk.get("at") != self._junk_seen:
            self._junk_seen = junk.get("at")
            if junk.get("error"):
                self.app.mobile_voice.say("cleanup_error")
            elif not junk.get("game"):  # skipped for a game: nothing was cleaned
                self.app.mobile_voice.say("cleanup_done")
        if ram.get("at") != self._ram_seen:
            self._ram_seen = ram.get("at")
            if ram.get("error"):  # it runs every hour, so only a problem is spoken
                self.app.mobile_voice.say("cleanup_ram_error")
