"""Clean config.ini entries of features that no longer exist."""

# Voices that needed an API key, removed in 3.12.6. The keys were stored as
# plain text, so they must not stay behind in the file.
_API_VOICE_KEYS = (
    "gemini_api_key", "gemini_model", "gemini_voice", "gemini_style",
    "openai_api_key", "openai_model", "openai_voice", "openai_instructions", "openai_speed",
)


def drop_api_voice_settings(config):
    """Remove them from ``config``. Returns True when the file needs saving."""
    if not config.has_section("settings"):
        return False
    removed = [config.remove_option("settings", key) for key in _API_VOICE_KEYS]
    if config.get("settings", "voice_provider", fallback="edge") in ("gemini", "openai"):
        config.set("settings", "voice_provider", "edge")
        return True
    return any(removed)
