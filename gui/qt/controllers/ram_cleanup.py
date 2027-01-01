"""Optimizer > Cleanup: empty the standby memory every hour (Task Scheduler)."""

from datetime import datetime

from PySide6.QtCore import Slot

from core import cleanup_schedule as sched
from core import elevation
from core.app_logger import get_logger
from optimizer.optimizer_core import ram_cleanup

from ..base import StateObject, as_bool

GB = 1024 ** 3


class RamCleanupController(StateObject):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.logger = get_logger("Logic")
        self._busy = False
        self._message = ("", "muted")
        self._publish()

    def _last_text(self):
        report, tr = ram_cleanup.load_report(), self.app.tr
        try:
            at = datetime.fromisoformat(report.get("at"))
            freed, free = float(report.get("freed", 0)) / GB, float(report.get("free", 0)) / GB
        except (TypeError, ValueError):
            return ""
        result = (f"{tr('Windows could not clear the memory')}: {report['error']}" if report.get("error")
                  else f"{tr('cached memory cleared')}: {freed:.1f} GB, {tr('free memory now')}: {free:.1f} GB ({report.get('by') or 'Windows'})")
        return f"{tr('Last RAM cleanup:')} {at.day}/{at.month} {at:%H:%M} · {result}"

    def _publish(self):
        message, style = self._message
        self.update_state(enabled=self.app.app_settings["ram_cleanup"], busy=self._busy, last=self._last_text(),
                          message=self.app.tr(message), message_style=style)

    def _finish(self, message, style):
        self._busy = False
        self._message = (message, style)
        # Two steps, so a refused switch goes back to its place.
        self.update_state(enabled=not self.app.app_settings["ram_cleanup"])
        self._publish()

    def _start(self, work, done, failure):
        if self._busy:
            return
        self._busy = True
        self._message = ("", "muted")
        self._publish()

        def failed(error):
            self.logger.error(f"RAM cleanup: {error}")
            self._finish(failure, "danger")

        self.app.run_task(work, lambda ok: done() if ok else self._finish(failure, "danger"), failed)

    def apply_language(self):
        self._publish()

    @Slot()
    def refresh(self):
        self._publish()

    @Slot("QVariant")
    def setEnabled(self, on):
        on = as_bool(on)

        def done():
            self.app.app_settings["ram_cleanup"] = on
            self.app.save_app_setting("ram_cleanup")
            self._finish("Saved.", "success")

        self._start(lambda: sched.sync_ram_task(on, self.logger), done,
                    "Windows did not accept the schedule. The previous one is unchanged.")

    @Slot()
    def clearNow(self):
        def work():
            if elevation.is_admin():
                return ram_cleanup.main() == 0
            command, arguments = sched.program_parts([sched.FREE_RAM_FLAG])
            return elevation.run_elevated(command, arguments) == 0

        def done():
            self._finish("", "muted")
            self.app.mobile_voice.say("cleanup_ram_done")

        self._start(work, done, "The memory was not cleared.")
