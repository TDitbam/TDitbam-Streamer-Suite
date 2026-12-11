"""Mobile Microphone page: building the cards and widgets.

Mixed into gui.mobile_mic_frame.MobileMicFrame.
"""

import customtkinter as ctk
from core.mobile_mic import controller as ctl
from core.mobile_mic import vbcable
from core.mobile_mic.dependencies import SCRCPY_REPOSITORY_URL
from core.mobile_mic.scrcpy import (
    BITRATE_MAX_KBPS, BITRATE_MIN_KBPS, BUFFER_MAX_MS, BUFFER_MIN_MS, BUFFER_STEP_MS, PRESETS, clamp_bitrate,
)
from .context_menu import ContextMenu
from .ui_theme import COLORS, PAGE_PAD, card, page_header, section_heading
from .mobile_mic_common import MODE_LABELS, STATE_STYLE, URI_SOUND_SETTINGS, URI_VOLUME_MIXER, WRAP


class MobileMicLayoutMixin:
    # ============================================================ layout
    def _card(self, parent, title, subtitle, row, column, columnspan=1):
        frame = card(parent)
        frame.grid(row=row, column=column, columnspan=columnspan, sticky="nsew", padx=5, pady=5)
        inner = ctk.CTkFrame(frame, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=16, pady=14)
        section_heading(inner, self.app, title, subtitle)
        return inner

    def _info_grid(self, parent, rows, wrap=260):
        grid = ctk.CTkFrame(parent, fg_color="transparent")
        grid.pack(fill="x", pady=(8, 0))
        labels = {}
        for index, (key, title) in enumerate(rows):
            ctk.CTkLabel(grid, text=title, font=self.app.small_font, text_color=COLORS["muted"]).grid(
                row=index, column=0, sticky="nw", padx=(0, 10), pady=1)
            value = ctk.CTkLabel(grid, text="—", font=self.app.default_font, anchor="w", justify="left", wraplength=wrap)
            value.grid(row=index, column=1, sticky="w", pady=1)
            labels[key] = value
        return labels

    def _button(self, parent, text, command, style="neutral", height=34):
        palette = {
            "primary": (COLORS["accent"], COLORS["accent_hover"]),
            "success": (COLORS["success"], COLORS["success_hover"]),
            "danger": (COLORS["danger"], COLORS["danger_hover"]),
            "neutral": (COLORS["surface_hover"], COLORS["border"]),
        }
        fg, hover = palette[style]
        return ctk.CTkButton(parent, text=text, command=command, height=height, fg_color=fg, hover_color=hover,
                             font=self.app.bold_font)

    def _button_grid(self, parent, specs, columns=2, pady=(8, 0)):
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="x", pady=pady)
        frame.grid_columnconfigure(tuple(range(columns)), weight=1, uniform=str(id(frame)))
        buttons = []
        for index, (text, command, style) in enumerate(specs):
            button = self._button(frame, text, command, style)
            button.grid(row=index // columns, column=index % columns, sticky="ew", padx=3, pady=3)
            buttons.append(button)
        return buttons

    def _entry(self, parent, placeholder, on_commit=None):
        entry = ctk.CTkEntry(parent, height=32, placeholder_text=placeholder, font=self.app.default_font)
        ContextMenu.add_context_menu(entry)
        if on_commit:
            entry.bind("<Return>", lambda _e: on_commit())
            entry.bind("<FocusOut>", lambda _e: on_commit())
        return entry

    def _labeled_entries(self, parent, specs):
        fields = ctk.CTkFrame(parent, fg_color="transparent")
        fields.pack(fill="x", pady=(8, 0))
        fields.grid_columnconfigure((0, 1), weight=1)
        entries = []
        for index, (text, placeholder, on_commit) in enumerate(specs):
            row, column = (index // 2) * 2, index % 2
            ctk.CTkLabel(fields, text=text, font=self.app.small_font, text_color=COLORS["muted"]).grid(
                row=row, column=column, sticky="w", padx=4, pady=(4, 2))
            entry = self._entry(fields, placeholder, on_commit)
            entry.grid(row=row + 1, column=column, sticky="ew", padx=4)
            entries.append(entry)
        return entries

    def _note(self, parent, text, **kwargs):
        label = ctk.CTkLabel(parent, text=text, font=self.app.small_font, text_color=COLORS["muted"],
                             justify="left", wraplength=WRAP, anchor="w")
        label.pack(anchor="w", fill="x", pady=kwargs.get("pady", (8, 0)))
        return label

    def _checkbox_grid(self, parent, specs):
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="x", pady=(8, 0))
        frame.grid_columnconfigure((0, 1), weight=1)
        for index, (text, variable, command) in enumerate(specs):
            ctk.CTkCheckBox(frame, text=text, variable=variable, command=command, font=self.app.default_font,
                            checkbox_width=20, checkbox_height=20).grid(
                row=index // 2, column=index % 2, sticky="w", padx=4, pady=3)
        return frame

    def setup_ui(self):
        header = page_header(
            self, self.app, "Mobile Microphone",
            "Use an Android phone as a microphone over USB or Wi-Fi with scrcpy. Audio only — no screen or camera.",
        )
        self.state_badge = ctk.CTkLabel(
            header, text=self.app.tr(ctl.DISCONNECTED), width=150, height=30, corner_radius=15,
            fg_color=STATE_STYLE[ctl.DISCONNECTED][0], text_color=STATE_STYLE[ctl.DISCONNECTED][1],
            font=self.app.bold_font,
        )
        self.state_badge.place(relx=1.0, rely=0.15, anchor="ne")

        scroll = ctk.CTkScrollableFrame(
            self, fg_color="transparent",
            scrollbar_button_color=COLORS["surface_alt"], scrollbar_button_hover_color=COLORS["surface_hover"],
        )
        scroll.pack(fill="both", expand=True, padx=PAGE_PAD - 5, pady=(0, 16))
        scroll.grid_columnconfigure((0, 1), weight=1, uniform="mic")
        self.scroll = scroll

        left = ctk.CTkFrame(scroll, fg_color="transparent")
        right = ctk.CTkFrame(scroll, fg_color="transparent")
        left.grid(row=0, column=0, sticky="new")
        right.grid(row=0, column=1, sticky="new")
        left.grid_columnconfigure(0, weight=1)
        right.grid_columnconfigure(0, weight=1)

        self._build_device_info(left, 0)
        self._build_connection(left, 1)
        self._build_tcpip(left, 2)
        self._build_pairing(left, 3)
        self._build_camera(left, 4)
        self._build_control(right, 0)
        self._build_audio(right, 1)
        self._build_vbcable(right, 2)
        self._build_output(right, 3)
        self._build_status(right, 4)
        self._build_dependencies(right, 5)
        self._build_log(scroll)

    # ---------------------------------------------------- left column
    def _build_device_info(self, parent, row):
        inner = self._card(parent, "Device Information", "Values are read from the phone over ADB.", row, 0)
        device_row = ctk.CTkFrame(inner, fg_color="transparent")
        device_row.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(device_row, text="Device", font=self.app.small_font, text_color=COLORS["muted"]).pack(side="left")
        self.device_menu = ctk.CTkOptionMenu(device_row, values=[self.app.tr("No devices")],
                                             command=self._on_device_selected, height=32,
                                             font=self.app.default_font, dynamic_resizing=False)
        self.device_menu.pack(side="left", fill="x", expand=True, padx=(10, 0))
        self.info = self._info_grid(inner, (
            ("name", "Device Name"), ("manufacturer", "Device Manufacturer"), ("model", "Device Model"),
            ("android", "Android Version"), ("serial", "Device Serial"), ("ip", "IP Address"),
            ("port", "ADB Port"), ("connection", "Connection Type"), ("status", "Connection Status"),
            ("authorization", "Authorization Status"), ("adb_version", "ADB Version"),
            ("scrcpy_version", "scrcpy Version"),
        ))

    def _build_connection(self, parent, row):
        inner = self._card(parent, "Connection Mode",
                           "Legacy ADB TCP/IP and Wireless debugging are separate: they use different ports and steps.",
                           row, 0)
        self.mode_menu = ctk.CTkOptionMenu(inner, values=[self.app.tr(label) for _v, label in MODE_LABELS],
                                           command=self._on_mode_changed, height=34, font=self.app.default_font,
                                           dynamic_resizing=False)
        self.mode_menu.pack(fill="x", pady=(10, 0))
        self.mode_hint = self._note(inner, "")

        self.btn_usb_to_wifi = self._button(inner, "USB to Wi-Fi (Automatic)", self._usb_to_wifi, "success", height=42)
        self.btn_usb_to_wifi.pack(fill="x", pady=(10, 0))
        progress_row = ctk.CTkFrame(inner, fg_color="transparent")
        progress_row.pack(fill="x", pady=(6, 0))
        self.progress = ctk.CTkProgressBar(progress_row, height=10, progress_color=COLORS["accent"])
        self.progress.pack(side="left", fill="x", expand=True)
        self.progress.set(0)
        self.btn_cancel = self._button(progress_row, "Cancel", self.controller.cancel_operation, "danger", height=28)
        self.btn_cancel.configure(width=90)
        self.btn_cancel.pack(side="left", padx=(8, 0))
        self.progress_label = self._note(inner, "", pady=(4, 0))

        ctk.CTkLabel(inner, text="ADB", font=self.app.bold_font).pack(anchor="w", pady=(10, 0))
        (self.btn_refresh, self.btn_server, self.btn_connect_usb, self.btn_disconnect,
         self.btn_reconnect, _detect) = self._button_grid(inner, (
            ("Refresh Devices", self.controller.refresh_devices, "neutral"),
            ("Start ADB Server", self.controller.start_adb_server, "neutral"),
            ("Connect USB", self.controller.connect_usb, "primary"),
            ("Disconnect", self.controller.disconnect, "danger"),
            ("Reconnect", self.controller.reconnect, "neutral"),
            ("Detect Device IP", self.controller.detect_ip, "neutral"),
        ), pady=(4, 0))
        ctk.CTkLabel(inner, text="Legacy ADB TCP/IP", font=self.app.bold_font).pack(anchor="w", pady=(10, 0))
        self.btn_enable_tcpip, self.btn_disable_tcpip = self._button_grid(inner, (
            ("Enable ADB TCP/IP", self._enable_tcpip, "primary"),
            ("Disable ADB TCP/IP", self.controller.disable_tcpip, "neutral"),
        ), pady=(4, 0))
        ctk.CTkLabel(inner, text="On the phone", font=self.app.bold_font).pack(anchor="w", pady=(10, 0))
        self._button_grid(inner, (
            ("Open Android Developer Options", lambda: self.controller.open_android_settings("developer"), "neutral"),
            ("Open Android Wireless Debugging Settings",
             lambda: self.controller.open_android_settings("wireless_debugging"), "neutral"),
        ), columns=1, pady=(4, 0))
        self._note(inner, "Disconnect only drops this PC's link. The phone keeps listening on its TCP/IP port "
                          "until you press Disable ADB TCP/IP or restart the phone.")

    def _build_tcpip(self, parent, row):
        inner = self._card(parent, "TCP/IP Configuration", "Used by USB to Wi-Fi and Enable ADB TCP/IP.", row, 0)
        self.entry_ip, self.entry_tcpip_port, self.entry_timeout = self._labeled_entries(inner, (
            ("Device IP Address", "detected automatically", self._commit_tcpip_fields),
            ("TCP/IP Port", "5555", self._commit_tcpip_fields),
            ("Connection Timeout (s)", "10", self._commit_tcpip_fields),
        ))
        self.var_auto_detect_ip = ctk.BooleanVar()
        self.var_remember_ip = ctk.BooleanVar()
        self.var_auto_connect_tcpip = ctk.BooleanVar()
        self.var_auto_start = ctk.BooleanVar()
        self._checkbox_grid(inner, (
            ("Auto Detect IP Address", self.var_auto_detect_ip, self._on_toggle),
            ("Remember Last IP Address", self.var_remember_ip, self._on_toggle),
            ("Auto Connect After Enable TCP/IP", self.var_auto_connect_tcpip, self._on_toggle),
            ("Auto Start Microphone After Connect", self.var_auto_start, self._on_toggle),
        ))
        self._note(inner, "Security: legacy ADB TCP/IP accepts connections from your local network without pairing. "
                          "Use it only on a private, trusted Wi-Fi. Streamer Suite never opens router ports.")

    def _build_pairing(self, parent, row):
        inner = self._card(parent, "Wireless Debugging (Pairing)",
                           "Android 11+: Settings > Developer options > Wireless debugging > Pair device with pairing code.",
                           row, 0)
        self.entry_pair_ip, self.entry_pair_conn_port, self.entry_pair_port, self.entry_pair_code = \
            self._labeled_entries(inner, (
                ("Device IP Address", "192.168.1.20", None),
                ("Connection Port", "from Wireless debugging", None),
                ("Pairing Port", "from the pairing dialog", None),
                ("Pairing Code", "6 digits (not saved)", None),
            ))
        self.btn_pair, self.btn_connect_wireless = self._button_grid(inner, (
            ("Pair Wireless Device", self._pair, "primary"),
            ("Connect Wireless", self._connect_wireless, "primary"),
        ))
        self._note(inner, "The pairing port and the connection port are different numbers and both change; "
                          "5555 is not used here. After a phone restart the new port is found with mDNS.")

    # --------------------------------------------------- right column
    def _build_control(self, parent, row):
        inner = self._card(parent, "Microphone Control Panel", "Start the microphone without typing any command.", row, 0)
        self.btn_start, self.btn_stop, self.btn_restart, _copy, _reset = self._button_grid(inner, (
            ("Start Microphone", self.controller.start_mic, "success"),
            ("Stop Microphone", self.controller.stop_mic, "danger"),
            ("Restart Microphone", self.controller.restart_mic, "primary"),
            ("Copy Generated Command", self.copy_command, "neutral"),
            ("Reset Settings", self.reset_settings, "neutral"),
        ), pady=(10, 0))
        level_row = ctk.CTkFrame(inner, fg_color="transparent")
        level_row.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(level_row, text="Audio Level (CABLE Input)", font=self.app.small_font,
                     text_color=COLORS["muted"]).pack(side="left")
        self.level_value = ctk.CTkLabel(level_row, text="—", font=self.app.small_font, text_color=COLORS["muted"])
        self.level_value.pack(side="right")
        self.level_bar = ctk.CTkProgressBar(inner, height=12, progress_color=COLORS["success"])
        self.level_bar.pack(fill="x", pady=(4, 0))
        self.level_bar.set(0)
        self.btn_test = self._button(inner, "Test Microphone", self.test_microphone, "primary")
        self.btn_test.pack(fill="x", pady=(8, 0))
        self.command_label = ctk.CTkLabel(inner, text="", font=ctk.CTkFont(family="Consolas", size=11),
                                          text_color=COLORS["muted"], justify="left", wraplength=WRAP, anchor="w")
        self.command_label.pack(fill="x", pady=(8, 0))
        self.var_auto_detect = ctk.BooleanVar()
        self.var_auto_connect = ctk.BooleanVar()
        self.var_auto_reconnect = ctk.BooleanVar()
        self.var_remember = ctk.BooleanVar()
        self._checkbox_grid(inner, (
            ("Auto Detect Device", self.var_auto_detect, self._on_toggle),
            ("Auto Connect", self.var_auto_connect, self._on_toggle),
            ("Auto Reconnect", self.var_auto_reconnect, self._on_toggle),
            ("Auto Start Microphone", self.var_auto_start, self._on_toggle),
            ("Auto Connect After Enable TCP/IP", self.var_auto_connect_tcpip, self._on_toggle),
            ("Remember Last Device", self.var_remember, self._on_toggle),
            ("Remember Last IP Address", self.var_remember_ip, self._on_toggle),
            ("Start Minimized", self.app.start_minimized, self.app.save_app_settings),
            ("Minimize to System Tray", self.app.minimize_to_tray, self.app.save_app_settings),
            ("Launch with Windows", self.app.run_on_startup, self.app.save_app_settings),
        ))
        ctk.CTkLabel(inner, text="USB first, Wi-Fi backup", font=self.app.bold_font).pack(anchor="w", pady=(10, 0))
        self.var_failover = ctk.BooleanVar()
        self.var_voice = ctk.BooleanVar()
        self._checkbox_grid(inner, (
            ("Wi-Fi backup when USB is unplugged", self.var_failover, self._on_failover_toggled),
            ("Voice alerts (gTTS)", self.var_voice, self._on_toggle),
        ))
        usb_row = ctk.CTkFrame(inner, fg_color="transparent")
        usb_row.pack(fill="x", pady=(6, 0))
        ctk.CTkLabel(usb_row, text="USB Audio Buffer (ms)", font=self.app.default_font).pack(side="left")
        self.entry_usb_buffer = ctk.CTkEntry(usb_row, width=70, height=30, font=self.app.default_font, justify="center")
        self.entry_usb_buffer.pack(side="right")
        self.entry_usb_buffer.bind("<Return>", lambda _e: self._commit_usb_buffer())
        self.entry_usb_buffer.bind("<FocusOut>", lambda _e: self._commit_usb_buffer())
        self._note(inner, "USB is always used first. With Wi-Fi backup on, the phone stays reachable over Wi-Fi "
                          "(ADB TCP/IP is turned on over USB while the phone is idle): when the cable is pulled the "
                          "microphone, Screen Share and Phone Webcam move to Wi-Fi at once, and back to USB when it "
                          "returns. USB uses its own small audio buffer; Wi-Fi uses the Audio Buffer above.")
        limit_row = ctk.CTkFrame(inner, fg_color="transparent")
        limit_row.pack(fill="x", pady=(8, 0))
        ctk.CTkLabel(limit_row, text="Max Reconnect Attempts (0 = no limit)", font=self.app.default_font).pack(side="left")
        self.entry_reconnect_limit = ctk.CTkEntry(limit_row, width=70, height=30, font=self.app.default_font,
                                                  justify="center")
        self.entry_reconnect_limit.pack(side="right")
        self.entry_reconnect_limit.bind("<Return>", lambda _e: self._commit_reconnect_limit())
        self.entry_reconnect_limit.bind("<FocusOut>", lambda _e: self._commit_reconnect_limit())
        self._note(inner, "Start Minimized, Minimize to System Tray and Launch with Windows are shared with App Settings.")

    def _build_audio(self, parent, row):
        inner = self._card(parent, "Audio Settings", "Options are checked against the installed scrcpy.", row, 0)
        grid = ctk.CTkFrame(inner, fg_color="transparent")
        grid.pack(fill="x", pady=(10, 0))
        grid.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(grid, text="Audio Source", font=self.app.default_font).grid(row=0, column=0, sticky="w", pady=4)
        self.source_menu = ctk.CTkOptionMenu(grid, values=["—"], command=self._on_audio_changed, height=32,
                                             font=self.app.default_font, dynamic_resizing=False)
        self.source_menu.grid(row=0, column=1, sticky="ew", padx=(12, 0), pady=4)
        ctk.CTkLabel(grid, text="Audio Codec", font=self.app.default_font).grid(row=1, column=0, sticky="w", pady=4)
        self.codec_menu = ctk.CTkOptionMenu(grid, values=["—"], command=self._on_audio_changed, height=32,
                                            font=self.app.default_font, dynamic_resizing=False)
        self.codec_menu.grid(row=1, column=1, sticky="ew", padx=(12, 0), pady=4)

        buffer_row = ctk.CTkFrame(inner, fg_color="transparent")
        buffer_row.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(buffer_row, text="Audio Buffer (ms)", font=self.app.default_font).pack(side="left")
        self.entry_buffer = ctk.CTkEntry(buffer_row, width=70, height=30, font=self.app.default_font, justify="center")
        self.entry_buffer.pack(side="right")
        self.entry_buffer.bind("<Return>", lambda _e: self._on_buffer_entry())
        self.entry_buffer.bind("<FocusOut>", lambda _e: self._on_buffer_entry())
        self.buffer_slider = ctk.CTkSlider(inner, from_=BUFFER_MIN_MS, to=BUFFER_MAX_MS,
                                           number_of_steps=(BUFFER_MAX_MS - BUFFER_MIN_MS) // BUFFER_STEP_MS,
                                           command=self._on_buffer_moved)
        self.buffer_slider.pack(fill="x", pady=(6, 2))
        self.buffer_slider.bind("<ButtonRelease-1>", lambda _e: self._on_audio_changed())

        presets = ctk.CTkFrame(inner, fg_color="transparent")
        presets.pack(fill="x", pady=(6, 0))
        presets.grid_columnconfigure((0, 1, 2), weight=1, uniform="mic_presets")
        for index, (label, value) in enumerate(PRESETS):
            ctk.CTkButton(presets, text=f"{label}\n{value} ms", height=42, fg_color=COLORS["surface_alt"],
                          hover_color=COLORS["surface_hover"], border_width=1, border_color=COLORS["border"],
                          font=self.app.small_font, command=lambda v=value: self._apply_preset(v)).grid(
                row=index // 3, column=index % 3, sticky="ew", padx=2, pady=2)
        self._note(inner, "Presets are starting points to experiment with, not a stability guarantee. The buffer is a "
                          "setting, not a measured delay. A larger buffer keeps audio continuous on busy Wi-Fi.")

        ctk.CTkLabel(inner, text="Advanced Audio Settings", font=self.app.bold_font).pack(anchor="w", pady=(10, 0))
        advanced = ctk.CTkFrame(inner, fg_color="transparent")
        advanced.pack(fill="x", pady=(4, 0))
        advanced.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(advanced, text="Audio Output Buffer (ms)", font=self.app.default_font).grid(row=0, column=0, sticky="w", pady=3)
        self.entry_output_buffer = ctk.CTkEntry(advanced, width=70, height=30, font=self.app.default_font, justify="center")
        self.entry_output_buffer.grid(row=0, column=1, sticky="e", pady=3)
        self.entry_output_buffer.bind("<Return>", lambda _e: self._on_audio_changed())
        self.entry_output_buffer.bind("<FocusOut>", lambda _e: self._on_audio_changed())
        self.bitrate_row = ctk.CTkFrame(advanced, fg_color="transparent")
        self.bitrate_row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=3)
        ctk.CTkLabel(self.bitrate_row, text="Audio Bitrate", font=self.app.default_font).pack(side="left")
        self.bitrate_value = ctk.CTkLabel(self.bitrate_row, text="128 kbps", font=self.app.bold_font)
        self.bitrate_value.pack(side="right")
        self.bitrate_slider = ctk.CTkSlider(advanced, from_=BITRATE_MIN_KBPS, to=BITRATE_MAX_KBPS,
                                            number_of_steps=(BITRATE_MAX_KBPS - BITRATE_MIN_KBPS) // 16,
                                            command=lambda v: self.bitrate_value.configure(text=f"{clamp_bitrate(v)} kbps"))
        self.bitrate_slider.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        self.bitrate_slider.bind("<ButtonRelease-1>", lambda _e: self._on_audio_changed())
        self.var_require_audio = ctk.BooleanVar()
        ctk.CTkCheckBox(advanced, text="Require Audio", variable=self.var_require_audio, command=self._on_audio_changed,
                        font=self.app.default_font, checkbox_width=20, checkbox_height=20).grid(
            row=3, column=0, sticky="w", pady=3)
        self._button(advanced, "Reset Audio Settings", self.reset_audio).grid(row=3, column=1, sticky="e", pady=3)
        self._note(inner, "Require Audio makes scrcpy stop with an error when audio cannot start, so failures are "
                          "visible. Bitrate applies to Opus and AAC only.")

    def _build_camera(self, parent, row):
        inner = self._card(parent, "Phone Webcam",
                           "Use the phone camera as a webcam through scrcpy and OBS Virtual Camera.", row, 0)
        grid = ctk.CTkFrame(inner, fg_color="transparent")
        grid.pack(fill="x", pady=(10, 0))
        grid.grid_columnconfigure(1, weight=1)
        menus = {}
        for index, (key, title) in enumerate((("camera", "Camera"), ("size", "Resolution"),
                                              ("aspect", "Aspect Ratio"), ("fps", "Frame Rate"))):
            ctk.CTkLabel(grid, text=title, font=self.app.default_font).grid(row=index, column=0, sticky="w", pady=4)
            menu = ctk.CTkOptionMenu(grid, values=["—"], command=lambda _v: self._on_camera_changed(), height=32,
                                     font=self.app.default_font, dynamic_resizing=False)
            menu.grid(row=index, column=1, sticky="ew", padx=(12, 0), pady=4)
            menus[key] = menu
        self.camera_menu, self.camera_size_menu = menus["camera"], menus["size"]
        self.camera_aspect_menu, self.camera_fps_menu = menus["aspect"], menus["fps"]
        self.btn_camera_start, self.btn_camera_stop, self.btn_camera_list, _obs = self._button_grid(inner, (
            ("Start Camera", self.start_camera, "success"),
            ("Stop Camera", self.stop_camera, "danger"),
            ("Refresh Cameras", self.refresh_cameras, "neutral"),
            ("Open OBS + Virtual Camera", self.open_obs, "primary"),
        ), pady=(10, 0))
        self.camera_info = self._info_grid(inner, (("state", "Camera Status"), ("obs", "OBS Virtual Camera")), wrap=280)
        self._note(inner,
                   "1. Connect the phone, then press Start Camera (a window titled \"TDitbam Phone Camera\" opens)\n"
                   "2. Press Open OBS + Virtual Camera\n"
                   "3. In OBS add Sources > Window Capture > [scrcpy.exe]: TDitbam Phone Camera\n"
                   "4. In Discord, Zoom or Meet choose \"OBS Virtual Camera\" as the camera")
        self._note(inner, "Keep the camera window open (it may be behind other windows, but not minimized). "
                          "Camera mirroring needs Android 12 or newer. The microphone keeps running separately. "
                          "OBS is only needed when other apps must see the phone as a webcam.")

    def _build_vbcable(self, parent, row):
        inner = self._card(parent, "VB-CABLE Virtual Audio Driver",
                           "Turns scrcpy's playback into a microphone that OBS and Discord can select.", row, 0)
        self.vb = self._info_grid(inner, (
            ("state", "VB-CABLE Status"), ("playback", "CABLE Input (Playback)"),
            ("recording", "CABLE Output (Recording)"), ("driver", "Driver"),
        ), wrap=280)
        self.btn_install_vb, _refresh_vb = self._button_grid(inner, (
            ("Install VB-CABLE", self.install_vbcable, "success"),
            ("Refresh", self.refresh_vbcable, "neutral"),
        ))
        self.vb_progress = self._note(inner, "", pady=(4, 0))
        self._button_grid(inner, (
            ("VB-CABLE Website", lambda: self._open_url(vbcable.WEBSITE), "neutral"),
            ("Support VB-Audio", lambda: self._open_url(vbcable.DONATE_URL), "neutral"),
        ), pady=(4, 0))
        self._note(inner, "VB-CABLE Virtual Audio Driver — developed by VB-Audio Software (www.vb-cable.com). "
                          "License: Donationware. VB-CABLE is a donationware, all participations are welcome. "
                          "It is not part of TDitbam Streamer Suite and is not removed when Streamer Suite is "
                          "uninstalled. Installing it needs administrator permission and Windows asks you to "
                          "trust the VB-Audio driver; Windows may need a restart afterwards.")

    def _build_output(self, parent, row):
        inner = self._card(parent, "Windows Audio Output", "scrcpy plays the phone's microphone on a Windows output device.", row, 0)
        self.btn_route = self._button(inner, "Send scrcpy Audio to CABLE Input", self.route_to_cable, "success", height=42)
        self.btn_route.pack(fill="x", pady=(10, 0))
        self._note(inner, "Sets scrcpy's own output device the same way the Windows Volume Mixer does. The default "
                          "device and other apps are not changed. The microphone must be running. If no virtual "
                          "cable is installed, the VB-CABLE download page opens.", pady=(4, 0))
        self._button_grid(inner, (
            ("Open Windows Volume Mixer", lambda: self._open_uri(URI_VOLUME_MIXER), "primary"),
            ("Open Sound Settings", lambda: self._open_uri(URI_SOUND_SETTINGS), "neutral"),
            ("Open Recording Devices", self.open_recording_devices, "neutral"),
            ("Refresh Audio Devices", lambda: (self.refresh_audio_outputs(), self.refresh_vbcable()), "neutral"),
        ), pady=(10, 0))
        self.cable_hint = ctk.CTkLabel(inner, text="", font=self.app.small_font, justify="left", wraplength=WRAP, anchor="w")
        self.cable_hint.pack(anchor="w", fill="x", pady=(8, 4))
        self.output_box = ctk.CTkTextbox(inner, height=110, fg_color=COLORS["input"], border_width=1,
                                         border_color=COLORS["border"], corner_radius=10,
                                         font=ctk.CTkFont(family="Consolas", size=12))
        self.output_box.pack(fill="x")
        self._note(inner,
                   "1. Start Mobile Microphone\n2. Press Send scrcpy Audio to CABLE Input\n"
                   "   (or set scrcpy's Output device to CABLE Input in the Volume Mixer)\n"
                   "3. Choose CABLE Output as the microphone in OBS or Discord")
        self._note(inner, "Pipeline: Android mic → USB / Wi-Fi ADB → scrcpy → Windows audio routing → "
                          "CABLE Input → CABLE Output → OBS / Discord. Streamer Suite does not change your default "
                          "device or install drivers.")

    def _build_status(self, parent, row):
        inner = self._card(parent, "Status Monitoring", "Only values that are actually measured are shown.", row, 0)
        self.status = self._info_grid(inner, (
            ("adb", "ADB Server Status"), ("authorization", "Device Authorization"),
            ("usb", "USB Connection Status"), ("wireless", "Wireless Connection Status"),
            ("tcpip", "TCP/IP Activation Status"), ("standby", "Wi-Fi Backup"), ("ip", "Device IP Address"), ("port", "Connection Port"),
            ("scrcpy", "scrcpy Process Status"), ("output", "scrcpy Output Device"), ("signal", "Audio Signal"),
            ("vbcable", "VB-CABLE Status"), ("cable_in", "Audio Output Device"), ("cable_out", "Audio Input Device"),
            ("source", "Audio Source"),
            ("codec", "Audio Codec"), ("buffer", "Configured Audio Buffer"), ("duration", "Connected Duration"),
            ("reconnects", "Reconnection Count"), ("cpu", "Process CPU Usage"), ("ram", "Process RAM Usage"),
            ("error", "Last Error"),
        ), wrap=250)

    def _build_dependencies(self, parent, row):
        inner = self._card(parent, "Dependencies", "adb and scrcpy are used from this PC; nothing else is installed.", row, 0)
        self.deps = self._info_grid(inner, (("adb", "adb.exe"), ("scrcpy", "scrcpy.exe"), ("files", "scrcpy files")), wrap=280)
        self._button_grid(inner, (
            ("Choose adb.exe", lambda: self._browse("adb"), "neutral"),
            ("Choose scrcpy.exe", lambda: self._browse("scrcpy"), "neutral"),
            ("Download scrcpy (GitHub)", self.download_scrcpy, "primary"),
            ("Check Again", self.controller.detect_dependencies, "neutral"),
        ))
        self.btn_download = None
        self.download_label = self._note(inner, "")
        self._note(inner, f"Official source: {SCRCPY_REPOSITORY_URL} — the Windows package includes adb and "
                          "scrcpy-server. ADB docs: https://developer.android.com/tools/adb", pady=(2, 0))

    def _build_log(self, parent):
        frame = card(parent)
        frame.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=5, pady=5)
        header = ctk.CTkFrame(frame, fg_color="transparent")
        header.pack(fill="x", padx=14, pady=(10, 6))
        ctk.CTkLabel(header, text="Error Log", font=self.app.bold_font).pack(side="left")
        ctk.CTkButton(header, text="Clear", width=70, height=28, fg_color="transparent", border_width=1,
                      border_color=COLORS["border"], hover_color=COLORS["surface_hover"], font=self.app.default_font,
                      command=self._clear_log).pack(side="right")
        self.log_box = ctk.CTkTextbox(frame, height=180, fg_color=COLORS["input"], border_width=1,
                                      border_color=COLORS["border"], corner_radius=10,
                                      font=ctk.CTkFont(family="Consolas", size=12))
        self.log_box.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.log_box.configure(state="disabled")
        ContextMenu.add_context_menu(self.log_box)
