import configparser
import os
import tempfile
import threading
import unittest
from unittest import mock

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication

from core.voice_clips import MAX_TEXT, ClipStore

EDGE = "edge:th-TH-NiwatNeural"


def write_clip(text, voice, speed, path):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(f"{voice}|{speed}|{text}")


class ClipStoreTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.synth = mock.Mock(side_effect=write_clip)
        self.store = ClipStore(os.path.join(folder.name, "clips"), self.synth)

    def test_clip_is_kept_and_not_made_twice(self):
        self.assertEqual(self.store.clips(), [])
        name = self.store.make(' สวัสดี: "ทุกคน"\nครับ? ', EDGE, 25)
        self.assertTrue(name.endswith(" สวัสดี ทุกคน ครับ.mp3"), name)
        self.assertEqual(self.store.clips(), [{"name": name, "text": 'สวัสดี: "ทุกคน"\nครับ?', "voice": EDGE, "speed": 25}])
        self.assertEqual(self.store.make('สวัสดี: "ทุกคน"\nครับ?', EDGE, 25), name)
        self.assertEqual(self.synth.call_count, 1)
        other = self.store.make('สวัสดี: "ทุกคน"\nครับ?', "gtts:th", 25)
        self.assertNotEqual(other, name)
        self.assertEqual(self.synth.call_args.args[2], 0, "gTTS has no speed")
        self.store.delete(name)
        self.assertEqual([clip["name"] for clip in self.store.clips()], [other])

    def test_failed_clip_leaves_nothing(self):
        for effect in (OSError("offline"), lambda *a: open(a[3], "w").close()):
            self.synth.side_effect = effect
            with self.assertRaises(OSError):
                self.store.make("hello", EDGE)
        self.assertEqual(os.listdir(self.store.folder), [])

    def test_wrong_input_and_files_outside_the_folder(self):
        for text, voice in ((" ", EDGE), ("x" * (MAX_TEXT + 1), EDGE), ("hi", "edge:other")):
            with self.assertRaises(ValueError):
                self.store.make(text, voice)
        name = self.store.make("hi", EDGE)
        outside = os.path.join(os.path.dirname(self.store.folder), "mine.mp3")
        open(outside, "w").close()
        self.store.delete("../mine.mp3")
        self.assertTrue(os.path.isfile(outside))
        with open(os.path.join(self.store.folder, "clips.json"), "w") as handle:
            handle.write("broken")
        self.assertEqual([clip["name"] for clip in self.store.clips()], [name], "the files count, not the list")


class VoiceMakerControllerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.qt = QApplication.instance() or QApplication([])

    def setUp(self):
        from gui.qt.controllers.voice_maker import VoiceMakerController

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.store = ClipStore(os.path.join(folder.name, "clips"), mock.Mock(side_effect=write_clip))
        app = self.app = QObject()
        app.config = configparser.ConfigParser()
        app.tr = lambda text: text
        app.write_config, app.inform, app.ask, app.pick_file = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock()
        app.call_in_ui = lambda callback: callback()

        def run_task(work, done, failed):
            try:
                result = work()
            except Exception as error:
                failed(error)
            else:
                done(result)

        app.run_task = run_task
        self.played, self.finished = [], threading.Event()
        self.mic = mock.Mock(**{"return_value.done.return_value": True})
        self.new = lambda: VoiceMakerController(app, self.store, self.play, self.mic)
        self.page = self.new()

    def play(self, path, stop):
        self.played.append(os.path.basename(path))
        self.finished.set()

    def join(self):
        for thread in threading.enumerate():
            if thread.name == "text-to-voice":
                thread.join(3)

    def test_typed_text_is_made_played_and_listed(self):
        self.assertFalse(self.page.make("  "))
        self.assertTrue(self.page.make("สวัสดี"))
        self.join()
        clip = self.page.get("clips")[0]
        self.assertEqual((clip["text"], clip["voice"], self.played), ("สวัสดี", "gTTS (TH)", [clip["name"]]))
        self.assertEqual((self.page.get("busy"), self.page.get("playing"), self.page.get("status_style")), (False, "", "success"))
        self.mic.assert_not_called()
        self.page.set("to_mic", True)
        self.page.play(clip["name"])
        self.join()
        self.mic.assert_called_once()
        self.mic.return_value.close.assert_called_once()

    def test_failure_is_shown_and_choices_are_kept(self):
        self.store._synth.side_effect = OSError("offline")
        self.page.make("hi")
        self.assertIn("offline", self.page.get("status"))
        self.assertEqual((self.page.get("busy"), self.page.get("status_style"), self.played), (False, "danger", []))
        self.page.set("voice", "gtts:en")
        self.page.set("speed", 50)
        self.page.set("voice", "other")
        self.page.set("busy", True)
        again = self.new()
        self.assertEqual((again.get("voice"), again.get("speed"), again.get("busy")), ("gtts:en", 50, False))

    def test_save_as_and_delete_after_a_question(self):
        self.page.make("hi")
        self.join()
        name = self.page.get("clips")[0]["name"]
        self.page.saveAs(name)
        self.assertEqual(self.app.pick_file.call_args.kwargs["mode"], "save:" + name)
        self.app.pick_file.call_args.args[2](os.path.join(self.folder, "copy"))
        self.assertTrue(os.path.isfile(os.path.join(self.folder, "copy.mp3")))
        self.page.remove(name)
        self.assertEqual(len(self.page.get("clips")), 1, "not before the answer")
        self.app.ask.call_args.args[2]()
        self.assertEqual(self.page.get("clips"), [])


if __name__ == "__main__":
    unittest.main()
