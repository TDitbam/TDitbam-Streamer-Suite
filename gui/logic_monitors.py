"""Dashboard monitors: CPU topology usage and system metrics, sampled off the Tk thread.

Mixed into gui.logic.AppLogic.
"""

import threading
import time
import psutil
from tkinter import TclError
from core.system_metrics import sample_program_usage, sample_windows_gpu
from optimizer.optimizer_core.cpu_topology import split_p_e_cores


class MonitorsMixin:
    def start_cpu_monitor(self):
        """Sample per-core CPU usage off the Tk main thread."""
        if self._cpu_monitor_thread and self._cpu_monitor_thread.is_alive():
            return
        self.app.cpu_monitor_stop_event.clear()
        exclude_core_0 = self.app.opt_exclude_c0.get()
        disable_smt = self.app.opt_disable_smt.get()

        def monitor():
            # CPU topology is stable for the lifetime of the process, so do
            # the Windows API query once instead of on every UI refresh.
            p_cores, e_cores = split_p_e_cores(False, False)
            optimizer_p, optimizer_e = split_p_e_cores(exclude_core_0, disable_smt)
            self._optimizer_p_core_count = len(optimizer_p)
            self._optimizer_e_core_count = len(optimizer_e)
            psutil.cpu_percent(interval=None, percpu=True)  # Prime counters.
            while not self.app.cpu_monitor_stop_event.wait(1.0):
                if not self.app.dashboard_metrics_active.is_set():
                    continue
                per_cpu = psutil.cpu_percent(interval=None, percpu=True)
                if self.app.cpu_monitor_stop_event.is_set():
                    break
                try:
                    queued = self.app.call_in_ui(
                        lambda p=p_cores, e=e_cores, usage=per_cpu:
                            self._render_cpu_stats(p, e, usage)
                    )
                    if not queued:
                        break
                except (RuntimeError, TclError):
                    break

        self._cpu_monitor_thread = threading.Thread(target=monitor, daemon=True)
        self._cpu_monitor_thread.start()

    def update_topology_stats(self):
        """Refresh the effective Optimizer pools without blocking Tk."""
        exclude_core_0 = self.app.opt_exclude_c0.get()
        disable_smt = self.app.opt_disable_smt.get()
        self._topology_refresh_id += 1
        refresh_id = self._topology_refresh_id

        def refresh():
            p_cores, e_cores = split_p_e_cores(exclude_core_0, disable_smt)
            if refresh_id != self._topology_refresh_id:
                return
            self._optimizer_p_core_count = len(p_cores)
            self._optimizer_e_core_count = len(e_cores)

        threading.Thread(target=refresh, daemon=True).start()

    def _render_cpu_stats(self, p, e, per_cpu):
        """Render a prepared CPU sample on Tk's UI thread."""

        def average_usage(core_ids):
            values = [per_cpu[index] for index in core_ids if 0 <= index < len(per_cpu)]
            return sum(values) / len(values) if values else None

        p_usage = average_usage(p)
        e_usage = average_usage(e)
        dashboard = self.app.frames["dashboard"]
        dashboard.pcore_lbl.configure(text=f"{p_usage:.0f}%" if p_usage is not None else "N/A")
        dashboard.ecore_lbl.configure(text=f"{e_usage:.0f}%" if e_usage is not None else "N/A")
        used = self.app.tr("Used")
        optimizer_p_count = self._optimizer_p_core_count if self.app.opt_running else 0
        optimizer_e_count = self._optimizer_e_core_count if self.app.opt_running else 0
        dashboard.pcore_count_lbl.configure(
            text=f"{used} {optimizer_p_count} / {len(p)}"
        )
        dashboard.ecore_count_lbl.configure(
            text=f"{used} {optimizer_e_count} / {len(e)}"
        )

    def start_system_metrics_monitor(self):
        """Collect RAM, GPU and per-program usage without blocking Tk."""
        if self._system_metrics_thread and self._system_metrics_thread.is_alive():
            return

        def monitor():
            error_reported = False
            last_gpu_sample = 0.0
            gpu_usage = None
            gpu_by_pid = {}
            while not self.app.cpu_monitor_stop_event.is_set():
                if not self.app.dashboard_metrics_active.is_set():
                    if self.app.cpu_monitor_stop_event.wait(0.25):
                        break
                    continue
                try:
                    memory = psutil.virtual_memory()
                    now = time.monotonic()
                    if now - last_gpu_sample >= 5.0:
                        gpu_usage, gpu_by_pid = sample_windows_gpu()
                        last_gpu_sample = time.monotonic()
                    rows = sample_program_usage(gpu_by_pid, self._process_cpu_cache)
                    snapshot = {
                        "ram_percent": memory.percent,
                        "ram_used_gb": memory.used / (1024 ** 3),
                        "ram_total_gb": memory.total / (1024 ** 3),
                        "gpu_percent": gpu_usage,
                        "rows": rows,
                    }
                    if self.app.cpu_monitor_stop_event.is_set():
                        break
                    try:
                        queued = self.app.call_in_ui(
                            lambda data=snapshot: self._render_system_metrics(data)
                        )
                        if not queued:
                            break
                    except (RuntimeError, TclError):
                        break
                    error_reported = False
                except Exception as error:
                    # The process may be closing or Windows counters may be
                    # temporarily unavailable; the next cycle retries cleanly.
                    if not error_reported:
                        self.logger.debug(f"Performance monitor retrying after error: {error}")
                        error_reported = True
                if self.app.cpu_monitor_stop_event.wait(2.0):
                    break

        self._system_metrics_thread = threading.Thread(target=monitor, daemon=True)
        self._system_metrics_thread.start()

    def _render_system_metrics(self, snapshot):
        """Render a complete metrics snapshot on Tk's UI thread."""
        dashboard = self.app.frames.get("dashboard")
        if dashboard is None or not dashboard.winfo_exists():
            return

        dashboard.ram_lbl.configure(text=f"{snapshot['ram_percent']:.0f}%")
        dashboard.ram_detail_lbl.configure(
            text=f"{snapshot['ram_used_gb']:.1f} / {snapshot['ram_total_gb']:.1f} GB"
        )
        gpu_percent = snapshot["gpu_percent"]
        if gpu_percent is None:
            dashboard.gpu_lbl.configure(text="N/A")
            dashboard.gpu_detail_lbl.configure(text=self.app.tr("GPU counters unavailable"))
        else:
            dashboard.gpu_lbl.configure(text=f"{gpu_percent:.0f}%")
            dashboard.gpu_detail_lbl.configure(text=self.app.tr("Per-program GPU"))
        dashboard.render_process_usage(snapshot["rows"])
