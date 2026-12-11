"""Optimizer page logic: managed programs, directories, per-game affinity and Quick Add.

Mixed into gui.logic.AppLogic.
"""

import customtkinter as ctk
import os
import threading
import psutil
from tkinter import TclError, filedialog, messagebox
from .ui_theme import COLORS
from optimizer.optimizer_core.config_loader import (
    AFFINITY_CHOICES,
    game_affinity_mode,
    set_game_affinity,
    get_paths as get_opt_paths,
    get_user_targets as get_opt_targets,
    update_config as update_opt_config,
)


class OptimizerTargetsMixin:
    def create_game_affinity_menu(self, parent, name, on_saved):
        menu = ctk.CTkOptionMenu(parent, values=[self.app.tr(v) for v in AFFINITY_CHOICES.values()])
        def selected(label):
            executable = name()
            if not executable:
                return
            mode = next(k for k, v in AFFINITY_CHOICES.items() if self.app.tr(v) == label)
            if self.save_game_affinity(executable, mode):
                on_saved()
            menu.set(self.app.tr(AFFINITY_CHOICES[game_affinity_mode(self.app.opt_config, executable)]))
        menu.configure(command=selected)
        if name():
            menu.set(self.app.tr(AFFINITY_CHOICES[game_affinity_mode(self.app.opt_config, name())]))
        return menu

    def save_game_affinity(self, name, mode):
        try:
            self.app.opt_config = update_opt_config(
                lambda latest: set_game_affinity(latest, name, mode)
            )
        except OSError as error:
            self.logger.error("Could not save CPU affinity for %s: %s", name, error)
            messagebox.showerror(self.app.tr("CPU Affinity"), str(error), parent=self.app)
            return False
        return True

    def refresh_opt_list(self):
        for w in self.app.g_scroll.winfo_children(): w.destroy()
        targets = get_opt_targets(self.app.opt_config)
        if not targets:
            ctk.CTkLabel(
                self.app.g_scroll,
                text=self.app.tr("No managed programs yet"),
                font=self.app.default_font,
                text_color=COLORS["muted"],
            ).pack(pady=24)
            return
        for name, prio in targets:
            r = ctk.CTkFrame(
                self.app.g_scroll,
                fg_color=COLORS["surface"],
                corner_radius=9,
                border_width=1,
                border_color=COLORS["border"],
            )
            r.pack(fill="x", pady=3, padx=5)
            ctk.CTkLabel(r, text=name, font=self.app.bold_font).pack(side="left", padx=12, pady=8)
            ctk.CTkButton(
                r, text="Remove", width=74, height=28,
                fg_color="transparent", border_width=1,
                border_color=COLORS["danger"], text_color="#FF8A8A",
                hover_color="#3B2328",
                command=lambda n=name: self.remove_opt_target(n),
            ).pack(side="right", padx=8, pady=6)
            ctk.CTkLabel(
                r, text=prio, font=self.app.small_font,
                text_color=COLORS["muted"],
            ).pack(side="right", padx=6)
            self.create_game_affinity_menu(
                r, lambda n=name: n, lambda: self.app.frames["optimizer"].refresh_supported_affinity()
            ).pack(side="right", padx=8)

    def refresh_path_list(self):
        for w in self.app.d_scroll.winfo_children(): w.destroy()
        paths = get_opt_paths(self.app.opt_config)
        if not paths:
            ctk.CTkLabel(
                self.app.d_scroll,
                text=self.app.tr("No managed directories yet"),
                font=self.app.default_font,
                text_color=COLORS["muted"],
            ).pack(pady=24)
            return
        for path, prio in paths:
            r = ctk.CTkFrame(
                self.app.d_scroll,
                fg_color=COLORS["surface"],
                corner_radius=9,
                border_width=1,
                border_color=COLORS["border"],
            )
            r.pack(fill="x", pady=3, padx=5)
            display_path = (path[:40] + '...') if len(path) > 40 else path
            ctk.CTkLabel(r, text=display_path, font=self.app.bold_font).pack(side="left", padx=12, pady=8)
            ctk.CTkButton(
                r, text="Remove", width=74, height=28,
                fg_color="transparent", border_width=1,
                border_color=COLORS["danger"], text_color="#FF8A8A",
                hover_color="#3B2328",
                command=lambda p=path: self.remove_opt_path(p),
            ).pack(side="right", padx=8, pady=6)
            ctk.CTkLabel(
                r, text=prio, font=self.app.small_font,
                text_color=COLORS["muted"],
            ).pack(side="right", padx=6)

    def add_opt_target(self):
        n = self.app.entry_new_game.get().strip()
        if n:
            self._save_opt_target(n)
            self.app.entry_new_game.delete(0, 'end')

    def _save_opt_target(self, process_name):
        process_name = os.path.basename(process_name.strip())
        if not process_name:
            return
        priority = self.app.opt_priority_var.get()
        self.app.opt_config = update_opt_config(
            lambda latest: latest["Targets"].__setitem__(process_name, priority)
        )
        self.save_opt_settings()
        self.refresh_opt_list()
        self.app.notify_windows("Optimizer", f"{self.app.tr('Program added')}: {process_name}")

    def add_selected_process(self):
        process_name = self.app.running_process_var.get().strip()
        unavailable = {
            self.app.tr("No running process found"),
            self.app.tr("No matching process"),
        }
        if process_name and process_name not in unavailable:
            self._save_opt_target(process_name)

    def filter_running_processes(self):
        """Filter the cached process list immediately as the user types."""
        query = self.app.process_search_var.get().strip().casefold()
        if query:
            values = [name for name in self._running_process_names if query in name.casefold()]
        else:
            values = list(self._running_process_names)
        if not values:
            placeholder = "No matching process" if query else "No running process found"
            values = [self.app.tr(placeholder)]
        values_key = tuple(values)
        current_value = self.app.running_process_var.get()
        if values_key == self._last_process_menu_values and current_value in values:
            return
        self.app.running_process_menu.configure(values=values)
        self._last_process_menu_values = values_key
        if current_value not in values:
            self.app.running_process_var.set(values[0])

    def refresh_running_processes(self):
        if self.app.shutdown_event.is_set():
            return
        if self._process_refresh_running:
            return
        if self._process_refresh_after_id:
            try:
                self.app.after_cancel(self._process_refresh_after_id)
            except (RuntimeError, TclError):
                pass
            self._process_refresh_after_id = None
        self._process_refresh_running = True

        def scan():
            names = set()
            for process in psutil.process_iter(["name"]):
                if self.app.shutdown_event.is_set():
                    self._process_refresh_running = False
                    return
                try:
                    name = (process.info.get("name") or "").strip()
                    if name:
                        names.add(name)
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    continue
            values = sorted(names, key=str.casefold)

            def apply_values():
                if self.app.shutdown_event.is_set():
                    self._process_refresh_running = False
                    return
                if values != self._running_process_names:
                    self._running_process_names = values
                    self.filter_running_processes()
                self._process_refresh_running = False
                # Keep the cache fresh automatically; only one timer exists.
                self._process_refresh_after_id = self.app.after(
                    5000, self.refresh_running_processes
                )

            if not self.app.call_in_ui(apply_values):
                self._process_refresh_running = False

        threading.Thread(target=scan, daemon=True).start()

    def browse_opt_target(self):
        path = filedialog.askopenfilename(
            title=self.app.tr("Select a program"),
            filetypes=[("Windows programs", "*.exe"), ("All files", "*.*")],
        )
        if path:
            self.app.entry_new_game.delete(0, "end")
            self.app.entry_new_game.insert(0, os.path.basename(path))

    def remove_opt_target(self, name):
        self.app.opt_config = update_opt_config(
            lambda latest: latest.remove_option("Targets", name)
        )
        self.save_opt_settings()
        self.refresh_opt_list()

    def add_opt_path(self):
        f = filedialog.askdirectory()
        if f:
            prio = self.app.opt_dir_prio_menu.get()
            self.app.opt_config = update_opt_config(
                lambda latest: latest["Paths"].__setitem__(f, prio)
            )
            self.save_opt_settings()
            self.refresh_path_list()

    def remove_opt_path(self, path):
        self.app.opt_config = update_opt_config(
            lambda latest: latest.remove_option("Paths", path)
        )
        self.save_opt_settings()
        self.refresh_path_list()
