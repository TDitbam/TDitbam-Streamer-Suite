"""Validated remote catalog and last-known-good cache for popular games."""

import configparser
import json
import os
import tempfile
import time
from datetime import datetime, timezone
from urllib.request import Request, urlopen

from .game_presets import (
    GAME_DISPLAY_NAMES,
    POPULAR_GAME_PRESETS,
    POPULAR_GAME_PRESET_VERSION,
)


POPULAR_GAMES_URL = (
    "https://raw.githubusercontent.com/TDitbam/"
    "TDitbam-Streamer-Suite/refs/heads/main/optimizer-config.ini"
)
CATALOG_SCHEMA_VERSION = 1
CATALOG_DOWNLOAD_TIMEOUT = 8
CATALOG_DOWNLOAD_MAX_BYTES = 1024 * 1024
ALLOWED_POLICIES = {"P-CORE", "E-CORE", "NORMAL"}


class GameCatalogError(RuntimeError):
    """Raised when a game catalog cannot be downloaded or validated safely."""


def _utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _fallback_display_name(executable):
    known_name = GAME_DISPLAY_NAMES.get(executable.casefold())
    if known_name:
        return known_name
    name = executable[:-4] if executable.casefold().endswith(".exe") else executable
    return name.replace("_", " ").strip()


def validate_catalog(data, *, source=None, fetched_at=None):
    if not isinstance(data, dict):
        raise GameCatalogError("catalog root must be an object")
    if data.get("schema_version") != CATALOG_SCHEMA_VERSION:
        raise GameCatalogError(
            f"unsupported catalog schema: {data.get('schema_version')!r}"
        )

    catalog_version = data.get("catalog_version")
    if (
        not isinstance(catalog_version, int)
        or isinstance(catalog_version, bool)
        or catalog_version < 1
    ):
        raise GameCatalogError("catalog_version must be a positive integer")

    games = data.get("games")
    if not isinstance(games, list) or not games:
        raise GameCatalogError("catalog must contain at least one game")

    normalized_games = []
    seen_executables = set()
    for index, game in enumerate(games, start=1):
        if not isinstance(game, dict):
            raise GameCatalogError(f"game entry {index} must be an object")

        display_name = str(game.get("display_name", "")).strip()
        if not display_name:
            raise GameCatalogError(f"game entry {index} has no display_name")

        policy = str(game.get("policy", "")).strip().upper()
        if policy not in ALLOWED_POLICIES:
            raise GameCatalogError(
                f"game entry {index} has unsupported policy: {policy!r}"
            )

        executables = game.get("executables")
        if not isinstance(executables, list) or not executables:
            raise GameCatalogError(f"game entry {index} has no executables")

        normalized_executables = []
        for executable in executables:
            executable = str(executable).strip()
            executable_key = executable.casefold()
            if not executable or not executable_key.endswith(".exe"):
                raise GameCatalogError(
                    f"game entry {index} has an invalid executable: {executable!r}"
                )
            if executable_key in seen_executables:
                raise GameCatalogError(
                    f"duplicate executable in catalog: {executable}"
                )
            seen_executables.add(executable_key)
            normalized_executables.append(executable)

        normalized_games.append(
            {
                "display_name": display_name,
                "executables": normalized_executables,
                "policy": policy,
            }
        )

    normalized_games.sort(
        key=lambda game: (
            game["display_name"].casefold(),
            game["executables"][0].casefold(),
        )
    )
    return {
        "schema_version": CATALOG_SCHEMA_VERSION,
        "catalog_version": catalog_version,
        "source": source if source is not None else str(data.get("source", "")),
        "fetched_at": (
            fetched_at
            if fetched_at is not None
            else str(data.get("fetched_at", ""))
        ),
        "games": normalized_games,
    }


def embedded_catalog():
    games = [
        {
            "display_name": _fallback_display_name(executable),
            "executables": [executable],
            "policy": policy,
        }
        for executable, policy in POPULAR_GAME_PRESETS.items()
    ]
    return validate_catalog(
        {
            "schema_version": CATALOG_SCHEMA_VERSION,
            "catalog_version": POPULAR_GAME_PRESET_VERSION,
            "games": games,
        },
        source="embedded",
        fetched_at="",
    )


def catalog_from_legacy_presets(presets):
    games = [
        {
            "display_name": _fallback_display_name(executable),
            "executables": [executable],
            "policy": policy,
        }
        for executable, policy in presets.items()
    ]
    return validate_catalog(
        {
            "schema_version": CATALOG_SCHEMA_VERSION,
            "catalog_version": POPULAR_GAME_PRESET_VERSION,
            "games": games,
        },
        source="migrated-local-config",
        fetched_at=_utc_now(),
    )


def _catalog_from_ini(payload):
    """Convert the published optimizer INI's PopularGames section to a catalog."""
    parser = configparser.ConfigParser(
        delimiters=("=",), interpolation=None, strict=True
    )
    parser.optionxform = str
    try:
        parser.read_string(payload.decode("utf-8-sig"))
    except (UnicodeDecodeError, configparser.Error) as error:
        raise GameCatalogError(f"downloaded catalog is invalid INI: {error}") from error

    if "PopularGames" not in parser:
        raise GameCatalogError("downloaded catalog has no PopularGames section")

    try:
        catalog_version = parser.getint("Presets", "popular_games_version")
    except (ValueError, configparser.Error) as error:
        raise GameCatalogError("downloaded catalog has an invalid version") from error

    games = [
        {
            "display_name": _fallback_display_name(executable),
            "executables": [executable],
            "policy": policy,
        }
        for executable, policy in parser.items("PopularGames")
    ]
    return validate_catalog(
        {
            "schema_version": CATALOG_SCHEMA_VERSION,
            "catalog_version": catalog_version,
            "games": games,
        },
        source=POPULAR_GAMES_URL,
        fetched_at=_utc_now(),
    )


def download_catalog():
    separator = "&" if "?" in POPULAR_GAMES_URL else "?"
    request = Request(
        f"{POPULAR_GAMES_URL}{separator}cache={time.time_ns()}",
        headers={
            "Accept": "text/plain",
            "Cache-Control": "no-cache",
            "User-Agent": "TDitbam-Streamer-Suite/3.6.6",
        },
    )
    try:
        with urlopen(request, timeout=CATALOG_DOWNLOAD_TIMEOUT) as response:
            payload = response.read(CATALOG_DOWNLOAD_MAX_BYTES + 1)
    except Exception as error:
        raise GameCatalogError(f"catalog download failed: {error}") from error

    if not payload or len(payload) > CATALOG_DOWNLOAD_MAX_BYTES:
        raise GameCatalogError("downloaded catalog is empty or too large")

    return _catalog_from_ini(payload)


def load_catalog_cache(cache_path):
    try:
        with open(cache_path, "r", encoding="utf-8-sig") as cache_file:
            data = json.load(cache_file)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise GameCatalogError(f"unable to read catalog cache: {error}") from error
    return validate_catalog(data)


def write_catalog_cache(catalog, cache_path):
    catalog = validate_catalog(catalog)
    cache_dir = os.path.dirname(cache_path)
    os.makedirs(cache_dir, exist_ok=True)
    file_descriptor, temp_path = tempfile.mkstemp(
        prefix="popular-games-cache-",
        suffix=".tmp",
        dir=cache_dir,
        text=True,
    )
    try:
        with os.fdopen(file_descriptor, "w", encoding="utf-8") as cache_file:
            json.dump(
                catalog,
                cache_file,
                ensure_ascii=False,
                indent=2,
            )
            cache_file.write("\n")
        os.replace(temp_path, cache_path)
    except Exception:
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise


def flatten_catalog(catalog):
    targets = {}
    for game in catalog["games"]:
        for executable in game["executables"]:
            targets[executable] = game["policy"]
    return targets


def catalog_display_names(catalog):
    names = {}
    for game in catalog["games"]:
        for executable in game["executables"]:
            names[executable] = game["display_name"]
    return names
