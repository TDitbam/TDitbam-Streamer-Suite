"""Bot Live Chat page: platform connections, voice provider and speech options."""

from PySide6.QtCore import QTimer, Slot

import time

from core import cable_output, hotkeys, local_ai
from core.app_logger import get_logger

from ..base import StateObject, as_bool, plain
from ..services import CHAT_DEFAULTS, REALTIME_KEYS

# Changes to these apply to a running engine at once (the Tk trace_add list).
LIVE_KEYS = {
    "auto_translate", "profanity_enabled", "voice", "voice_provider", "gtts_language",
    "tts_to_mic", "tts_mic_monitor", "translate_provider", "ollama_model", "ollama_url",
    "ask_before_reading", "read_chat_aloud",
}
# Voice to Mic page switches and "ask before reading": saved as soon as they change.
INSTANT_KEYS = {"tts_to_mic", "tts_mic_monitor", "ask_before_reading", "read_chat_aloud"}
BOOL_KEYS = {"yt_enabled", "tw_enabled", "tk_enabled", "auto_translate", "profanity_enabled",
             "tts_to_mic", "tts_mic_monitor", "ask_before_reading", "read_chat_aloud"}

CHOICES = {
    "providers": ["edge", "gtts"],
    "edge_voices": ["th-TH-PremwadeeNeural", "th-TH-NiwatNeural"],
    "gtts_languages": ["th", "en"],
}


class ChatController(StateObject):
    def __init__(self, app, chat_service):
        super().__init__(app)
        self.app = app
        self.service = chat_service
        self.logger = get_logger("Logic")
        self._mic_timer = QTimer(self)
        self._mic_timer.setInterval(250)
        self._mic_timer.timeout.connect(self._poll_mic)
        self._ask_timer = QTimer(self)
        self._ask_timer.setInterval(500)
        self._ask_timer.timeout.connect(self._poll_waiting)
        self.update_state(waiting=0)
        self._publish()
        self.refreshCable()
        if self.service.values.get("translate_provider") == "ollama":
            self.refreshOllama()

    def _publish(self):
        values = dict(self.service.values)
        values["filter_text"] = self.service.filter_text
        values["choices"] = dict(CHOICES, translate_providers=[
            {"key": "google", "label": self.app.tr("Google Translate (online)")},
            {"key": "ollama", "label": self.app.tr("Ollama (offline, on this PC)")},
        ])
        self.update_state(values)

    # ----- ask before reading -----

    def sync_asking(self):
        """Take the key from other programs only while there is something to allow."""
        values = self.service.values
        asking = values["ask_before_reading"] == values["read_chat_aloud"] == "True"
        active = asking and self.service.running
        keys = self.app.controllers.get("shortcuts")
        if keys is not None:
            keys.set_app_key("chat_next", self.service.values["next_key"] if asking else "", active)
        if active:
            self._ask_timer.start()
        else:
            self._ask_timer.stop()
        self._poll_waiting()

    def _poll_waiting(self):
        self.update_state(waiting=self.service.engine.waiting_count() if self._ask_timer.isActive() else 0)

    @Slot()
    def playNext(self):
        """The key, the button and the shortcut action: read the next waiting message."""
        self.service.engine.approve_next()
        self._poll_waiting()

    @Slot(str, result=str)
    def setNextKey(self, hotkey):
        """Save the key ("" removes it). Returns "" or an error to show."""
        hotkey = hotkeys.tidy(hotkey)
        keys = self.app.controllers.get("shortcuts")
        error = keys.key_error(hotkey) if keys is not None and hotkey else ""
        if error:
            return error
        self.service.values["next_key"] = hotkey
        self._publish()
        self.service.save_keys(["next_key"])
        self.sync_asking()
        return ""

    # ----- voice into the microphone (VB-CABLE) -----

    @Slot()
    def refreshCable(self):
        try:
            found = cable_output.find_cable() is not None
        except Exception as error:
            self.logger.debug(f"Could not list playback devices: {error!r}")
            found = False
        self.update_state(cable_found=found)

    @Slot()
    def toggleMic(self):
        """The button at the top of every page: chat voice into the microphone on / off."""
        on = self.service.values["tts_to_mic"] != "True"
        self.set("tts_to_mic", on)
        if on:
            self.refreshCable()
            if not self.get("cable_found"):
                self.app.inform("Voice to microphone", self.app.tr(
                    "VB-CABLE (CABLE Input) was not found. Install VB-CABLE from the Phone page."))

    def toggleMicByKey(self):
        """Shortcut: the window may be hidden, so say the result."""
        self.toggleMic()
        on = self.service.values["tts_to_mic"] == "True"
        self.app.notify_windows("Bot Live Chat", self.app.tr(
            "Chat voice now goes into the microphone" if on else "Chat voice no longer goes into the microphone"))

    def toggleReadingByKey(self):
        """Shortcut: read the chat aloud, or only show it on the screen."""
        on = self.service.values["read_chat_aloud"] != "True"
        self.set("read_chat_aloud", on)
        self.app.notify_windows("Bot Live Chat", self.app.tr("Chat is read aloud" if on else "Chat is no longer read aloud"))

    # ----- offline translation (Ollama) -----

    @Slot()
    def refreshOllama(self):
        """List the models installed in Ollama for the model picker."""
        url = self.service.values["ollama_url"]
        self.update_state(ollama_busy=True)

        def done(models):
            current = self.service.values["ollama_model"]
            if not models:
                status = self.app.tr("Ollama is running but has no models. Run: ollama pull ") + local_ai.DEFAULT_MODEL
            elif current not in models:
                status = self.app.tr("Model not installed: ") + current
            else:
                status = self.app.tr("Ollama is ready.")
            if current and current not in models:
                models = models + [current]
            self.update_state(ollama_busy=False, ollama_models=models, ollama_status=status)

        def failed(error):
            self.update_state(ollama_busy=False, ollama_models=[self.service.values["ollama_model"]],
                              ollama_status=self.app.tr("Ollama is not running. Install it from ollama.com, then open it.")
                              + " (" + str(error) + ")")

        self.app.run_task(lambda: local_ai.list_models(url), done, failed)

    @Slot()
    def testOllama(self):
        """Translate one sample line with the chosen model and show the result."""
        values = self.service.values
        translator = local_ai.OllamaTranslator(values["ollama_model"], values["ollama_url"])
        sample = "hello everyone, nice stream today!"
        self.update_state(ollama_busy=True, ollama_status=self.app.tr("Testing..."))

        def work():
            started = time.monotonic()
            result = translator.translate(sample)
            return result, time.monotonic() - started

        def done(outcome):
            result, seconds = outcome
            self.update_state(ollama_busy=False,
                              ollama_status="%s → %s (%.1f s)" % (sample, result, seconds))

        def failed(error):
            self.update_state(ollama_busy=False, ollama_status=self.app.tr("Test failed: ") + str(error))

        self.app.run_task(work, done, failed)

    @Slot(str, result=bool)
    def speakToMic(self, text):
        text = (text or "").strip()
        if not text:
            return False
        self.refreshCable()
        if not self.get("cable_found"):
            self.app.inform("Voice to microphone",
                            self.app.tr("VB-CABLE (CABLE Input) was not found. Install VB-CABLE from the Phone page."),
                            kind="error")
            return False
        engine = self.service.engine
        # Typed text uses the voice chosen on this page, even with the chat stopped.
        engine.update_config({key: self.service.values[key] for key in REALTIME_KEYS})
        if not engine.speak_to_mic(text):
            return False
        self.update_state(mic_busy=True)
        self._mic_timer.start()
        return True

    @Slot()
    def stopMicSpeech(self):
        self.service.engine.stop_mic_speech()
        self._poll_mic()

    def _poll_mic(self):
        busy = bool(self.service.engine.mic_speech_busy())
        self.update_state(mic_busy=busy)
        if not busy:
            self._mic_timer.stop()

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
        if key in INSTANT_KEYS:
            self.service.save_keys([key])
        if key in LIVE_KEYS:
            self.service.apply_realtime_config()
        if key in ("ask_before_reading", "read_chat_aloud"):
            self.sync_asking()

    @Slot()
    def applyDelays(self):
        self.service.apply_realtime_config()

    @Slot(str)
    def setFilterText(self, text):
        self.service.filter_text = text or ""
        self.update_state(filter_text=self.service.filter_text)

    @Slot(result=bool)
    def save(self):
        return bool(self.service.save())
