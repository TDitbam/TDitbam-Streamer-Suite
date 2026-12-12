"""Optimizer page (programs, supported games, directories) and the shared
Optimizer settings used by Cleanup and Windows Tools > Scheduler."""

import os

import psutil
from PySide6.QtCore import QObject, Property, QTimer, Slot

from core.app_logger import get_logger
from optimizer.optimizer_core.cleaner import clean_junk
from optimizer.optimizer_core.config_loader import (
    AFFINITY_CHOICES,
    game_affinity_mode,
    get_paths as get_opt_paths,
    get_popular_game_catalog,
    get_popular_game_count,
    get_popular_games_status,
    get_user_targets as get_opt_targets,
    reset_config as reset_opt_config_file,
    set_game_affinity,
    update_config as update_opt_config,
    update_popular_games as update_opt_popular_games,
)

from ..base import StateObject, as_bool, plain
from ..models import LogModel, RowsModel
from ..services import sync_shutdown_task

PRIORITIES = ["P-CORE", "E-CORE", "NORMAL"]
DIR_PRIORITIES = ["P-CORE", "E-CORE"]
PROCESS_REFRESH_MS = 5000


class OptimizerController(StateObject):
    def __init__(self, app, optimizer_service, dashboard):
        super().__init__(app)
        self.app = app
        self.service = optimizer_service
        self.dashboard = dashboard
        self.logger = get_logger("Logic")
        settings = app.opt_config["Settings"]
        self.values = {
            "exclude_core_0": settings.getboolean("exclude_core_0", fallback=True),
            "disable_smt": settings.getboolean("disable_smt", fallback=False),
            "auto_cleanup": settings.getboolean("auto_cleanup", fallback=False),
            "cleanup_interval": settings.get("cleanup_interval", "1440"),
            "auto_shutdown": settings.getboolean("auto_shutdown", fallback=False),
            "shutdown_time": settings.get("shutdown_time", fallback="23:59"),
        }
        self._saved_shutdown = (self.values["auto_shutdown"], self.values["shutdown_time"].strip())
        self._running_names = []
        self._process_query = ""
        self._games_query = ""
        self._scan_running = False
        self.targets = RowsModel(("name", "priority", "affinity"), self)
        self.paths = RowsModel(("path", "display", "priority"), self)
        self.games = RowsModel(("index", "title", "exe", "policy", "affinity"), self)
        self.cleanup_log = LogModel(capacity=5000, trim_to=4000, parent=self)
        self._cleanup_running = False

        self._process_timer = QTimer(self)
        self._process_timer.setSingleShot(True)
        self._process_timer.timeout.connect(self.refresh_running_processes)
        self.update_state(priority="P-CORE", dir_priority="P-CORE", games_busy=False,
                          process_choices=[], selected_process="", cleanup_running=False)
        self._publish()
        self.refresh_lists()

    # ----------------------------------------------------------- state
    def _affinity_labels(self):
        return [{"key": key, "label": self.app.tr(label)} for key, label in AFFINITY_CHOICES.items()]

    def _publish(self):
        status = get_popular_games_status(self.app.opt_config)
        source = status.get("source", "")
        if source.startswith("http"):
            source = "GitHub"
        elif source == "migrated-local-config":
            source = self.app.tr("Migrated local config")
        elif not source or source == "embedded":
            source = self.app.tr("Built-in fallback")
        tr = self.app.tr
        values = dict(self.values)
        values.update(
            preset_summary=(f"{get_popular_game_count(self.app.opt_config)} {tr('popular game presets active')} • "
                            f"{tr('custom programs below')}"),
            games_status=(f"{tr('Source')}: {source}  •  {tr('Catalog version')}: "
                          f"{status.get('catalog_version', '') or '-'}  •  {tr('Last updated')}: "
                          f"{status.get('fetched_at', '') or tr('Not available')}"),
            affinity_choices=self._affinity_labels(),
            priorities=PRIORITIES, dir_priorities=DIR_PRIORITIES,
        )
        self.update_state(values)

    def apply_language(self):
        self._publish()
        self.refresh_lists()
        self._filter_processes()

    def page_shown(self, first_visit):
        # The running-process list refreshes every 5 s, only while visible.
        if not self._process_timer.isActive():
            self._process_timer.start(200 if first_visit else 0)

    def ui_active_changed(self, active):
        if active and self.app.page_active("optimizer") and not self._process_timer.isActive():
            self._process_timer.start(0)

    # ------------------------------------------------------- settings
    @Slot(str, "QVariant")
    def set(self, key, value):
        if key not in self.values:
            return
        value = plain(value)
        if isinstance(self.values[key], bool):
            value = as_bool(value)
        else:
            value = "" if value is None else str(value)
        self.values[key] = value
        self._publish()

    @Slot(str, "QVariant")
    def setAndSave(self, key, value):
        self.set(key, value)
        self.save()

    @Slot()
    def save(self):
        """Same as AppLogic.save_opt_settings; schtasks runs on a worker."""
        values = {
            "exclude_core_0": str(self.values["exclude_core_0"]).lower(),
            "disable_smt": str(self.values["disable_smt"]).lower(),
            "auto_cleanup": str(self.values["auto_cleanup"]).lower(),
            "cleanup_interval": str(self.values["cleanup_interval"]),
            "auto_shutdown": str(self.values["auto_shutdown"]).lower(),
            "shutdown_time": str(self.values["shutdown_time"]),
        }
        self.app.opt_config = update_opt_config(lambda latest: latest["Settings"].update(values))
        wanted = (self.values["auto_shutdown"], self.values["shutdown_time"].strip())
        if wanted != self._saved_shutdown:
            def done(ok):
                if ok:
                    self._saved_shutdown = wanted

            self.app.run_task(lambda: sync_shutdown_task(wanted[0], wanted[1], self.logger), done)
        self.dashboard.update_topology()

    @Slot(str, str)
    def setChoice(self, key, value):
        if key in ("priority", "dir_priority"):
            self.update_state({key: value})

    # ---------------------------------------------------------- lists
    def refresh_lists(self):
        config = self.app.opt_config
        tr = self.app.tr
        self.targets.set_rows([
            {"name": name, "priority": prio, "affinity": game_affinity_mode(config, name)}
            for name, prio in get_opt_targets(config)
        ])
        self.paths.set_rows([
            {"path": path, "display": (path[:40] + "...") if len(path) > 40 else path, "priority": prio}
            for path, prio in get_opt_paths(config)
        ])
        query = self._games_query
        catalog = get_popular_game_catalog(config)
        visible = [g for g in catalog if not query or any(query in part.casefold() for part in g)]
        self.games.set_rows([
            {"index": i, "title": title, "exe": exe, "policy": policy, "affinity": game_affinity_mode(config, exe)}
            for i, (title, exe, policy) in enumerate(visible, start=1)
        ])
        self.update_state(games_count=f"{len(visible)} / {len(catalog)} {tr('supported games')}",
                          targets_count=self.targets.count, paths_count=self.paths.count)

    def _targets(self):
        return self.targets

    def _paths(self):
        return self.paths

    def _games(self):
        return self.games

    def _cleanup(self):
        return self.cleanup_log

    targetModel = Property(QObject, _targets, constant=True)
    pathModel = Property(QObject, _paths, constant=True)
    gameModel = Property(QObject, _games, constant=True)
    cleanupLog = Property(QObject, _cleanup, constant=True)

    @Slot(str)
    def searchGames(self, text):
        self._games_query = (text or "").strip().casefold()
        self.refresh_lists()

    @Slot(str, str)
    def setGameAffinity(self, executable, mode):
        if not executable or mode not in AFFINITY_CHOICES:
            return
        try:
            self.app.opt_config = update_opt_config(lambda latest: set_game_affinity(latest, executable, mode))
        except OSError as error:
            self.logger.error("Could not save CPU affinity for %s: %s", executable, error)
            self.app.inform("CPU Affinity", str(error), kind="error")
        self.refresh_lists()

    def _save_target(self, process_name):
        process_name = os.path.basename(process_name.strip())
        if not process_name:
            return
        priority = self.get("priority", "P-CORE")
        self.app.opt_config = update_opt_config(lambda latest: latest["Targets"].__setitem__(process_name, priority))
        self.save()
        self.refresh_lists()
        self.app.notify_windows("Optimizer", f"{self.app.tr('Program added')}: {process_name}")

    @Slot(str)
    def addTarget(self, name):
        if name and name.strip():
            self._save_target(name)

    @Slot(str)
    def addSelectedProcess(self, name):
        if name and name not in (self.app.tr("No running process found"), self.app.tr("No matching process")):
            self._save_target(name)

    @Slot(str)
    def removeTarget(self, name):
        self.app.opt_config = update_opt_config(lambda latest: latest.remove_option("Targets", name))
        self.save()
        self.refresh_lists()

    @Slot()
    def browseTarget(self):
        self.app.pick_file("Select a program", ["Windows programs (*.exe)", "All files (*.*)"],
                           lambda path: self.update_state(manual_entry=os.path.basename(path)))

    @Slot()
    def addPath(self):
        def chosen(folder):
            prio = self.get("dir_priority", "P-CORE")
            self.app.opt_config = update_opt_config(lambda latest: latest["Paths"].__setitem__(folder, prio))
            self.save()
            self.refresh_lists()

        self.app.pick_file("Add Managed Directory", [], chosen, mode="folder")

    @Slot(str)
    def removePath(self, path):
        self.app.opt_config = update_opt_config(lambda latest: latest.remove_option("Paths", path))
        self.save()
        self.refresh_lists()

    # --------------------------------------------- running processes
    @Slot()
    def refresh_running_processes(self):
        if self.app.shutdown_event.is_set() or self._scan_running:
            return
        self._scan_running = True

        def scan():
            names = set()
            for process in psutil.process_iter(["name"]):
                if self.app.shutdown_event.is_set():
                    break
                try:
                    name = (process.info.get("name") or "").strip()
                    if name:
                        names.add(name)
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    continue
            return sorted(names, key=str.casefold)

        def done(values):
            self._scan_running = False
            if values != self._running_names:
                self._running_names = values
                self._filter_processes()
            # Keep the cache fresh, but only while the page is on screen.
            if self.app.page_active("optimizer"):
                self._process_timer.start(PROCESS_REFRESH_MS)

        def failed(_error):
            self._scan_running = False

        self.app.run_task(scan, done, failed)

    @Slot(str)
    def searchProcesses(self, text):
        self._process_query = (text or "").strip().casefold()
        self._filter_processes()

    def _filter_processes(self):
        query = self._process_query
        values = [n for n in self._running_names if query in n.casefold()] if query else list(self._running_names)
        if not values:
            values = [self.app.tr("No matching process" if query else "No running process found")]
        self.update_state(process_choices=values)

    # ----------------------------------------------------- reset / update
    @Slot()
    def resetConfig(self):
        self.app.ask(
            "Reset Optimizer Config",
            "This will reset Optimizer settings, custom programs, and directories. "
            "The supported game catalog will be kept. Continue?",
            self._reset_confirmed,
        )

    def _reset_confirmed(self):
        try:
            with self.service.registry.lock:
                config = reset_opt_config_file()
                settings = config["Settings"]
                self.app.opt_config = config
                self.service.registry.management_enabled = settings.getboolean("manage_game_cpu", fallback=True)
            self.values.update(
                exclude_core_0=settings.getboolean("exclude_core_0", fallback=True),
                disable_smt=settings.getboolean("disable_smt", fallback=False),
                auto_cleanup=settings.getboolean("auto_cleanup", fallback=False),
                cleanup_interval=settings.get("cleanup_interval", "1440"),
                auto_shutdown=settings.getboolean("auto_shutdown", fallback=False),
                shutdown_time=settings.get("shutdown_time", "23:59"),
            )
            wanted = (self.values["auto_shutdown"], self.values["shutdown_time"].strip())
            # Resetting Auto Shutdown also removes a task from the old profile.
            self.app.run_task(lambda: sync_shutdown_task(wanted[0], wanted[1], self.logger))
            self._saved_shutdown = wanted
            self.dashboard.update_topology()
            self._publish()
            self.refresh_lists()
            self.logger.info("Optimizer config reset to ready defaults.")
            self.app.inform("Reset Optimizer Config", self.app.tr(
                "Optimizer settings have been reset. The supported game catalog was kept."))
        except Exception as error:
            self.logger.error(f"Unable to reset Optimizer config: {error}")
            self.app.inform("Reset Optimizer Config", self.app.tr("Unable to reset Optimizer config."), kind="error")

    @Slot()
    def updateGames(self):
        if self.get("games_busy"):
            return
        self.update_state(games_busy=True)
        current = self.app.opt_config

        def done(config):
            self.app.opt_config = config
            self.update_state(games_busy=False)
            self._publish()
            self.refresh_lists()
            self.logger.info("Popular game catalog updated from GitHub.")
            self.app.inform("Update Game List", self.app.tr(
                "The supported game list was updated. Your Optimizer settings were not changed."))

        def failed(error):
            self.update_state(games_busy=False)
            self.logger.error(f"Unable to update supported game list: {error}")
            self.app.inform("Update Game List", self.app.tr(
                "Unable to update the supported game list. The last valid list is still active."), kind="error")

        # Network request: on a worker (the Tk version blocked the UI here).
        self.app.run_task(lambda: update_opt_popular_games(current), done, failed)

    # ----------------------------------------------------------- cleanup
    @Slot()
    def runCleanup(self):
        if self._cleanup_running or self.app.shutdown_event.is_set():
            return
        self._cleanup_running = True
        self.update_state(cleanup_running=True)
        self.cleanup_log.append_lines(["Starting junk cleanup..."])

        def log_fn(message):
            self.app.call_in_ui(lambda: self.cleanup_log.append_lines([message]))

        include_system = self.app.is_admin()
        if not include_system:
            self.cleanup_log.append_lines([self.app.tr("Skipping C:\\Windows\\Temp (needs administrator rights)")])

        def work():
            return clean_junk(log_fn, cancel_event=self.app.shutdown_event, include_system=include_system)

        def done(result):
            self._cleanup_running = False
            self.update_state(cleanup_running=False)
            if self.app.shutdown_event.is_set():
                return
            files, bytes_saved = result
            mb = bytes_saved / (1024 * 1024)
            self.cleanup_log.append_lines(["--- Cleanup Finished ---", f"Files deleted: {files}",
                                           f"Space recovered: {mb:.2f} MB"])
            self.app.notify_windows(self.app.tr("Cleanup"),
                                    f"{self.app.tr('Cleanup completed')}: {files} files, {mb:.2f} MB")

        def failed(error):
            self._cleanup_running = False
            self.update_state(cleanup_running=False)
            self.cleanup_log.append_lines([f"Error: {error}"])

        self.app.run_task(work, done, failed)

    @Slot()
    def clearCleanupLog(self):
        self.cleanup_log.clear()
