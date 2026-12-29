"""Junk cleanup with its memory: when the graphics caches were last removed and
what the last automatic cleanup did.

``StreamerSuite.exe --cleanup`` (Windows Task Scheduler) ends in ``main``. It
must not touch the app's settings or log files, which a running copy may own.
"""

import json
import os
import tempfile
from datetime import datetime, timedelta

from .cleaner import clean_junk
from .config_loader import get_opt_config_path, get_popular_games_cache_path
from .game_catalog import GameCatalogError, embedded_catalog, flatten_catalog, load_catalog_cache

# Games build these caches again, which costs loading time and stutter, so they
# are removed only once a week. An hour of slack keeps a daily schedule from
# slipping to the eighth day.
GRAPHICS_EVERY = timedelta(days=7)
_SLACK = timedelta(hours=1)
MAX_LINES = 300


def state_path():
    return os.path.join(os.path.dirname(get_opt_config_path()), "cleanup_state.json")


def load_state():
    try:
        with open(state_path(), encoding="utf-8") as file:
            state = json.load(file)
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def _update_state(**values):
    path = state_path()
    state = {**load_state(), **values}
    handle, partial = tempfile.mkstemp(prefix="cleanup_state_", suffix=".tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(state, file, ensure_ascii=False)
        os.replace(partial, path)
    except OSError:
        os.remove(partial)
        raise


def read_time(text):
    try:
        return datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def next_graphics_cleanup(now=None):
    """When the graphics caches may be removed again; None means now."""
    now = now or datetime.now()
    last = read_time(load_state().get("graphics_at"))
    if last is None or last > now or now - last >= GRAPHICS_EVERY - _SLACK:
        return None
    return last + GRAPHICS_EVERY


def run_cleanup(log, cancel_event=None, include_system=True, now=None):
    """Remove junk; the graphics caches only when their week is over."""
    now = now or datetime.now()
    waiting = next_graphics_cleanup(now)
    if waiting is not None:
        log(f"[*] Graphics cache: kept until {waiting:%Y-%m-%d} (once a week)")
    result = clean_junk(log, cancel_event=cancel_event, include_system=include_system,
                        include_graphics=waiting is None)
    if waiting is None and not (cancel_event and cancel_event.is_set()):
        _update_state(graphics_at=now.isoformat(timespec="seconds"))
    return result


def running_game():
    """Name of a supported game that is running, or ""."""
    import psutil

    try:
        catalog = load_catalog_cache(get_popular_games_cache_path())
    except (GameCatalogError, OSError):
        catalog = embedded_catalog()
    # Catalogs saved in December 2026 list this app, which is what runs the
    # cleanup: counting it as a game would skip every cleanup.
    games = {name.casefold() for name in flatten_catalog(catalog)} - {"streamersuite.exe"}
    for process in psutil.process_iter(["name"]):
        name = process.info.get("name") or ""
        if name.casefold() in games:
            return name
    return ""


def main(skip_game, is_admin):
    """One automatic cleanup. The Cleanup tab shows the saved result."""
    lines = []
    report = {"files": 0, "bytes": 0, "game": "", "error": ""}
    try:
        report["game"] = running_game() if skip_game else ""
        if not report["game"]:
            report["files"], report["bytes"] = run_cleanup(lines.append, include_system=is_admin)
    except Exception as error:  # nobody sees this process: the tab must tell
        report["error"] = str(error) or type(error).__name__
    report.update(at=datetime.now().isoformat(timespec="seconds"), lines=lines[-MAX_LINES:])
    _update_state(last_run=report)
    return 1 if report["error"] else 0
