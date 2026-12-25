"""Windows Tools > Scheduler: automatic shutdown at one or more times."""

from core import shutdown_schedule as sched
from optimizer.optimizer_core.config_loader import update_config as update_opt_config

from .time_list import TimeListController


class ShutdownTimerController(TimeListController):
    NEXT_TEXT = "Next shutdown:"
    NONE_TEXT = "No automatic shutdown is on."

    def _read(self):
        return sched.load_schedules(self.app.opt_config["Settings"])

    def _new(self):
        return sched.ShutdownSchedule()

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
