"""Calculator page: calculations, saved values ("405 = 130,000") and history."""

from PySide6.QtCore import Slot
from PySide6.QtGui import QGuiApplication

from core.app_logger import get_logger
from core.calculator import CalcError, Calculator, format_number, group_digits

from ..base import StateObject


class CalculatorController(StateObject):
    """State: ``saved`` [{name, value}], ``history`` [{text, shown, result}], newest first."""

    def __init__(self, app, path=None):
        super().__init__(app)
        self.app = app
        self._calculator = Calculator(path)
        self._publish()

    def _publish(self):
        self.update_state(saved=[{"name": name, "value": format_number(value)}
                                 for name, value in self._calculator.values.items()],
                          history=[dict(row) for row in self._calculator.history])

    def _store(self):
        self._publish()
        try:
            self._calculator.save()
        except OSError as error:
            get_logger("App").error(f"Could not save the calculator: {error}")
            self.app.inform("Calculator", str(error), kind="error")

    def _error(self, error):
        return f"{self.app.tr(error.message)} {error.detail}".strip()

    @Slot(str, int, result="QVariantMap")
    def group(self, text, cursor):
        """The text with commas in its numbers, and where the cursor goes."""
        text, cursor = group_digits(text, cursor, self._calculator.find)
        return {"text": text, "cursor": cursor}

    @Slot(str, result="QVariantMap")
    def preview(self, text):
        """While typing: {name, result, shown}, or {error}."""
        try:
            name, value, shown = self._calculator.preview(text)
        except CalcError as error:
            return {"name": "", "result": "", "shown": "", "error": self._error(error)}
        return {"name": name, "result": format_number(value), "shown": shown, "error": ""}

    @Slot(str, result="QVariantMap")
    def calculate(self, text):
        """The = button: {text to go on with, saved: name or "", error}."""
        try:
            name, value = self._calculator.calculate(text)
        except CalcError as error:
            return {"text": "", "saved": "", "error": self._error(error)}
        self._store()
        return {"text": name or self._calculator.literal(value), "saved": name, "error": ""}

    @Slot(str, str, result=str)
    def saveValue(self, name, text):
        """Save or replace one value; ``text`` may be a calculation. Returns "" or an error to show."""
        try:
            self._calculator.set_value(name, text)
        except CalcError as error:
            return self._error(error)
        self._store()
        return ""

    @Slot(str)
    def confirmRemove(self, name):
        def remove():
            self._calculator.remove_value(name)
            self._store()

        self.app.ask("Delete saved value", self.app.tr("Delete this saved value?") + f"\n\n{name}", remove)

    @Slot()
    def confirmClearHistory(self):
        def clear():
            self._calculator.history = []
            self._store()

        self.app.ask("Clear history", self.app.tr("Delete all calculations in the history? Saved values stay."), clear)

    @Slot(str)
    def copy(self, text):
        QGuiApplication.clipboard().setText(text.replace(",", ""))
