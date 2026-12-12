"""Bot Live Chat page: platform connections, voice provider and speech options."""

from PySide6.QtCore import Slot

from ..base import StateObject, as_bool, plain
from ..services import CHAT_DEFAULTS

# Changes to these apply to a running engine at once (the Tk trace_add list).
LIVE_KEYS = {
    "auto_translate", "profanity_enabled", "voice", "voice_provider", "gtts_language", "gemini_api_key",
    "gemini_model", "gemini_voice", "gemini_style", "openai_api_key", "openai_model", "openai_voice",
    "openai_instructions", "openai_speed",
}
BOOL_KEYS = {"yt_enabled", "tw_enabled", "tk_enabled", "auto_translate", "profanity_enabled"}

CHOICES = {
    "providers": ["edge", "gtts", "gemini", "openai"],
    "edge_voices": ["th-TH-PremwadeeNeural", "th-TH-NiwatNeural"],
    "gtts_languages": ["th", "en"],
    "gemini_voices": ["Kore", "Puck", "Charon", "Fenrir", "Leda", "Orus", "Aoede", "Zephyr"],
    "gemini_models": ["gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts", "gemini-2.5-pro-preview-tts"],
    "openai_models": ["tts-1", "tts-1-hd", "gpt-4o-mini-tts"],
    "openai_voices": ["alloy", "ash", "ballad", "coral", "echo", "fable", "onyx", "nova", "sage", "shimmer",
                      "verse", "marin", "cedar"],
}


class ChatController(StateObject):
    def __init__(self, app, chat_service):
        super().__init__(app)
        self.app = app
        self.service = chat_service
        self._publish()

    def _publish(self):
        values = dict(self.service.values)
        values["filter_text"] = self.service.filter_text
        values["choices"] = CHOICES
        self.update_state(values)

    @Slot(str, "QVariant")
    def set(self, key, value):
        if key not in CHAT_DEFAULTS:
            return
        value = plain(value)
        if key in BOOL_KEYS:
            value = "True" if as_bool(value) else "False"
        else:
            value = "" if value is None else str(value)
        if self.service.values.get(key) == value:
            return
        self.service.values[key] = value
        self._publish()
        if key in LIVE_KEYS:
            self.service.apply_realtime_config()

    @Slot()
    def applyDelays(self):
        self.service.apply_realtime_config()

    @Slot(str)
    def setFilterText(self, text):
        self.service.filter_text = text or ""
        self.update_state(filter_text=self.service.filter_text)

    @Slot()
    def save(self):
        self.service.save()
