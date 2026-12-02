import customtkinter as ctk

from optimizer.optimizer_core.config_loader import (
    disabled_game_affinities,
    get_popular_game_count,
    get_popular_game_catalog,
    get_popular_games_status,
)

from .context_menu import ContextMenu
from .cpu_stability_frame import CPUStabilityFrame
from .ui_theme import COLORS, PAGE_PAD, card, page_header, section_heading


class OptimizerFrame(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.setup_ui()

    def _preset_summary(self):
        preset_count = get_popular_game_count(self.app.opt_config)
        return (
            f"{preset_count} {self.app.tr('popular game presets active')} • "
            f"{self.app.tr('custom programs below')}"
        )

    def refresh_preset_summary(self):
        self.app.popular_presets_label.configure(text=self._preset_summary())

    def setup_ui(self):
        page_header(
            self,
            self.app,
            "Optimizer",
            "Choose CPU behavior and manage programs optimized during streaming.",
        )

        strategy_card = card(self)
        strategy_card.pack(fill="x", padx=PAGE_PAD, pady=(0, 8))
        strategy_inner = ctk.CTkFrame(strategy_card, fg_color="transparent")
        strategy_inner.pack(fill="x", padx=16, pady=12)
        strategy_text = ctk.CTkFrame(strategy_inner, fg_color="transparent")
        strategy_text.pack(side="left", fill="x", expand=True)
        section_heading(
            strategy_text,
            self.app,
            "CPU Strategy",
            "Changes are applied immediately to the Optimizer core pool.",
        )
        switches = ctk.CTkFrame(strategy_inner, fg_color="transparent")
        switches.pack(side="right", padx=(12, 0))
        ctk.CTkButton(
            switches,
            text="RESET CONFIG",
            width=112,
            height=34,
            command=self.app.reset_opt_config,
            font=self.app.bold_font,
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_hover"],
        ).pack(side="right", padx=(8, 0))
        if not hasattr(self.app, "opt_exclude_c0"):
            self.app.opt_exclude_c0 = ctk.BooleanVar(
                value=self.app.opt_config["Settings"].getboolean(
                    "exclude_core_0", fallback=True
                )
            )
        ctk.CTkSwitch(
            switches,
            text="Exclude Core 0",
            variable=self.app.opt_exclude_c0,
            command=self.app.save_opt_settings,
            font=self.app.default_font,
        ).pack(side="left", padx=8)
        if not hasattr(self.app, "opt_disable_smt"):
            self.app.opt_disable_smt = ctk.BooleanVar(
                value=self.app.opt_config["Settings"].getboolean(
                    "disable_smt", fallback=False
                )
            )
        ctk.CTkSwitch(
            switches,
            text="Disable SMT",
            variable=self.app.opt_disable_smt,
            command=self.app.save_opt_settings,
            font=self.app.default_font,
        ).pack(side="left", padx=8)

        self.opt_tabs = ctk.CTkTabview(
            self,
            corner_radius=14,
            fg_color=COLORS["surface"],
            segmented_button_fg_color=COLORS["surface_alt"],
            segmented_button_selected_color=COLORS["accent"],
            segmented_button_selected_hover_color=COLORS["accent_hover"],
        )
        self.opt_tabs.pack(
            fill="both", expand=True, padx=PAGE_PAD, pady=(0, 16)
        )
        self._opt_tab_titles = {
            "games": self.app.tr("Programs"),
            "supported": self.app.tr("Supported Games"),
            "directories": self.app.tr("Directories"),
            "stability": self.app.tr("CPU Stability"),
        }
        self.setup_games_tab(self.opt_tabs.add(self._opt_tab_titles["games"]))
        self.setup_supported_games_tab(
            self.opt_tabs.add(self._opt_tab_titles["supported"])
        )
        self.setup_dirs_tab(self.opt_tabs.add(self._opt_tab_titles["directories"]))
        self.cpu_stability_frame = CPUStabilityFrame(
            self.opt_tabs.add(self._opt_tab_titles["stability"]), self.app
        )
        self.cpu_stability_frame.pack(fill="both", expand=True)

    def shutdown(self):
        self.cpu_stability_frame.shutdown()

    def setup_games_tab(self, tab):
        self.app.opt_priority_var = ctk.StringVar(value="P-CORE")
        add_modes = ctk.CTkTabview(
            tab,
            height=170,
            fg_color=COLORS["surface_alt"],
            segmented_button_fg_color=COLORS["surface"],
            segmented_button_selected_color=COLORS["accent"],
            segmented_button_selected_hover_color=COLORS["accent_hover"],
        )
        add_modes.pack(fill="x", pady=(4, 10))
        self.add_modes = add_modes
        self._add_mode_titles = {
            "quick": self.app.tr("Quick Add"),
            "manual": self.app.tr("Manual Entry"),
        }

        quick_tab = add_modes.add(self._add_mode_titles["quick"])
        quick_inner = ctk.CTkFrame(quick_tab, fg_color="transparent")
        quick_inner.pack(fill="x", padx=8, pady=8)
        self.app.process_search_var = ctk.StringVar()
        self.app.process_search_entry = ctk.CTkEntry(
            quick_inner,
            textvariable=self.app.process_search_var,
            placeholder_text="Search running processes...",
            height=36,
            font=self.app.default_font,
        )
        self.app.process_search_entry.pack(fill="x", pady=(0, 6))
        quick_row = ctk.CTkFrame(quick_inner, fg_color="transparent")
        quick_row.pack(fill="x")
        self.app.running_process_var = ctk.StringVar(value="No running process found")
        self.app.running_process_menu = ctk.CTkOptionMenu(
            quick_row,
            values=["No running process found"],
            variable=self.app.running_process_var,
            height=36,
            font=self.app.default_font,
        )
        self.app.running_process_menu.pack(side="left", expand=True, fill="x")
        ctk.CTkOptionMenu(
            quick_row,
            values=["P-CORE", "E-CORE", "NORMAL"],
            variable=self.app.opt_priority_var,
            width=112,
            height=36,
            font=self.app.default_font,
        ).pack(side="left", padx=6)
        ctk.CTkButton(
            quick_row,
            text="Add Selected",
            width=110,
            height=36,
            command=self.app.add_selected_process,
            font=self.app.bold_font,
        ).pack(side="left")
        ContextMenu.add_context_menu(self.app.process_search_entry)
        self.app.process_search_var.trace_add(
            "write", lambda *_: self.app.filter_running_processes()
        )

        manual_tab = add_modes.add(self._add_mode_titles["manual"])
        manual_inner = ctk.CTkFrame(manual_tab, fg_color="transparent")
        manual_inner.pack(fill="x", padx=8, pady=10)
        self.app.entry_new_game = ctk.CTkEntry(
            manual_inner,
            placeholder_text="game.exe",
            height=36,
            font=self.app.default_font,
        )
        self.app.entry_new_game.pack(side="left", expand=True, fill="x")
        ContextMenu.add_context_menu(self.app.entry_new_game)
        self.app.opt_prio_menu = ctk.CTkOptionMenu(
            manual_inner,
            values=["P-CORE", "E-CORE", "NORMAL"],
            variable=self.app.opt_priority_var,
            width=112,
            height=36,
            font=self.app.default_font,
        )
        self.app.opt_prio_menu.pack(side="left", padx=6)
        ctk.CTkButton(
            manual_inner,
            text="Browse .exe",
            width=100,
            height=36,
            command=self.app.browse_opt_target,
            font=self.app.default_font,
            fg_color=COLORS["surface_hover"],
            hover_color=COLORS["border"],
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            manual_inner,
            text="Add",
            width=70,
            height=36,
            command=self.app.add_opt_target,
            font=self.app.bold_font,
        ).pack(side="left")

        list_header = ctk.CTkFrame(tab, fg_color="transparent")
        list_header.pack(fill="x", padx=4, pady=(0, 5))
        ctk.CTkLabel(
            list_header, text="Managed Programs", font=self.app.section_font
        ).pack(side="left")
        self.app.popular_presets_label = ctk.CTkLabel(
            list_header,
            text=self._preset_summary(),
            font=self.app.small_font,
            text_color=COLORS["muted"],
        )
        self.app.popular_presets_label.pack(side="right")
        self.app.g_scroll = ctk.CTkScrollableFrame(
            tab,
            fg_color=COLORS["surface_alt"],
            corner_radius=10,
            scrollbar_button_color=COLORS["border"],
            scrollbar_button_hover_color=COLORS["surface_hover"],
        )
        self.app.g_scroll.pack(fill="both", expand=True)

        self.app.refresh_opt_list()
        self.app.after(200, self.app.refresh_running_processes)

    def setup_supported_games_tab(self, tab):
        toolbar = ctk.CTkFrame(
            tab,
            fg_color=COLORS["surface_alt"],
            corner_radius=10,
        )
        toolbar.pack(fill="x", pady=(4, 10))

        self.supported_games_description_label = ctk.CTkLabel(
            toolbar,
            text=self.app.tr(
                "Games loaded from the active PopularGames config. "
                "The executable name is what Optimizer detects."
            ),
            font=self.app.small_font,
            text_color=COLORS["muted"],
            anchor="w",
        )
        self.supported_games_description_label.pack(
            fill="x",
            padx=12,
            pady=(10, 6),
        )

        search_row = ctk.CTkFrame(toolbar, fg_color="transparent")
        search_row.pack(fill="x", padx=12, pady=(0, 10))
        self.supported_games_search_var = ctk.StringVar()
        self.supported_games_search_entry = ctk.CTkEntry(
            search_row,
            textvariable=self.supported_games_search_var,
            placeholder_text=self.app.tr("Search supported games..."),
            height=36,
            font=self.app.default_font,
        )
        ContextMenu.add_context_menu(self.supported_games_search_entry)

        self.update_games_button = ctk.CTkButton(
            search_row,
            text=self.app.tr("UPDATE GAME LIST"),
            width=150,
            height=36,
            command=self.app.update_popular_games,
            font=self.app.bold_font,
            fg_color=COLORS["success"],
            hover_color=COLORS["success_hover"],
        )
        self.update_games_button.pack(side="right")

        self.supported_games_count_label = ctk.CTkLabel(
            search_row,
            text="",
            width=130,
            font=self.app.small_font,
            text_color=COLORS["muted"],
            anchor="e",
        )
        self.supported_games_count_label.pack(side="right", padx=(12, 0))
        self.supported_games_search_entry.pack(
            side="left",
            fill="x",
            expand=True,
        )

        self.supported_games_status_label = ctk.CTkLabel(
            toolbar,
            text="",
            font=self.app.small_font,
            text_color=COLORS["muted"],
            anchor="w",
        )
        self.supported_games_status_label.pack(
            fill="x",
            padx=12,
            pady=(0, 10),
        )

        affinity_row = ctk.CTkFrame(toolbar, fg_color="transparent")
        affinity_row.pack(fill="x", padx=12, pady=(0, 10))
        self.supported_affinity_switch = ctk.CTkSwitch(
            affinity_row, text=self.app.tr("CPU Affinity"),
            command=self._toggle_supported_affinity,
        )
        self.supported_affinity_switch.pack(side="right", padx=(8, 0))
        self.supported_game_selector = ctk.CTkOptionMenu(
            affinity_row, values=[], command=self.refresh_supported_affinity,
        )
        self.supported_game_selector.pack(side="left", fill="x", expand=True)

        self.supported_games_text = ctk.CTkTextbox(
            tab,
            fg_color=COLORS["surface_alt"],
            border_width=1,
            border_color=COLORS["border"],
            corner_radius=10,
            font=("Consolas", 13),
            wrap="none",
        )
        self.supported_games_text.pack(fill="both", expand=True)
        self.supported_games_search_var.trace_add(
            "write",
            self.refresh_supported_games,
        )
        self.refresh_supported_games()

    def refresh_supported_games(self, *_):
        games = get_popular_game_catalog(self.app.opt_config)
        query = self.supported_games_search_var.get().strip().casefold()
        visible_games = [
            (display_name, executable, policy)
            for display_name, executable, policy in games
            if not query
            or query in display_name.casefold()
            or query in executable.casefold()
            or query in policy.casefold()
        ]

        choices = {f"{title} ({exe})": exe for title, exe, _ in visible_games}
        self.supported_game_choices = choices
        selector = self.supported_game_selector
        selector.configure(values=list(choices), state="normal" if choices else "disabled")
        if selector.get() not in choices:
            selector.set(next(iter(choices), self.app.tr("No supported games found")))
        self.refresh_supported_affinity()

        self.supported_games_count_label.configure(
            text=(
                f"{len(visible_games)} / {len(games)} "
                f"{self.app.tr('supported games')}"
            )
        )
        status = get_popular_games_status(self.app.opt_config)
        source = status.get("source", "")
        if source.startswith("http"):
            source = "GitHub"
        elif source == "migrated-local-config":
            source = self.app.tr("Migrated local config")
        elif not source or source == "embedded":
            source = self.app.tr("Built-in fallback")
        fetched_at = status.get("fetched_at", "") or self.app.tr("Not available")
        version = status.get("catalog_version", "") or "-"
        self.supported_games_status_label.configure(
            text=(
                f"{self.app.tr('Source')}: {source}  •  "
                f"{self.app.tr('Catalog version')}: {version}  •  "
                f"{self.app.tr('Last updated')}: {fetched_at}"
            )
        )
        self.supported_games_text.configure(state="normal")
        self.supported_games_text.delete("1.0", "end")
        if visible_games:
            lines = [
                f"{index:>3}.  {display_name:<28} {executable:<42} {policy}"
                for index, (display_name, executable, policy) in enumerate(
                    visible_games,
                    start=1,
                )
            ]
            self.supported_games_text.insert("1.0", "\n".join(lines))
        else:
            self.supported_games_text.insert(
                "1.0",
                self.app.tr("No supported games found"),
            )
        self.supported_games_text.configure(state="disabled")

    def refresh_supported_affinity(self, *_):
        executable = self.supported_game_choices.get(self.supported_game_selector.get())
        disabled = disabled_game_affinities(self.app.opt_config)
        self.supported_affinity_switch.configure(state="normal" if executable else "disabled")
        if executable and executable.lower() not in disabled:
            self.supported_affinity_switch.select()
        else:
            self.supported_affinity_switch.deselect()

    def _toggle_supported_affinity(self):
        executable = self.supported_game_choices.get(self.supported_game_selector.get())
        if executable and self.app.logic.toggle_game_affinity(executable, self.supported_affinity_switch):
            self.app.refresh_opt_list()

    def set_game_update_busy(self, busy):
        self.update_games_button.configure(
            state="disabled" if busy else "normal",
            text=self.app.tr("UPDATING...") if busy else self.app.tr(
                "UPDATE GAME LIST"
            ),
        )

    def setup_dirs_tab(self, tab):
        toolbar = ctk.CTkFrame(tab, fg_color=COLORS["surface_alt"], corner_radius=10)
        toolbar.pack(fill="x", pady=(4, 10))
        toolbar_inner = ctk.CTkFrame(toolbar, fg_color="transparent")
        toolbar_inner.pack(fill="x", padx=12, pady=12)
        toolbar_text = ctk.CTkFrame(toolbar_inner, fg_color="transparent")
        toolbar_text.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            toolbar_text, text="Managed Directories", font=self.app.bold_font
        ).pack(anchor="w")
        ctk.CTkLabel(
            toolbar_text,
            text="Apply a preferred core group to programs launched from a folder.",
            font=self.app.small_font,
            text_color=COLORS["muted"],
        ).pack(anchor="w", pady=(2, 0))
        self.app.opt_dir_prio_menu = ctk.CTkOptionMenu(
            toolbar_inner,
            values=["P-CORE", "E-CORE"],
            width=112,
            height=36,
            font=self.app.default_font,
        )
        self.app.opt_dir_prio_menu.pack(side="left", padx=8)
        ctk.CTkButton(
            toolbar_inner,
            text="Add Managed Directory",
            width=180,
            height=36,
            command=self.app.add_opt_path,
            font=self.app.bold_font,
        ).pack(side="left")

        self.app.d_scroll = ctk.CTkScrollableFrame(
            tab,
            fg_color=COLORS["surface_alt"],
            corner_radius=10,
            scrollbar_button_color=COLORS["border"],
            scrollbar_button_hover_color=COLORS["surface_hover"],
        )
        self.app.d_scroll.pack(fill="both", expand=True)
        self.app.refresh_path_list()

    def apply_language(self):
        self.cpu_stability_frame.apply_language()
        self.refresh_preset_summary()
        self.supported_games_description_label.configure(
            text=self.app.tr(
                "Games loaded from the active PopularGames config. "
                "The executable name is what Optimizer detects."
            )
        )
        self.supported_games_search_entry.configure(
            placeholder_text=self.app.tr("Search supported games...")
        )
        self.set_game_update_busy(False)
        self.refresh_supported_games()
        for key, english_title in (
            ("games", "Programs"),
            ("supported", "Supported Games"),
            ("directories", "Directories"),
            ("stability", "CPU Stability"),
        ):
            current_title = self._opt_tab_titles[key]
            translated_title = self.app.tr(english_title)
            if translated_title != current_title:
                self.opt_tabs.rename(current_title, translated_title)
                self._opt_tab_titles[key] = translated_title

        for key, english_title in (("quick", "Quick Add"), ("manual", "Manual Entry")):
            current_title = self._add_mode_titles[key]
            translated_title = self.app.tr(english_title)
            if translated_title != current_title:
                self.add_modes.rename(current_title, translated_title)
                self._add_mode_titles[key] = translated_title
