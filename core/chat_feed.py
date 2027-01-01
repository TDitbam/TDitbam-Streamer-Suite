"""Copy live chat to other parts of the app while the bot reads it."""


class ChatTap:
    """The queue end a collector writes to; every message is also shown.

    Messages are reported before they are queued, so the screen does not wait
    for the voice and still gets what a full queue drops.
    """

    def __init__(self, target, platform, stop_event, report):
        self._target, self.platform = target, platform
        self._stop_event, self._report = stop_event, report

    def put_nowait(self, data):
        if not self._stop_event.is_set():
            self._report(self.platform, data)
        self._target.put_nowait(data)
