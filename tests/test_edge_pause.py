import asyncio
import unittest
from unittest import mock

from edge_tts.exceptions import ConnectionClosedBeforeAudio, NoAudioReceived

from core import tts_engine

DOWN = ConnectionClosedBeforeAudio("closed")


class EdgePauseTest(unittest.TestCase):
    def setUp(self):
        engine = self.engine = tts_engine.ChatTTSEngine.__new__(tts_engine.ChatTTSEngine)
        engine.voice, engine.voice_provider, engine._edge_paused = "premwadee", "edge", {}
        engine._save_gtts = self.gtts = mock.Mock()
        engine._save_edge_tts = self.edge = mock.AsyncMock()
        self.now = 1000.0
        for patch in (mock.patch.object(tts_engine.time, "monotonic", lambda: self.now),
                      mock.patch.object(tts_engine.asyncio, "sleep", mock.AsyncMock())):
            patch.start()
            self.addCleanup(patch.stop)

    def read(self):
        """Edge and gTTS calls of one message."""
        self.edge.reset_mock()
        self.gtts.reset_mock()
        # The event loop needs the real clock.
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(self.engine._generate_audio("hi", "x.mp3"))
        finally:
            loop.close()
        return self.edge.await_count, self.gtts.call_count

    def test_voice_that_is_down_is_left_alone_then_tried_again(self):
        self.edge.side_effect = DOWN
        self.assertEqual(self.read(), (2, 1))
        self.assertEqual(self.read(), (0, 1), "no waiting for the next messages")
        self.now += tts_engine.EDGE_PAUSE_S
        self.assertEqual(self.read(), (1, 1), "one try")
        self.assertEqual(self.read(), (0, 1))
        self.now += tts_engine.EDGE_PAUSE_S
        self.edge.side_effect = None
        self.assertEqual(self.read(), (1, 0), "it is back")
        self.assertEqual(self.engine._edge_paused, {})

    def test_other_voice_works_at_once(self):
        self.edge.side_effect = asyncio.TimeoutError()
        self.read()
        self.edge.side_effect = None
        self.engine.voice = "niwat"
        self.assertEqual(self.read(), (1, 0))
        self.engine.voice, self.engine.voice_provider = "premwadee", "gtts"
        self.assertEqual(self.read(), (0, 1))

    def test_one_bad_text_or_a_short_problem_does_not_pause(self):
        self.edge.side_effect = NoAudioReceived("nothing to speak")
        self.assertEqual(self.read(), (2, 1))
        self.edge.side_effect = [DOWN, None]
        self.assertEqual(self.read(), (2, 0))
        self.assertEqual(self.engine._edge_paused, {})


if __name__ == "__main__":
    unittest.main()
