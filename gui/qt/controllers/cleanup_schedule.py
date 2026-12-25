"""Optimizer > Cleanup: when Windows Task Scheduler runs the automatic cleanup.

The switch works at once; the other choices reach Windows from "Save & Apply".
"""

from dataclasses import replace

from PySide6.QtCore import Slot

from core import cleanup_schedule as sched
from core.app_logger import get_logger
from core.shutdown_schedule import DAYS, clean_time
from optimizer.optimizer_core import cleanup_run
from optimizer.optimizer_core.config_loader import update_config as update_opt_config

from ..base import StateObject, as_bool, plain

MODE_LABELS = ((sched.DAILY, "Every day"), (sched.WEEKLY, "Chosen days"), (sched.HOURLY, "Every few hours"))


class CleanupScheduleController(StateObject):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.logger = get_logger("Logic")
        self._busy = False
        self._message = ("", "muted")
        self._seen_run = (cleanup_run.load_state().get("last_run") or {}).get("at")
        self._load()

    def _load(self):
        settings = self.app.opt_config["Settings"]
        self._saved = sched.load_schedule(settings)
        self._from_timer = sched.schedule_from_timer(settings)
        self._draft = replace(self._from_timer, enabled=False) if self._from_timer else self._saved
        if self._from_timer:
            self._message = ("Turn the switch on to move your earlier cleanup timer to Windows Task Scheduler.", "warning")
        self._publish()

    # ---------------------------------------------------------- state
    def _day_text(self, moment):
        year = moment.year + (543 if self.app.language_code == "th" else 0)
        return f"{self.app.tr(list(DAYS.values())[moment.weekday()])} {moment.day}/{moment.month}/{year}"

    def _last_text(self, report):
        tr, at = self.app.tr, cleanup_run.read_time(report.get("at"))
        if at is None:
            return ""
        if report.get("error"):
            result = f"{tr('the cleanup failed')}: {report['error']}"
        elif report.get("game"):
            result = f"{tr('skipped, a game was running')} ({report['game']})"
        else:
            result = f"{tr('files removed')}: {report.get('files', 0)}, {report.get('bytes', 0) / (1024 * 1024):.2f} MB"
        return f"{tr('Last automatic cleanup:')} {self._day_text(at)} {at:%H:%M} · {result}"

    def _publish(self):
        tr, draft = self.app.tr, self._draft
        moment = self._saved.next_run() if self._saved.enabled else None
        graphics = cleanup_run.next_graphics_cleanup()
        message, message_style = self._message
        self.update_state({
            "enabled": self._saved.enabled, "busy": self._busy, "changed": draft != self._saved,
            "mode": draft.mode, "hour": draft.time[:2], "minute": draft.time[3:], "hours": str(draft.hours),
            "skip_game": draft.skip_game,
            "days": [{"key": key, "label": tr(name), "on": key in draft.days} for key, name in DAYS.items()],
            "modes": [{"key": key, "label": tr(label)} for key, label in MODE_LABELS],
            "hour_items": [f"{n:02}" for n in range(24)], "minute_items": [f"{n:02}" for n in range(60)],
            "hours_items": [{"key": str(n), "label": tr(f"Every {n} hour{'s' if n > 1 else ''}")} for n in sched.HOUR_CHOICES],
            "status": (f"{tr('Next cleanup:')} {self._day_text(moment)} {moment:%H:%M}" if moment
                       else tr("Automatic cleanup is off.")),
            "status_style": "success" if moment else "muted",
            "last": self._last_text(cleanup_run.load_state().get("last_run") or {}),
            "graphics": (tr("Graphics cache (NVIDIA, AMD, Intel): once a week, so games do not rebuild it all the time.") + " "
                         + (f"{tr('Next time from')} {self._day_text(graphics)}" if graphics
                            else tr("It is included in the next cleanup."))),
            "message": tr(message), "message_style": message_style,
        })

    def _say(self, message, style="muted"):
        if message:
            # Two steps, so a refused switch is redrawn even when the same message is shown again.
            self._message = ("", "muted")
            self.update_state({"enabled": not self._saved.enabled})
            self._publish()
        self._message = (message, style)
        self._publish()

    def apply_language(self):
        self._publish()

    @Slot()
    def refresh(self):
        """The tab became visible: show an automatic cleanup that ran since."""
        report = cleanup_run.load_state().get("last_run") or {}
        if report.get("at") and report["at"] != self._seen_run:
            self._seen_run = report["at"]
            self.app.controllers["optimizer"].cleanup_log.append_lines(
                [*map(str, report.get("lines") or ()), f"--- {self._last_text(report)} ---"])
        self._publish()

    # -------------------------------------------------------- choices
    @Slot(str, "QVariant")
    def set(self, key, value):
        value = plain(value)
        hour, minute = self._draft.time.split(":")
        if key == "skip_game":
            changes = {"skip_game": as_bool(value)}
        elif key == "mode" and value in sched.MODES:
            changes = {"mode": value}
        elif key == "hours" and str(value).isdigit() and int(value) in sched.HOUR_CHOICES:
            changes = {"hours": int(value)}
        elif key == "hour" and clean_time(f"{value}:{minute}"):
            changes = {"time": clean_time(f"{value}:{minute}")}
        elif key == "minute" and clean_time(f"{hour}:{value}"):
            changes = {"time": clean_time(f"{hour}:{value}")}
        else:
            return
        self._draft = replace(self._draft, **changes)
        self._message = ("", "muted")
        self._publish()

    @Slot(str, "QVariant")
    def setDay(self, day, on):
        chosen = set(self._draft.days) - {day}
        if as_bool(on):
            chosen.add(day)
        self._draft = replace(self._draft, days=tuple(key for key in DAYS if key in chosen))
        self._message = ("", "muted")
        self._publish()

    # ---------------------------------------------------------- apply
    @Slot("QVariant")
    def setEnabled(self, on):
        self._apply(replace(self._draft, enabled=as_bool(on)))

    @Slot()
    def save(self):
        self._apply(replace(self._draft, enabled=self._saved.enabled))

    def migrate(self):
        """Move the old Optimizer timer (which needed admin rights) without a UAC prompt."""
        if self._from_timer is not None and self.app.is_admin():
            self._apply(self._from_timer)

    def _apply(self, wanted):
        if self._busy:
            return
        if wanted.next_run() is None:
            self._say("Choose at least one day.", "danger")
            return
        self._busy = True
        self._publish()

        def done(ok):
            self._busy = False
            if not ok:
                self._say("Windows did not accept the schedule. The previous one is unchanged.", "danger")
                return
            self.app.opt_config = update_opt_config(lambda latest: sched.store_schedule(latest["Settings"], wanted))
            self._saved = self._draft = wanted
            self._from_timer = None
            self._say("Saved.", "success")

        def failed(error):
            self.logger.error(f"Auto-Cleanup could not be saved: {error}")
            done(False)

        self.app.run_task(lambda: sched.sync_task(wanted, self.logger), done, failed)

    def config_reset(self):
        """Optimizer settings were reset: this also removes the task."""
        self._message = ("", "muted")
        self._load()
        wanted = self._saved
        self.app.run_task(lambda: sched.sync_task(wanted, self.logger))
