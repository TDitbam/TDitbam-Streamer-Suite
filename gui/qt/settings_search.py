"""The settings search: finds a setting by its text and opens its page and tab.

The index is read from the QML pages themselves, so a new setting is found
without being listed anywhere.
"""

import os
import re

from PySide6.QtCore import Signal, Slot

from core.app_logger import get_logger
from core.system_tts import SYSTEMS

from ..i18n import THAI
from .base import StateObject
from .controllers.cpu_stability import FIELDS
from .controllers.shortcuts import ACTION_LABELS
from .tray_menu import PAGE_TITLES

QML_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qml")
MAX_RESULTS = 40
LONGEST_NAME = 90  # longer texts explain something; they are no setting
FORMS = {"ShortcutForm", "TimeList", "FilterOptions"}  # components with settings of their own
SHOWN = {"title", "label"}
EXPLAINS = {"subtitle", "description"}
NO_SETTING = {"hint", "kind", "style", "placeholderText"}
# On many pages and no setting by themselves.
COMMON = {"Save", "Saved.", "Cancel", "Refresh", "Clear", "Copy", "Browse...", "Edit", "Delete", "Stop", "Remove", "Optional",
          "Off", "on", "off", ": on", ": off", "Add", "Cut", "Paste", "Select All", "SAVE SETTINGS", "SAVE ALL SETTINGS"}
_TOKEN = re.compile(r'//[^\n]*|/\*.*?\*/|"((?:\\.|[^"\\\n])*)"|([A-Za-z_.]+)?\s*\{|\}', re.S)
_MAIN_TABS = re.compile(r"id: tabs\b.*?\btabs: \[(.*?)\]", re.S)


def page_sources():
    """page name -> QML file, from Main.qml."""
    return dict(re.findall(r'page: "(\w+)", title: "[^"]+", source: "([^"]+)"', _read(os.path.join(QML_DIR, "Main.qml"))))


def tab_names(source):
    found = _MAIN_TABS.search(source)
    return re.findall(r'"([^"]+)"', found.group(1)) if found else []


def _read(path):
    with open(path, encoding="utf-8") as file:
        return file.read()


def scan(path, tab=-1):
    """[tab, text, explanation] of every named thing in one QML file. ``tab`` -1: outside the tabs."""
    source, folder, found, stack = _read(path), os.path.dirname(path), [], []

    def current():
        return stack[-1][1] if stack else tab

    def nested(name):
        other = os.path.join(folder, name)
        if name[:-4] in FORMS:
            other = os.path.join(QML_DIR, "components", name)
        if name.endswith(".qml") and os.path.isfile(other):
            found.extend(scan(other, current()))

    for token in _TOKEN.finditer(source):
        text = token.group(0)
        if text.startswith(("//", "/*")):
            continue
        if text == "}":
            if stack:
                stack.pop()
            continue
        if text.endswith("{"):
            kind = token.group(2) or ""
            ahead = source[token.end():].split("{", 1)[0]
            inside = current()
            if kind[:1].isupper() and stack and stack[-1][2] is not None:  # a direct child of the tabs' stack
                inside = stack[-1][2]
                stack[-1][2] += 1
            own = re.match(r"\s*visible: tabs\.currentIndex === (\d+)", ahead)
            if own:
                inside = int(own.group(1))
            pages = 0 if kind == "StackLayout" and re.search(r"currentIndex: tabs\.currentIndex\b", ahead) else None
            stack.append([kind, inside, pages])
            if kind[:1].isupper():
                nested(kind + ".qml")
            continue
        words = token.group(1).replace('\\"', '"').replace("\\n", " ").strip()
        before = re.search(r"(\w+):[^:;\n]*$", source[max(0, token.start() - 200):token.start()])
        name = before.group(1) if before else ""
        if name == "source":
            nested(words)
        elif name in EXPLAINS:
            if found:
                found[-1][2] += " " + words
        elif name not in NO_SETTING and words not in COMMON and 1 < len(words) <= LONGEST_NAME and not words.endswith(".") \
                and (words in THAI or (name in SHOWN and re.search("[A-Za-z]{2}", words))):
            found.append([current(), words, ""])
    return found


def build_index():
    """[{page, tab, tab_name, text, more}] for all pages; texts are English."""
    entries, seen = [], set()

    def add(page, tab, names, text, more=""):
        if (page, tab, text) not in seen:
            seen.add((page, tab, text))
            entries.append({"page": page, "tab": tab, "tab_name": names[tab] if 0 <= tab < len(names) else "",
                            "text": text, "more": more.strip()})

    for page, source in page_sources().items():
        path = os.path.join(QML_DIR, *source.split("/"))
        names = tab_names(_read(path))
        for index, name in enumerate(names):
            add(page, index, names, name)
        for tab, text, more in scan(path):
            if text not in names:
                add(page, tab, names, text, more)
        if page == "shortcuts":  # the rows of these come from Python
            for label in ACTION_LABELS.values():
                add(page, names.index("Keys for every system"), names, label, "Keyboard keys:")
        elif page == "optimizer":
            for _key, title, _initial in FIELDS:
                add(page, names.index("CPU Stability"), names, title)
        elif page == "settings":
            for title in SYSTEMS.values():
                add(page, names.index("System TTS"), names, title, "Alert voice")
    return entries


class SettingsSearch(StateObject):
    openRequested = Signal()
    tabWanted = Signal(str)  # page
    found = Signal(str, str)  # page, English text to point at

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self._index = None
        self._tabs = {}  # page -> tab to open as soon as the page exists

    def _entries(self):
        if self._index is None:
            try:
                self._index = build_index()
            except (OSError, ValueError) as error:
                get_logger("App").error(f"The settings search has no index: {error}")
                self._index = []
        return self._index

    @Slot()
    def open(self):
        self.openRequested.emit()

    @Slot(str, result="QVariantList")
    def find(self, text):
        """Settings with every typed word, in Thai or English; the best matches first."""
        words, tr = text.casefold().split(), self.app.tr
        if not words:
            return []

        def both(english):
            return f"{english} {THAI.get(english, '')}".casefold()

        titles, results = dict(PAGE_TITLES), []
        for order, entry in enumerate(self._entries()):
            page, tab_name, name = titles[entry["page"]], entry["tab_name"], both(entry["text"])
            if not all(word in " ".join((name, both(page), both(tab_name), both(entry["more"]))) for word in words):
                continue
            hits = sum(word in name for word in words)
            starts = any(part.casefold().startswith(words[0]) for part in (entry["text"], THAI.get(entry["text"], "")))
            # The Dashboard only repeats what has its own page.
            results.append(((-hits, entry["page"] == "dashboard", not starts, order), {
                "page": entry["page"], "tab": entry["tab"], "text": entry["text"],
                "title": tr(entry["text"]).rstrip(" :"),
                "place": "  ›  ".join(tr(part) for part in (page, tab_name) if part)}))
        return [result for _rank, result in sorted(results, key=lambda item: item[0])[:MAX_RESULTS]]

    @Slot(str, int, str)
    def go(self, page, tab, text):
        if tab >= 0:
            self._tabs[page] = tab
        self.app.showPage(page)
        self.tabWanted.emit(page)
        self.found.emit(page, text)

    @Slot(str, result=int)
    def takeTab(self, page):
        return self._tabs.pop(page, -1)
