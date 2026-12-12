"""Thread-safe hand-off from worker threads to the Qt GUI thread.

Workers never touch QML objects. They either

* post a callback with ``Dispatcher.call_in_ui`` (queued Qt signal), or
* write the newest value into a ``LatestValue`` slot that a GUI timer reads
  (coalescing: only the latest snapshot survives, so a paused or slow GUI
  can never build up a backlog of updates).

``TaskPool`` is a small persistent pool for short blocking jobs (PowerShell,
schtasks, file I/O, ADB queries). Threads are created once and reused.
"""

import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, Qt, Signal, Slot

log = logging.getLogger("ChatTTS.Qt")


class Dispatcher(QObject):
    """Run callables on the thread that owns this object (the GUI thread)."""

    _post = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._closed = threading.Event()
        # QueuedConnection: the slot always runs from the GUI event loop,
        # even when the signal is emitted on the GUI thread itself.
        self._post.connect(self._run, Qt.QueuedConnection)

    def call_in_ui(self, callback):
        if self._closed.is_set():
            return False
        self._post.emit(callback)
        return True

    def close(self):
        self._closed.set()

    @property
    def closed(self):
        return self._closed.is_set()

    @Slot(object)
    def _run(self, callback):
        if self._closed.is_set():
            return
        try:
            callback()
        except Exception:
            log.exception("UI callback failed")


class LatestValue:
    """Single-slot mailbox: writers overwrite, the reader takes the newest."""

    __slots__ = ("_lock", "_value", "_version")

    def __init__(self, value=None):
        self._lock = threading.Lock()
        self._value = value
        self._version = 0

    def put(self, value):
        with self._lock:
            self._value = value
            self._version += 1

    def get(self):
        with self._lock:
            return self._version, self._value

    @property
    def version(self):
        with self._lock:
            return self._version


class TaskPool:
    """Persistent worker threads with results delivered on the GUI thread."""

    def __init__(self, dispatcher, workers=4, name="ui-task"):
        self._dispatcher = dispatcher
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix=name)
        self._closed = False

    def run(self, work, done=None, error=None):
        """Run ``work()`` on a worker; call ``done(result)`` / ``error(exc)`` in the UI."""
        if self._closed:
            return None

        def task():
            try:
                result = work()
            except Exception as failure:  # reported on the GUI thread
                if error is not None:
                    # Bind the exception now: Python deletes ``failure`` when
                    # the except block ends, before the GUI runs the callback.
                    self._dispatcher.call_in_ui(lambda failure=failure: error(failure))
                else:
                    log.warning("Background task failed: %s", failure)
                return None
            if done is not None:
                self._dispatcher.call_in_ui(lambda: done(result))
            return result

        try:
            return self._executor.submit(task)
        except RuntimeError:  # executor already shut down
            return None

    def shutdown(self):
        self._closed = True
        self._executor.shutdown(wait=False, cancel_futures=True)
