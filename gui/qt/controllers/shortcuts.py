"""Shortcuts page: buttons that open a website, start a program, run a command
or run one of Streamer Suite's own actions. The Dashboard shows the same list."""

import os
import subprocess
import sys

from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QGuiApplication

from core import hotkeys, shortcuts
from core.app_logger import get_logger
from core.system_tts import SYSTEMS

from ..base import StateObject, plain


# Labels for core.shortcuts.ACTIONS (translated when published).
ACTION_LABELS = {
    "mic_usb": "Phone Mic: connect USB and start",
    "mic_wifi": "Phone Mic: connect Wi-Fi and start",
    "mic_stop": "Phone Mic: stop",
    "chat_toggle": "Start / stop Bot Live Chat",
    "chat_next": "Bot Live Chat: read the next message",
    "optimizer_toggle": "Start / stop Optimizer",
    "system_tts_toggle": "All System TTS into the microphone on / off",
    "system_tts_mute": "All System TTS alerts on / off",
    **{"system_tts_" + key: f"System TTS alerts on / off: {title}" for key, title in SYSTEMS.items()},
    **{f"system_tts_{key}_mic": f"System TTS into the microphone on / off: {title}" for key, title in SYSTEMS.items()},
}

APP_KEY = "action:"  # listener names of keys that belong to other pages


def cli_prefix():
    """The program to type in cmd: the installed exe, or python + main.py in development."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    main_py = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))), "main.py")
    return [sys.executable, main_py]


class ShortcutsController(StateObject):
    def __init__(self, app, path=None, runner=shortcuts.run, listener=None):
        super().__init__(app)
        self.app = app
        self.logger = get_logger("Shortcuts")
        self._path = path
        self._runner = runner
        self._items = shortcuts.load(path)
        self._listener = listener or hotkeys.HotkeyListener(
            lambda shortcut_id: app.call_in_ui(lambda: self.run_by_key(shortcut_id)))
        self._keys, self._refused, self._capturing = {}, set(), False
        self._app_keys = {}  # action -> (keys, registered now); set on other pages
        self.update_state(kinds=list(shortcuts.KINDS), picked_path="", picked_folder="")
        self._publish()
        self.apply_language()

    def apply_language(self):
        self.update_state(actions=[{"key": key, "label": self.app.tr(ACTION_LABELS[key])}
                                   for key in shortcuts.ACTIONS])

    def _actions(self):
        """Callables for ``action`` shortcuts; they run on the UI thread."""
        mic = self.app.mobile_mic
        dashboard = self.app.controllers.get("dashboard")
        actions = {
            "mic_usb": mic.connect_usb_and_start,
            "mic_wifi": mic.connect_wireless_and_start,
            "mic_stop": mic.stop_mic,
        }
        if dashboard is not None:
            actions["chat_toggle"] = dashboard.toggleTts
            actions["optimizer_toggle"] = dashboard.toggleOptimizer
        chat = self.app.controllers.get("chat")
        if chat is not None:
            actions["chat_next"] = chat.playNext
        tts = self.app.controllers.get("systemtts")
        if tts is not None:
            actions["system_tts_toggle"] = lambda: tts.toggle("", True)
            actions["system_tts_mute"] = lambda: tts.toggle("")
            for key in SYSTEMS:
                actions["system_tts_" + key] = lambda key=key: tts.toggle(key)
                actions[f"system_tts_{key}_mic"] = lambda key=key: tts.toggle(key, True)
        return actions

    @Slot(str)
    def runAction(self, name):
        """Built-in buttons on the Dashboard (no saved shortcut needed)."""
        action = self._actions().get(name)
        if action is None:
            return
        self.logger.info(f"Running action: {self.app.tr(ACTION_LABELS.get(name, name))}")
        action()

    def _command(self, entry):
        return subprocess.list2cmdline(cli_prefix() + ["--shortcut", entry["name"]])

    # ------------------------------------------------------------ keyboard
    def _register_keys(self):
        wanted = {} if self._capturing else {entry["id"]: entry["hotkey"] for entry in self._items if entry["hotkey"]}
        if not self._capturing:
            wanted.update({APP_KEY + action: keys for action, (keys, active) in self._app_keys.items() if active})
        if wanted == self._keys:
            return
        self._keys, refused = wanted, self._listener.set(wanted)
        if self._capturing:
            return  # keep showing what was refused before
        for entry in self._items:
            if entry["id"] in refused - self._refused:
                self.logger.warning(f"{entry['hotkey']} is used by another program: {entry['name']}")
        for action, (keys, _active) in self._app_keys.items():
            if APP_KEY + action in refused - self._refused:
                self.logger.warning(f"{keys} is used by another program or shortcut: {ACTION_LABELS[action]}")
        self._refused = refused

    def set_app_key(self, action, keys, active):
        """A key chosen on another page. Without ``active`` it is only kept from other shortcuts."""
        if keys:
            self._app_keys[action] = (keys, bool(active))
        else:
            self._app_keys.pop(action, None)
        self._publish()

    def key_error(self, keys, shortcut_id=None):
        """Why ``keys`` cannot be used by a shortcut, or by another page (no id). "" when free."""
        error = hotkeys.problem(keys)
        if error:
            return self.app.tr(error)
        taken = [entry["name"] for entry in self._items if entry["hotkey"] == keys and entry["id"] != shortcut_id]
        if shortcut_id is not None:
            taken += [self.app.tr(ACTION_LABELS[action]) for action, (used, _active) in self._app_keys.items() if used == keys]
        return f"{self.app.tr('Another shortcut already has these keys:')} {taken[0]}" if taken else ""

    @Slot(bool)
    def setCapturing(self, on):
        """The form reads keys: release ours, so that they can be pressed there."""
        self._capturing = on
        self._publish()

    @Slot(int, int, int, result="QVariantMap")
    def readKeys(self, key, modifiers, scan_code):
        """The pressed combination; both texts are empty while only Ctrl, Alt... is down."""
        name = hotkeys.key_name(scan_code) if scan_code else chr(key) if 0x30 <= key <= 0x5A else ""
        if not name:
            waiting = key in (Qt.Key_Control, Qt.Key_Alt, Qt.Key_AltGr, Qt.Key_Shift, Qt.Key_Meta)
            return {"hotkey": "", "error": "" if waiting else self.app.tr("This key cannot be used.")}
        held = [text for text, flag in (("Ctrl", Qt.ControlModifier), ("Alt", Qt.AltModifier), ("Shift", Qt.ShiftModifier),
                                        ("Win", Qt.MetaModifier)) if modifiers & flag.value]
        hotkey = hotkeys.tidy("+".join([*held, name]))
        error = hotkeys.problem(hotkey)
        return {"hotkey": "" if error else hotkey, "error": self.app.tr(error)}

    def run_by_key(self, shortcut_id):
        if self._capturing:
            return
        if shortcut_id.startswith(APP_KEY):
            self.runAction(shortcut_id[len(APP_KEY):])
        else:
            self.run(shortcut_id)

    def shutdown(self):
        self._listener.stop()

    def _publish(self):
        self._register_keys()
        items = [dict(entry, command=self._command(entry), hotkey_refused=entry["id"] in self._refused)
                 for entry in self._items]
        self.update_state(items=items, count=len(items),
                          refused_actions=[action for action in self._app_keys if APP_KEY + action in self._refused],
                          list_command=subprocess.list2cmdline(cli_prefix() + ["--list-shortcuts"]))

    def _store(self):
        try:
            shortcuts.save(self._items, self._path)
            return True
        except (OSError, shortcuts.ShortcutError) as error:
            self.logger.error(f"Could not save shortcuts: {error}")
            self.app.inform("Shortcuts", str(error), kind="error")
            return False

    def _index(self, shortcut_id):
        for index, entry in enumerate(self._items):
            if entry["id"] == shortcut_id:
                return index
        return -1

    @Slot("QVariant", result=str)
    def save(self, data):
        """Add (no id) or update a shortcut. Returns "" or an error to show."""
        data = dict(plain(data) or {})
        try:
            entry = shortcuts.clean(data)
        except shortcuts.ShortcutError as error:
            return self.app.tr(str(error))
        clash = shortcuts.find(self._items, entry["name"])
        if clash is not None and clash["id"] != data.get("id"):
            return self.app.tr("A shortcut with this name already exists")
        if entry["hotkey"]:
            error = self.key_error(entry["hotkey"], data.get("id") or "")
            if error:
                return error
        index = self._index(data.get("id") or "")
        if index >= 0:
            self._items[index] = entry
        else:
            if len(self._items) >= shortcuts.MAX_SHORTCUTS:
                return self.app.tr("Too many shortcuts")
            self._items.append(entry)
        if not self._store():
            self._items = shortcuts.load(self._path)
            self._publish()
            return self.app.tr("Could not save shortcuts")
        self.logger.info(f"Shortcut saved: {entry['name']} ({entry['kind']})")
        self._publish()
        return ""

    @Slot(str)
    def remove(self, shortcut_id):
        index = self._index(shortcut_id)
        if index < 0:
            return
        entry = self._items.pop(index)
        self._store()
        self.logger.info(f"Shortcut removed: {entry['name']}")
        self._publish()

    @Slot(str)
    def confirmRemove(self, shortcut_id):
        index = self._index(shortcut_id)
        if index < 0:
            return
        name = self._items[index]["name"]
        self.app.ask("Delete shortcut", self.app.tr("Delete this shortcut?") + f"\n\n{name}",
                     lambda: self.remove(shortcut_id))

    @Slot(str, int)
    def move(self, shortcut_id, delta):
        index = self._index(shortcut_id)
        target = index + int(delta)
        if index < 0 or not 0 <= target < len(self._items):
            return
        self._items[index], self._items[target] = self._items[target], self._items[index]
        self._store()
        self._publish()

    @Slot(str)
    def run(self, shortcut_id):
        index = self._index(shortcut_id)
        if index < 0:
            return
        entry = dict(self._items[index])

        def failed(error):
            self.logger.error(f"Shortcut failed: {error}")
            self.app.inform("Shortcuts", str(error), kind="error")
            self.app.notify_windows("Shortcuts", f"{entry['name']}: {error}")  # the window may be hidden

        self.logger.info(f"Running shortcut: {entry['name']}")
        if entry["kind"] == "action":
            # App actions only queue work for their own threads: run them here.
            try:
                self._runner(entry, actions=self._actions())
            except shortcuts.ShortcutError as error:
                failed(error)
            return
        # Starting a program can take a moment: never on the UI thread.
        self.app.run_task(lambda: self._runner(entry), error=failed)

    @Slot(str)
    def copyCommand(self, text):
        QGuiApplication.clipboard().setText(text or "")

    @Slot()
    def browseProgram(self):
        self.app.pick_file("Choose a program", ["Programs (*.exe *.bat *.cmd *.lnk)", "All files (*)"],
                           lambda path: self.update_state(picked_path=path))

    @Slot()
    def browseFolder(self):
        self.app.pick_file("Choose the working folder", [],
                           lambda path: self.update_state(picked_folder=path), mode="folder")

    @Slot()
    def clearPicked(self):
        self.update_state(picked_path="", picked_folder="")
