"""Fetch the third-party packages bundled by the installer into third_party/.

- scrcpy (includes adb) from the official GitHub release, pinned SHA-256.
- VB-CABLE standard driver pack from vb-audio.com, pinned SHA-256, plus a
  Windows Authenticode check that the setup is signed by VB-Audio.

Files are extracted AS IS (never modified). Run before building the installer:
    python tools/fetch_third_party.py
"""

import hashlib
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core.mobile_mic import vbcable  # noqa: E402

THIRD_PARTY = os.path.join(ROOT, "third_party")
SCRCPY_VERSION = "v5.0.1"
SCRCPY_ZIP = f"scrcpy-win64-{SCRCPY_VERSION}.zip"
SCRCPY_URL = f"https://github.com/Genymobile/scrcpy/releases/download/{SCRCPY_VERSION}/{SCRCPY_ZIP}"
SCRCPY_SHA256 = "b12a2c4ee8be317422451fc7dcf8ee20a71b5ea7ef9ad73ddd825a25316227a5"


def download(url, sha256, folder):
    path = os.path.join(folder, url.rsplit("/", 1)[1])
    request = urllib.request.Request(url, headers={"User-Agent": "TDitbam-Streamer-Suite-build"})
    with urllib.request.urlopen(request, timeout=60) as response, open(path, "wb") as out:
        shutil.copyfileobj(response, out)
    digest = hashlib.sha256(open(path, "rb").read()).hexdigest()
    if digest != sha256:
        raise SystemExit(f"SHA-256 mismatch for {url}: {digest}")
    print(f"verified {os.path.basename(path)} {digest}")
    return path


def extract(archive, target, strip_top=False):
    if os.path.isdir(target):
        shutil.rmtree(target)
    os.makedirs(target)
    with zipfile.ZipFile(archive) as package:
        for info in package.infolist():
            name = info.filename.split("/", 1)[1] if strip_top and "/" in info.filename else info.filename
            if not name or name.endswith("/"):
                continue
            destination = os.path.realpath(os.path.join(target, name))
            if not destination.startswith(os.path.realpath(target) + os.sep):
                raise SystemExit(f"unsafe path in {archive}: {info.filename}")
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            with package.open(info) as source, open(destination, "wb") as out:
                shutil.copyfileobj(source, out)


def main():
    os.makedirs(THIRD_PARTY, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        scrcpy_zip = download(SCRCPY_URL, SCRCPY_SHA256, folder)
        extract(scrcpy_zip, os.path.join(THIRD_PARTY, "scrcpy"), strip_top=True)
        vb_zip = download(vbcable.PACK_URL, vbcable.PACK_SHA256, folder)
        target = os.path.join(THIRD_PARTY, "vbcable")
        extract(vb_zip, target)
    ok, detail = vbcable.verify_signature(os.path.join(target, vbcable.SETUP_X64))
    if not ok:
        raise SystemExit(f"VB-CABLE setup signature check failed: {detail}")
    print(f"VB-CABLE setup signature: {detail}")
    print("third_party is ready")


if __name__ == "__main__":
    main()
