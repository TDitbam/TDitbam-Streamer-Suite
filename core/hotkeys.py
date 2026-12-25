"""Keyboard keys for shortcuts, working in every program (RegisterHotKey).

Windows itself reports only the registered combinations: nothing else that is
typed is seen, so this is no keyboard hook. A key is kept as text such as
``Ctrl+Alt+1``.
"""

import ctypes
import itertools
import os
import queue
import threading

MODIFIERS = {"Ctrl": 0x0002, "Alt": 0x0001, "Shift": 0x0004, "Win": 0x0008}  # MOD_*
MOD_NOREPEAT = 0x4000
WM_HOTKEY, WM_QUIT, WM_APP = 0x0312, 0x0012, 0x8000

KEYS = {
    **{chr(code): code for code in (*range(0x30, 0x3A), *range(0x41, 0x5B))},
    **{f"F{n}": 0x6F + n for n in range(1, 25)},
    **{f"Num{n}": 0x60 + n for n in range(10)},
    "NumMul": 0x6A, "NumAdd": 0x6B, "NumSub": 0x6D, "NumDec": 0x6E, "NumDiv": 0x6F,
    "Backspace": 0x08, "Tab": 0x09, "Enter": 0x0D, "Pause": 0x13, "Esc": 0x1B, "Space": 0x20,
    "PageUp": 0x21, "PageDown": 0x22, "End": 0x23, "Home": 0x24, "Left": 0x25, "Up": 0x26, "Right": 0x27, "Down": 0x28,
    "PrintScreen": 0x2C, "Insert": 0x2D, "Delete": 0x2E, "ScrollLock": 0x91,
    ";": 0xBA, "=": 0xBB, ",": 0xBC, "-": 0xBD, ".": 0xBE, "/": 0xBF, "`": 0xC0, "[": 0xDB, "\\": 0xDC, "]": 0xDD, "'": 0xDE,
}
NAMES = {code: name for name, code in KEYS.items()}
_FOLDED = {name.casefold(): name for name in (*MODIFIERS, *KEYS)}
# Scan codes of the number pad: Windows maps them to Home, Left... instead.
_NUMPAD = {0x52: 0x60, 0x4F: 0x61, 0x50: 0x62, 0x51: 0x63, 0x4B: 0x64, 0x4C: 0x65, 0x4D: 0x66,
           0x47: 0x67, 0x48: 0x68, 0x49: 0x69, 0x53: 0x6E, 0x37: 0x6A}
# May be used without Ctrl, Alt or Win: nobody types text with them.
_ALONE = {*(f"F{n}" for n in range(1, 25)), "Pause", "ScrollLock"}
# Taking these away would break every program.
_COMMON = {*(f"Ctrl+{key}" for key in "ACFNOPSTVWXYZ"), "Ctrl+Tab", "Alt+Tab", "Alt+F4", "Alt+Esc", "Ctrl+Esc",
           "Alt+Space", "Ctrl+Enter", "Ctrl+Backspace", "Ctrl+Left", "Ctrl+Right", "Win+L"}


def tidy(text):
    """``ctrl + alt+1`` -> ``Ctrl+Alt+1``; "" when it is not a combination."""
    parts = [_FOLDED.get(part.strip().casefold()) for part in str(text or "").split("+")]
    if None in parts or parts[-1] not in KEYS or any(part not in MODIFIERS for part in parts[:-1]):
        return ""
    return "+".join([name for name in MODIFIERS if name in parts[:-1]] + [parts[-1]])


def problem(hotkey):
    """Why a tidy combination must not be used, or ""."""
    *modifiers, key = hotkey.split("+")
    if not set(modifiers) - {"Shift"} and key not in _ALONE:
        return "Add Ctrl, Alt or Win: this key alone is needed for typing. F1-F24 also work alone."
    if hotkey in _COMMON:
        return "Every program uses this key combination. Choose another one."
    return ""


def codes(hotkey):
    *modifiers, key = hotkey.split("+")
    return sum(MODIFIERS[name] for name in modifiers), KEYS[key]


def key_name(scan_code):
    """Name of a pressed key by its place, so it is the same with a Thai layout. "" for others."""
    extended, scan = scan_code & 0x100, scan_code & 0xFF
    if not extended and scan in _NUMPAD:
        code = _NUMPAD[scan]
    elif os.name == "nt":
        user32 = ctypes.WinDLL("user32")
        code = user32.MapVirtualKeyW(scan | (0xE000 if extended else 0), 3)  # MAPVK_VSC_TO_VK_EX
    else:
        code = 0
    return NAMES.get(code, "")


class HotkeyListener:
    """Calls ``pressed(name)`` on its own thread. The thread starts with the first key."""

    def __init__(self, pressed):
        self._pressed = pressed
        self._requests = queue.Queue()
        self._thread = None
        self._thread_id = 0

    def set(self, wanted):
        """Replace all keys: {name: "Ctrl+Alt+1"}. Returns the names Windows refused
        (another program has the key)."""
        if os.name != "nt" or (not wanted and self._thread is None):
            return set()
        if self._thread is None:
            started = threading.Event()
            self._thread = threading.Thread(target=self._run, args=(started,), name="hotkeys", daemon=True)
            self._thread.start()
            started.wait(5)
        answer = queue.Queue()
        self._requests.put((dict(wanted), answer))
        self._post(WM_APP)
        try:
            return answer.get(timeout=5)
        except queue.Empty:
            return set(wanted)

    def stop(self):
        if self._thread is not None:
            self._post(WM_QUIT)
            self._thread.join(2)
            self._thread = None

    def _post(self, message):
        ctypes.WinDLL("user32").PostThreadMessageW(self._thread_id, message, 0, 0)

    def _run(self, started):
        from ctypes import wintypes

        user32, message = ctypes.WinDLL("user32"), wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # creates the message queue
        self._thread_id = ctypes.WinDLL("kernel32").GetCurrentThreadId()
        started.set()
        numbers = itertools.cycle(range(1, 0xBFFF))  # a late press must not run another shortcut
        active = {}
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_HOTKEY and message.wParam in active:
                self._pressed(active[message.wParam])
            elif message.message == WM_APP:
                while not self._requests.empty():
                    wanted, answer = self._requests.get()
                    for number in active:
                        user32.UnregisterHotKey(None, number)
                    active, refused = {}, set()
                    for name, hotkey in wanted.items():
                        number, (modifiers, key) = next(numbers), codes(hotkey)
                        if user32.RegisterHotKey(None, number, modifiers | MOD_NOREPEAT, key):
                            active[number] = name
                        else:
                            refused.add(name)
                    answer.put(refused)
        for number in active:
            user32.UnregisterHotKey(None, number)
