"""Shortcuts page: buttons that open a website, start a program, run a command
or run one of Streamer Suite's own actions. The Dashboard shows the same list."""

import os
import subprocess
import sys

from PySide6.QtCore import Slot
from PySide6.QtGui import QGuiApplication

from core import shortcuts
from core.app_logger import get_logger

from ..base import StateObject, plain


# Labels for core.shortcuts.ACTIONS (translated when published).
ACTION_LABELS = {
    "mic_usb": "Phone Mic: connect USB and start",
    "mic_wifi": "Phone Mic: connect Wi-Fi and start",
    "mic_stop": "Phone Mic: stop",
    "chat_toggle": "Start / stop Bot Live Chat",
    "optimizer_toggle": "Start / stop Optimizer",
    "system_tts_toggle": "Turn System TTS into the microphone on / off",
    "system_tts_mute": "Turn System TTS alerts on / off",
}


def cli_prefix():
    """The program to type in cmd: the installed exe, or python + main.py in development."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    main_py = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))), "main.py")
    return [sys.executable, main_py]


class ShortcutsController(StateObject):
    def __init__(self, app, path=None, runner=shortcuts.run):
        super().__init__(app)
        self.app = app
        self.logger = get_logger("Shortcuts")
        self._path = path
        self._runner = runner
        self._items = shortcuts.load(path)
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
        settings = self.app.controllers.get("settings")
        if settings is not None:
            actions["system_tts_toggle"] = settings.toggleSystemTts
        phone = self.app.controllers.get("mobilemic")
        if phone is not None:
            actions["system_tts_mute"] = phone.toggleVoiceAlerts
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

    def _publish(self):
        items = [dict(entry, command=self._command(entry)) for entry in self._items]
        self.update_state(items=items, count=len(items),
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
