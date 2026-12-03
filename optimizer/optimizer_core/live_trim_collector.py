"""In-memory frametime telemetry for Adaptive Stability."""

import csv
import json
import os
import subprocess
import threading
import time
import tempfile
from collections import deque
from statistics import median, pvariance

from .hwinfo_sensors import read_hwinfo_sensors


class LiveTrimCollector:
    """Collect PresentMon CSV output without creating a telemetry file."""

    def __init__(self, process_id=None, process_name=None, executable=None, executable_candidates=(), debug_interval=60):
        self.process_id = process_id
        self.process_name = process_name
        self.executable = executable
        self.executable_candidates = tuple(executable_candidates)
        self.process = None
        self.stop_event = threading.Event()
        self.samples = deque(maxlen=2400)
        self.lock = threading.Lock()
        self.thread = None
        self.debug_interval = debug_interval
        self._last_debug_write = 0.0

    @property
    def debug_path(self):
        return os.path.join(tempfile.gettempdir(), "TDitbam", "live_trim_test.json")

    def _write_debug(self, payload):
        now = time.time()
        if now - self._last_debug_write < self.debug_interval:
            return
        self._last_debug_write = now
        directory = os.path.dirname(self.debug_path)
        try:
            os.makedirs(directory, exist_ok=True)
            temp_path = self.debug_path + ".tmp"
            with open(temp_path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
            os.replace(temp_path, self.debug_path)
        except OSError:
            return

    @staticmethod
    def foreground_process_id():
        if os.name != "nt":
            return None
        try:
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == os.getpid():
                return None
            return pid.value or None
        except (AttributeError, OSError):
            return None

    @staticmethod
    def game_process_id():
        """Choose a visible game process when Apply is clicked from the app."""
        pid = LiveTrimCollector.foreground_process_id()
        if pid:
            try:
                import psutil
                name = (psutil.Process(pid).name() or "").casefold()
                excluded = {"streamersuite.exe", "python.exe", "pythonw.exe", "powershell.exe",
                            "pwsh.exe", "cmd.exe", "explorer.exe", "dwm.exe", "hwinfo64.exe"}
                if name and name not in excluded:
                    return pid
            except (ImportError, OSError, psutil.Error):
                pass
        try:
            import psutil
            names = ("blackdesert64.exe", "eldenring.exe", "helldivers2.exe",
                     "valorant-win64-shipping.exe", "cs2.exe", "fortniteclient-win64-shipping.exe")
            for process in psutil.process_iter(("pid", "name")):
                if (process.info.get("name") or "").casefold() in names:
                    return process.info["pid"]
        except (ImportError, OSError):
            pass
        return None

    @staticmethod
    def game_process_name():
        names = ("BlackDesert64.exe", "eldenring.exe", "helldivers2.exe",
                 "VALORANT-Win64-Shipping.exe", "cs2.exe",
                 "FortniteClient-Win64-Shipping.exe")
        try:
            import psutil
            for process in psutil.process_iter(("name",)):
                if (process.info.get("name") or "").casefold() in {name.casefold() for name in names}:
                    return process.info.get("name")
        except (ImportError, OSError, psutil.Error):
            pass
        return None

    @staticmethod
    def find_presentmon():
        candidates = []
        if os.name == "nt":
            candidates.extend((
                r"C:\Program Files\NVIDIA Corporation\FrameViewSDK\bin\PresentMon_x64.exe",
                r"C:\Program Files (x86)\RivaTuner Statistics Server\Plugins\Client\PresentMonDataProvider\PresentMon-2.3.1-x64.exe",
            ))
        for path in candidates:
            if os.path.isfile(path):
                return path
        return None

    def start(self):
        if self.thread and self.thread.is_alive():
            return True
        path = self.find_presentmon()
        if not path or (not self.process_id and not self.process_name):
            return False
        selector = (["--process_id", str(self.process_id)] if self.process_id
                    else ["--process_name", self.process_name])
        args = [path, *selector, "--output_stdout", "--no_csv",
                "--no_console_stats", "--exclude_dropped", "--no_track_gpu",
                "--terminate_on_proc_exit"]
        try:
            self.process = subprocess.Popen(args, stdout=subprocess.PIPE,
                                            stderr=subprocess.DEVNULL, text=True,
                                            encoding="utf-8", errors="replace",
                                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                            bufsize=1)
        except OSError:
            return False
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._read, name="live-trim-presentmon", daemon=True)
        self.thread.start()
        return True

    def _read(self):
        try:
            header = None
            for line in self.process.stdout:
                if self.stop_event.is_set():
                    break
                line = line.strip()
                if not line:
                    continue
                if header is None:
                    if "MsBetweenPresents" in line or "MsUntilRenderComplete" in line:
                        header = next(csv.reader([line]))
                    continue
                values = next(csv.reader([line]))
                row = dict(zip(header, values))
                raw = row.get("MsBetweenPresents") or row.get("MsUntilRenderComplete")
                try:
                    frame_ms = float(raw)
                except (TypeError, ValueError):
                    continue
                if 0 < frame_ms < 2000:
                    with self.lock:
                        self.samples.append(frame_ms)
        except (OSError, ValueError, csv.Error):
            return
        finally:
            if self.process and self.process.stdout:
                try:
                    self.process.stdout.close()
                except OSError:
                    pass

    def sample(self):
        with self.lock:
            values = list(self.samples)
            self.samples.clear()
        if len(values) < 30:
            return None
        middle = median(values)
        if middle <= 0:
            return None
        sensors = read_hwinfo_sensors()
        payload = {
            "timestamp": time.time(),
            "thermal_throttling": bool(sensors.get("thermal_throttling", False)),
            "power_limit_throttling": bool(sensors.get("power_limit_throttling", False)),
            "cpu_bound": self._cpu_bound(values),
            "spike_ratio": sum(value > middle * 2 for value in values) / len(values),
            "frametime_variance_ms2": pvariance(values),
        }
        self._write_debug(payload)
        return payload

    @staticmethod
    def _cpu_bound(values):
        # A conservative fallback until GPU utilization is available.
        return median(values) >= 8.0

    def stop(self):
        self.stop_event.set()
        if self.process:
            try:
                self.process.terminate()
                self.process.wait(timeout=1)
            except OSError:
                pass
            except subprocess.TimeoutExpired:
                self.process.kill()
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join(timeout=1)
        self.process = None
