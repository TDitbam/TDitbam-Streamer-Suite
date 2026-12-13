"""Offline chat translation through a local Ollama server (https://ollama.com).

Ollama runs language models on this PC, so translation works without the
internet and nothing leaves the machine. Only the standard library is used.
"""
import json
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
