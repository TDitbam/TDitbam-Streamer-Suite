"""AI Assistant page: ask a local Ollama model; the answer is read aloud."""

import threading

from PySide6.QtCore import QTimer, Slot

from core import local_ai
from core.app_logger import get_logger

from ..base import StateObject, as_bool, plain
from ..services import REALTIME_KEYS

SECTION = "assistant"
MAX_MESSAGES = 60   # shown on the page; older ones scroll away


class AssistantController(StateObject):
    def __init__(self, app, chat_service, stream=local_ai.stream_chat, models=local_ai.list_models):
        super().__init__(app)
        self.app = app
        self.service = chat_service
        self.logger = get_logger("Assistant")
        self._stream = stream
        self._list_models = models
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._pending = ""          # streamed text not shown yet
        self._job = 0
        self._messages = []
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._poll)
        config = app.config
        self.update_state(
            messages=[], busy=False, speaking=False, status="", models=[],
            model=config.get(SECTION, "model", fallback="") or local_ai.DEFAULT_MODEL,
            speak=as_bool(config.get(SECTION, "speak", fallback="True")),
        )

    # ----- settings -----

    def _save(self, key, value):
        config = self.app.config
        if not config.has_section(SECTION):
            config.add_section(SECTION)
        config.set(SECTION, key, value)
        self.app.write_config()

    @Slot(bool)
    def setSpeak(self, value):
        value = bool(plain(value))
        self.update_state(speak=value)
        self._save("speak", str(value))
        if not value:
            self.service.engine.stop_mic_speech()

    @Slot(str)
    def setModel(self, model):
        model = (model or "").strip()
        if model:
            self.update_state(model=model)
            self._save("model", model)

    @Slot()
    def refreshModels(self):
        url = self.service.values.get("ollama_url") or local_ai.DEFAULT_URL

        def done(models):
            model = self.get("model")
            if models and model not in models:
                status = self.app.tr("Model not installed: ") + model
            elif not models:
                status = self.app.tr("Ollama is running but has no models. Run: ollama pull ") + local_ai.DEFAULT_MODEL
            else:
                status = ""
            if model not in models:
                models = models + [model]
            self.update_state(models=models, status=status)

        def failed(error):
            self.update_state(models=[self.get("model")],
                              status=self.app.tr("Ollama is not running. Install it from ollama.com, then open it."))

        self.app.run_task(lambda: self._list_models(url), done, failed)

    # ----- asking -----

    def _show(self):
        self.update_state(messages=[dict(m) for m in self._messages[-MAX_MESSAGES:]])

    @Slot(str, result=bool)
    def ask(self, question):
        question = (question or "").strip()
        if not question or self.get("busy"):
            return False
        history = [m for m in self._messages if m.get("text")]
        self._messages.append({"role": "user", "text": question})
        self._messages.append({"role": "assistant", "text": ""})
        self._job += 1
        job = self._job
        self._cancel = cancel = threading.Event()
        with self._lock:
            self._pending = ""
        speak = bool(self.get("speak"))
        engine = self.service.engine
        if speak:
            engine.stop_mic_speech()
            # Answers use the voice chosen on the Bot Live Chat page.
            engine.update_config({key: self.service.values[key] for key in REALTIME_KEYS})
        model = self.get("model")
        url = self.service.values.get("ollama_url") or local_ai.DEFAULT_URL
        splitter = local_ai.SentenceSplitter()

        def say(pieces):
            for piece in pieces:
                text = local_ai.speakable(piece)
                if text and not cancel.is_set() and not engine.speak_aloud(text):
                    self.logger.warning("AI Assistant: speech queue is full, a sentence was skipped")

        def on_text(piece):
            with self._lock:
                self._pending += piece
            if speak:
                say(splitter.feed(piece))

        def work():
            answer = self._stream(local_ai.assistant_messages(history, question), model, url,
                                  on_text, cancel.is_set)
            if speak:
                say(splitter.flush())
            return answer

        def done(answer):
            if job == self._job:
                self._finish(answer, "")

        def failed(error):
            if job != self._job:
                return
            if isinstance(error, local_ai.Cancelled):
                self._finish(None, self.app.tr("Stopped."))
            elif isinstance(error, local_ai.LocalAIUnavailable):
                self._finish(None, self.app.tr("Ollama is not running. Install it from ollama.com, then open it."))
            else:
                self._finish(None, self.app.tr("AI error: ") + str(error))

        self.update_state(busy=True, status=self.app.tr("Thinking..."))
        self._show()
        self._timer.start()
        self.app.run_task(work, done, failed)
        return True

    def _take_pending(self):
        with self._lock:
            text, self._pending = self._pending, ""
        return text

    def _poll(self):
        text = self._take_pending()
        if text and self._messages and self._messages[-1]["role"] == "assistant":
            self._messages[-1]["text"] += text
            self._show()
        speaking = bool(self.service.engine.mic_speech_busy()) if self.get("speak") else False
        self.update_state(speaking=speaking)
        if not self.get("busy") and not speaking:
            self._timer.stop()

    def _finish(self, answer, status):
        last = self._messages[-1] if self._messages else None
        if last is not None and last["role"] == "assistant":
            last["text"] += self._take_pending()
            if answer is not None:
                last["text"] = answer
            if not last["text"].strip():
                self._messages.pop()
        self.update_state(busy=False, status=status)
        self._show()

    @Slot()
    def stop(self):
        self._cancel.set()
        self.service.engine.stop_mic_speech()
        self._poll()

    @Slot()
    def clear(self):
        self.stop()
        self._job += 1
        self._messages = []
        with self._lock:
            self._pending = ""
        self.update_state(busy=False, status="")
        self._show()

    @Slot(str)
    def copyText(self, text):
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.clipboard().setText(text or "")
