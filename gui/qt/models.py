"""List models for QML views (virtualized; only visible rows are created)."""

from collections import deque

from PySide6.QtCore import (
    Property, QAbstractListModel, QByteArray, QModelIndex, Qt, Signal, Slot,
)


class LogModel(QAbstractListModel):
    """Bounded append-only text log. Appends are batched into one insert."""

    TextRole = Qt.UserRole + 1
    countChanged = Signal()

    def __init__(self, capacity=3000, trim_to=2500, parent=None):
        super().__init__(parent)
        self._lines = deque()
        self._ended = True
        self._capacity = capacity
        self._trim_to = trim_to

    def roleNames(self):
        return {self.TextRole: QByteArray(b"line")}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._lines)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._lines):
            return None
        if role in (self.TextRole, Qt.DisplayRole):
            return self._lines[index.row()]
        return None

    def append_lines(self, lines):
        lines = [line for chunk in lines for line in str(chunk).split("\n")]
        if lines and lines[-1] == "":
            lines.pop()
        if not lines:
            return
        overflow = len(self._lines) + len(lines) - self._capacity
        if overflow > 0:
            drop = min(len(self._lines), len(self._lines) + len(lines) - self._trim_to)
            if drop > 0:
                self.beginRemoveRows(QModelIndex(), 0, drop - 1)
                for _ in range(drop):
                    self._lines.popleft()
                self.endRemoveRows()
            if len(lines) > self._capacity:
                lines = lines[-self._trim_to:]
        first = len(self._lines)
        self.beginInsertRows(QModelIndex(), first, first + len(lines) - 1)
        self._lines.extend(lines)
        self.endInsertRows()
        self.countChanged.emit()

    def append_text(self, text):
        """Append text that may continue the last line (streamed output)."""
        text = str(text)
        if not text:
            return
        if self._lines and not self._ended:
            head, sep, rest = text.partition("\n")
            last = len(self._lines) - 1
            self._lines[last] += head
            index = self.index(last)
            self.dataChanged.emit(index, index, [self.TextRole])
            if not sep:
                return
            text = rest
        self._ended = text.endswith("\n") or text == ""
        self.append_lines([text])

    @Slot()
    def clear(self):
        if not self._lines:
            return
        self.beginResetModel()
        self._lines.clear()
        self._ended = True
        self.endResetModel()
        self.countChanged.emit()

    @Slot(result=str)
    def text(self):
        return "\n".join(self._lines)

    def _count(self):
        return len(self._lines)

    count = Property(int, _count, notify=countChanged)


class RowsModel(QAbstractListModel):
    """Table-like rows of dicts with fixed role names.

    ``set_rows`` updates rows in place (dataChanged) when the count is the same
    and only resets on a size change, so views keep their delegates.
    """

    countChanged = Signal()

    def __init__(self, roles, parent=None):
        super().__init__(parent)
        self._roles = list(roles)
        self._role_ids = {Qt.UserRole + 1 + i: name for i, name in enumerate(self._roles)}
        self._rows = []

    def roleNames(self):
        return {role: QByteArray(name.encode()) for role, name in self._role_ids.items()}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        name = self._role_ids.get(role)
        if name is None:
            return None
        return self._rows[index.row()].get(name)

    def set_rows(self, rows):
        rows = [dict(row) for row in rows]
        if rows == self._rows:
            return
        if len(rows) == len(self._rows):
            first = last = None
            for i, (old, new) in enumerate(zip(self._rows, rows)):
                if old != new:
                    first = i if first is None else first
                    last = i
            self._rows = rows
            if first is not None:
                self.dataChanged.emit(self.index(first), self.index(last))
            return
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()
        self.countChanged.emit()

    def rows(self):
        return list(self._rows)

    def _count(self):
        return len(self._rows)

    count = Property(int, _count, notify=countChanged)
