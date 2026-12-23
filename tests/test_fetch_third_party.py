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


if __name__ == "__main__":
    unittest.main()
