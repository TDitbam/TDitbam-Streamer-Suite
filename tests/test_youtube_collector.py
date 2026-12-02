import unittest
from queue import Queue
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core.collectors import yt_chat


def message(message_id):
    return SimpleNamespace(
        id=message_id, author=SimpleNamespace(name="Viewer"), message=message_id
    )


class YouTubeCollectorTests(unittest.TestCase):
    def setUp(self):
        self.queue = Queue()
        self.stop = Mock(spec=Event)
        self.stop.is_set.return_value = False
        self.stop.wait.return_value = True

    @staticmethod
    def chat(*batches, replay=False):
        chat = Mock()
        chat.is_alive.return_value = True
        chat.is_replay.return_value = replay
        chat.get.side_effect = batches
        return chat

    def test_live_batch_is_delivered_before_waiting_for_next_poll(self):
        batch = SimpleNamespace(
            items=[message("first"), message("second")],
            interval=4.0,
            sync_items=Mock(side_effect=AssertionError("Live data should not be paced")),
        )
        chat = self.chat(batch)

        def on_wait(interval):
            self.assertEqual(4.0, interval)
            self.assertEqual("first", self.queue.get_nowait()["message"])
            self.assertEqual("second", self.queue.get_nowait()["message"])
            return True

        self.stop.wait.side_effect = on_wait
        with patch.object(yt_chat.pytchat, "create", return_value=chat):
            yt_chat.youtube_collector("video", self.queue, self.stop)

        chat.terminate.assert_called_once()
        batch.sync_items.assert_not_called()

    def test_idle_poll_uses_interval_floor_and_cancels_cleanly(self):
        chat = self.chat(SimpleNamespace(items=[], interval=0))
        with patch.object(yt_chat.pytchat, "create", return_value=chat):
            yt_chat.youtube_collector("video", self.queue, self.stop)
        self.stop.wait.assert_called_once_with(yt_chat.MIN_POLL_INTERVAL)
        self.assertTrue(self.queue.empty())
        chat.terminate.assert_called_once()

    def test_reconnect_keeps_recent_ids_after_buffer_is_full(self):
        first = self.chat(SimpleNamespace(items=[message("a"), message("b"), message("c")], interval=1))
        first.continuation = None
        second = self.chat(SimpleNamespace(items=[message("c"), message("d")], interval=1))
        self.stop.wait.side_effect = [False, True]
        with patch.object(yt_chat, "RECENT_ID_LIMIT", 2), patch.object(
            yt_chat.pytchat, "create", side_effect=[first, second]
        ) as create:
            yt_chat.youtube_collector("video", self.queue, self.stop)
        self.assertEqual(["a", "b", "c", "d"], [
            self.queue.get_nowait()["message"] for _ in range(self.queue.qsize())
        ])
        self.assertIsNot(
            create.call_args_list[0].kwargs["processor"],
            create.call_args_list[1].kwargs["processor"],
        )
        first.terminate.assert_called_once()
        second.terminate.assert_called_once()

    def test_replay_preserves_paced_iterator(self):
        batch = SimpleNamespace(sync_items=Mock(return_value=iter([message("replay")])))
        chat = self.chat(batch, replay=True)
        with patch.object(yt_chat.pytchat, "create", return_value=chat):
            yt_chat.youtube_collector("video", self.queue, self.stop)
        batch.sync_items.assert_called_once()
        self.assertEqual("replay", self.queue.get_nowait()["message"])

    def test_failed_connections_use_cancellable_backoff(self):
        self.stop.wait.side_effect = [False, True]
        with patch.object(yt_chat.pytchat, "create", side_effect=RuntimeError("connection lost")):
            yt_chat.youtube_collector("video", self.queue, self.stop)
        self.assertEqual([5, 10], [call.args[0] for call in self.stop.wait.call_args_list])


if __name__ == "__main__":
    unittest.main()
