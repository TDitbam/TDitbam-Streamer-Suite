"""Audio level meter for an endpoint (Windows IAudioMeterInformation).

Reads the peak level Windows already computes for the endpoint, so no
audio is captured, copied or resampled by Streamer Suite. Sampling runs on
one background thread only while the meter is enabled.
"""

import math
import threading
import time

from .core_audio import CoreAudio, CoreAudioError

SAMPLE_INTERVAL_S = 0.05
SILENCE_DBFS = -60.0


def to_dbfs(peak):
    return SILENCE_DBFS if peak <= 0.001 else max(SILENCE_DBFS, 20.0 * math.log10(peak))


class AudioMeter:
    def __init__(self, audio_factory=CoreAudio, interval=SAMPLE_INTERVAL_S):
        self._audio_factory = audio_factory
        self._interval = interval
        self._lock = threading.Lock()
        self._endpoint_id = ""
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = None
        self.peak = 0.0
        self.max_peak = 0.0
        self.error = ""

    def enable(self, endpoint_id):
        with self._lock:
            changed = endpoint_id != self._endpoint_id
            self._endpoint_id = endpoint_id or ""
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="mobile-mic-meter", daemon=True)
            self._thread.start()
        if changed:
            self._wake.set()

    def disable(self):
        with self._lock:
            self._endpoint_id = ""
        self.peak = 0.0
        self._wake.set()

    def shutdown(self):
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=2)

    def reset_max(self):
        self.max_peak = 0.0

    def _run(self):
        audio = None
        meter = None
        current = ""
        try:
            while not self._stop.is_set():
                with self._lock:
                    wanted = self._endpoint_id
                if wanted != current:
                    if meter is not None:
                        meter.close()
                        meter = None
                    current = wanted
                    if wanted:
                        try:
                            audio = audio or self._audio_factory()
                            meter = audio.open_meter(wanted)
                            self.error = ""
                        except (CoreAudioError, OSError) as error:
                            self.error = str(error)
                            meter = None
                if meter is None:
                    self._wake.wait(1.0 if current else None)
                    self._wake.clear()
                    if current and meter is None:
                        current = ""  # retry opening on the next loop
                    continue
                try:
                    value = meter.peak()
                except (CoreAudioError, OSError) as error:
                    self.error = str(error)
                    meter.close()
                    meter = None
                    continue
                self.peak = value
                self.max_peak = max(self.max_peak, value)
                self._wake.wait(self._interval)
                self._wake.clear()
        finally:
            if meter is not None:
                meter.close()
            if audio is not None:
                audio.close()

    def measure(self, endpoint_id, seconds=5.0, stop_event=None):
        """Watch the level for ``seconds``; return the highest peak (0..1)."""
        self.enable(endpoint_id)
        self.reset_max()
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if stop_event is not None and stop_event.wait(0.1):
                break
            if stop_event is None:
                time.sleep(0.1)
        return self.max_peak
