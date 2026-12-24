"""Windows hidden Qt baseline with offline chat and read-only process scans."""
import argparse
import asyncio
import io
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import wave

import psutil

ROOT = Path(__file__).resolve().parents[1]
MODES = ("tray", "chat", "optimizer", "both")


def worker(mode, base):
    sys.path.insert(0, str(ROOT))
    os.environ.update(APPDATA=base, SDL_AUDIODRIVER="dummy", QT_QPA_PLATFORM="offscreen",
                      QSG_RHI_BACKEND="software", PYGAME_HIDE_SUPPORT_PROMPT="1")
    from bench_gui import prepare_appdata
    folder = Path(prepare_appdata(base))
    config = folder / "config.ini"
    config.write_text(config.read_text().replace("start_minimized = False", "start_minimized = True"))
    from PySide6.QtCore import QTimer
    from pygame import mixer
    from PySide6.QtWidgets import QApplication
    from core.tts_engine import ChatTTSEngine
    from gui.qt import app
    from optimizer.optimizer_core import config_loader, optimizer_engine as opt
    config_loader.write_catalog_cache(config_loader.embedded_catalog(),
                                      config_loader.get_popular_games_cache_path())

    engine = ChatTTSEngine()
    counts = dict(clips=0, scans=0, played=0)
    load = opt.load_config
    def read_only_config():
        cfg = load()
        cfg["Settings"]["auto_cleanup"] = "false"
        counts["scans"] += 1
        return cfg
    opt.load_config = read_only_config
    opt.Enforcer.enforce = lambda *args, **kwargs: False
    opt.clean_junk = lambda *args, **kwargs: None
    async def local_audio(text, path):
        await asyncio.sleep(0.1)
        with wave.open(path, "wb") as out:
            out.setparams((1, 2, 22050, 0, "NONE", ""))
            out.writeframes(bytes(44100))
        counts["clips"] += 1
    engine._generate_audio = local_audio
    # The engine names every clip .mp3; these offline ones are WAV.
    load_clip = mixer.music.load
    mixer.music.load = lambda path: load_clip(io.BytesIO(Path(path).read_bytes()), "wav")
    play = engine._play_chat_clip
    def counted_play(*args):
        play(*args)
        counts["played"] += 1
    engine._play_chat_clip = counted_play
    stop = threading.Event()
    thread = threading.Thread(target=opt.optimize_processes, args=(stop, 5), daemon=True)
    def ready(manager):
        if mode in ("chat", "both"):
            engine.start({"voice_provider": "edge", "tts_to_mic": "False"})
            def send():
                engine.msg_queue.put_nowait(dict(author="Offline", message=str(time.monotonic_ns())))
            timer = QTimer(manager.backend)
            timer.timeout.connect(send)
            timer.start(2000)
            send()
        if mode in ("optimizer", "both"):
            thread.start()
        def check():
            if (Path(base) / "stop").exists():
                stop.set()
                QApplication.quit()
        poll = QTimer(manager.backend)
        poll.timeout.connect(check)
        poll.start(1000)
        (Path(base) / "ready").write_text(str(os.getpid()))
    app.WindowManager.create_tray = ready
    app.run(engine, argv=["bench", "--graphics=software"])
    stop.set()
    if thread.is_alive():
        thread.join(3)
    (Path(base) / "counts").write_text(json.dumps(counts))


def measure(mode, seconds):
    with tempfile.TemporaryDirectory() as base:
        with subprocess.Popen([sys.executable, __file__, "--worker", mode, base],
                              cwd=ROOT, stdout=subprocess.DEVNULL) as child:
            try:
                deadline = time.monotonic() + 40
                while not (Path(base) / "ready").exists():
                    if child.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError("Qt startup failed")
                    time.sleep(.1)
                time.sleep(6)
                # On Windows the venv launcher may be a separate parent.
                proc = psutil.Process(int((Path(base) / "ready").read_text()))
                proc.cpu_percent()
                rss, children, child_rss, child_cpu = [], [], [], []
                previous = {}
                started = time.monotonic()
                for _ in range(seconds):
                    time.sleep(1)
                    rss.append(proc.memory_info().rss)
                    group = proc.children(recursive=True)
                    children.append(len(group))
                    mem = cpu = 0
                    for sub in group:
                        try:
                            mem += sub.memory_info().rss
                            cpu += previous.setdefault(sub, sub).cpu_percent()
                        except psutil.Error:
                            continue
                    child_rss.append(mem)
                    child_cpu.append(cpu)
                usage = proc.cpu_percent() / psutil.cpu_count()
                elapsed = time.monotonic() - started
                (Path(base) / "stop").touch()
                if child.wait(timeout=15):
                    raise RuntimeError("Qt worker failed")
                counts = json.loads((Path(base) / "counts").read_text())
                if mode in ("chat", "both") and not counts["played"]:
                    raise RuntimeError("No audio played")
                if mode in ("optimizer", "both") and counts["scans"] < 2:
                    raise RuntimeError("Scan failed")
                return dict(seconds=round(elapsed, 2), cpu_pct=round(usage, 3),
                            rss_mib=round(statistics.mean(rss)/2**20, 1),
                            children_peak=max(children), child_rss_mib=round(statistics.mean(child_rss)/2**20, 1),
                            child_cpu_pct=round(statistics.mean(child_cpu)/psutil.cpu_count(), 3),
                            including_warmup=counts)
            finally:
                if child.poll() is None:
                    child.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=30)
    parser.add_argument("--worker", nargs=2)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.worker:
        worker(*args.worker)
    else:
        import ctypes
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            cpu_name = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        result = dict(cpu=cpu_name, logical=psutil.cpu_count(), windows=platform.version(),
                      screen=[ctypes.windll.user32.GetSystemMetrics(i) for i in (0, 1)],
                      plan=subprocess.check_output(["powercfg", "/getactivescheme"]).decode("oem", "replace").strip(),
                      workload="hidden Qt offscreen, dummy audio 1s/2s, no network, optimizer scan only")
        for mode in MODES:
            result[mode] = measure(mode, args.seconds)
            print(mode, result[mode], flush=True)
            if args.out:
                args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
