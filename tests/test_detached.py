import os
import subprocess
import unittest

from core.mobile_mic import detached
from core.mobile_mic.controller import MobileMicController
from core.mobile_mic.screen_share import ScreenShare

PIPE_ARGS = dict(stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                 text=True, encoding="utf-8", errors="replace")


class PopenOutsideTreeTest(unittest.TestCase):
    def test_falls_back_when_spawn_fails(self):
        calls = []

        def spawn(*_):
            raise OSError("no shell")

        result = detached.popen_outside_tree(["x"], fallback=lambda args, **kw: calls.append(args) or "child",
                                             spawn=spawn, **PIPE_ARGS)
        self.assertEqual(result, "child")
        self.assertEqual(calls, [["x"]])

    def test_unsupported_pipes_use_normal_popen(self):
        calls = []
        detached.popen_outside_tree(["x"], stdout=None, fallback=lambda args, **kw: calls.append(kw))
        self.assertEqual(len(calls), 1)

    def test_defaults_keep_scrcpy_out_of_our_tree(self):
        import inspect
        default = inspect.signature(MobileMicController.__init__).parameters["popen"].default
        self.assertIs(default, detached.popen_outside_tree)
        share = ScreenShare(lambda *a: None)
        self.assertIs(share._popen, detached.popen_outside_tree)

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_real_process_is_not_our_child(self):
        import psutil

        process = detached.popen_outside_tree(
            ["cmd", "/c", "echo ready & ping -n 3 127.0.0.1 >nul"], env=os.environ.copy(),
            creationflags=detached.subprocess.CREATE_NO_WINDOW, **PIPE_ARGS)
        try:
            if isinstance(process, detached.DetachedProcess):
                self.assertNotIn(process.pid, [c.pid for c in psutil.Process().children(recursive=True)])
            self.assertEqual(process.stdout.readline().strip(), "ready")
            self.assertIsNone(process.poll())
            with self.assertRaises(subprocess.TimeoutExpired):
                process.wait(timeout=0.1)
        finally:
            process.terminate()
            process.wait(timeout=5)
            process.stdout.close()
        self.assertIsNotNone(process.poll())


if __name__ == "__main__":
    unittest.main()
