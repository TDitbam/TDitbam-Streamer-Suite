import io
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock
from contextlib import redirect_stdout
from unittest.mock import patch

from core import hotkeys, shortcuts


class CleanTest(unittest.TestCase):
    def test_url_gets_https(self):
        entry = shortcuts.clean({"kind": "url", "name": "  You   Tube ", "target": "youtube.com"})
        self.assertEqual(entry["target"], "https://youtube.com")
        self.assertEqual(entry["name"], "You Tube")
        self.assertTrue(entry["id"])

    def test_keeps_other_schemes(self):
        entry = shortcuts.clean({"kind": "url", "name": "Steam", "target": "steam://open/main"})
        self.assertEqual(entry["target"], "steam://open/main")

    def test_rejects_bad_entries(self):
        for bad in ({"kind": "url", "name": "", "target": "x"}, {"kind": "url", "name": "a", "target": ""},
                    {"kind": "rm", "name": "a", "target": "x"}, "text"):
            with self.assertRaises(shortcuts.ShortcutError):
                shortcuts.clean(bad)

    def test_fields_per_kind(self):
        url = shortcuts.clean({"kind": "url", "name": "a", "target": "a.com", "args": "x", "workdir": "C:\\"})
        self.assertEqual((url["args"], url["workdir"]), ("", ""))
        cmd = shortcuts.clean({"kind": "command", "name": "c", "target": "dir", "show_window": False})
        self.assertFalse(cmd["show_window"])


class HotkeyTextTest(unittest.TestCase):
    def test_tidy(self):
        for text, wanted in (("shift+CTRL+f5", "Ctrl+Shift+F5"), ("F13", "F13"), ("ctrl+;", "Ctrl+;"), ("", ""), (None, ""),
                             ("Ctrl", ""), ("Ctrl+", ""), ("A+B", ""), ("Ctrl+Nope", "")):
            self.assertEqual(hotkeys.tidy(text), wanted, text)
        self.assertEqual(hotkeys.codes("Ctrl+Alt+1"), (3, 0x31))
        self.assertEqual(len(hotkeys.NAMES), len(hotkeys.KEYS))
        self.assertEqual([hotkeys.problem(key) for key in ("F13", "Ctrl+Alt+C", "Alt+Num1")], ["", "", ""])
        self.assertTrue(all(hotkeys.problem(key) for key in ("A", "Shift+A", "Space", "Alt+F4", "Num1")))

    def test_broken_keys_do_not_lose_the_shortcut(self):
        self.assertEqual(shortcuts.clean({"kind": "url", "name": "a", "target": "b.com", "hotkey": "???"})["hotkey"], "")


class ActionTest(unittest.TestCase):
    def test_action_targets_are_checked(self):
        entry = shortcuts.clean({"kind": "action", "name": "USB", "target": "mic_usb", "workdir": "C:\\"})
        self.assertEqual((entry["target"], entry["workdir"], entry["args"]), ("mic_usb", "", ""))
        with self.assertRaises(shortcuts.ShortcutError):
            shortcuts.clean({"kind": "action", "name": "x", "target": "format_c"})

    def test_action_runs_only_with_the_window(self):
        entry = shortcuts.clean({"kind": "action", "name": "USB", "target": "mic_usb"})
        called = []
        shortcuts.run(entry, actions={"mic_usb": lambda: called.append(1)})
        self.assertEqual(called, [1])
        with self.assertRaises(shortcuts.ShortcutError):
            shortcuts.run(entry)  # cmd: no window, no action


class StorageTest(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "sub", "shortcuts.json")

    def test_round_trip_unicode(self):
        items = [shortcuts.clean({"kind": "url", "name": "ยูทูบ", "target": "youtube.com"}),
                 shortcuts.clean({"kind": "command", "name": "Flush DNS", "target": "ipconfig /flushdns"})]
        shortcuts.save(items, self.path)
        self.assertEqual(shortcuts.load(self.path), items)
        self.assertFalse(os.path.exists(self.path + ".tmp"))

    def test_missing_or_broken_file_is_empty(self):
        self.assertEqual(shortcuts.load(self.path), [])
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as file:
            file.write("{not json")
        self.assertEqual(shortcuts.load(self.path), [])

    def test_skips_invalid_and_duplicate_ids(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w", encoding="utf-8") as file:
            json.dump({"shortcuts": [
                {"id": "a", "kind": "url", "name": "One", "target": "a.com"},
                {"id": "a", "kind": "url", "name": "Two", "target": "b.com"},
                {"kind": "nope", "name": "x", "target": "y"},
            ]}, file)
        items = shortcuts.load(self.path)
        self.assertEqual([i["name"] for i in items], ["One", "Two"])
        self.assertNotEqual(items[0]["id"], items[1]["id"])

    def test_find_by_id_or_name(self):
        items = [shortcuts.clean({"id": "x1", "kind": "url", "name": "OBS Docs", "target": "obsproject.com"})]
        self.assertIs(shortcuts.find(items, "x1"), items[0])
        self.assertIs(shortcuts.find(items, "obs docs"), items[0])
        self.assertIsNone(shortcuts.find(items, "missing"))


class RunTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.popen = lambda *a, **k: self.calls.append(("popen", a, k))
        self.startfile = lambda *a: self.calls.append(("startfile", a))

    def run_entry(self, **entry):
        shortcuts.run(shortcuts.clean(entry), popen=self.popen, startfile=self.startfile)

    def test_url_opens_with_windows(self):
        self.run_entry(kind="url", name="a", target="youtube.com")
        self.assertEqual(self.calls, [("startfile", ("https://youtube.com",))])

    def test_program_with_args(self):
        exe = os.path.join(tempfile.mkdtemp(), "My App.exe")
        open(exe, "wb").close()
        self.run_entry(kind="program", name="a", target=exe, args="--fast")
        kind, args, kwargs = self.calls[0]
        self.assertEqual(args[0], f'"{exe}" --fast')
        self.assertEqual(kwargs["cwd"], os.path.dirname(exe))

    def test_missing_program(self):
        with self.assertRaises(shortcuts.ShortcutError):
            self.run_entry(kind="program", name="a", target="C:\\nope\\missing.exe")

    def test_lnk_uses_startfile(self):
        lnk = os.path.join(tempfile.mkdtemp(), "OBS.lnk")
        open(lnk, "wb").close()
        self.run_entry(kind="program", name="a", target=lnk)
        self.assertEqual(self.calls, [("startfile", (lnk,))])

    def test_command_window_or_hidden(self):
        self.run_entry(kind="command", name="a", target="ipconfig /all")
        self.assertEqual(self.calls[0][1][0], "cmd.exe /k ipconfig /all")
        self.assertEqual(self.calls[0][2]["creationflags"], shortcuts.CREATE_NEW_CONSOLE)
        self.calls.clear()
        self.run_entry(kind="command", name="a", target="ipconfig", show_window=False)
        self.assertEqual(self.calls[0][1][0], "cmd.exe /c ipconfig")
        self.assertEqual(self.calls[0][2]["creationflags"], shortcuts.CREATE_NO_WINDOW)

    def test_bad_workdir(self):
        with self.assertRaises(shortcuts.ShortcutError):
            self.run_entry(kind="command", name="a", target="dir", workdir="C:\\no\\such\\folder")

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_real_hidden_command(self):
        folder = tempfile.mkdtemp()
        marker = os.path.join(folder, "done.txt")
        process = []
        entry = shortcuts.clean({"kind": "command", "name": "t", "target": f'echo ok> "{marker}"',
                                 "show_window": False, "workdir": folder})
        shortcuts.run(entry, popen=lambda *a, **k: process.append(subprocess.Popen(*a, **k)))
        process[0].wait(10)
        with open(marker, encoding="utf-8") as file:
            self.assertEqual(file.read().strip(), "ok")


class CliTest(unittest.TestCase):
    def setUp(self):
        self.items = [shortcuts.clean({"kind": "url", "name": "YouTube", "target": "youtube.com"})]
        patcher = patch.object(shortcuts, "load", lambda path=None: list(self.items))
        patcher.start()
        self.addCleanup(patcher.stop)
        patch_console = patch.object(shortcuts, "_attach_console", lambda: None)
        patch_console.start()
        self.addCleanup(patch_console.stop)

    def cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = shortcuts.cli(list(argv), "StreamerSuite.exe")
        return code, out.getvalue()

    def test_normal_start_is_untouched(self):
        self.assertIsNone(shortcuts.cli([], "x"))
        self.assertIsNone(shortcuts.cli(["--legacy-ui"], "x"))

    def test_runs_by_name(self):
        with patch.object(shortcuts, "run") as run:
            code, out = self.cli("--shortcut", "youtube")
        self.assertEqual(code, 0)
        run.assert_called_once_with(self.items[0])
        self.assertIn("Started: YouTube", out)

    def test_unknown_and_usage(self):
        self.assertEqual(self.cli("--shortcut", "nope")[0], 1)
        self.assertEqual(self.cli("--shortcut")[0], 2)

    def test_list(self):
        code, out = self.cli("--list-shortcuts")
        self.assertEqual(code, 0)
        self.assertIn("YouTube  [url]  https://youtube.com", out)

    def test_command_line_text(self):
        self.assertEqual(shortcuts.command_line("C:\\Program Files\\App\\StreamerSuite.exe", self.items[0]),
                         '"C:\\Program Files\\App\\StreamerSuite.exe" --shortcut YouTube')


class ControllerTest(unittest.TestCase):
    def setUp(self):
        from PySide6.QtCore import QObject
        from gui.qt.controllers.shortcuts import ShortcutsController

        test = self

        class FakeApp(QObject):
            def tr(self, text):
                return text

            def inform(self, *args, **kwargs):
                test.informed.append(args)

            def run_task(self, work, done=None, error=None):
                return work()

            def ask(self, title, text, on_yes):
                on_yes()

            def notify_windows(self, *_args):
                pass

        self.path = os.path.join(tempfile.mkdtemp(), "shortcuts.json")
        self.ran = []
        self.informed = []
        self.app = FakeApp()
        self.registered = []

        class FakeListener:
            refuse = set()

            def set(self, wanted):
                test.registered.append(sorted(wanted.values()))
                return {name for name, keys in wanted.items() if keys in self.refuse}

        self.listener = FakeListener()
        self.ctl = ShortcutsController(self.app, path=self.path, runner=self.ran.append, listener=self.listener)

    def test_add_edit_move_remove(self):
        self.assertEqual(self.ctl.save({"kind": "url", "name": "A", "target": "a.com"}), "")
        self.assertEqual(self.ctl.save({"kind": "command", "name": "B", "target": "dir"}), "")
        self.assertEqual(self.ctl.save({"kind": "url", "name": "a", "target": "x.com"}),
                         "A shortcut with this name already exists")
        items = self.ctl.get("items")
        self.assertIn("--shortcut A", items[0]["command"])
        first = items[0]["id"]
        self.assertEqual(self.ctl.save({"id": first, "kind": "url", "name": "A2", "target": "b.com"}), "")
        self.ctl.move(first, 1)
        self.assertEqual([i["name"] for i in shortcuts.load(self.path)], ["B", "A2"])
        self.ctl.run(first)
        self.assertEqual(self.ran[0]["target"], "https://b.com")
        self.ctl.confirmRemove(first)
        self.assertEqual([i["name"] for i in shortcuts.load(self.path)], ["B"])

    def test_action_shortcuts_and_dashboard_buttons(self):
        calls = []

        class FakeMic:
            def connect_usb_and_start(self):
                calls.append("usb")

            def connect_wireless_and_start(self):
                calls.append("wifi")

            def stop_mic(self):
                calls.append("stop")

        self.app.mobile_mic = FakeMic()
        class FakeTts:
            def toggle(self, system, to_mic=False):
                calls.append((system, to_mic))

        self.app.controllers = {"systemtts": FakeTts()}
        ctl = shortcuts_controller(self.app, self.path)
        self.assertEqual([a["key"] for a in ctl.get("actions")], list(shortcuts.ACTIONS))
        need_pages = {"chat_toggle", "chat_voice_toggle", "chat_next", "chat_overlay", "chat_mic_toggle", "mic_clean_toggle", "phone_clean_toggle", "optimizer_toggle", "share_toggle", "sound_toggle",
                      "camera_toggle", "reminder_ack", "cleanup_junk", "cleanup_ram", "voice_stop"}
        self.assertEqual(set(shortcuts.ACTIONS) - need_pages, set(ctl._actions()))
        tts = self.app.controllers["systemtts"]
        self.app.controllers = {"systemtts": tts, **{name: mock.Mock() for name in (
            "dashboard", "chat", "chatoverlay", "miccleaner", "screenshare", "mobilemic", "reminders", "optimizer", "ramcleanup")}}
        self.assertEqual(set(shortcuts.ACTIONS), set(ctl._actions()))
        self.app.controllers = {"systemtts": tts}
        self.assertEqual(ctl.save({"kind": "action", "name": "Mic", "target": "mic_wifi"}), "")
        ctl.run(ctl.get("items")[0]["id"])
        ctl.runAction("mic_usb")
        ctl.runAction("mic_stop")
        ctl.runAction("system_tts_toggle")
        ctl.runAction("system_tts_mute")
        ctl.runAction("system_tts_share")
        ctl.runAction("system_tts_camera_mic")
        ctl.runAction("chat_toggle")  # no dashboard: ignored
        self.assertEqual(calls, ["wifi", "usb", "stop", ("", True), ("", False), ("share", False), ("camera", True)])

    def test_keyboard_keys(self):
        save = lambda name, keys, **more: self.ctl.save({"kind": "url", "name": name, "target": "a.com", "hotkey": keys, **more})
        self.assertEqual(save("A", "alt + ctrl+1"), "")
        self.assertEqual(shortcuts.load(self.path)[0]["hotkey"], "Ctrl+Alt+1")
        self.assertIn("A", save("B", "Ctrl+Alt+1"))
        self.assertIn("Every program", save("B", "Ctrl+C"))
        first = self.ctl.get("items")[0]["id"]
        self.assertEqual(save("A", "Ctrl+Alt+1", id=first), "", "its own keys are no clash")
        self.assertEqual(self.registered, [["Ctrl+Alt+1"]], "registered once")
        self.ctl.run_by_key(first)
        self.assertEqual(len(self.ran), 1)
        self.ctl.setCapturing(True)
        self.ctl.run_by_key(first)
        self.assertEqual((len(self.ran), self.registered[-1]), (1, []))
        self.listener.refuse = {"Ctrl+Alt+1"}
        self.ctl.setCapturing(False)
        self.assertTrue(self.ctl.get("items")[0]["hotkey_refused"])
        self.ctl.remove(first)
        self.assertEqual(self.registered[-1], [])

    def test_every_system_can_have_its_own_keys(self):
        import configparser
        from gui.qt.controllers.shortcuts import ACTION_LABELS, KEY_ORDER, KEY_SECTION, ShortcutsController

        self.assertEqual(sorted(KEY_ORDER), sorted(shortcuts.ACTIONS))
        self.assertEqual(set(ACTION_LABELS), set(shortcuts.ACTIONS))
        self.app.config, self.app.write_config = configparser.ConfigParser(interpolation=None), mock.Mock()
        make = lambda: ShortcutsController(self.app, path=self.path, runner=self.ran.append, listener=self.listener)
        ctl = make()
        row = lambda key: next(row for row in ctl.get("key_rows") if row["key"] == key)
        self.assertEqual(ctl.setActionKey("share_toggle", "ctrl+alt+s"), "")
        self.assertEqual((row("share_toggle")["hotkey"], self.registered[-1]), ("Ctrl+Alt+S", ["Ctrl+Alt+S"]))
        self.assertIn("Screen Share", ctl.setActionKey("mic_toggle", "Ctrl+Alt+S"))
        self.assertIn("Screen Share", ctl.save({"kind": "url", "name": "A", "target": "a.com", "hotkey": "Ctrl+Alt+S"}))
        self.assertEqual(ctl.save({"kind": "url", "name": "A", "target": "a.com", "hotkey": "Ctrl+Alt+Q"}), "")
        self.assertIn("A", ctl.setActionKey("mic_toggle", "Ctrl+Alt+Q"))
        self.assertIn("Every program", ctl.setActionKey("mic_toggle", "Ctrl+C"))
        self.assertEqual(ctl.setActionKey("share_toggle", "Ctrl+Alt+S"), "", "its own keys are no clash")
        ctl.runAction = mock.Mock()
        ctl.run_by_key("action:share_toggle")
        ctl.runAction.assert_called_once_with("share_toggle")
        self.listener.refuse = {"Ctrl+Alt+S"}
        ctl = make()
        self.assertEqual((row("share_toggle")["hotkey"], row("share_toggle")["refused"]), ("Ctrl+Alt+S", True))
        self.assertEqual(ctl.setActionKey("share_toggle", ""), "")
        self.assertEqual(dict(self.app.config[KEY_SECTION]), {})
        self.assertEqual(self.registered[-1], ["Ctrl+Alt+Q"])

    def test_reading_pressed_keys(self):
        ctrl, alt, shift = 0x04000000, 0x08000000, 0x02000000
        read = lambda *args: tuple(self.ctl.readKeys(*args)[key] for key in ("hotkey", "error"))
        self.assertEqual(read(0x01000021, ctrl, 0x1D), ("", ""), "only Ctrl is down yet")
        self.assertIn("alone", read(ord("A"), shift, 0)[1])
        self.assertEqual(read(ord("K"), ctrl | alt, 0), ("Ctrl+Alt+K", ""))
        if os.name == "nt":
            self.assertEqual(read(0x0E1F, ctrl | alt, 0x1E)[0], "Ctrl+Alt+A", "a Thai letter: the key counts")
            self.assertEqual(read(0, ctrl, 0x47)[0], "Ctrl+Num7")
            self.assertEqual(read(0, ctrl, 0x147)[0], "Ctrl+Home")
            self.assertEqual(read(0, 0, 0x3F)[0], "F5")

    def test_invalid_returns_error(self):
        self.assertEqual(self.ctl.save({"kind": "url", "name": "", "target": "a"}), "Name is required")
        self.assertEqual(self.ctl.get("count"), 0)


def shortcuts_controller(app, path):
    from gui.qt.controllers.shortcuts import ShortcutsController
    return ShortcutsController(app, path=path)


if __name__ == "__main__":
    unittest.main()
