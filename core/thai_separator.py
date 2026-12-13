import re
import logging
import threading
import time
from collections import OrderedDict
from typing import List, Tuple

logger = logging.getLogger("Engine.ThaiSeparator")


class TranslationRateLimited(RuntimeError):
    """Raised while Google Translate is in a cooldown window."""


class TranslationRateLimiter:
    """Throttle, cache, and cool down Google Translate chunk requests."""

    def __init__(self, min_interval=0.25, cooldown_seconds=30.0, cache_size=500):
        self.min_interval = min_interval
        self.cooldown_seconds = cooldown_seconds
        self.cache_size = cache_size
        self._lock = threading.Lock()
        self._next_request_at = 0.0
        self._cooldown_until = 0.0
        self._cache = OrderedDict()

    @staticmethod
    def _is_rate_limit_error(error):
        message = str(error).casefold()
        return any(
            marker in message
            for marker in ("too many requests", "rate limit", "http 429", "status 429")
        )

    def translate(self, translator, text):
        with self._lock:
            cached = self._cache.get(text)
            if cached is not None:
                self._cache.move_to_end(text)
                return cached

            now = time.monotonic()
            if now < self._cooldown_until:
                raise TranslationRateLimited("Google Translate is temporarily rate limited")

            delay = self._next_request_at - now
            if delay > 0:
                time.sleep(delay)

            # Reserve the following request before calling the remote service,
            # so concurrent messages cannot exceed Google's five-per-second cap.
            self._next_request_at = time.monotonic() + self.min_interval
            try:
                translated = translator.translate(text)
            except Exception as error:
                if self._is_rate_limit_error(error):
                    self._cooldown_until = time.monotonic() + self.cooldown_seconds
                    raise TranslationRateLimited("Google Translate rate limit reached") from error
                raise

            self._cache[text] = translated
            self._cache.move_to_end(text)
            while len(self._cache) > self.cache_size:
                self._cache.popitem(last=False)
            return translated

def is_thai_char(char: str) -> bool:
    """Check if a character is in the Thai Unicode range."""
    return '\u0e00' <= char <= '\u0e7f'

def contains_thai(text: str) -> bool:
    """Check if the string contains any Thai characters."""
    return any(is_thai_char(c) for c in text)

def split_thai_and_non_thai(text: str) -> List[Tuple[str, bool]]:
    """
    Splits text into chunks of Thai and non-Thai characters.
    Returns a list of tuples: (chunk_text, is_thai)
    """
    if not text:
        return []
        
    # Split by sequence of Thai characters, keeping the delimiters in the result
    chunks = re.split(r'([\u0e00-\u0e7f]+)', text)
    
    result = []
    for chunk in chunks:
        if not chunk:
            continue
        # If the chunk contains any Thai characters, it's considered a Thai chunk
        is_thai = contains_thai(chunk)
        result.append((chunk, is_thai))
        
    return result

def translate_mixed_text(text: str, translator, translate_chunk=None) -> str:
    """
    Translates non-Thai parts of the text into Thai while leaving Thai parts intact.
    """
    if not text:
        return text

    translate_chunk = translate_chunk or translator.translate
    chunks = split_thai_and_non_thai(text)
    translated_parts = []
    rate_limited = False
    
    for chunk, is_thai in chunks:
        if is_thai:
            translated_parts.append(chunk)
        else:
            # Check if there are translatable characters (e.g. alphabetic letters)
            if any(char.isalpha() for char in chunk):
                try:
                    # Match leading whitespace, actual content, and trailing whitespace
                    match = re.match(r'^(\s*)(.*?)(\s*)$', chunk, re.DOTALL)
                    if match:
                        leading, content, trailing = match.groups()
                        if rate_limited:
                            translated_parts.append(chunk)
                        elif any(c.isalpha() for c in content):
                            # Translate the core content
                            translated = translate_chunk(content)
                            translated_parts.append(f"{leading}{translated}{trailing}")
                        else:
                            translated_parts.append(chunk)
                    else:
                        translated = translate_chunk(chunk)
                        translated_parts.append(translated)
                except TranslationRateLimited as e:
                    logger.warning(f"Translation is unavailable ({e}); using original text temporarily.")
                    rate_limited = True
                    translated_parts.append(chunk)
                except Exception as e:
                    logger.error(f"Failed to translate chunk '{chunk}': {e}")
                    translated_parts.append(chunk)
            else:
                # Pure whitespace, punctuation, or numbers without letters
                translated_parts.append(chunk)
                
    return "".join(translated_parts)
