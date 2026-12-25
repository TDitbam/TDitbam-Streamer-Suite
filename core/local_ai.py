"""Local AI through an Ollama server (https://ollama.com): chat translation and the AI Assistant.

Ollama runs language models on this PC, so translation works without the
internet and nothing leaves the machine. Only the standard library is used.
"""
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict

from .thai_separator import TranslationRateLimited

DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen3.5:4b"
REQUEST_TIMEOUT = 20.0
# After a connection failure, skip Ollama for a while instead of making every
# chat message wait for another timeout.
RETRY_AFTER = 30.0
MAX_OUTPUT_CHARS = 400

SYSTEM_PROMPT = (
    "Translate the user's live-stream chat message into natural Thai. Keep names, "
    "emotes, numbers and Thai text as they are. Reply with the Thai translation only, "
    "no notes."
)


class LocalAIError(RuntimeError):
    """Ollama answered with an error, or with no usable text."""


class LocalAIUnavailable(TranslationRateLimited):
    """Ollama could not be reached; chat keeps the original text for now."""


def _opener():
    # Local server: never route through a system proxy.
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def normalize_url(url):
    url = (url or "").strip().rstrip("/") or DEFAULT_URL
    if "://" not in url:
        url = "http://" + url
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError("Ollama address must look like http://127.0.0.1:11434")
    return url


def _request(url, path, body=None, timeout=REQUEST_TIMEOUT):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(normalize_url(url) + path, data,
                                     {"Content-Type": "application/json"})
    try:
        with _opener().open(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        try:
            detail = json.loads(error.read().decode("utf-8")).get("error", "")
        except (ValueError, OSError, AttributeError):
            detail = ""
        raise LocalAIError(detail or "Ollama returned HTTP %s" % error.code) from error
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise LocalAIUnavailable("Ollama is not running at %s" % normalize_url(url)) from error


def list_models(url=DEFAULT_URL, timeout=5.0):
    """Names of the models installed in Ollama, sorted."""
    reply = _request(url, "/api/tags", timeout=timeout)
    return sorted(m.get("name", "") for m in reply.get("models", []) if m.get("name"))


def clean_reply(text):
    """The translation without wrapping quotes, notes on later lines or think tags."""
    text = (text or "").strip()
    if "</think>" in text:
        text = text.rsplit("</think>", 1)[1].strip()
    text = text.splitlines()[0].strip() if text else ""
    if len(text) >= 2 and (text[0] + text[-1]) in ('""', "''", "“”", "「」", "‘’"):
        text = text[1:-1].strip()
    return text[:MAX_OUTPUT_CHARS]


class OllamaTranslator:
    """Translate chat chunks into Thai with a local model; thread safe, cached."""

    def __init__(self, model=DEFAULT_MODEL, url=DEFAULT_URL, cache_size=500):
        self.model = model or DEFAULT_MODEL
        self.url = url or DEFAULT_URL
        self.cache_size = cache_size
        self._cache = OrderedDict()
        self._lock = threading.Lock()
        self._down_until = 0.0
        self._think_supported = True

    def configure(self, model=None, url=None):
        with self._lock:
            changed = (model and model != self.model) or (url and url != self.url)
            if model:
                self.model = model
            if url:
                self.url = url
            if changed:
                self._cache.clear()
                self._down_until = 0.0
                self._think_supported = True

    def _chat(self, text):
        body = {
            "model": self.model, "stream": False, "keep_alive": "30m",
            "options": {"temperature": 0.2, "num_predict": 160},
            "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                         {"role": "user", "content": text}],
        }
        if self._think_supported:
            body["think"] = False  # reasoning models answer far faster without it
        try:
            return _request(self.url, "/api/chat", body)
        except LocalAIError as error:
            if self._think_supported and "think" in str(error).lower():
                self._think_supported = False
                body.pop("think", None)
                return _request(self.url, "/api/chat", body)
            raise

    def translate(self, text):
        text = (text or "").strip()
        if not text:
            return text
        with self._lock:
            cached = self._cache.get(text)
            if cached is not None:
                self._cache.move_to_end(text)
                return cached
            if time.monotonic() < self._down_until:
                raise LocalAIUnavailable("Ollama is not reachable; retrying shortly")
        try:
            reply = self._chat(text)
        except LocalAIUnavailable:
            with self._lock:
                self._down_until = time.monotonic() + RETRY_AFTER
            raise
        translated = clean_reply((reply.get("message") or {}).get("content", ""))
        if not translated:
            raise LocalAIError("The model returned no translation")
        with self._lock:
            self._cache[text] = translated
            while len(self._cache) > self.cache_size:
                self._cache.popitem(last=False)
        return translated


# ----- AI Assistant: ask questions, answers are read aloud -----

ASSISTANT_PROMPT = (
    "You are the AI assistant inside TDitbam Streamer Suite, running offline on the user's PC. "
    "Reply in the language the user writes in (Thai by default). Keep answers short and clear: "
    "a few sentences unless the user asks for more. Your reply is read aloud, so write plain "
    "spoken sentences with no markdown, tables, emoji or code blocks. "
    "If you do not know something, say so instead of guessing.\n"
    "Facts about TDitbam Streamer Suite, a Windows app for streamers and gamers, for questions about it: "
    "Dashboard shows CPU (P-Core/E-Core), RAM and GPU use. Bot Live Chat (บอทอ่านแชท) reads YouTube, Twitch and "
    "TikTok live chat aloud with Edge-TTS or gTTS voices, can translate chat to Thai "
    "with Google or offline with Ollama, and filters bad words. Optimizer gives chosen games P-Cores or "
    "E-Cores and priority, and CPU Stability caps CPU clock through the Windows power plan (both need "
    "admin rights). The Cleanup tab of Optimizer removes temporary files. Windows Tools has WinGet and a shutdown timer. "
    "Mobile Microphone, Screen Share and Phone Webcam use an Android phone over USB or Wi-Fi with "
    "scrcpy, and VB-CABLE carries the phone mic to other apps. Voice to Mic speaks typed text into "
    "VB-CABLE so Discord or games hear it. Shortcuts are buttons that open websites, programs or "
    "commands, also from cmd with StreamerSuite.exe --shortcut NAME. Reminders speaks up to 20 "
    "texts at chosen times and can repeat them until acknowledged. AI Assistant is this page. "
    "The app does not record, stream or analyse viewers; OBS or similar software does the streaming."
)
ASSISTANT_HISTORY = 12      # earlier messages sent back to the model for context
ASSISTANT_MAX_TOKENS = 700


class Cancelled(Exception):
    """The user pressed Stop while the answer was coming in."""


def stream_chat(messages, model=DEFAULT_MODEL, url=DEFAULT_URL, on_text=None, should_stop=None,
                timeout=120.0, tools=None, calls=None):
    """Ask Ollama and return the whole answer; ``on_text(piece)`` gets it as it arrives.

    With ``tools`` the model may ask for some of them: they are added to the list ``calls``."""
    body = {"model": model or DEFAULT_MODEL, "stream": True, "think": False, "keep_alive": "30m",
            "options": {"num_predict": ASSISTANT_MAX_TOKENS}, "messages": list(messages)}
    if tools:
        body["tools"] = tools
        body["options"]["temperature"] = 0.1  # orders: the same words should do the same

    def open_stream(payload):
        request = urllib.request.Request(normalize_url(url) + "/api/chat",
                                         json.dumps(payload).encode("utf-8"),
                                         {"Content-Type": "application/json"})
        try:
            return _opener().open(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            try:
                detail = json.loads(error.read().decode("utf-8")).get("error", "")
            except (ValueError, OSError, AttributeError):
                detail = ""
            raise LocalAIError(detail or "Ollama returned HTTP %s" % error.code) from error
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise LocalAIUnavailable("Ollama is not running at %s" % normalize_url(url)) from error

    try:
        response = open_stream(body)
    except LocalAIError as error:
        if "think" not in str(error).lower():
            raise
        body.pop("think")
        response = open_stream(body)
    parts = []
    with response:
        for line in response:
            if should_stop is not None and should_stop():
                raise Cancelled()
            line = line.strip()
            if not line:
                continue
            try:
                chunk = json.loads(line.decode("utf-8"))
            except ValueError:
                continue
            if chunk.get("error"):
                raise LocalAIError(chunk["error"])
            message = chunk.get("message") or {}
            if calls is not None:
                calls.extend(message.get("tool_calls") or ())
            piece = message.get("content", "")
            if piece:
                parts.append(piece)
                if on_text is not None:
                    on_text(piece)
            if chunk.get("done"):
                break
    return "".join(parts).strip()


def assistant_messages(history, question, extra_prompt=""):
    """System prompt + the last few turns (with the tools used in them) + the new question."""
    messages = [{"role": "system", "content": ASSISTANT_PROMPT + extra_prompt}]
    for item in list(history)[-ASSISTANT_HISTORY:]:
        messages.extend(item.get("trace") or ())
        if item.get("role") in ("user", "assistant") and item.get("text"):
            messages.append({"role": item["role"], "content": item["text"]})
    messages.append({"role": "user", "content": question})
    return messages


_MARKUP = [
    (re.compile(r"```.*?```", re.S), " "),
    (re.compile(r"`([^`]*)`"), r"\1"),
    (re.compile(r"!?\[([^\]]*)\]\([^)]*\)"), r"\1"),
    (re.compile(r"https?://\S+"), " "),
    (re.compile(r"^\s{0,3}(#{1,6}|>|[-*+•]|\d+[.)])\s+", re.M), ""),
    (re.compile(r"(\*\*|__|\*|~~)"), ""),
    (re.compile(r"[|]"), " "),
]


def speakable(text):
    """Text as it should be read aloud: no markdown, links or code."""
    for pattern, replacement in _MARKUP:
        text = pattern.sub(replacement, text)
    return re.sub(r"[ \t]+", " ", text).strip()


class SentenceSplitter:
    """Cut a streamed answer into pieces that can be spoken while the rest arrives."""
    ENDS = ".!?。！？\n"

    def __init__(self, min_chars=60, max_chars=220):
        self.min_chars, self.max_chars = min_chars, max_chars
        self._buffer = ""

    def feed(self, piece):
        self._buffer += piece
        out = []
        while True:
            cut = self._cut()
            if cut is None:
                return out
            text, self._buffer = self._buffer[:cut], self._buffer[cut:]
            if text.strip():
                out.append(text.strip())

    def _cut(self):
        buffer = self._buffer
        # A line break ends a piece, unless the line so far is tiny ("1.").
        newline = buffer.find("\n")
        while newline != -1:
            if newline >= self.min_chars or len(buffer[:newline].strip()) >= 8:
                return newline + 1
            newline = buffer.find("\n", newline + 1)
        # Sentence punctuation followed by a space ("3.5" is not an end).
        for i in range(self.min_chars, len(buffer) - 1):
            if buffer[i] in self.ENDS and buffer[i + 1].isspace():
                return i + 1
        # Thai often has no punctuation: cut long text at a space.
        if len(buffer) > self.max_chars:
            space = buffer.rfind(" ", self.min_chars, self.max_chars)
            return space + 1 if space > 0 else self.max_chars
        return None

    def flush(self):
        text, self._buffer = self._buffer.strip(), ""
        return [text] if text else []
