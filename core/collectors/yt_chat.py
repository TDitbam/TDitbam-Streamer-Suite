"""Deliver live YouTube messages without replay-style pacing."""

from math import isfinite
from queue import Full

import pytchat

from ..app_logger import get_logger
from ..chat_emoji import youtube_text


logger = get_logger("YouTube")
RECENT_ID_LIMIT = 1000
MIN_POLL_INTERVAL = 0.5
INITIAL_RETRY_DELAY = 5
MAX_RETRY_DELAY = 60


def youtube_collector(video_id, msg_queue, stop_event):
    logger.info("YouTube Collector started: %s", video_id)
    recent_ids = {}
    retry_delay = INITIAL_RETRY_DELAY

    while not stop_event.is_set():
        chat = None
        try:
            chat = pytchat.create(
                video_id=video_id,
                processor=pytchat.DefaultProcessor(),
                interruptable=False,
                hold_exception=False,
            )
            while not stop_event.is_set() and chat.is_alive():
                batch = chat.get()
                if stop_event.is_set():
                    return
                replay = chat.is_replay()
                # sync_items() artificially spreads a live batch over the gap
                # between its timestamps. Only replay needs that pacing.
                items = batch.sync_items() if replay else batch.items
                for item in items:
                    if stop_event.is_set():
                        return
                    if item.id in recent_ids:
                        continue
                    recent_ids[item.id] = None
                    if len(recent_ids) > RECENT_ID_LIMIT:
                        del recent_ids[next(iter(recent_ids))]
                    try:
                        msg_queue.put_nowait({"author": item.author.name, "message": youtube_text(item)})
                    except Full:
                        logger.warning("Message queue full; dropping YouTube message.")

                if not chat.continuation:
                    break
                retry_delay = INITIAL_RETRY_DELAY
                interval = MIN_POLL_INTERVAL if replay else batch.interval
                if not isfinite(interval):
                    interval = MIN_POLL_INTERVAL
                if stop_event.wait(max(MIN_POLL_INTERVAL, interval)):
                    return
        except pytchat.ChatDataFinished:
            if chat is not None and chat.is_replay():
                logger.info("YouTube chat replay ended: %s", video_id)
                return
            logger.info("YouTube chat is unavailable; reconnecting: %s", video_id)
        except Exception as error:
            if not stop_event.is_set():
                logger.warning("YouTube chat interrupted: %s", error)
        finally:
            if chat is not None:
                chat.terminate()

        if stop_event.wait(retry_delay):
            return
        retry_delay = min(retry_delay * 2, MAX_RETRY_DELAY)
