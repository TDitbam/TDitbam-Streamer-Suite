import configparser
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from optimizer.optimizer_core import config_loader, game_catalog
from optimizer.optimizer_core.game_presets import POPULAR_GAME_PRESETS


def make_catalog(
    *,
    version=2,
    executable="new-game.exe",
    display_name="New Game",
    policy="P-CORE",
):
    return game_catalog.validate_catalog(
        {
            "schema_version": 1,
            "catalog_version": version,
            "games": [
                {
                    "display_name": display_name,
                    "executables": [executable],
                    "policy": policy,
                }
            ],
        },
        source=game_catalog.POPULAR_GAMES_URL,
        fetched_at="2026-10-05T03:00:00+00:00",
    )


class PopularGamePresetTests(unittest.TestCase):
    def setUp(self):
        # Unit tests are deterministic and never depend on GitHub access.
        downloader = patch.object(
            config_loader,
            "download_catalog",
            side_effect=game_catalog.GameCatalogError("offline in test"),
        )
        downloader.start()
        self.addCleanup(downloader.stop)

    def test_new_config_downloads_and_caches_shared_catalog(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "optimizer_config.ini")
            shared = make_catalog()
            with (
                patch.object(config_loader, "get_opt_config_path", return_value=path),
                patch.object(
                    config_loader,
                    "download_catalog",
                    return_value=shared,
                ) as download,
            ):
                config = config_loader.load_config()

            download.assert_called_once_with()
            self.assertEqual(
                {"new-game.exe": "P-CORE"},
                dict(config.items("PopularGames")),
            )
            self.assertTrue(
                os.path.isfile(
                    os.path.join(directory, "popular-games-cache.json")
                )
            )

            persisted = configparser.ConfigParser()
            persisted.read(path, encoding="utf-8")
            self.assertEqual(
                {"Settings", "Targets", "Paths"},
                set(persisted.sections()),
            )

    def test_remote_optimizer_ini_is_converted_to_valid_catalog(self):
        catalog = game_catalog._catalog_from_ini(
            b"[PopularGames]\n"
            b"game-one.exe = P-CORE\n"
            b"game-two.exe = NORMAL\n"
            b"\n[Presets]\n"
            b"popular_games_version = 7\n"
        )

        self.assertEqual(7, catalog["catalog_version"])
        self.assertEqual(game_catalog.POPULAR_GAMES_URL, catalog["source"])
        self.assertEqual(
            {"game-one.exe": "P-CORE", "game-two.exe": "NORMAL"},
            game_catalog.flatten_catalog(catalog),
        )

    def test_remote_game_list_url_uses_optimizer_config_ini(self):
        self.assertEqual(
            "https://raw.githubusercontent.com/TDitbam/"
            "TDitbam-Streamer-Suite/refs/heads/main/optimizer-config.ini",
            game_catalog.POPULAR_GAMES_URL,
        )

    def test_new_config_contains_embedded_catalog_when_offline(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "optimizer_config.ini")
            with patch.object(config_loader, "get_opt_config_path", return_value=path):
                config = config_loader.load_config()

            self.assertTrue(os.path.isfile(path))
            self.assertEqual(
                {
                    "Settings",
                    "Targets",
                    "Paths",
                    "PopularGames",
                    "PopularGameNames",
                    "PopularGamesMeta",
                },
                set(config.sections()),
            )
            self.assertEqual("5", config["Settings"]["interval"])
            self.assertFalse(config["Settings"].getboolean("exclude_core_0"))
            self.assertEqual("", config["Settings"]["cleanup_schedule"])
            self.assertNotIn("auto_cleanup", config["Settings"])
            self.assertEqual(0, len(config["Targets"]))
            self.assertEqual(0, len(config["Paths"]))
            self.assertEqual(
                len(POPULAR_GAME_PRESETS),
                len(config["PopularGames"]),
            )
            self.assertEqual("P-CORE", config["PopularGames"]["cs2.exe"])
            self.assertNotIn("javaw.exe", config["PopularGames"])
            self.assertEqual(
                "embedded",
                config["PopularGamesMeta"]["source"],
            )
            self.assertFalse(
                any(name.endswith(".tmp") for name in os.listdir(directory))
            )

    def test_repository_catalog_is_valid_and_contains_current_100_entries(self):
        catalog_path = Path(__file__).resolve().parents[1] / "popular-games.json"
        with catalog_path.open("r", encoding="utf-8") as catalog_file:
            catalog = game_catalog.validate_catalog(json.load(catalog_file))

        targets = {
            executable.casefold(): policy
            for executable, policy in game_catalog.flatten_catalog(catalog).items()
        }
        self.assertEqual(100, len(targets))
        self.assertEqual("P-CORE", targets["javaw.exe"])
        self.assertEqual("P-CORE", targets["valorant.exe"])
        self.assertEqual("P-CORE", targets["wuthering waves.exe"])
        self.assertEqual("P-CORE", targets["client-win64-shipping.exe"])

    def test_published_ini_shows_wuthering_waves_by_name(self):
        ini_path = Path(__file__).resolve().parents[1] / "optimizer-config.ini"
        catalog = game_catalog._catalog_from_ini(ini_path.read_bytes())

        self.assertEqual(
            "P-CORE",
            game_catalog.flatten_catalog(catalog)["client-win64-shipping.exe"],
        )
        self.assertEqual(
            "Wuthering Waves",
            game_catalog.catalog_display_names(catalog)["client-win64-shipping.exe"],
        )

    def test_catalog_validation_rejects_duplicate_executables(self):
        with self.assertRaisesRegex(
            game_catalog.GameCatalogError,
            "duplicate executable",
        ):
            game_catalog.validate_catalog(
                {
                    "schema_version": 1,
                    "catalog_version": 1,
                    "games": [
                        {
                            "display_name": "One",
                            "executables": ["Same.exe"],
                            "policy": "P-CORE",
                        },
                        {
                            "display_name": "Two",
                            "executables": ["same.EXE"],
                            "policy": "P-CORE",
                        },
                    ],
                }
            )

    def test_catalog_validation_rejects_unknown_policy(self):
        with self.assertRaisesRegex(
            game_catalog.GameCatalogError,
            "unsupported policy",
        ):
            game_catalog.validate_catalog(
                {
                    "schema_version": 1,
                    "catalog_version": 1,
                    "games": [
                        {
                            "display_name": "Broken",
                            "executables": ["broken.exe"],
                            "policy": "P-PORE",
                        }
                    ],
                }
            )

    def test_catalog_rows_are_sorted_by_display_name(self):
        config = config_loader._new_config_parser()
        config["PopularGames"] = {
            "zulu.exe": "P-CORE",
            "alpha.exe": "E-CORE",
        }
        config["PopularGameNames"] = {
            "zulu.exe": "Zulu Game",
            "alpha.exe": "Alpha Game",
        }

        self.assertEqual(
            [
                ("Alpha Game", "alpha.exe", "E-CORE"),
                ("Zulu Game", "zulu.exe", "P-CORE"),
            ],
            config_loader.get_popular_game_catalog(config),
        )

    def test_user_settings_remain_editable_and_catalog_stays_separate(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "optimizer_config.ini")
            with patch.object(config_loader, "get_opt_config_path", return_value=path):
                config = config_loader.load_config()
                config["Settings"]["interval"] = "12"
                config["Targets"]["my-game.exe"] = "NORMAL"
                config_loader.save_config(config)
                reloaded = config_loader.load_config()

            self.assertEqual("12", reloaded["Settings"]["interval"])
            self.assertEqual("NORMAL", reloaded["Targets"]["my-game.exe"])

            persisted = configparser.ConfigParser()
            persisted.read(path, encoding="utf-8")
            self.assertNotIn("PopularGames", persisted)
            self.assertNotIn("PopularGameNames", persisted)
            self.assertNotIn("PopularGamesMeta", persisted)

    def test_reset_clears_local_values_but_keeps_cached_catalog(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "optimizer_config.ini")
            shared = make_catalog(executable="cached-game.exe")
            with (
                patch.object(config_loader, "get_opt_config_path", return_value=path),
                patch.object(config_loader, "download_catalog", return_value=shared),
            ):
                config = config_loader.load_config()

            config["Settings"]["interval"] = "30"
            config["Targets"]["my-game.exe"] = "NORMAL"
            config["Paths"]["c:\\games"] = "E-CORE"
            with patch.object(config_loader, "get_opt_config_path", return_value=path):
                config_loader.save_config(config)
                reset = config_loader.reset_config()

            self.assertEqual("5", reset["Settings"]["interval"])
            self.assertEqual(0, len(reset["Targets"]))
            self.assertEqual(0, len(reset["Paths"]))
            self.assertEqual(
                {"cached-game.exe": "P-CORE"},
                dict(reset.items("PopularGames")),
            )

    def test_game_list_update_preserves_all_local_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "optimizer_config.ini")
            with patch.object(config_loader, "get_opt_config_path", return_value=path):
                config = config_loader.load_config()
                config["Settings"]["interval"] = "17"
                config["Targets"]["custom.exe"] = "NORMAL"
                config["Paths"]["c:\\stream"] = "E-CORE"
                config_loader.save_config(config)

                updated_catalog = make_catalog(
                    version=3,
                    executable="fresh.exe",
                    display_name="Fresh Game",
                )
                with patch.object(
                    config_loader,
                    "download_catalog",
                    return_value=updated_catalog,
                ):
                    updated = config_loader.update_popular_games(config)

                reloaded = config_loader.load_config()

            self.assertEqual("17", updated["Settings"]["interval"])
            self.assertEqual("NORMAL", updated["Targets"]["custom.exe"])
            self.assertEqual("E-CORE", updated["Paths"]["c:\\stream"])
            self.assertEqual("P-CORE", updated["PopularGames"]["fresh.exe"])
            self.assertEqual("3", updated["PopularGamesMeta"]["catalog_version"])
            self.assertEqual("17", reloaded["Settings"]["interval"])
            self.assertEqual("NORMAL", reloaded["Targets"]["custom.exe"])
            self.assertEqual("P-CORE", reloaded["PopularGames"]["fresh.exe"])

    def test_legacy_popular_games_migrate_once_to_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "optimizer_config.ini")
            existing = configparser.ConfigParser(delimiters=("=",))
            existing["Settings"] = {"interval": "10"}
            existing["Targets"] = {"cs2.exe": "E-CORE"}
            existing["PopularGames"] = {
                "legacy-game.exe": "P-CORE",
                "cs2.exe": "P-CORE",
            }
            existing["Paths"] = {}
            existing["Presets"] = {"popular_games_version": "1"}
            with open(path, "w", encoding="utf-8") as config_file:
                existing.write(config_file)

            with patch.object(config_loader, "get_opt_config_path", return_value=path):
                migrated = config_loader.load_config()

            self.assertEqual("10", migrated["Settings"]["interval"])
            self.assertEqual(
                "migrated-local-config",
                migrated["PopularGamesMeta"]["source"],
            )
            self.assertEqual("P-CORE", migrated["PopularGames"]["legacy-game.exe"])
            self.assertEqual(
                "E-CORE",
                dict(config_loader.get_targets(migrated))["cs2.exe"],
            )

            persisted = configparser.ConfigParser()
            persisted.read(path, encoding="utf-8")
            self.assertNotIn("PopularGames", persisted)
            self.assertNotIn("Presets", persisted)
            self.assertTrue(
                os.path.isfile(
                    os.path.join(directory, "popular-games-cache.json")
                )
            )

    def test_last_known_good_cache_avoids_broken_remote_catalog(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "optimizer_config.ini")
            cache_path = os.path.join(directory, "popular-games-cache.json")
            game_catalog.write_catalog_cache(
                make_catalog(executable="known-good.exe"),
                cache_path,
            )

            with (
                patch.object(config_loader, "get_opt_config_path", return_value=path),
                patch.object(config_loader, "download_catalog") as download,
            ):
                config = config_loader.load_config()

            download.assert_not_called()
            self.assertEqual("P-CORE", config["PopularGames"]["known-good.exe"])

    def test_focused_update_preserves_concurrent_sections(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "optimizer_config.ini")
            with patch.object(config_loader, "get_opt_config_path", return_value=path):
                config_loader.update_config(
                    lambda config: config["Targets"].__setitem__(
                        "stream-game.exe",
                        "P-CORE",
                    )
                )
                updated = config_loader.update_config(
                    lambda config: config["Settings"].__setitem__(
                        "interval",
                        "12345",
                    )
                )

            self.assertEqual("P-CORE", updated["Targets"]["stream-game.exe"])
            self.assertEqual("12345", updated["Settings"]["interval"])


if __name__ == "__main__":
    unittest.main()
