"""Fetch the third-party packages bundled by the installer into third_party/.

- scrcpy (includes adb) from the official GitHub release, pinned SHA-256.
- VB-CABLE standard driver pack from vb-audio.com, pinned SHA-256, plus a
  Windows Authenticode check that the setup is signed by VB-Audio.
- The microphone noise filter: Python 3.12 from python.org and the packages it
  needs from PyPI, pinned SHA-256. Each is unpacked into a folder of its own.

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

# folder in third_party/denoise -> (url, SHA-256). Python 3.12 is the newest the filter supports.
_PYPI = "https://files.pythonhosted.org/packages/"
DENOISE = {
    "python": ("https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip",
               "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"),
    "numpy": (_PYPI + "ae/11/23aa5d640f133b5927b5a013c2b1f05952e12b9ecd35ddc10026864119c9/numpy-2.6.0-cp312-cp312-win_amd64.whl",
              "ab5d5c7f89194f1d0dc7c3595ec2394e47e3ff2633d954393bf2a2de84e209e4"),
    "deepfilternet": (_PYPI + "34/d1/026e3528dcd60002a8fc4677b944ef2e39df2b5672b4df9c39411737297d/"
                      "deepfilternet_rs-0.2.0-cp312-cp312-win_amd64.whl",
                      "57a3ce622873be7451e6c25567ce4e3167e18c1db33f058be837218c92085384"),
    "rnnoise": (_PYPI + "e3/a0/d15da42873e1a8474c9147de59845345ba91e495e6a2f505dfd30d39cfde/"
                "pyrnnoise-0.4.6-py3-none-win_amd64.whl",
                "f34c07815581e110a84e820e7abf452578ad6d2d8af4b4178e2541d247e2d634"),
    "sounddevice": (_PYPI + "8d/3e/cbc593c31a5f0d817b3fe97e64aa8461bd0f55cb07b67ce1b776296ae336/"
                    "sounddevice-0.5.6-py3-none-win_amd64.whl",
                    "7f4162f514f007b0bf25a3ccfed3f1705bc2ec311888a90232729eec4f57a4f4"),
    "cffi": (_PYPI + "d9/79/615cc094e2fb508cade7de88d3b4f6c4ec2bab695c97bce9153dc65aadf5/cffi-2.1.1-cp312-cp312-win_amd64.whl",
             "f53e442b08449d42821fa4a4fba000095af9f62742a500f978a9f557ec44339a"),
    "pycparser": (_PYPI + "cc/88/e9432f1d81b57f103f0e83fe3885d095a3aea1ca4fc361f2411bbf0e3b58/pycparser-3.13-py3-none-any.whl",
                  "45f3f62c019d9db141bffdf06f487b8c9407ba655e03e2718ef4e7f9b53b71d0"),
}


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
    for name, (url, sha256) in DENOISE.items():
        extract(download(url, sha256, CACHE), os.path.join(THIRD_PARTY, "denoise", name))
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
