"""AI Assistant page: ask a local Ollama model; the answer is read aloud."""

import json
import threading
from datetime import datetime

from PySide6.QtCore import QTimer, Slot

from core import local_ai
from core.app_logger import get_logger

from ..ai_tools import PROMPT, TOOLS, AppTools, Confirm, with_clock_times
from ..base import StateObject, as_bool, plain
from ..services import REALTIME_KEYS

SECTION = "assistant"
MAX_ROUNDS = 6      # model -> tools -> model ... for one question
MAX_MESSAGES = 60   # shown on the page; older ones scroll away


class AssistantController(StateObject):
    def __init__(self, app, chat_service, stream=local_ai.stream_chat, models=local_ai.list_models, tools=None):
        super().__init__(app)
        self.app = app
        self.service = chat_service
        self.logger = get_logger("Assistant")
        self._stream = stream
        self._list_models = models
        self._tools = tools or AppTools(app)
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._pending = ""          # streamed text not shown yet
        self._job = 0
        self._messages = []
        self._permission = None     # (allow, refuse) of the question on the page
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._poll)
        config = app.config
        self.update_state(
            messages=[], busy=False, speaking=False, status="", models=[], permission=None,
            model=config.get(SECTION, "model", fallback="") or local_ai.DEFAULT_MODEL,
            speak=as_bool(config.get(SECTION, "speak", fallback="True")),
            control=as_bool(config.get(SECTION, "control", fallback="True")),
            skip_permission=as_bool(config.get(SECTION, "skip_permission", fallback="False")),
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

    @Slot(bool)
    def setControl(self, value):
        value = bool(plain(value))
        self.update_state(control=value)
        self._save("control", str(value))

    @Slot(bool)
    def setSkipPermission(self, value):
        """Run the AI's orders without asking; turning this on is asked once."""
        def apply(on):
            # Two steps, so a refused switch goes back to its place.
            self.update_state(skip_permission=not on)
            self.update_state(skip_permission=on)

        def accept():
            apply(True)
            self._save("skip_permission", "True")

        if bool(plain(value)):
            self.app.ask("Skip permission questions", "The AI will do everything at once without asking: also shut the PC down "
                         "at a time, delete files, open the phone microphone or camera, and run your shortcuts. It can misunderstand "
                         "you. Each action is still shown with its warning. Turn this on?",
                         accept, lambda: apply(False), kind="warning")
        else:
            apply(False)
            self._save("skip_permission", "False")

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
        self.update_state(messages=[{"role": m["role"], "text": m["text"], "ok": m.get("ok", True)} for m in self._messages[-MAX_MESSAGES:]])

    # ----- controlling the program -----

    def _start_tool(self, name, arguments, cancel, finish):
        """UI thread: run one tool, after a question when it needs one."""
        warning = ""

        def run(action):
            nonlocal warning
            if cancel.is_set():
                return
            try:
                result = action()
            except ValueError as problem:
                finish(None, {"error": str(problem)})
                return
            except Exception as error:
                self.logger.exception(f"AI Assistant: {name} failed")
                finish(None, {"error": str(error) or type(error).__name__})
                return
            if isinstance(result, Confirm) and self.get("skip_permission"):
                warning = result.warning
                run(result.run)
                return
            if isinstance(result, Confirm):
                self._permission = (lambda: run(result.run), lambda: finish(
                    f"{self.app.tr('Not allowed:')} {result.action}", {"result": "The user did not allow it. Nothing was changed."}, False))
                self.update_state(permission={"action": result.action, "warning": self.app.tr(result.warning)})
                self.app.mobile_voice.say("app_ai_asks")
                if not self.app.page_active("assistant"):
                    self.app.notify_windows(self.app.tr("The AI asks for permission"), result.action)
                return
            line, answer = result
            if line and warning:  # nobody was asked: tell it now
                line = f"{self.app.tr(line)}\n⚠ {self.app.tr(warning)}"
            finish(line, answer if isinstance(answer, dict) else {"result": answer})

        run(lambda: self._tools.run(name, arguments))

    @Slot(bool)
    def answerPermission(self, allowed):
        """Allow / Don't allow under the question."""
        choice, self._permission = self._permission, None
        self.update_state(permission=None)
        if choice is not None and not self._cancel.is_set():
            choice[0 if allowed else 1]()

    def _use_tool(self, call, job, cancel):
        """Worker: returns the message with the tool's result for the model."""
        function = call.get("function") or {}
        name, arguments = str(function.get("name") or ""), function.get("arguments")
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments or "{}")
            except ValueError:
                pass  # refused below: not an object
        finished, answers = threading.Event(), []

        def finish(line, answer, ok=True):
            if line and job == self._job:
                # Shown by the program itself, so the user sees what really happened.
                self._messages.insert(len(self._messages) - 1, {"role": "action", "text": self.app.tr(line), "ok": ok})
                self._show()
            answers.append(answer)
            finished.set()

        self.app.call_in_ui(lambda: self._start_tool(name, arguments if arguments is not None else {}, cancel, finish))
        while not finished.wait(0.1):
            if cancel.is_set() or self.app.shutdown_event.is_set():
                raise local_ai.Cancelled()
        self.logger.info(f"AI Assistant used {name}")
        return {"role": "tool", "tool_name": name, "content": json.dumps(answers[0], ensure_ascii=False)}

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

        control = bool(self.get("control"))
        trace = []       # tool calls and results: later questions may refer to them
        refused = []     # the model has no tool support

        def round_of(messages, tools):
            calls = []
            extra = {"tools": tools, "calls": calls} if tools else {}
            text = self._stream(messages, model, url, on_text, cancel.is_set, **extra)
            if speak:
                say(splitter.flush())
            return text, calls

        def work():
            if not control:
                return round_of(local_ai.assistant_messages(history, question), None)[0]
            now = datetime.now()
            messages = local_ai.assistant_messages(
                history, with_clock_times(question), PROMPT.replace("{now}", f"{now:%A %Y-%m-%d %H:%M}"))
            texts = []
            for number in range(MAX_ROUNDS):
                try:
                    # The last round has to answer with what is known.
                    text, calls = round_of(messages + trace, TOOLS if number < MAX_ROUNDS - 1 else None)
                except local_ai.LocalAIError as error:
                    if number or "does not support tools" not in str(error):
                        raise
                    refused.append(True)
                    return round_of(local_ai.assistant_messages(history, question), None)[0]
                if text:
                    texts.append(text)
                if not calls:
                    break
                on_text("\n" if text else "")
                trace.append({"role": "assistant", "content": text, "tool_calls": calls})
                for call in calls:
                    trace.append(self._use_tool(call, job, cancel))
            return "\n".join(texts)

        def done(answer):
            if job == self._job:
                self._messages[-1]["trace"] = trace
                self._finish(answer, self.app.tr("This model cannot control the program. Choose one that supports tools, "
                                                 "for example qwen3.5:4b.") if refused else "")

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
        self.answerPermission(False)  # the question goes away; nothing runs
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
