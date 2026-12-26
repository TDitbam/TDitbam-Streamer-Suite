"""AI Assistant page, tab "Text to Voice": typed text becomes an MP3 clip."""

import os
import shutil
import threading

from PySide6.QtCore import Property, Slot

from core import cable_output
from core.app_logger import get_app_dir, get_logger
from core.mobile_mic.voice_alerts import _default_play as play_clip, _default_play_to_mic as play_clip_to_mic
from core.voice_clips import DEFAULT_VOICE, MAX_TEXT, SPEEDS, VOICES, ClipStore

from ..base import StateObject, as_bool, plain

SECTION = "voice_maker"


class VoiceMakerController(StateObject):
    def __init__(self, app, store=None, play=play_clip, play_to_mic=play_clip_to_mic):
        super().__init__(app)
        self.app = app
        self.logger = get_logger("Text to Voice")
        self._store = store or ClipStore(os.path.join(get_app_dir(), "voice_clips"))
        self._play = play
        self._play_to_mic = play_to_mic
        self._stop = threading.Event()
        config = app.config
        voice = config.get(SECTION, "voice", fallback=DEFAULT_VOICE)
        speed = config.get(SECTION, "speed", fallback="0")
        self.update_state(
            busy=False, playing="", status="", status_style="muted", clips=[],
            voice=voice if voice in VOICES else DEFAULT_VOICE,
            speed=int(speed) if speed in map(str, SPEEDS) else 0,
            to_mic=as_bool(config.get(SECTION, "to_mic", fallback="False")),
        )
        self.refresh()

    voices = Property("QVariantList", lambda self: [{"key": key, "label": label} for key, label in VOICES.items()], constant=True)
    speeds = Property("QVariantList", lambda self: [{"key": speed, "label": f"{100 + speed}%"} for speed in SPEEDS], constant=True)
    maxText = Property(int, lambda self: MAX_TEXT, constant=True)

    def _say(self, text, style="muted", detail=""):
        self.update_state(status=self.app.tr(text) + detail, status_style=style)

    @Slot()
    def refresh(self):
        self.update_state(clips=[dict(clip, voice=VOICES.get(clip["voice"], ""), speed=f"{100 + clip['speed']}%" if clip["speed"] else "")
                                 for clip in self._store.clips()])

    @Slot(str, "QVariant")
    def set(self, key, value):
        value = plain(value)
        if key == "to_mic":
            value = as_bool(value)
        elif key == "speed":
            value = int(value)
        if (key, value) not in [("to_mic", True), ("to_mic", False), *(("speed", s) for s in SPEEDS), *(("voice", v) for v in VOICES)]:
            return
        self.update_state({key: value})
        config = self.app.config
        if not config.has_section(SECTION):
            config.add_section(SECTION)
        config.set(SECTION, key, str(value))
        self.app.write_config()
        if key == "to_mic" and value and cable_output.find_cable() is None:
            self.app.inform("Text to Voice", self.app.tr(
                "VB-CABLE (CABLE Input) was not found. Install VB-CABLE from the Mobile Microphone page."))

    @Slot(str, result=bool)
    def make(self, text):
        """Make the clip in the background, then play it."""
        text = (text or "").strip()
        if not text or len(text) > MAX_TEXT or self.get("busy"):
            return False
        voice, speed = self.get("voice"), self.get("speed")
        self.update_state(busy=True)
        self._say("Making the voice...")

        def done(name):
            self.update_state(busy=False)
            self.refresh()
            self._say("The voice is ready and kept below.", "success")
            self.play(name)

        def failed(error):
            self.logger.warning(f"Text to Voice failed: {error!r}")
            self.update_state(busy=False)
            self._say("The voice could not be made. Check the internet or choose another voice.", "danger", f" ({error})")

        self.app.run_task(lambda: self._store.make(text, voice, speed), done, failed)
        return True

    # ----- one clip -----

    @Slot(str)
    def play(self, name):
        path = self._store.path(name)
        if path is None:
            self.refresh()
            return
        self.stop()
        self._stop = stop = threading.Event()
        to_mic = self.get("to_mic")
        self.update_state(playing=name)

        def problem(error):
            self.logger.warning(f"Text to Voice could not play: {error!r}")
            self.app.call_in_ui(lambda: self._say("The clip could not be played:", "danger", f" {error}"))

        def work():
            mic = None
            try:
                if to_mic:
                    try:
                        mic = self._play_to_mic(path)
                    except Exception as error:  # the speakers still play it
                        problem(error)
                self._play(path, stop)
                while mic is not None and not mic.done() and not stop.wait(0.03):
                    pass
            except Exception as error:
                problem(error)
            finally:
                if mic is not None:
                    mic.close()
                self.app.call_in_ui(lambda: self._stop is stop and self.update_state(playing=""))

        threading.Thread(target=work, name="text-to-voice", daemon=True).start()

    @Slot()
    def stop(self):
        self._stop.set()
        self.update_state(playing="")

    @Slot(str)
    def saveAs(self, name):
        source = self._store.path(name)
        if source is None:
            self.refresh()
            return

        def chosen(path):
            if not path.lower().endswith(".mp3"):
                path += ".mp3"
            try:
                shutil.copyfile(source, path)
            except (OSError, shutil.SameFileError) as error:
                self._say("The file could not be saved:", "danger", f" {error}")
            else:
                self._say("Saved:", "success", f" {path}")

        self.app.pick_file("Save voice clip", ["MP3 (*.mp3)"], chosen, mode="save:" + name)

    @Slot(str)
    def remove(self, name):
        def accept():
            if self.get("playing") == name:
                self.stop()
            try:
                self._store.delete(name)
            except OSError as error:
                self._say("The clip could not be deleted:", "danger", f" {error}")
            self.refresh()

        self.app.ask("Delete voice clip", "Delete this voice clip? The file cannot be recovered.", accept, kind="warning")

    @Slot()
    def openFolder(self):
        os.makedirs(self._store.folder, exist_ok=True)
        self.app.open_uri(self._store.folder)

    def shutdown(self):
        self._stop.set()
