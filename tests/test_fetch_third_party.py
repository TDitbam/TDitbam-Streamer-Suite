"""Build tool: third-party downloads are reused only when their hash matches."""

import contextlib
import hashlib
import io
import os
import tempfile
import unittest
from unittest import mock

from tools import fetch_third_party as fetch

URL = "https://example.test/pack.zip"
DATA = b"official package"
SHA = hashlib.sha256(DATA).hexdigest()


class _Response(io.BytesIO):
    headers = {"Content-Length": str(len(DATA))}


class DownloadCacheTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = os.path.join(folder.name, "downloads")
        self.path = os.path.join(self.folder, "pack.zip")

    def get(self, body=DATA):
        with mock.patch.object(fetch.urllib.request, "urlopen", side_effect=lambda *a, **k: _Response(body)) as opened, \
                contextlib.redirect_stdout(io.StringIO()):
            try:
                self.assertEqual(fetch.download(URL, SHA, self.folder), self.path)
            finally:
                self.calls = opened.call_count

    def test_second_build_does_not_download(self):
        self.get()
        self.assertEqual(self.calls, 1)
        self.get()
        self.assertEqual(self.calls, 0)

    def test_damaged_copy_is_downloaded_again(self):
        self.get()
        with open(self.path, "wb") as out:
            out.write(b"tampered")
        self.get()
        self.assertEqual(self.calls, 1)
        with open(self.path, "rb") as saved:
            self.assertEqual(saved.read(), DATA)

    def test_wrong_hash_stops_and_keeps_nothing(self):
        with self.assertRaises(SystemExit):
            self.get(b"something else")
        self.assertEqual(os.listdir(self.folder), [])


class ExtractTests(unittest.TestCase):
    def test_matching_files_are_kept_and_changed_ones_replaced(self):
        import zipfile
        from unittest import mock

        folder = tempfile.mkdtemp()
        archive, target = os.path.join(folder, "a.zip"), os.path.join(folder, "out")
        with zipfile.ZipFile(archive, "w") as package:
            package.writestr("top/adb.exe", b"adb")
            package.writestr("top/sub/x.txt", b"x")
        fetch.extract(archive, target, strip_top=True)
        with mock.patch.object(fetch.shutil, "rmtree") as rmtree:
            fetch.extract(archive, target, strip_top=True)
        rmtree.assert_not_called()
        for name, data in (("adb.exe", b"bad"), ("extra.dll", b"new")):
            with open(os.path.join(target, name), "wb") as out:
                out.write(data)
            fetch.extract(archive, target, strip_top=True)
            self.assertEqual(sorted(os.listdir(target)), ["adb.exe", "sub"])
            with open(os.path.join(target, "adb.exe"), "rb") as source:
                self.assertEqual(source.read(), b"adb")


if __name__ == "__main__":
    unittest.main()
