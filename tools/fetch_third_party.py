"""Fetch the third-party packages bundled by the installer into third_party/.

- scrcpy (includes adb) from the official GitHub release, pinned SHA-256.
- VB-CABLE standard driver pack from vb-audio.com, pinned SHA-256, plus a
  Windows Authenticode check that the setup is signed by VB-Audio.

Downloads are kept in .tools/downloads and checked against the pinned SHA-256
on every run. Files are extracted AS IS (never modified). Run before building the installer:
    python tools/fetch_third_party.py
"""

import hashlib
import os
import shutil
import sys
import time
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core.mobile_mic import vbcable  # noqa: E402

THIRD_PARTY = os.path.join(ROOT, "third_party")
CACHE = os.path.join(ROOT, ".tools", "downloads")  # verified packages kept between builds (not in git)
SCRCPY_VERSION = "v5.0.1"
SCRCPY_ZIP = f"scrcpy-win64-{SCRCPY_VERSION}.zip"
SCRCPY_URL = f"https://github.com/Genymobile/scrcpy/releases/download/{SCRCPY_VERSION}/{SCRCPY_ZIP}"
SCRCPY_SHA256 = "b12a2c4ee8be317422451fc7dcf8ee20a71b5ea7ef9ad73ddd825a25316227a5"


def file_sha256(path):
    with open(path, "rb") as source:
        return hashlib.sha256(source.read()).hexdigest()


def download(url, sha256, folder):
    """Return the package in ``folder``, downloading it only when no copy with
    the pinned SHA-256 is there. The hash is checked on every build."""
    name = url.rsplit("/", 1)[1]
    path = os.path.join(folder, name)
    if os.path.isfile(path):
        if file_sha256(path) == sha256:
            print(f"using saved {name} {sha256}", flush=True)
            return path
        print(f"saved {name} is damaged or outdated: downloading it again", flush=True)
    os.makedirs(folder, exist_ok=True)
    partial = path + ".part"
    request = urllib.request.Request(url, headers={"User-Agent": "TDitbam-Streamer-Suite-build"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response, open(partial, "wb") as out:
            total = int(response.headers.get("Content-Length") or 0)
            print(f"downloading {name} ({total / 1048576:.1f} MB)", flush=True)
            done, shown = 0, time.monotonic()
            while True:
                chunk = response.read1(65536)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if time.monotonic() - shown >= 5:
                    shown = time.monotonic()
                    percent = f" ({done * 100 // total}%)" if total else ""
                    print(f"  {name}: {done / 1048576:.1f} MB{percent}", flush=True)
        digest = file_sha256(partial)
        if digest != sha256:
            raise SystemExit(f"SHA-256 mismatch for {url}: {digest}")
        os.replace(partial, path)  # only a verified file is ever kept
    finally:
        if os.path.exists(partial):
            os.remove(partial)
    print(f"verified {name} {digest}", flush=True)
    return path


def unpacked(package, files, target):
    """True when ``target`` holds exactly the files of the package, byte for byte."""
    found = {os.path.realpath(os.path.join(folder, name)) for folder, _, names in os.walk(target) for name in names}
    if found != set(files):
        return False
    for path, info in files.items():
        with open(path, "rb") as current:
            if current.read() != package.read(info):
                return False
    return True


def extract(archive, target, strip_top=False):
    with zipfile.ZipFile(archive) as package:
        files = {}
        for info in package.infolist():
            name = info.filename.split("/", 1)[1] if strip_top and "/" in info.filename else info.filename
            if not name or name.endswith("/"):
                continue
            destination = os.path.realpath(os.path.join(target, name))
            if not destination.startswith(os.path.realpath(target) + os.sep):
                raise SystemExit(f"unsafe path in {archive}: {info.filename}")
            files[destination] = info
        # A running adb.exe cannot be deleted, and need not be when nothing changed.
        if unpacked(package, files, target):
            print(f"{os.path.basename(target)}: unpacked files already match the package", flush=True)
            return
        if os.path.isdir(target):
            shutil.rmtree(target)
        for destination, info in files.items():
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            with package.open(info) as source, open(destination, "wb") as out:
                shutil.copyfileobj(source, out)


def main():
    os.makedirs(THIRD_PARTY, exist_ok=True)
    scrcpy_zip = download(SCRCPY_URL, SCRCPY_SHA256, CACHE)
    extract(scrcpy_zip, os.path.join(THIRD_PARTY, "scrcpy"), strip_top=True)
    vb_zip = download(vbcable.PACK_URL, vbcable.PACK_SHA256, CACHE)
    target = os.path.join(THIRD_PARTY, "vbcable")
    extract(vb_zip, target)
    ok, detail = vbcable.verify_signature(os.path.join(target, vbcable.SETUP_X64))
    if not ok:
        raise SystemExit(f"VB-CABLE setup signature check failed: {detail}")
    print(f"VB-CABLE setup signature: {detail}")
    print("third_party is ready")


if __name__ == "__main__":
    main()
