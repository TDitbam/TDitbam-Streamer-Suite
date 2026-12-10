"""Locate adb/scrcpy, and optionally download scrcpy from its official GitHub.

Downloads are restricted to release assets of ``Genymobile/scrcpy`` served by
GitHub over HTTPS, and every archive must match the SHA-256 published by
GitHub (asset digest or the release's ``SHA256SUMS.txt``) before extraction.
"""

import glob
import hashlib
import json
import os
import platform
import re
import shutil
import zipfile
from dataclasses import dataclass
from urllib.parse import urlparse
from urllib.request import Request, urlopen

SCRCPY_REPOSITORY_URL = "https://github.com/Genymobile/scrcpy"
SCRCPY_RELEASE_API = "https://api.github.com/repos/Genymobile/scrcpy/releases/latest"
DOWNLOAD_PREFIX = "https://github.com/Genymobile/scrcpy/releases/download/"
ALLOWED_DOWNLOAD_HOSTS = {
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}
USER_AGENT = "TDitbam-Streamer-Suite"
EXE = ".exe" if os.name == "nt" else ""


class DependencyError(RuntimeError):
    pass


def _is_file(path):
    return bool(path) and os.path.isfile(path)


def tools_dir(app_dir):
    return os.path.join(app_dir, "tools", "scrcpy")


def _running_adb_server_path():
    """Prefer the adb that already runs a server: avoids version fights."""
    try:
        import psutil
    except ImportError:
        return None
    try:
        for process in psutil.process_iter(["name", "exe"]):
            name = (process.info.get("name") or "").lower()
            if name in ("adb.exe", "adb"):
                exe = process.info.get("exe")
                if _is_file(exe):
                    return exe
    except Exception:
        return None
    return None


def bundled_tool_dirs():
    """Folders where the installer (or a dev checkout) keeps third-party tools."""
    import sys

    roots = []
    if getattr(sys, "frozen", False):
        roots.append(os.path.join(os.path.dirname(sys.executable), "third_party"))
    roots.append(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                              "third_party"))
    return roots


def scrcpy_candidates(app_dir):
    local = os.environ.get("LOCALAPPDATA", "")
    home = os.path.expanduser("~")
    candidates = [os.path.join(root, "scrcpy", "scrcpy" + EXE) for root in bundled_tool_dirs()]
    candidates.append(shutil.which("scrcpy"))
    candidates += sorted(glob.glob(os.path.join(tools_dir(app_dir), "*", "scrcpy" + EXE)), reverse=True)
    candidates += sorted(glob.glob(os.path.join(tools_dir(app_dir), "*", "*", "scrcpy" + EXE)), reverse=True)
    if local:
        candidates += glob.glob(os.path.join(local, "Microsoft", "WinGet", "Packages", "Genymobile.scrcpy*", "**", "scrcpy.exe"), recursive=True)
        candidates.append(os.path.join(local, "Microsoft", "WinGet", "Links", "scrcpy.exe"))
    candidates.append(os.path.join(home, "scoop", "apps", "scrcpy", "current", "scrcpy.exe"))
    candidates.append(os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "chocolatey", "bin", "scrcpy.exe"))
    return candidates


def locate_scrcpy(configured, app_dir):
    if _is_file(configured):
        return os.path.abspath(configured)
    for candidate in scrcpy_candidates(app_dir):
        if _is_file(candidate):
            return os.path.abspath(candidate)
    return None


def locate_adb(configured, scrcpy_path=None):
    if _is_file(configured):
        return os.path.abspath(configured)
    local = os.environ.get("LOCALAPPDATA", "")
    candidates = [_running_adb_server_path(), shutil.which("adb")]
    if scrcpy_path:
        candidates.append(os.path.join(os.path.dirname(scrcpy_path), "adb" + EXE))
    if local:
        candidates.append(os.path.join(local, "Android", "Sdk", "platform-tools", "adb.exe"))
    android_home = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if android_home:
        candidates.append(os.path.join(android_home, "platform-tools", "adb" + EXE))
    for candidate in candidates:
        if _is_file(candidate):
            return os.path.abspath(candidate)
    return None


# Files the official Windows package ships next to scrcpy.exe.
REQUIRED_SCRCPY_FILES = ("scrcpy-server",)
# scrcpy 2.x-3.x ship SDL2.dll, scrcpy 4+ ship SDL3.dll.
REQUIRED_SCRCPY_PATTERNS = ("SDL[23].dll", "avcodec-*.dll", "avformat-*.dll", "avutil-*.dll", "swresample-*.dll")


def verify_scrcpy_files(scrcpy_path):
    """Return ``(missing, verified)`` for the files scrcpy needs at runtime.

    Package-manager shims (Chocolatey, WinGet links) live away from the real
    install; when the folder holds no scrcpy files at all the check is
    reported as not verifiable instead of guessing.
    """
    if not _is_file(scrcpy_path):
        return ["scrcpy.exe"], False
    folder = os.path.dirname(os.path.realpath(scrcpy_path))
    if os.name != "nt":
        return [], False
    missing = [name for name in REQUIRED_SCRCPY_FILES if not os.path.isfile(os.path.join(folder, name))]
    missing += [pattern for pattern in REQUIRED_SCRCPY_PATTERNS if not glob.glob(os.path.join(folder, pattern))]
    total = len(REQUIRED_SCRCPY_FILES) + len(REQUIRED_SCRCPY_PATTERNS)
    if len(missing) == total:
        return [], False  # a shim: the real files are elsewhere
    return missing, True


@dataclass
class ReleaseAsset:
    tag: str
    name: str
    url: str
    size: int
    sha256: str


def windows_asset_suffix():
    machine = (platform.machine() or "").lower()
    if machine in ("arm64", "aarch64"):
        return "winarm64"
    if machine in ("x86", "i386", "i686") and not os.environ.get("PROGRAMFILES(X86)"):
        return "win32"
    return "win64"


def _http_get(url, timeout, opener=urlopen):
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    return opener(request, timeout=timeout)


def select_release_asset(release, suffix=None, fetch_text=None):
    """Pick the Windows zip of a GitHub release JSON and its SHA-256."""
    suffix = suffix or windows_asset_suffix()
    tag = release.get("tag_name", "")
    pattern = re.compile(rf"^scrcpy-{re.escape(suffix)}-v[\d.]+\.zip$")
    assets = release.get("assets") or []
    asset = next((item for item in assets if pattern.match(item.get("name", ""))), None)
    if asset is None:
        raise DependencyError(f"No scrcpy {suffix} package in release {tag}")
    url = asset.get("browser_download_url", "")
    if not url.startswith(DOWNLOAD_PREFIX):
        raise DependencyError("Release asset is not hosted by the official scrcpy repository")
    digest = (asset.get("digest") or "").lower()
    sha256 = digest.split(":", 1)[1] if digest.startswith("sha256:") else ""
    if not sha256 and fetch_text is not None:
        sums = next((item for item in assets if item.get("name") == "SHA256SUMS.txt"), None)
        if sums and sums.get("browser_download_url", "").startswith(DOWNLOAD_PREFIX):
            sha256 = parse_sha256sums(fetch_text(sums["browser_download_url"]), asset["name"])
    if not re.fullmatch(r"[0-9a-f]{64}", sha256 or ""):
        raise DependencyError("The official release does not publish a SHA-256 for this package")
    return ReleaseAsset(tag=tag, name=asset["name"], url=url, size=int(asset.get("size") or 0), sha256=sha256)


def parse_sha256sums(text, filename):
    for line in (text or "").splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == filename and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            return parts[0].lower()
    return ""


def fetch_latest_asset(timeout=10.0, opener=urlopen):
    with _http_get(SCRCPY_RELEASE_API, timeout, opener) as response:
        release = json.loads(response.read().decode("utf-8"))

    def fetch_text(url):
        with _http_get(url, timeout, opener) as reply:
            return reply.read(65536).decode("utf-8", "replace")

    return select_release_asset(release, fetch_text=fetch_text)


def _check_host(url):
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_DOWNLOAD_HOSTS:
        raise DependencyError(f"Refusing download from untrusted host: {parsed.hostname}")


def safe_extract(archive_path, destination):
    """Extract a zip, refusing entries that would escape ``destination``."""
    destination = os.path.abspath(destination)
    with zipfile.ZipFile(archive_path) as archive:
        for member in archive.infolist():
            target = os.path.abspath(os.path.join(destination, member.filename))
            if os.path.commonpath([destination, target]) != destination:
                raise DependencyError(f"Unsafe path in archive: {member.filename}")
        archive.extractall(destination)


def download_scrcpy(asset, app_dir, progress=None, cancel_event=None, timeout=30.0, opener=urlopen):
    """Download, verify and extract ``asset``. Returns the scrcpy.exe path."""
    _check_host(asset.url)
    root = tools_dir(app_dir)
    os.makedirs(root, exist_ok=True)
    tag = re.sub(r"[^A-Za-z0-9._-]", "_", asset.tag or "latest")
    final_dir = os.path.join(root, tag)
    partial = os.path.join(root, asset.name + ".part")
    digest = hashlib.sha256()
    received = 0
    try:
        with _http_get(asset.url, timeout, opener) as response:
            final_url = getattr(response, "geturl", lambda: asset.url)()
            _check_host(final_url)
            with open(partial, "wb") as stream:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        raise DependencyError("Download cancelled")
                    chunk = response.read(256 * 1024)
                    if not chunk:
                        break
                    stream.write(chunk)
                    digest.update(chunk)
                    received += len(chunk)
                    if progress:
                        progress(received, asset.size)
        if digest.hexdigest() != asset.sha256:
            raise DependencyError("SHA-256 mismatch: the download was discarded")
        staging = final_dir + ".extract"
        shutil.rmtree(staging, ignore_errors=True)
        safe_extract(partial, staging)
        shutil.rmtree(final_dir, ignore_errors=True)
        os.replace(staging, final_dir)
    finally:
        if os.path.exists(partial):
            try:
                os.remove(partial)
            except OSError:
                pass
    found = glob.glob(os.path.join(final_dir, "**", "scrcpy" + EXE), recursive=True)
    if not found:
        raise DependencyError("scrcpy.exe was not found in the downloaded package")
    return os.path.abspath(found[0])
