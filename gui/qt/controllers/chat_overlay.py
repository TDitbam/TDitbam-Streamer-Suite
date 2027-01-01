"""Live chat on top of the game: a see-through window that ignores the mouse.

The window is an ordinary topmost window. Nothing is added to the game, so it
shows over windowed and borderless games but not over exclusive full screen.
"""

import html
import os
import time

from PySide6.QtCore import QRect, QTimer, QUrl, Slot
from PySide6.QtGui import QGuiApplication

from core.app_logger import get_logger

from ..base import StateObject, as_bool, plain

SECTION = "chat_overlay"
# key -> (default, lowest, highest)
NUMBERS = {
    "opacity": (45, 0, 100),
    "font_size": (18, 12, 40),
    "max_rows": (8, 1, 20),
    "seconds": (30, 0, 300),  # 0 keeps messages until newer ones push them out
}
DEFAULT_SIZE = (420, 360)
MIN_SIZE = (200, 120)
MARGIN = 24
MAX_LETTERS = 300
COLORS = {"youtube": "#FF7B72", "twitch": "#C4A1FF", "tiktok": "#5EEAD4"}
QML_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "qml", "ChatOverlay.qml")


def row_html(platform, author, message):
    """One line for StyledText; viewers' own text must not become markup."""
    name = html.escape(" ".join(str(author).split()))
    return f'<font color="{COLORS.get(platform, "#6CB6FF")}"><b>{name}</b></font>&nbsp; {html.escape(message)}'


class ChatOverlayController(StateObject):
    def __init__(self, app, chat_service, clock=time.monotonic):
        super().__init__(app)
        self.app = app
        self.logger = get_logger("Overlay")
        self._clock = clock
        self._engine = self._component = self._window = None
        self._rows = []  # (html, time it disappears or None)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._publish_rows)
        values = {key: self._number(key, app.config.get(SECTION, key, fallback=None)) for key in NUMBERS}
        self.update_state(values, enabled=app.config.get(SECTION, "enabled", fallback="False") == "True",
                          moving=False, rows=[])
        chat_service.engine.on_chat = self._from_collector

    @staticmethod
    def _number(key, value):
        default, lowest, highest = NUMBERS[key]
        try:
            return max(lowest, min(highest, int(float(value))))
        except (TypeError, ValueError, OverflowError):
            return default

    def _save(self, **values):
        config = self.app.config
        if not config.has_section(SECTION):
            config.add_section(SECTION)
        for key, value in values.items():
            config.set(SECTION, key, str(value))
        self.app.write_config()

    # ----- messages -----

    def _from_collector(self, platform, author, message):
        """Runs on a collector thread."""
        if self.get("enabled"):
            self.app.call_in_ui(lambda: self.add(platform, author, message))

    def add(self, platform, author, message):
        message = " ".join(str(message or "").split())
        if not message or not self.get("enabled"):
            return
        if len(message) > MAX_LETTERS:
            message = message[:MAX_LETTERS] + "…"
        seconds = self.get("seconds")
        self._rows.append((row_html(platform, author, message), self._clock() + seconds if seconds else None))
        self._publish_rows()
        if self._window is not None and self._window.isVisible():
            self._window.raise_()  # a game that is topmost too may have covered it

    def _publish_rows(self):
        now = self._clock()
        self._rows = [row for row in self._rows if row[1] is None or row[1] > now][-self.get("max_rows"):]
        self.update_state(rows=[row[0] for row in self._rows])
        ends = [row[1] for row in self._rows if row[1] is not None]
        if ends:
            self._timer.start(max(50, int((min(ends) - now) * 1000) + 20))
        else:
            self._timer.stop()

    # ----- window -----

    def attach(self, engine):
        """Called once the QML engine runs; the window exists only when it is wanted."""
        self._engine = engine
        if self.get("enabled"):
            self._open()

    def _open(self):
        if self._window is not None or self._engine is None:
            return
        from PySide6.QtQml import QQmlComponent

        self._component = QQmlComponent(self._engine, QUrl.fromLocalFile(QML_FILE), self)
        window = self._component.create()
        if window is None:
            self.logger.error("The chat overlay could not be opened: " + self._component.errorString())
            return
        self._window = window
        window.setGeometry(self._saved_place())

    def _close(self):
        window, self._window = self._window, None
        if window is not None:
            window.hide()
            window.deleteLater()

    def _default_place(self):
        screen = QGuiApplication.primaryScreen().availableGeometry()
        return QRect(screen.x() + MARGIN, screen.y() + screen.height() // 4, *DEFAULT_SIZE)

    def _saved_place(self):
        """The saved rectangle, or the default one when no screen shows it any more."""
        try:
            place = QRect(*(int(self.app.config.get(SECTION, key)) for key in ("x", "y", "width", "height")))
        except Exception:  # nothing saved yet, or edited by hand
            return self._default_place()
        place.setWidth(max(MIN_SIZE[0], place.width()))
        place.setHeight(max(MIN_SIZE[1], place.height()))
        for screen in QGuiApplication.screens():
            seen = screen.availableGeometry().intersected(place)
            if seen.width() >= 80 and seen.height() >= 60:
                return place
        return self._default_place()

    def _save_place(self):
        if self._window is not None:
            place = self._window.geometry()
            self._save(x=place.x(), y=place.y(), width=place.width(), height=place.height())

    # ----- page and shortcut -----

    @Slot(bool)
    def setEnabled(self, on):
        on = as_bool(on)
        if on == self.get("enabled"):
            return
        if not on:
            self.setMoving(False)
            self._rows = []
            self._publish_rows()
        self.update_state(enabled=on)
        self._save(enabled=on)
        if on:
            self._open()
        else:
            self._close()

    @Slot()
    def toggle(self):
        self.setEnabled(not self.get("enabled"))

    @Slot(bool)
    def setMoving(self, on):
        """While moving, the window takes the mouse and shows its frame."""
        on = as_bool(on) and self.get("enabled")
        if on == self.get("moving"):
            return
        self.update_state(moving=on)
        if not on:
            self._save_place()

    @Slot()
    def resetPlace(self):
        if self._window is not None:
            self._window.setGeometry(self._default_place())
            self._save_place()

    @Slot(str, "QVariant")
    def set(self, key, value):
        if key not in NUMBERS:
            return
        value = self._number(key, plain(value))
        self.preview(key, value)
        if self.app.config.get(SECTION, key, fallback=None) != str(value):
            self._save(**{key: value})

    @Slot(str, "QVariant")
    def preview(self, key, value):
        """Show a value while its slider is dragged; set() saves it on release."""
        if key in NUMBERS and self.update_state({key: self._number(key, plain(value))}) and key == "max_rows":
            self._publish_rows()

    @Slot()
    def showSample(self):
        """Lines to judge size and place with while nobody chats."""
        for platform, author, message in (
                ("youtube", "YouTube", "สวัสดีครับ มาดูไลฟ์แล้ว"), ("twitch", "Twitch", "hello! nice stream today"),
                ("tiktok", "TikTok", "เล่นเก่งมากเลยค่ะ ข้อความยาวหน่อยจะขึ้นบรรทัดใหม่ให้เองแบบนี้")):
            self.add(platform, author, message)

    def shutdown(self):
        if self.get("moving"):
            self._save_place()
        self._timer.stop()
        self._close()
