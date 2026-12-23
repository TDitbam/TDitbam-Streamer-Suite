import configparser
import logging
import os
import tempfile
import threading

from .game_catalog import (
    GameCatalogError,
    catalog_display_names,
    catalog_from_legacy_presets,
    download_catalog,
    embedded_catalog,
    flatten_catalog,
    load_catalog_cache,
    write_catalog_cache,
)


DEFAULT_SETTINGS = {
    "interval": "5",
    "exclude_core_0": "false",
    "disable_smt": "false",
    "auto_cleanup": "true",
    "cleanup_interval": "60",
    "last_cleanup": "0",
    "auto_shutdown": "false",
    "shutdown_time": "23:59",
    "shutdown_list": "",
}

_TRANSIENT_CATALOG_SECTIONS = {
    "PopularGames",
    "PopularGameNames",
    "PopularGamesMeta",
    "Presets",
}
_CONFIG_LOCK = threading.RLock()
_LOGGER = logging.getLogger(__name__)


def _new_config_parser():
    return configparser.ConfigParser(delimiters=("=",), interpolation=None)


def get_opt_config_path():
    if os.name == "nt":
        app_dir = os.path.join(
            os.environ["APPDATA"],
            "TDitbam-Streamer-Suite",
        )
    else:
        app_dir = os.path.join(
            os.path.expanduser("~"),
            ".tditbam-streamer-suite",
        )
    os.makedirs(app_dir, exist_ok=True)
    return os.path.join(app_dir, "optimizer_config.ini")


def get_popular_games_cache_path():
    return os.path.join(
        os.path.dirname(get_opt_config_path()),
        "popular-games-cache.json",
    )


def _create_local_default_config():
    config = _new_config_parser()
    config["Settings"] = dict(DEFAULT_SETTINGS)
    config["Targets"] = {}
    config["Paths"] = {}
    return config


def _apply_catalog(config, catalog):
    for section in (
        "PopularGames",
        "PopularGameNames",
        "PopularGamesMeta",
        "Presets",
    ):
        config.remove_section(section)

    config["PopularGames"] = flatten_catalog(catalog)
    config["PopularGameNames"] = catalog_display_names(catalog)
    config["PopularGamesMeta"] = {
        "schema_version": str(catalog["schema_version"]),
        "catalog_version": str(catalog["catalog_version"]),
        "source": catalog.get("source", ""),
        "fetched_at": catalog.get("fetched_at", ""),
    }
    return config


def _create_ready_default_config():
    """Build local defaults combined with the embedded game catalog."""
    return _apply_catalog(_create_local_default_config(), embedded_catalog())


def _persisted_config_copy(config):
    persisted = _new_config_parser()
    for section in config.sections():
        if section not in _TRANSIENT_CATALOG_SECTIONS:
            persisted[section] = dict(config.items(section))
    return persisted


def _write_config(config, config_path):
    """Atomically persist only machine-local Optimizer settings."""
    os.makedirs(os.path.dirname(config_path), exist_ok=True)
    persisted = _persisted_config_copy(config)
    file_descriptor, temp_path = tempfile.mkstemp(
        prefix="optimizer_config_",
        suffix=".tmp",
        dir=os.path.dirname(config_path),
        text=True,
    )
    try:
        with os.fdopen(file_descriptor, "w", encoding="utf-8") as config_file:
            persisted.write(config_file)
        os.replace(temp_path, config_path)
    except Exception:
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise


def _normalize_local_config(config):
    changed = False
    for section in _TRANSIENT_CATALOG_SECTIONS:
        if config.remove_section(section):
            changed = True

    if "Settings" not in config:
        config["Settings"] = {}
        changed = True
    for name, value in DEFAULT_SETTINGS.items():
        if name not in config["Settings"]:
            config["Settings"][name] = value
            changed = True
    if "Targets" not in config:
        config["Targets"] = {}
        changed = True
    if "Paths" not in config:
        config["Paths"] = {}
        changed = True
    return changed


def _load_catalog_unlocked(legacy_presets=None):
    cache_path = get_popular_games_cache_path()
    if os.path.isfile(cache_path):
        try:
            return load_catalog_cache(cache_path)
        except GameCatalogError as error:
            _LOGGER.warning("Ignoring invalid popular-games cache: %s", error)

    try:
        catalog = download_catalog()
        write_catalog_cache(catalog, cache_path)
        _LOGGER.info("Downloaded and cached the popular-games catalog.")
        return catalog
    except GameCatalogError as error:
        _LOGGER.warning("Unable to download popular-games catalog: %s", error)

    if legacy_presets:
        try:
            catalog = catalog_from_legacy_presets(legacy_presets)
            write_catalog_cache(catalog, cache_path)
            _LOGGER.info("Migrated legacy PopularGames to the catalog cache.")
            return catalog
        except GameCatalogError as error:
            _LOGGER.warning("Unable to migrate legacy PopularGames: %s", error)

    catalog = embedded_catalog()
    write_catalog_cache(catalog, cache_path)
    _LOGGER.warning("Using the embedded popular-games catalog.")
    return catalog


def _load_config_unlocked():
    config_path = get_opt_config_path()
    is_new = not os.path.isfile(config_path)
    if is_new:
        config = _create_local_default_config()
        legacy_presets = None
    else:
        config = _new_config_parser()
        config.read(config_path, encoding="utf-8")
        legacy_presets = (
            dict(config.items("PopularGames"))
            if "PopularGames" in config
            else None
        )

    changed = _normalize_local_config(config)
    catalog = _load_catalog_unlocked(legacy_presets)
    _apply_catalog(config, catalog)

    if is_new or changed:
        _write_config(config, config_path)
    return config


def load_config():
    with _CONFIG_LOCK:
        return _load_config_unlocked()


def save_config(config):
    with _CONFIG_LOCK:
        _write_config(config, get_opt_config_path())


def reset_config():
    """Reset local settings while preserving the current game catalog."""
    with _CONFIG_LOCK:
        config = _create_local_default_config()
        catalog = _load_catalog_unlocked()
        _apply_catalog(config, catalog)
        _write_config(config, get_opt_config_path())
        return config


def update_popular_games(config):
    """Download a valid game catalog without changing user settings."""
    with _CONFIG_LOCK:
        catalog = download_catalog()
        write_catalog_cache(catalog, get_popular_games_cache_path())
        _apply_catalog(config, catalog)
        return config


def update_config(mutator):
    """Atomically apply a focused mutation to the latest local config."""
    with _CONFIG_LOCK:
        config = _load_config_unlocked()
        mutator(config)
        _write_config(config, get_opt_config_path())
        return config


def get_targets(config):
    """Return active presets plus user targets, with user policies winning."""
    targets = (
        dict(config.items("PopularGames"))
        if "PopularGames" in config
        else {}
    )
    if "Targets" in config:
        targets.update(config.items("Targets"))
    return list(targets.items())


def disabled_game_affinities(config):
    if not config.has_section("GameAffinity"):
        return set()
    return {name for name, value in config.items("GameAffinity")
            if value.strip().lower() == "false"}


AFFINITY_CHOICES = {"profile": "Follow stability profile", "rule": "Use game core rule", "false": "Affinity off"}


def game_affinity_mode(config, name):
    value = config.get("GameAffinity", name, fallback="profile").strip().lower()
    return value if value in AFFINITY_CHOICES else "profile"


def set_game_affinity(config, name, enabled):
    mode = {True: "profile", False: "false"}.get(enabled, enabled)
    if mode not in AFFINITY_CHOICES:
        raise ValueError("Invalid game affinity mode")
    if mode == "profile":
        if config.has_section("GameAffinity"):
            config.remove_option("GameAffinity", name)
    else:
        if not config.has_section("GameAffinity"):
            config.add_section("GameAffinity")
        config.set("GameAffinity", name, mode)


def get_user_targets(config):
    return config.items("Targets") if "Targets" in config else []


def get_popular_game_count(config):
    return len(config["PopularGames"]) if "PopularGames" in config else 0


def get_popular_games(config):
    """Return executable policies in a stable display order."""
    if "PopularGames" not in config:
        return []
    return sorted(
        config.items("PopularGames"),
        key=lambda item: item[0].casefold(),
    )


def get_popular_game_catalog(config):
    """Return display name, executable, and policy for the active catalog."""
    names = (
        dict(config.items("PopularGameNames"))
        if "PopularGameNames" in config
        else {}
    )
    rows = [
        (
            names.get(executable, executable[:-4]),
            executable,
            policy,
        )
        for executable, policy in get_popular_games(config)
    ]
    return sorted(
        rows,
        key=lambda row: (row[0].casefold(), row[1].casefold()),
    )


def get_popular_games_status(config):
    if "PopularGamesMeta" not in config:
        return {
            "catalog_version": "",
            "source": "embedded",
            "fetched_at": "",
        }
    return dict(config.items("PopularGamesMeta"))


def get_paths(config):
    return config.items("Paths") if "Paths" in config else []
