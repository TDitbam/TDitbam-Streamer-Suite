"""Shared QObject base for page controllers."""

from PySide6.QtCore import Property, QObject, Signal
from PySide6.QtQml import QJSValue

_MISSING = object()


def plain(value):
    """Convert a value received from QML into plain Python data."""
    if isinstance(value, QJSValue):
        value = value.toVariant()
    return value


def as_bool(value):
    value = plain(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


class StateObject(QObject):
    """Expose a dict snapshot to QML as one ``state`` property.

    ``update_state`` emits only when a value really changed, so bindings are
    not re-evaluated for identical snapshots.
    """

    stateChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._state = {}

    def _get_state(self):
        return self._state

    state = Property("QVariantMap", _get_state, notify=stateChanged)

    def update_state(self, values=None, **kwargs):
        if values:
            kwargs.update(values)
        changed = False
        new_state = None
        for key, value in kwargs.items():
            if self._state.get(key, _MISSING) != value:
                if new_state is None:
                    new_state = dict(self._state)
                new_state[key] = value
                changed = True
        if changed:
            self._state = new_state
            self.stateChanged.emit()
        return changed

    def get(self, key, default=None):
        return self._state.get(key, default)
