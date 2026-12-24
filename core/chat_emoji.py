"""Remove emoji from live chat before it is spoken."""

import re

# YouTube sends emoji as names without spaces between them, often glued to the
# text: "555:face-red-heart-shape::face-red-heart-shape:".
_ALONE = re.compile(r"(?<![\w:])(?::[^\s:]+:)+(?![\w:])")
# Glued to Thai text or a number the name must be plain ASCII with a letter, so
# times ("10:30:45"), URLs and "a:b:c" stay.
_GLUED = re.compile(r"(?<![A-Za-z_:/])(?::(?=[^\s:]*[A-Za-z])[A-Za-z0-9_+\-]+:)+(?![A-Za-z0-9_:/])")
_UNICODE = re.compile(
    "[0-9#*]\ufe0f?\u20e3"                                        # keycaps
    "|[\u00a9\u00ae\u203c\u2049\u2122\u2139\u2190-\u21ff]\ufe0f"  # text symbols shown as emoji
    "|[\u231a-\u23ff\u25aa-\u25fe\u2600-\u27bf\u2934\u2935\u2b00-\u2bff\u3030\u303d\u3297\u3299"
    "\U0001f000-\U0001faff\U000e0020-\U000e007f\u200d\ufe0e\ufe0f\u20e3]"
)
# TikTok writes its own emoji as "[laughwithtears]".
_TIKTOK = re.compile(r"\[[A-Za-z]+\]")


def strip_emoji(text):
    """``text`` without :emoji: names and Unicode emoji, spaces tidied."""
    for pattern in (_ALONE, _GLUED, _UNICODE):
        text = pattern.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def strip_tiktok_emoji(text):
    return _TIKTOK.sub(" ", text or "")


def youtube_text(item):
    """The typed text of a pytchat message: it lists emoji as separate dicts."""
    parts = getattr(item, "messageEx", None)
    if not isinstance(parts, list):
        return item.message
    return "".join(part if isinstance(part, str) else " " for part in parts)
