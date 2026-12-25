"""Right-click menu of the tray icon: the app's systems without opening the window.

Qt draws this menu itself (see ``platform_arguments`` in app.py): as a native
Windows menu, Qt 6.10 crashes with a stack overflow once it has submenus. Texts
and check marks are refreshed each time the menu opens; when the shortcuts
change, a whole new menu replaces it, so an open menu never loses entries.
"""

import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QMenu

from core.system_tts import SYSTEMS

# Same order and titles as the sidebar (Main.qml).
PAGE_TITLES = (
    ("dashboard", "Dashboard"), ("chat", "Bot Live Chat"), ("optimizer", "Optimizer"),
    ("windowstools", "Windows Tools"), ("mobilemic", "Mobile Microphone"), ("screenshare", "Screen Share"),
    ("voicemic", "Voice to Mic"), ("assistant", "AI Assistant"), ("reminders", "Reminders"),
    ("shortcuts", "Shortcuts"),
    ("settings", "App Settings"),
)
DIALOG_WINDOW_S = 10.0


class TrayMenu(QObject):
    menuReplaced = Signal()  # give the tray icon the new ``menu``

    def __init__(self, backend, restore, clock=time.monotonic):
        super().__init__(backend)
        self.backend = backend
        self._restore = restore
        self._clock = clock
        self._used_at = None
        self._previous = None
        self._build()
        backend.controllers["shortcuts"].stateChanged.connect(self._shortcuts_changed)
        backend.dialogRequested.connect(self._dialog_requested)

    # ---------------------------------------------------------- building
    def _build(self):
        backend, restore = self.backend, self._restore
        self.menu = QMenu()
        pages = backend.controllers
        dashboard, mic, share = pages["dashboard"], pages["mobilemic"], pages["screenshare"]
        mobile = backend.mobile_mic
        self._texts = []    # (action or submenu, English text)
        self._toggles = []  # (action, is_on, start text, stop text)

        self._add(self.menu, "Open Streamer Suite", restore)
        self._pages = self._submenu("Open page")
        for page, title in PAGE_TITLES:
            self._add(self._pages, title, lambda page=page: self._open_page(page))
        self.menu.addSeparator()

        self._toggle(lambda: dashboard.chat.running, dashboard.toggleTts, "Start Bot Live Chat", "Stop Bot Live Chat")
        self._toggle(lambda: dashboard.optimizer.running, dashboard.toggleOptimizer, "Start Optimizer", "Stop Optimizer")
        self.menu.addSeparator()
        self._toggle(mobile.is_mic_active, mobile.toggle_mic, "Start Mobile Microphone", "Stop Mobile Microphone")
        self._add(self.menu, "Phone Mic: connect USB and start", mobile.connect_usb_and_start)
        self._add(self.menu, "Phone Mic: connect Wi-Fi and start", mobile.connect_wireless_and_start)
        self._toggle(lambda: share.screen_active, lambda: share.stop() if share.screen_active else share.start(),
                     "Start Screen Share", "Stop Screen Share")
        self._toggle(lambda: share.sound_active, lambda: share.stopSound() if share.sound_active else share.startSound(),
                     "Start Phone Sound", "Stop Phone Sound")
        self._toggle(lambda: mic.camera_active, lambda: mic.stopCamera() if mic.camera_active else mic.startCamera(),
                     "Start Phone Webcam", "Stop Phone Webcam")
        self.menu.addSeparator()
        self._alerts = self._system_tts_menu("System TTS alerts", False)
        self._alerts_to_mic = self._system_tts_menu("Send System TTS into the microphone", True)
        # Always there and greyed out: entries must not come and go.
        self._reminder = self._add(self.menu, "Got it, stop reminding", pages["reminders"].acknowledge)
        self._shortcuts = self._submenu("Shortcuts")
        self._shown_shortcuts = self._shortcut_entries()
        for key, name in self._shown_shortcuts:
            action = self._shortcuts.addAction(name.replace("&", "&&"))
            action.triggered.connect(self._guard(lambda key=key: pages["shortcuts"].run(key)))
        if not self._shown_shortcuts:
            self._add(self._shortcuts, "No shortcuts yet", lambda: self._open_page("shortcuts"))
        self._shutdown = self.menu.addAction("", self._guard(lambda: self._open_page("windowstools")))
        self.menu.addSeparator()
        self._add(self.menu, "Exit", backend.requestExit)

        self.menu.aboutToShow.connect(self.refresh)
        self.refresh()

    def _guard(self, run):
        def triggered(*_checked):
            self._used_at = self._clock()
            run()
        return triggered

    def _add(self, menu, text, run):
        action = menu.addAction("")
        action.triggered.connect(self._guard(run))
        self._texts.append((action, text))
        return action

    def _submenu(self, text):
        menu = self.menu.addMenu("")
        self._texts.append((menu.menuAction(), text))
        return menu

    def _system_tts_menu(self, title, to_mic):
        """Submenu with a check mark for each system."""
        menu, tts, entries = self._submenu(title), self.backend.controllers["systemtts"], {}
        for key, system in SYSTEMS.items():
            entries[key] = self._add(menu, system, lambda key=key: tts.toggle(key, to_mic))
            entries[key].setCheckable(True)
        return entries

    def _toggle(self, is_on, run, start, stop):
        action = self.menu.addAction("")
        action.triggered.connect(self._guard(run))
        self._toggles.append((action, is_on, start, stop))

    # ----------------------------------------------------------- actions
    def _open_page(self, page):
        self.backend.showPage(page)
        self._restore()

    def _dialog_requested(self, *_dialog):
        """Questions are drawn inside the window: show it when a menu entry needs an answer."""
        used = self._used_at
        if used is not None and self._clock() - used < DIALOG_WINDOW_S and not self.backend.ui_active:
            self._restore()

    # ----------------------------------------------------------- refresh
    def _shortcut_entries(self):
        return [(entry["id"], entry["name"]) for entry in self.backend.controllers["shortcuts"].get("items") or []]

    def _shortcuts_changed(self):
        if self._shortcut_entries() != self._shown_shortcuts:
            self._previous = self.menu  # Windows may still be closing it
            self._build()
            self.menuReplaced.emit()

    def refresh(self):
        backend, tr = self.backend, self.backend.tr

        def label(text):
            return tr(text).replace("&", "&&")  # a single & would become a keyboard mnemonic

        for action, text in self._texts:
            action.setText(label(text))
        for action, is_on, start, stop in self._toggles:
            action.setText(label(stop if is_on() else start))
        self._reminder.setEnabled(bool(backend.controllers["reminders"].get("ringing")))
        for key in SYSTEMS:
            self._alerts[key].setChecked(backend.system_tts.on(key))
            self._alerts_to_mic[key].setChecked(backend.system_tts.to_mic(key))

        timer = backend.controllers["shutdowntimer"]
        timer.refresh()
        self._shutdown.setText(label(timer.get("status")))
