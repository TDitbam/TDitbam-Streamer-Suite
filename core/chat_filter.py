"""Shared chat filter storage for Qt, legacy UI and speech workers."""
import os
import tempfile
from pathlib import Path

from .app_logger import get_app_dir


def profanity_file_path():
    root = Path(get_app_dir())
    current = root / "bad_words.txt"
    legacy = root / "resources" / "bad_words.txt"
    # A source checkout used to save edits under resources. Preserve the
    # original as a backup. An intentionally empty current file wins too.
    return str(legacy if not current.exists() and legacy.is_file() else current)


def save_filter(text):
    target = Path(get_app_dir()) / "bad_words.txt"
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        path = Path(tmp.name)
    try:
        path.write_text(text, encoding="utf-8")
        os.replace(path, target)
    finally:
        path.unlink(missing_ok=True)


def parse_filter(text):
    words = (part.strip().lower() for part in text.replace(",", "\n").splitlines())
    return list(dict.fromkeys(word for word in words if word))
