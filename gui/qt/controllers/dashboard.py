"""Dashboard: hardware monitor, master controls and logs.

Sampling and display are decoupled:

* ``HardwareMonitor`` (two persistent threads, so the slow GPU/process
  queries never delay the CPU sampler) samples per-core CPU every
  250 ms, RAM every 500 ms, top programs every 1000 ms and GPU every 5 s while
  the Dashboard is on screen. While the window is minimized/hidden or another
  page is shown it keeps only a cheap CPU/RAM sample every second (so a
  restore can show fresh data immediately) and skips the per-process scan and
  the ``typeperf`` GPU query.
* The GUI reads the newest snapshot from a ``LatestValue`` slot on a 250 ms
  timer that runs only while the Dashboard is visible. Nothing is queued per
  sample, so a paused GUI cannot build up an event backlog.
"""

import logging
import queue
import threading
import time
from collections import deque

import psutil
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from core.app_logger import get_logger, logger as base_logger
from core.system_metrics import sample_program_usage, sample_windows_gpu
from optimizer.optimizer_core.cpu_topology import split_p_e_cores

from ..base import StateObject
from ..dispatch import LatestValue
from ..models import LogModel, RowsModel

CPU_INTERVAL = 0.25
RAM_INTERVAL = 0.5
PROCESS_INTERVAL = 1.0
GRAPH_INTERVAL = 0.5
GPU_INTERVAL = 5.0
HIDDEN_INTERVAL = 1.0
GRAPH_POINTS = 120
UI_INTERVAL_MS = 250


class HardwareMonitor:
    """Background sampler writing complete snapshots into a LatestValue."""

    def __init__(self, active_event, stop_event, logger):
        self.active = active_event
        self.stop = stop_event
        self.logger = logger
        self.snapshot = LatestValue()
        self.wake = threading.Event()
        self.slow_wake = threading.Event()
        self._slow_lock = threading.Lock()
        self._slow = {"rows": [], "gpu_percent": None, "gpu_measured": False}
        self._thread = None
        self._process_cache = {}
        self.p_cores = []
        self.e_cores = []
        self.history_cpu = deque(maxlen=GRAPH_POINTS)
        self.history_ram = deque(maxlen=GRAPH_POINTS)

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        # Two threads: the 250 ms CPU/RAM sampler must never wait for the slow
        # samplers (typeperf takes seconds, the process scan about a second).
        self._thread = threading.Thread(target=self._loop, name="hardware-monitor", daemon=True)
        self._slow_thread = threading.Thread(target=self._slow_loop, name="hardware-monitor-slow", daemon=True)
        self._thread.start()
        self._slow_thread.start()

    def poke(self):
        self.wake.set()
        self.slow_wake.set()

    def join(self, timeout=1.0):
        for thread in (self._thread, getattr(self, "_slow_thread", None)):
            if thread and thread.is_alive():
                thread.join(timeout)

    def _slow_loop(self):
        """Top programs every second and GPU every 5 s, only while visible."""
        next_rows = next_gpu = 0.0
        gpu_by_pid = {}
        error_reported = False
        while not self.stop.is_set():
            if not self.active.is_set():
                self.slow_wake.wait(HIDDEN_INTERVAL)
                self.slow_wake.clear()
                continue
            now = time.monotonic()
            try:
                if now >= next_rows:
                    rows = sample_program_usage(gpu_by_pid, self._process_cache)
                    with self._slow_lock:
                        self._slow["rows"] = rows
                    next_rows = time.monotonic() + PROCESS_INTERVAL
                    self.wake.set()  # publish without waiting for the next CPU tick
                if now >= next_gpu and not self.stop.is_set():
                    gpu_percent, gpu_by_pid = sample_windows_gpu()
                    with self._slow_lock:
                        self._slow.update(gpu_percent=gpu_percent, gpu_measured=True)
                    next_gpu = time.monotonic() + GPU_INTERVAL
                    self.wake.set()
                error_reported = False
            except Exception as error:
                if not error_reported:
                    self.logger.debug(f"Program/GPU sampler retrying after error: {error}")
                    error_reported = True
            delay = max(0.05, min(next_rows, next_gpu) - time.monotonic())
            self.slow_wake.wait(delay)
            self.slow_wake.clear()

    def _loop(self):
        # CPU topology is stable for the process lifetime: query it once.
        try:
            self.p_cores, self.e_cores = split_p_e_cores(False, False)
        except Exception as error:
            self.logger.debug(f"CPU topology unavailable: {error}")
            self.p_cores, self.e_cores = list(range(psutil.cpu_count() or 1)), []
        psutil.cpu_percent(interval=None, percpu=True)  # prime counters
        time.sleep(0.1)  # the first reading after priming would be a meaningless 0 %
        state = {"ram_percent": 0.0, "ram_used_gb": 0.0, "ram_total_gb": 0.0}
        next_ram = next_graph = 0.0
        error_reported = False
        while not self.stop.is_set():
            visible = self.active.is_set()
            now = time.monotonic()
            try:
                per_cpu = psutil.cpu_percent(interval=None, percpu=True)
                state["per_cpu"] = per_cpu
                if not visible or now >= next_ram:
                    memory = psutil.virtual_memory()
                    state.update(ram_percent=memory.percent, ram_used_gb=memory.used / 1024 ** 3,
                                 ram_total_gb=memory.total / 1024 ** 3)
                    next_ram = now + RAM_INTERVAL
                if not visible or now >= next_graph:
                    total = sum(per_cpu) / len(per_cpu) if per_cpu else 0.0
                    self.history_cpu.append(round(total, 1))
                    self.history_ram.append(round(state["ram_percent"], 1))
                    next_graph = now + GRAPH_INTERVAL
                snapshot = dict(state)
                with self._slow_lock:
                    snapshot.update(self._slow)
                snapshot["history_cpu"] = list(self.history_cpu)
                snapshot["history_ram"] = list(self.history_ram)
                self.snapshot.put(snapshot)
                error_reported = False
            except Exception as error:
                if not error_reported:
                    self.logger.debug(f"Performance monitor retrying after error: {error}")
                    error_reported = True
            # ``wake`` is set when the Dashboard becomes visible (or on exit)
            # so fast sampling resumes at once instead of after a full second.
            self.wake.wait(CPU_INTERVAL if visible else HIDDEN_INTERVAL)
            self.wake.clear()


class GuiLogHandler(logging.Handler):
    """Collect log records from any thread; the GUI drains them in batches."""

    def __init__(self):
        super().__init__()
        self.pending = queue.SimpleQueue()

    def emit(self, record):
        try:
            self.pending.put((self.category_for(record), self.format(record)))
        except Exception:
            self.handleError(record)

    @staticmethod
    def category_for(record):
        """Same routing as the Tk ``GuiLogHandler``."""
        logger_name = record.name.lower()
        message = record.getMessage().lower()
        if any(component in logger_name for component in ("engine", "youtube", "twitch", "tiktok")):
            return "chat"
        if any(term in message for term in ("bot live chat", "tts", "real-time configuration")):
            return "chat"
        if any(term in message for term in ("[opt]", "optimizer", "cleanup", "junk", "core", "auto-shutdown")):
            return "optimizer"
        return None


class DashboardController(StateObject):
    graphChanged = Signal()

    def __init__(self, app, chat_service, optimizer_service):
        super().__init__(app)
        self.app = app
        self.chat = chat_service
        self.optimizer = optimizer_service
        self.logger = get_logger("Logic")
        self._optimizer_p = 0
        self._optimizer_e = 0
        self._history_cpu = []
        self._history_ram = []
        self._seen_version = -1
        self._last_rows = None
        self.processes = RowsModel(("name", "cpu", "ram", "ramMb", "gpu"), self)
        self.logs = {key: LogModel(parent=self) for key in ("all", "chat", "optimizer")}

        self._active = threading.Event()
        self._stop = threading.Event()
        self.monitor = HardwareMonitor(self._active, self._stop, self.logger)

        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(UI_INTERVAL_MS)
        self._ui_timer.timeout.connect(self._pull_snapshot)

        self.log_handler = GuiLogHandler()
        self.log_handler.setFormatter(logging.Formatter("%(asctime)s: %(message)s", datefmt="%H:%M:%S"))
        self._log_timer = QTimer(self)
        self._log_timer.timeout.connect(self._drain_logs)

        self.update_state(
            p_usage=-1.0, e_usage=-1.0, p_count="", e_count="", ram_percent=0.0, ram_detail="--",
            gpu_percent=-1.0, gpu_detail="--", has_e_cores=False,
        )
        self.refresh_services()

    # ---------------------------------------------------------- lifecycle
    def start(self):
        base_logger.addHandler(self.log_handler)
        self._log_timer.start(100)
        self.monitor.start()
        self.update_topology()
        self._sync_activity()

    def shutdown(self):
        self._stop.set()
        self.monitor.poke()
        self._ui_timer.stop()
        self._log_timer.stop()
        base_logger.removeHandler(self.log_handler)
        self.monitor.join(0.5)

    def page_shown(self, _first_visit):
        self._sync_activity()

    def ui_active_changed(self, _active):
        self._sync_activity()
        # Keep draining logs while hidden (cheap, bounded models) but slower.
        self._log_timer.setInterval(100 if self.app.ui_active else 500)

    def _sync_activity(self):
        visible = self.app.page_active("dashboard")
        if visible:
            if not self._active.is_set():
                self._active.set()
                self.monitor.poke()
            # Restore path: paint the latest snapshot immediately, no waiting.
            self._pull_snapshot()
            if not self._ui_timer.isActive():
                self._ui_timer.start()
        else:
            self._active.clear()
            self._ui_timer.stop()

    # ----------------------------------------------------------- metrics
    def update_topology(self):
        opt = self.app.opt_config["Settings"]
        exclude_core_0 = opt.getboolean("exclude_core_0", fallback=True)
        disable_smt = opt.getboolean("disable_smt", fallback=False)

        def work():
            p, e = split_p_e_cores(exclude_core_0, disable_smt)
            return len(p), len(e)

        def done(counts):
            self._optimizer_p, self._optimizer_e = counts

        self.app.run_task(work, done)

    def _refresh_mic(self):
        """Phone microphone status for the Dashboard shortcut buttons."""
        mic = getattr(self.app, "mobile_mic", None)
        if mic is None:
            return
        snap = mic.snapshot()
        device = snap.get("device") or {}
        name = device.get("name") or device.get("model") or device.get("serial") or ""
        settings = mic.settings
        self.update_state(
            mic_state=self.app.tr(snap.get("state") or ""),
            mic_streaming=snap.get("state") == "Streaming",
            mic_active=bool(mic.is_mic_active()),
            mic_busy=bool(snap.get("busy")),
            mic_device=name,
            mic_wifi_ip=settings.last_device_ip or "",
        )

    @Slot()
    def _pull_snapshot(self):
        self._refresh_mic()
        version, snapshot = self.monitor.snapshot.get()
        if snapshot is None or version == self._seen_version:
            return
        self._seen_version = version
        tr = self.app.tr
        per_cpu = snapshot.get("per_cpu") or []
        p, e = self.monitor.p_cores, self.monitor.e_cores

        def average(core_ids):
            values = [per_cpu[i] for i in core_ids if 0 <= i < len(per_cpu)]
            return round(sum(values) / len(values)) if values else -1.0

        running = self.optimizer.running
        used = tr("Used")
        gpu = snapshot.get("gpu_percent")
        self.update_state(
            p_usage=float(average(p)), e_usage=float(average(e)), has_e_cores=bool(e),
            p_count=f"{used} {self._optimizer_p if running else 0} / {len(p)}",
            e_count=f"{used} {self._optimizer_e if running else 0} / {len(e)}",
            ram_percent=round(snapshot["ram_percent"]),
            ram_detail=f"{snapshot['ram_used_gb']:.1f} / {snapshot['ram_total_gb']:.1f} GB",
            gpu_percent=-1.0 if gpu is None else float(round(gpu)),
            gpu_detail=(tr("Per-program GPU") if gpu is not None
                        else tr("GPU counters unavailable") if snapshot.get("gpu_measured") else tr("Measuring...")),
        )
        rows = snapshot.get("rows") or []
        if rows is not self._last_rows:
            self._last_rows = rows
            self.processes.set_rows([
                {"name": r["name"], "cpu": round(r["cpu"], 1), "ram": round(r["ram"], 1),
                 "ramMb": round(r["ram_mb"]), "gpu": round(r["gpu"], 1)} for r in rows
            ])
        history_cpu, history_ram = snapshot.get("history_cpu", []), snapshot.get("history_ram", [])
        if history_cpu != self._history_cpu or history_ram != self._history_ram:
            self._history_cpu, self._history_ram = history_cpu, history_ram
            self.graphChanged.emit()

    def _get_history_cpu(self):
        return self._history_cpu

    def _get_history_ram(self):
        return self._history_ram

    historyCpu = Property("QVariantList", _get_history_cpu, notify=graphChanged)
    historyRam = Property("QVariantList", _get_history_ram, notify=graphChanged)

    def _get_process_model(self):
        return self.processes

    processModel = Property(QObject, _get_process_model, constant=True)

    # -------------------------------------------------------------- logs
    @Slot()
    def _drain_logs(self):
        batches = {key: [] for key in self.logs}
        for _ in range(400):
            try:
                category, message = self.log_handler.pending.get_nowait()
            except queue.Empty:
                break
            batches["all"].append(message)
            if category in batches and category != "all":
                batches[category].append(message)
        for key, lines in batches.items():
            if lines:
                self.logs[key].append_lines(lines)

    def _log_all(self):
        return self.logs["all"]

    def _log_chat(self):
        return self.logs["chat"]

    def _log_optimizer(self):
        return self.logs["optimizer"]

    logAll = Property(QObject, _log_all, constant=True)
    logChat = Property(QObject, _log_chat, constant=True)
    logOptimizer = Property(QObject, _log_optimizer, constant=True)

    @Slot(str)
    def clearLog(self, key):
        model = self.logs.get(key)
        if model is not None:
            model.clear()

    # ---------------------------------------------------------- controls
    def refresh_services(self):
        tts, opt = self.chat.running, self.optimizer.running
        self.update_state(
            tts_running=tts, tts_busy=self.chat.busy,
            opt_running=opt, opt_busy=self.optimizer.busy,
            status="RUNNING" if tts or opt else "IDLE",
        )

    @Slot()
    def toggleTts(self):
        self.chat.toggle(on_cleared_log=None if self.chat.running else lambda: self.logs["chat"].clear())

    @Slot()
    def toggleOptimizer(self):
        self.optimizer.toggle()

    def apply_language(self):
        self._seen_version = -1
        self._pull_snapshot()
