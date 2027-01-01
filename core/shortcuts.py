"""Shortcuts: saved buttons that open a website, start a program, run a
command or run one of Streamer Suite's own actions (``action``).

Stored in ``%APPDATA%\\TDitbam-Streamer-Suite\\shortcuts.json``. The Qt page
and the command line (``StreamerSuite.exe --shortcut "Name"``) both use this
module. It never imports the logger or Qt, so the command line can run a
shortcut without opening log files or a window.
"""

import json
import os
import subprocess
import uuid

from . import hotkeys
from .system_tts import SYSTEMS

KINDS = ("url", "program", "command", "action")
# Streamer Suite's own actions. They need the running window, so they work
# from the Dashboard and the Shortcuts page, not from ``--shortcut`` in cmd.
ACTIONS = (
    "mic_usb", "mic_wifi", "mic_stop", "mic_toggle", "share_toggle", "sound_toggle", "camera_toggle",
    "chat_toggle", "chat_voice_toggle", "chat_next", "chat_overlay", "chat_mic_toggle", "voice_stop", "mic_clean_toggle", "phone_clean_toggle",
    "reminder_ack",
    "optimizer_toggle", "cleanup_junk", "cleanup_ram", "app_show", "calculator_show", "system_tts_toggle",
    "system_tts_mute",
    *("system_tts_" + key for key in SYSTEMS),
    *("system_tts_" + key + "_mic" for key in SYSTEMS),
)
FILE_NAME = "shortcuts.json"
MAX_SHORTCUTS = 200
CREATE_NEW_CONSOLE = 0x00000010
CREATE_NO_WINDOW = 0x08000000


class ShortcutError(Exception):
    """A shortcut is invalid or could not be started."""


def data_dir():
    if os.name == "nt":
        return os.path.join(os.environ.get("APPDATA", ""), "TDitbam-Streamer-Suite")
    return os.path.join(os.path.expanduser("~"), ".tditbam-streamer-suite")


def default_path():
    return os.path.join(data_dir(), FILE_NAME)


def normalize_url(url):
    url = (url or "").strip()
    if url and "://" not in url and not url.lower().startswith(("mailto:", "steam:", "discord:")):
        url = "https://" + url
    return url


def clean(entry):
    """Validate one shortcut and return a tidy copy (raises ShortcutError)."""
    if not isinstance(entry, dict):
        raise ShortcutError("Shortcut must be an object")
    kind = str(entry.get("kind") or "").strip().lower()
    if kind not in KINDS:
        raise ShortcutError(f"Unknown shortcut type: {kind or '(empty)'}")
    name = " ".join(str(entry.get("name") or "").split())
    if not name:
        raise ShortcutError("Name is required")
    target = str(entry.get("target") or "").strip()
    if kind == "url":
        target = normalize_url(target)
    if kind == "action" and target not in ACTIONS:
        raise ShortcutError(f"Unknown action: {target or '(empty)'}")
    if not target:
        raise ShortcutError("Target is required")
    return {
        "id": str(entry.get("id") or uuid.uuid4().hex),
        "name": name[:60],
        "kind": kind,
        "target": target,
        "args": str(entry.get("args") or "").strip() if kind == "program" else "",
        "workdir": str(entry.get("workdir") or "").strip() if kind in ("program", "command") else "",
        "show_window": bool(entry.get("show_window", kind == "command")) if kind == "command" else True,
        "hotkey": hotkeys.tidy(entry.get("hotkey")),
    }


def load(path=None):
    """Saved shortcuts; a missing or broken file gives an empty list."""
    path = path or default_path()
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError):
        return []
    items = data.get("shortcuts", []) if isinstance(data, dict) else []
    result, seen = [], set()
    for item in items[:MAX_SHORTCUTS]:
        try:
            entry = clean(item)
        except ShortcutError:
            continue
        if entry["id"] in seen:
            entry["id"] = uuid.uuid4().hex
        seen.add(entry["id"])
        result.append(entry)
    return result


def save(shortcuts, path=None):
    """Write atomically (temp file + replace), so a crash never leaves half a file."""
    path = path or default_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {"version": 1, "shortcuts": [clean(item) for item in shortcuts][:MAX_SHORTCUTS]}
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
    os.replace(temp, path)


def find(shortcuts, name_or_id):
    """Match by id, then by name (case-insensitive)."""
    key = (name_or_id or "").strip()
    for entry in shortcuts:
        if entry["id"] == key:
            return entry
    lowered = key.lower()
    for entry in shortcuts:
        if entry["name"].lower() == lowered:
            return entry
    return None


def command_line(exe_path, entry):
    """What to type in cmd to run ``entry``."""
    return subprocess.list2cmdline([exe_path, "--shortcut", entry["name"]])


def _workdir(entry, fallback=None):
    folder = entry.get("workdir") or fallback
    if folder and not os.path.isdir(folder):
        raise ShortcutError(f"Working folder not found: {folder}")
    return folder or None


def run(entry, popen=subprocess.Popen, startfile=None, actions=None):
    """Start the shortcut without waiting for it. Raises ShortcutError.

    ``actions`` maps ACTIONS names to callables; the window passes them.
    """
    startfile = startfile or getattr(os, "startfile", None)
    kind, target = entry["kind"], entry["target"]
    if kind == "action":
        action = (actions or {}).get(target)
        if action is None:
            raise ShortcutError(f"{entry['name']} works only inside the Streamer Suite window")
        action()
        return
    try:
        if kind == "url":
            if startfile is None:
                import webbrowser
                webbrowser.open(target)
            else:
                startfile(target)
            return
        if kind == "program":
            folder = _workdir(entry, os.path.dirname(target) if os.path.isabs(target) else None)
            if os.path.isabs(target) and not os.path.exists(target):
                raise ShortcutError(f"Program not found: {target}")
            if target.lower().endswith((".exe", ".bat", ".cmd", ".com")):
                args = subprocess.list2cmdline([target]) + (" " + entry["args"] if entry["args"] else "")
                popen(args, cwd=folder, close_fds=True)
            elif startfile is not None:
                # .lnk, documents, folders: let Windows choose how to open them.
                if entry["args"]:
                    startfile(target, "open", entry["args"], folder or "")
                else:
                    startfile(target)
            else:
                popen([target] + (entry["args"].split() if entry["args"] else []), cwd=folder)
            return
        # command: run through cmd.exe, in its own console or hidden.
        folder = _workdir(entry)
        if entry.get("show_window", True):
            popen(f'cmd.exe /k {target}', cwd=folder, creationflags=CREATE_NEW_CONSOLE, close_fds=True)
        else:
            popen(f'cmd.exe /c {target}', cwd=folder, creationflags=CREATE_NO_WINDOW, close_fds=True,
                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except ShortcutError:
        raise
    except OSError as error:
        raise ShortcutError(f"Could not start {entry['name']}: {error}") from error


# ----------------------------------------------------------- command line

def _attach_console():
    """StreamerSuite.exe has no console; borrow the one of the cmd that started it."""
    if os.name != "nt":
        return
    import ctypes
    import sys

    if ctypes.windll.kernel32.AttachConsole(-1):  # ATTACH_PARENT_PROCESS
        try:
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace")
            sys.stderr = sys.stdout
        except OSError:
            pass


def cli(argv, exe_path):
    """Handle ``--shortcut NAME`` / ``--list-shortcuts``. Returns an exit code,
    or None when ``argv`` has neither (start the app normally)."""
    args = list(argv)
    if "--list-shortcuts" in args:
        _attach_console()
        items = load()
        if not items:
            print("No shortcuts saved yet. Add them on the Shortcuts page.")
        for entry in items:
            print(f"{entry['name']}  [{entry['kind']}]  {entry['target']}")
        return 0
    if "--shortcut" not in args:
        return None
    _attach_console()
    index = args.index("--shortcut")
    if index + 1 >= len(args):
        print('Usage: StreamerSuite.exe --shortcut "Name"   (or --list-shortcuts)')
        return 2
    entry = find(load(), args[index + 1])
    if entry is None:
        print(f"Shortcut not found: {args[index + 1]}")
        return 1
    try:
        run(entry)
    except ShortcutError as error:
        print(str(error))
        return 1
    print(f"Started: {entry['name']}")
    return 0
