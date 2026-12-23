"""Keep Screen Share and the Phone Webcam on the phone's current connection.

The Mobile Microphone controller decides the transport (USB first, Wi-Fi
backup). When it moves, or when a scrcpy window drops because the cable was
pulled, the process is started again on the transport now in use. A window
the user closes (scrcpy exit code 0) is left closed.
"""

import threading
import time

from .camera import FAILED, RUNNING, STOPPED

RETRY_S = 3.0
MAX_RETRIES = 10


class PhoneProcessFollower:
    def __init__(self, process, current_serial, start, announce, keys, log=None, clock=time.monotonic):
        """``start(serial)`` starts ``process`` on ``serial`` (blocking is fine:
        it runs on a helper thread). ``keys`` = (started, stopped, error)."""
        self.process = process
        self._current_serial = current_serial
        self._start = start
        self._announce = announce
        self._keys = keys
        self._log = log or (lambda level, message: None)
        self._clock = clock
        self.want = False
        self._last_state = process.state
        self._last_try = -RETRY_S
        self._retries = 0
        self._busy = threading.Lock()

    def started(self):
        self.want = True
        self._retries = 0

    def stopped(self):
        self.want = False

    def restart(self, reason):
        """Start the running process again, e.g. with changed settings."""
        serial = self._current_serial()
        if self.want and serial and self.process.active and not self._busy.locked():
            self._restart(serial, reason)

    def poll(self):
        """Call regularly from the UI tick."""
        process = self.process
        state = process.state
        if state != self._last_state:
            self._on_state(state)
            self._last_state = state
        if not self.want or self._busy.locked():
            return
        serial = self._current_serial()
        now = self._clock()
        if not serial or now - self._last_try < RETRY_S:
            return
        if process.active and process.serial and process.serial != serial:
            self._restart(serial, f"connection changed to {serial}")
        elif not process.active and state == FAILED:
            if self._retries >= MAX_RETRIES:
                self.want = False
                self._announce(self._keys[2])
                self._log("error", f"{process.TITLE}: gave up after {MAX_RETRIES} restarts")
                return
            self._restart(serial, "restarting after it stopped")

    def _on_state(self, state):
        started, stopped, _error = self._keys
        if state == RUNNING:
            self._retries = 0
            self._announce(started)
        elif state == STOPPED:
            if self.want and self.process.exit_code == 0 and not self._busy.locked():
                self.want = False  # the user closed the window
            if not self.want:
                self._announce(stopped)

    def _restart(self, serial, reason):
        self._last_try = self._clock()
        self._retries += 1
        self._log("info", f"{self.process.TITLE}: {reason}")

        def run():
            with self._busy:
                if self.process.active:
                    self.process.stop()
                if self.want:
                    self._start(serial)

        threading.Thread(target=run, name="phone-follow", daemon=True).start()
