"""Windows Tools > Scheduler: automatic shutdown at one or more times.

Adding or editing happens in a form: Windows gets it only from "Save & Apply".
The switch and Remove of a row work at once.
"""

from dataclasses import replace
from datetime import date, timedelta

from PySide6.QtCore import Slot

from core import shutdown_schedule as sched
from core.app_logger import get_logger
from optimizer.optimizer_core.config_loader import update_config as update_opt_config

from ..base import StateObject, as_bool, plain

MODE_LABELS = ((sched.DAILY, "Every day"), (sched.WEEKLY, "Chosen days"), (sched.ONCE, "Once, on a date"))
DATE_CHOICES = 90  # days ahead


class ShutdownTimerController(StateObject):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.logger = get_logger("Logic")
        self._busy = False
        self._message = ("", "muted")
        self._load()

    def _load(self):
        self._saved = sched.load_schedules(self.app.opt_config["Settings"])
        self._draft = None        # the form's schedule, None while it is closed
        self._editing = None      # index being edited, None for a new one
        self._publish()

    # ---------------------------------------------------------- state
    def _day_text(self, day):
        year = day.year + (543 if self.app.language_code == "th" else 0)
        return f"{self.app.tr(list(sched.DAYS.values())[day.weekday()])} {day.day}/{day.month}/{year}"

    def _row(self, schedule):
        tr = self.app.tr
        if schedule.mode == sched.DAILY:
            repeat = tr("Every day")
        elif schedule.mode == sched.WEEKLY:
            repeat = ", ".join(tr(sched.DAYS[day]) for day in schedule.days)
        else:
            try:
                repeat = f"{tr('Once')} · {self._day_text(date.fromisoformat(schedule.date))}"
            except ValueError:
                repeat = tr("Once")
        passed = schedule.next_run() is None
        return {"time": schedule.time, "repeat": repeat + (f" ({tr('passed')})" if passed else ""),
                "enabled": schedule.enabled and not passed}

    def _publish(self):
        tr = self.app.tr
        moment = sched.next_shutdown(self._saved)
        message, message_style = self._message
        values = {
            "items": [self._row(schedule) for schedule in self._saved],
            "status": (f"{tr('Next shutdown:')} {self._day_text(moment)} {moment:%H:%M}" if moment
                       else tr("No automatic shutdown is on.")),
            "status_style": "success" if moment else "muted",
            "message": tr(message), "message_style": message_style, "busy": self._busy,
            "editing": self._draft is not None, "is_new": self._editing is None,
            "can_add": len(self._saved) < sched.MAX_SCHEDULES,
            "modes": [{"key": key, "label": tr(label)} for key, label in MODE_LABELS],
            "hours": [f"{n:02}" for n in range(24)], "minutes": [f"{n:02}" for n in range(60)],
        }
        draft = self._draft
        if draft is not None:
            today = date.today()
            choices = [today + timedelta(days=offset) for offset in range(DATE_CHOICES)]
            values.update(
                mode=draft.mode, hour=draft.time[:2], minute=draft.time[3:], date=draft.date,
                days=[{"key": key, "label": tr(name), "on": key in draft.days} for key, name in sched.DAYS.items()],
                dates=[{"key": day.isoformat(), "label": self._day_text(day)} for day in choices])
        self.update_state(values)

    def _say(self, message, style="muted"):
        if message:
            # Two steps, so a refused switch is redrawn even when the same message is shown again.
            self._message = ("", "muted")
            self._publish()
        self._message = (message, style)
        self._publish()

    def apply_language(self):
        self._publish()

    @Slot()
    def refresh(self):
        """The page became visible: the next shutdown may have moved on."""
        self._publish()

    # ----------------------------------------------------------- form
    @Slot()
    def add(self):
        if len(self._saved) < sched.MAX_SCHEDULES:
            self._editing, self._draft = None, sched.ShutdownSchedule()
            self._say("")

    @Slot(int)
    def edit(self, index):
        if 0 <= index < len(self._saved):
            self._editing, self._draft = index, self._with_valid_date(self._saved[index])
            self._say("")

    @Slot()
    def cancelEdit(self):
        self._editing = self._draft = None
        self._say("")

    @staticmethod
    def _with_valid_date(schedule):
        today = date.today().isoformat()
        return replace(schedule, date=today) if schedule.mode == sched.ONCE and schedule.date < today else schedule

    def _change(self, **changes):
        self._draft = self._with_valid_date(replace(self._draft, **changes))
        self._say("")

    @Slot(str, "QVariant")
    def set(self, key, value):
        if self._draft is None:
            return
        value = str(plain(value))
        hour, minute = self._draft.time.split(":")
        if key == "mode" and value in sched.MODES:
            self._change(mode=value)
        elif key == "hour" and sched.clean_time(f"{value}:{minute}"):
            self._change(time=sched.clean_time(f"{value}:{minute}"))
        elif key == "minute" and sched.clean_time(f"{hour}:{value}"):
            self._change(time=sched.clean_time(f"{hour}:{value}"))
        elif key == "date":
            self._change(date=value)

    @Slot(str, "QVariant")
    def setDay(self, day, on):
        if self._draft is None:
            return
        chosen = set(self._draft.days) - {day}
        if as_bool(on):
            chosen.add(day)
        self._change(days=tuple(key for key in sched.DAYS if key in chosen))

    @Slot()
    def save(self):
        draft = self._draft
        if draft is None or self._busy:
            return
        if draft.next_run() is None:
            self._say("Choose at least one day." if draft.mode == sched.WEEKLY
                      else "Choose a time that has not passed.", "danger")
            return
        schedules = list(self._saved)
        if self._editing is None:
            schedules.append(draft)
        else:
            schedules[self._editing] = draft
        self._apply(schedules, close_form=True)

    # ----------------------------------------------------------- rows
    @Slot(int, "QVariant")
    def setEnabled(self, index, on):
        if self._busy or not 0 <= index < len(self._saved):
            return
        changed = replace(self._saved[index], enabled=as_bool(on))
        if changed.enabled and changed.next_run() is None:
            self._say("This date has passed. Press Edit to choose a new one.", "danger")
            return
        schedules = list(self._saved)
        schedules[index] = changed
        self._apply(schedules)

    @Slot(int)
    def remove(self, index):
        if self._busy or not 0 <= index < len(self._saved):
            return
        # An open form may point at this row or one after it.
        self._editing = self._draft = None
        schedules = list(self._saved)
        del schedules[index]
        self._apply(schedules)

    def _apply(self, schedules, close_form=False):
        wanted = tuple(schedules)
        self._busy = True
        self._publish()

        def done(ok):
            self._busy = False
            if not ok:
                self._say("Windows did not accept the schedule. The previous one is unchanged.", "danger")
                return
            self.app.opt_config = update_opt_config(
                lambda latest: latest["Settings"].update(sched.schedules_to_settings(wanted)))
            self._saved = wanted
            if close_form:
                self._editing = self._draft = None
            self._say("Saved.", "success")

        def failed(error):
            self.logger.error(f"Auto-Shutdown could not be saved: {error}")
            done(False)

        self.app.run_task(lambda: sched.sync_task(wanted, self.logger), done, failed)

    def config_reset(self):
        """Optimizer settings were reset: this also removes the task."""
        self._message = ("", "muted")
        self._load()
        wanted = self._saved
        self.app.run_task(lambda: sched.sync_task(wanted, self.logger))
