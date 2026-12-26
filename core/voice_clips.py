"""Typed text -> MP3 clips, for the "Text to Voice" tab of the AI Assistant page.

The clips are the user's own files: they stay in the folder until the user
deletes them. ``clips.json`` only remembers the text and voice of each file.
"""

import asyncio
import json
import os
import re
import threading
import time

MAX_TEXT = 5000
INDEX = "clips.json"
# key -> label. "edge:<voice>" or "gtts:<language>".
VOICES = {
    "edge:th-TH-PremwadeeNeural": "Edge - Premwadee (TH)",
    "edge:th-TH-NiwatNeural": "Edge - Niwat (TH)",
    "edge:en-US-JennyNeural": "Edge - Jenny (EN)",
    "edge:en-US-GuyNeural": "Edge - Guy (EN)",
    "gtts:th": "gTTS (TH)",
    "gtts:en": "gTTS (EN)",
}
DEFAULT_VOICE = "gtts:th"  # the voice of System TTS
SPEEDS = (-25, 0, 25, 50)  # percent; Edge voices only


def synthesize(text, voice, speed, path):
    """Make one MP3 at ``path``. Needs the internet; raises when it fails."""
    provider, name = voice.split(":", 1)
    if provider == "gtts":
        from gtts import gTTS

        gTTS(text=text, lang=name, timeout=20).save(path)
        return
    import edge_tts

    asyncio.run(edge_tts.Communicate(text, name, rate=f"{speed:+d}%").save(path))


class ClipStore:
    def __init__(self, folder, synth=synthesize):
        self.folder = folder
        self._synth = synth
        self._lock = threading.Lock()

    def path(self, name):
        """Full path of a clip in the folder, or None."""
        path = os.path.join(self.folder, name)
        if os.path.basename(name) != name or not name.endswith(".mp3") or not os.path.isfile(path):
            return None
        return path

    def _index(self):
        try:
            with open(os.path.join(self.folder, INDEX), encoding="utf-8") as handle:
                index = json.load(handle)
        except (OSError, ValueError):
            return {}
        return {name: entry for name, entry in index.items() if isinstance(entry, dict)} if isinstance(index, dict) else {}

    def _write(self, index):
        path = os.path.join(self.folder, INDEX)
        with open(path + ".part", "w", encoding="utf-8") as handle:
            json.dump(index, handle, ensure_ascii=False, indent=1)
        os.replace(path + ".part", path)

    def clips(self):
        """Every clip in the folder, newest first: name, text, voice, speed."""
        index = self._index()
        found = []
        for name in os.listdir(self.folder) if os.path.isdir(self.folder) else ():
            path = self.path(name)
            if path:
                entry = index.get(name, {})
                found.append((os.path.getmtime(path), name, {
                    "name": name, "text": str(entry.get("text") or name[:-4]),
                    "voice": str(entry.get("voice") or ""), "speed": entry.get("speed") or 0}))
        return [clip for _time, _name, clip in sorted(found, key=lambda item: item[:2], reverse=True)]

    def make(self, text, voice, speed=0):
        """Make a clip and return its name; the same text and voice are not made twice."""
        text = (text or "").strip()
        if not text or len(text) > MAX_TEXT or voice not in VOICES:
            raise ValueError("Invalid text or voice")
        speed = speed if voice.startswith("edge:") and speed in SPEEDS else 0
        with self._lock:
            wanted = {"text": text, "voice": voice, "speed": speed}
            index = self._index()
            for name, entry in index.items():
                if entry == wanted and self.path(name):
                    return name
            os.makedirs(self.folder, exist_ok=True)
            words = re.sub(r'[\x00-\x1f<>:"/\\|?*.]+', " ", text)
            stem = f"{time.strftime('%Y%m%d-%H%M%S')} {' '.join(words.split())[:40]}".strip()
            name, number = stem + ".mp3", 2
            while os.path.exists(os.path.join(self.folder, name)):
                name, number = f"{stem} ({number}).mp3", number + 1
            path = os.path.join(self.folder, name)
            try:
                self._synth(text, voice, speed, path + ".part")
                if not os.path.getsize(path + ".part"):
                    raise OSError("The voice service sent no sound")
                os.replace(path + ".part", path)
            finally:
                if os.path.exists(path + ".part"):
                    os.remove(path + ".part")
            index[name] = wanted
            self._write(index)
            return name

    def delete(self, name):
        path = self.path(name)
        if path is None:
            return
        with self._lock:
            os.remove(path)
            index = self._index()
            if index.pop(name, None) is not None:
                self._write(index)
