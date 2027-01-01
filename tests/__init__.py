"""Tests get an empty APPDATA: they never write to the settings and logs of the installed program."""

import atexit
import logging
import os
import shutil
import tempfile

_folder = tempfile.mkdtemp(prefix="tditbam-test-appdata-")
os.environ["APPDATA"] = _folder


def _remove():
    logging.shutdown()  # the log is written at the end; do it while the folder exists
    shutil.rmtree(_folder, ignore_errors=True)


atexit.register(_remove)
