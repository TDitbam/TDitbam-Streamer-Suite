import configparser
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core.removed_settings import drop_api_voice_settings
from core.tts_engine import ChatTTSEngine
from gui.qt.controllers.chat import CHOICES
from gui.qt.services import CHAT_DEFAULTS, ChatService


def config(**settings):
    result = configparser.ConfigParser()
    result["settings"] = settings
    return result


class RemovedApiVoicesTests(unittest.TestCase):
    def test_old_keys_are_deleted_and_the_file_is_saved(self):
        old = config(voice_provider="openai", openai_api_key="test", gemini_api_key="test", voice="v", ollama_model="m")
        app = SimpleNamespace(config=old, engine=Mock(), write_config=Mock())
        service = ChatService(app, Mock())
        self.assertEqual({"voice_provider": "edge", "voice": "v", "ollama_model": "m"}, dict(old["settings"]))
        self.assertEqual("edge", service.values["voice_provider"])
        app.write_config.assert_called_once()

    def test_clean_config_is_left_alone(self):
        for clean in (config(voice_provider="gtts"), config(), configparser.ConfigParser()):
            self.assertFalse(drop_api_voice_settings(clean))

    def test_only_keyless_voices_are_offered(self):
        self.assertEqual(["edge", "gtts"], CHOICES["providers"])
        self.assertFalse([key for key in CHAT_DEFAULTS if "api_key" in key])

    def test_engine_maps_removed_voice_to_edge(self):
        with patch.object(ChatTTSEngine, "_ensure_directories"), patch.object(ChatTTSEngine, "_load_profanity_list"):
            engine = ChatTTSEngine()
        for value, expected in (("gemini", "edge"), ("gtts", "gtts"), ("openai", "edge")):
            engine.update_config({"voice_provider": value})
            self.assertEqual(expected, engine.voice_provider)


if __name__ == "__main__":
    unittest.main()
