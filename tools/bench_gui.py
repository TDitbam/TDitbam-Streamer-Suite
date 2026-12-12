"""Measure Streamer Suite's GUI: startup, idle cost and minimize/restore latency.

Runs the app from source in a separate process with an isolated APPDATA
folder and its own single-instance name, so an installed copy can keep
running. Nothing is elevated and no Windows settings are changed. Only real
measurements are written; a metric that cannot be measured is reported as
``null`` with the reason.

Usage (Windows, from the repository root):

    .venv\\Scripts\\python.exe tools\\bench_gui.py --ui qml --cycles 100
    .venv\\Scripts\\python.exe tools\\bench_gui.py --ui legacy --cycles 100

Restore metrics per cycle (window minimized with SW_SHOWMINNOACTIVE, then
restored with SW_SHOWNOACTIVATE so the benchmark never steals focus):

* ``show_ms``: the synchronous ShowWindow call (the app's message loop has
  processed the restore messages);
* ``responsive_ms``: until a WM_NULL round trip succeeds afterwards;
* ``visual_ms``: until a static part of the sidebar is back on screen with
  the same pixels as before minimizing (includes DWM composition and the
  Windows restore animation, which is the same for both UIs).

All code is Python 3.9 compatible.
"""

import argparse
import configparser
import ctypes
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes

import psutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32

SW_SHOWNOACTIVATE = 4
SW_SHOWMINNOACTIVE = 7
WM_NULL = 0x0000
WM_CLOSE = 0x0010
SMTO_ABORTIFHUNG = 0x0002
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
SRCCOPY = 0x00CC0020

user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                                       wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, wintypes.UINT]
user32.GetGuiResources.argtypes = [wintypes.HANDLE, wintypes.DWORD]
user32.GetDC.restype = wintypes.HDC
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]
user32.GetDC.argtypes = [wintypes.HWND]
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HDC,
                         ctypes.c_int, ctypes.c_int, wintypes.DWORD]
gdi32.GetBitmapBits.argtypes = [wintypes.HBITMAP, ctypes.c_long, ctypes.c_void_p]


def set_dpi_aware():
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


# ----------------------------------------------------------------- windows
def process_tree(pid):
    try:
        root = psutil.Process(pid)
        return [root] + root.children(recursive=True)
    except psutil.Error:
        return []


def find_window(pids, title="Streamer Suite"):
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _param):
        if not user32.IsWindowVisible(hwnd):
            return True
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value in pids:
            buffer = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buffer, 256)
            if buffer.value == title:
                found.append((hwnd, owner.value))
        return True

    user32.EnumWindows(callback, 0)
    return found[0] if found else (None, None)


def ping(hwnd, timeout_ms=5000):
    result = ctypes.c_size_t()
    return bool(user32.SendMessageTimeoutW(hwnd, WM_NULL, 0, 0, SMTO_ABORTIFHUNG, timeout_ms, ctypes.byref(result)))


def window_rect(hwnd):
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect


class ScreenProbe:
    """Copy a small screen region quickly (BitBlt into a reusable bitmap)."""

    def __init__(self, x, y, width, height):
        self.x, self.y, self.w, self.h = x, y, width, height
        self.screen = user32.GetDC(None)
        self.mem = gdi32.CreateCompatibleDC(self.screen)
        self.bitmap = gdi32.CreateCompatibleBitmap(self.screen, width, height)
        gdi32.SelectObject(self.mem, self.bitmap)
        self.size = width * height * 4
        self.buffer = ctypes.create_string_buffer(self.size)

    def grab(self):
        gdi32.BitBlt(self.mem, 0, 0, self.w, self.h, self.screen, self.x, self.y, SRCCOPY)
        gdi32.GetBitmapBits(self.bitmap, self.size, self.buffer)
        return self.buffer.raw

    def close(self):
        gdi32.DeleteObject(self.bitmap)
        gdi32.DeleteDC(self.mem)
        user32.ReleaseDC(None, self.screen)


# ------------------------------------------------------------- statistics
def summary(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    ordered = sorted(values)
    p95 = ordered[min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))]
    return {"n": len(values), "avg": round(statistics.mean(values), 2), "median": round(statistics.median(values), 2),
            "p95": round(p95, 2), "max": round(max(values), 2), "min": round(min(values), 2)}


def process_stats(proc):
    info = {}
    try:
        memory = proc.memory_full_info()
        info["rss_mb"] = round(memory.rss / 1048576, 1)
        info["private_mb"] = round(getattr(memory, "private", memory.uss) / 1048576, 1)
        info["threads"] = proc.num_threads()
        info["handles"] = proc.num_handles()
        handle = kernel32.OpenProcess(0x1000, False, proc.pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if handle:
            info["gdi_objects"] = user32.GetGuiResources(handle, 0)
            info["user_objects"] = user32.GetGuiResources(handle, 1)
            kernel32.CloseHandle(handle)
    except psutil.Error as error:
        info["error"] = str(error)
    return info


def cpu_over(proc, seconds):
    """Average CPU % of one core over ``seconds`` (same scale as Task Manager x cores)."""
    try:
        start = proc.cpu_times()
        time.sleep(seconds)
        end = proc.cpu_times()
    except psutil.Error:
        return None
    used = (end.user - start.user) + (end.system - start.system)
    return round(used / seconds * 100.0 / (psutil.cpu_count() or 1), 3)


def gpu_usage(pid, samples=3):
    """Busiest GPU engine % and dedicated VRAM of ``pid`` from Windows counters."""
    from core.system_metrics import sample_windows_gpu

    engine = []
    for _ in range(samples):
        _total, by_pid = sample_windows_gpu()
        engine.append(float(by_pid.get(pid, 0.0)))
    vram = None
    try:
        out = subprocess.run(
            [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "typeperf.exe"),
             r"\GPU Process Memory(*)\Dedicated Usage", "-sc", "1"],
            capture_output=True, text=True, timeout=15, creationflags=0x08000000).stdout
        lines = [line for line in out.splitlines() if line.startswith('"')]
        if len(lines) >= 2:
            import csv

            headers = next(csv.reader([lines[0]]))
            values = next(csv.reader([lines[-1]]))
            total = 0.0
            for header, value in zip(headers[1:], values[1:]):
                if f"pid_{pid}_" in header.lower():
                    try:
                        total += float(value)
                    except ValueError:
                        pass
            vram = round(total / 1048576, 1)
    except Exception:
        vram = None
    return {"engine_percent_avg": round(statistics.mean(engine), 2) if engine else None, "vram_dedicated_mb": vram}


# --------------------------------------------------------------- the app
def prepare_appdata(base):
    app_dir = os.path.join(base, "TDitbam-Streamer-Suite")
    os.makedirs(app_dir, exist_ok=True)
    config = configparser.ConfigParser()
    config["settings"] = {
        "language": "en-US", "windows_notifications": "False", "auto_check_updates": "False",
        "auto_start_optimizer": "False", "minimize_to_tray": "False", "start_minimized": "False",
        "run_on_startup": "False",
    }
    config["mobile_microphone"] = {"auto_detect": "False", "auto_connect": "False", "auto_reconnect": "False",
                                   "auto_start": "False", "voice_alerts": "False"}
    with open(os.path.join(app_dir, "config.ini"), "w", encoding="utf-8") as handle:
        config.write(handle)
    return app_dir


def launch(ui, appdata, extra_env=None):
    env = dict(os.environ)
    env.update(APPDATA=appdata, STREAMER_SUITE_NO_ELEVATE="1", STREAMER_SUITE_INSTANCE="StreamerSuiteBench")
    env.pop("STREAMER_SUITE_UI", None)
    env.update(extra_env or {})
    args = [sys.executable, os.path.join(ROOT, "main.py")]
    if ui == "legacy":
        args.append("--legacy-ui")
    started = time.perf_counter()
    child = subprocess.Popen(args, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return child, started


def wait_for_window(child, started, timeout=60.0):
    while time.perf_counter() - started < timeout:
        if child.poll() is not None:
            raise RuntimeError(f"app exited early with code {child.returncode}")
        pids = {p.pid for p in process_tree(child.pid)}
        hwnd, pid = find_window(pids)
        if hwnd:
            visible_at = time.perf_counter()
            ping(hwnd)
            return hwnd, pid, (visible_at - started) * 1000, (time.perf_counter() - started) * 1000
        time.sleep(0.01)
    raise RuntimeError("window did not appear")


def wait_static(probe, timeout=20.0, stable=3, interval=0.3):
    """Wait until the probed region stops changing and return its pixels."""
    last, count, deadline = None, 0, time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        pixels = probe.grab()
        count = count + 1 if pixels == last else 0
        if count >= stable:
            return pixels
        last = pixels
        time.sleep(interval)
    return last


def close_app(child, hwnd):
    if hwnd:
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    try:
        child.wait(20)
    except subprocess.TimeoutExpired:
        for proc in reversed(process_tree(child.pid)):
            try:
                proc.kill()
            except psutil.Error:
                pass
        child.wait(10)


def measure_restore(hwnd, probe, reference, cycles, settle=0.45, timeout=3.0):
    rows = []
    for index in range(cycles):
        user32.ShowWindow(hwnd, SW_SHOWMINNOACTIVE)
        time.sleep(settle)
        t0 = time.perf_counter()
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
        t_show = time.perf_counter()
        responsive = ping(hwnd, 5000)
        t_ping = time.perf_counter()
        visual = None
        while time.perf_counter() - t0 < timeout:
            if probe.grab() == reference:
                visual = (time.perf_counter() - t0) * 1000
                break
        rows.append({"cycle": index + 1, "show_ms": round((t_show - t0) * 1000, 2),
                     "responsive_ms": round((t_ping - t0) * 1000, 2) if responsive else None,
                     "visual_ms": round(visual, 2) if visual is not None else None})
        time.sleep(0.15)
    return rows


def run(args):
    set_dpi_aware()
    work = tempfile.mkdtemp(prefix="ss-bench-")
    result = {"ui": args.ui, "python": sys.version.split()[0], "cycles": args.cycles, "machine": {
        "cpu": f"{psutil.cpu_count(logical=False)}C/{psutil.cpu_count()}T",
        "ram_gb": round(psutil.virtual_memory().total / 1024 ** 3, 1)}, "limitations": []}
    try:
        appdata = os.path.join(work, "appdata")
        prepare_appdata(appdata)
        # ---- startup (separate short runs)
        visible, responsive = [], []
        for _ in range(args.startups):
            child, started = launch(args.ui, appdata)
            hwnd, _pid, t_visible, t_responsive = wait_for_window(child, started)
            visible.append(t_visible)
            responsive.append(t_responsive)
            # Let the startup timers (last one at 2.2 s) run before closing:
            # closing the legacy Tk window earlier makes a pending timer fail.
            time.sleep(3.0)
            close_app(child, hwnd)
            time.sleep(1.0)
        result["startup_window_visible_ms"] = summary(visible)
        result["startup_responsive_ms"] = summary(responsive)

        # ---- one long run for idle cost and restore latency
        child, started = launch(args.ui, appdata)
        hwnd = None
        try:
            hwnd, pid, _v, _r = wait_for_window(child, started)
            measure_long_run(args, result, hwnd, pid)
        finally:
            if hwnd:
                user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
            close_app(child, hwnd)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return result


def measure_long_run(args, result, hwnd, pid):
    if True:
        proc = psutil.Process(pid)
        user32.SetWindowPos(hwnd, HWND_TOPMOST, 40, 40, 0, 0, SWP_NOSIZE | SWP_NOACTIVATE)
        time.sleep(args.settle)
        rect = window_rect(hwnd)
        # Static sidebar area with the logo and "STREAMER SUITE" text.
        probe = ScreenProbe(rect.left + 24, rect.top + 70, 140, 40)
        reference = wait_static(probe)
        result["visible_idle"] = process_stats(proc)
        result["visible_idle"]["cpu_percent"] = cpu_over(proc, args.idle_seconds)
        result["visible_idle"]["gpu"] = gpu_usage(pid)
        user32.ShowWindow(hwnd, SW_SHOWMINNOACTIVE)
        time.sleep(2.0)
        result["minimized_idle"] = process_stats(proc)
        result["minimized_idle"]["cpu_percent"] = cpu_over(proc, args.idle_seconds)
        result["minimized_idle"]["gpu"] = gpu_usage(pid)
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
        time.sleep(1.5)
        reference = wait_static(probe) or reference

        rows = measure_restore(hwnd, probe, reference, args.cycles)
        probe.close()
        result["restore"] = {key: summary([r[key] for r in rows]) for key in ("show_ms", "responsive_ms", "visual_ms")}
        result["restore"]["visual_timeouts"] = sum(1 for r in rows if r["visual_ms"] is None)
        result["restore_cycles"] = rows
        result["after_cycles"] = process_stats(proc)
        result["limitations"].append(
            "visual_ms includes the Windows minimize/restore animation and DWM composition (identical for both UIs).")
        result["limitations"].append("GPU engine % and VRAM come from Windows GPU performance counters (typeperf).")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--ui", choices=("qml", "legacy"), default="qml")
    parser.add_argument("--cycles", type=int, default=100)
    parser.add_argument("--startups", type=int, default=3)
    parser.add_argument("--settle", type=float, default=8.0)
    parser.add_argument("--idle-seconds", type=float, default=15.0)
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    if os.name != "nt":
        sys.exit("Windows only")
    result = run(args)
    text = json.dumps(result, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text)
    summary_only = {k: v for k, v in result.items() if k != "restore_cycles"}
    print(json.dumps(summary_only, indent=2))


if __name__ == "__main__":
    main()
