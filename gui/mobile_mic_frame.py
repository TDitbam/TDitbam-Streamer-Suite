"""Mobile Microphone page: Android phone -> scrcpy (audio only) -> Windows.

The page only reads the controller's snapshot and enqueues commands, so no
adb/scrcpy call ever runs on Tk's main thread.
"""

import os
import subprocess
import webbrowser
import threading
import time
from dataclasses import replace
from tkinter import TclError, filedialog, messagebox

import customtkinter as ctk

from core.app_logger import get_app_dir
from core.mobile_mic import audio_devices
from core.mobile_mic import controller as ctl
from core.mobile_mic import camera as phone_camera
from core.mobile_mic import vbcable
from core.mobile_mic.meter import AudioMeter, to_dbfs
from core.mobile_mic.adb import valid_host, valid_port
from core.mobile_mic.follow import PhoneProcessFollower
from core.mobile_mic.dependencies import SCRCPY_REPOSITORY_URL, DependencyError, download_scrcpy, fetch_latest_asset
from core.mobile_mic.process_utils import CREATE_NO_WINDOW
from core.mobile_mic.scrcpy import (
    AUDIO_CODECS, AUDIO_SOURCES, BITRATE_CODECS, BITRATE_MAX_KBPS, BITRATE_MIN_KBPS, BUFFER_MAX_MS, BUFFER_MIN_MS,
    BUFFER_STEP_MS, OUTPUT_BUFFER_MAX_MS, OUTPUT_BUFFER_MIN_MS, PRESETS, clamp_bitrate, clamp_buffer,
    clamp_output_buffer,
)
from core.mobile_mic.settings import DEFAULTS, TIMEOUT_MAX_S, TIMEOUT_MIN_S

from .context_menu import ContextMenu
from .ui_theme import COLORS, PAGE_PAD, card, page_header, section_heading

MODE_LABELS = (
    ("auto", "Auto Detect"),
    ("usb", "USB ADB"),
    ("usb_tcpip", "USB to Wireless TCP/IP"),
    ("pairing", "Wireless Debugging (Pairing)"),
    ("manual", "Manual IP Connection"),
)
BLUE = ("#153C5C", "#6CB6FF")
AMBER = ("#4A3A16", "#F2C66D")
STATE_STYLE = {
    ctl.DISCONNECTED: ("#2A2F3A", COLORS["muted"]),
    ctl.DETECTING: BLUE, ctl.DETECTING_IP: BLUE, ctl.ENABLING_TCPIP: BLUE, ctl.CONNECTING_WIRELESS: BLUE,
    ctl.USB_CONNECTED: BLUE, ctl.WIRELESS_CONNECTED: BLUE,
    ctl.WAITING_AUTH: AMBER, ctl.STARTING: AMBER, ctl.RECONNECTING: AMBER, ctl.USB_SETUP_REQUIRED: AMBER,
    ctl.STREAMING: ("#24452F", "#6BD58C"),
    ctl.ERROR: ("#542B2B", "#FF7B72"),
}
URI_VOLUME_MIXER = "ms-settings:apps-volume"
URI_SOUND_SETTINGS = "ms-settings:sound"
VB_CABLE_URL = "https://vb-audio.com/Cable/"
WRAP = 430


def _format_duration(seconds):
    if seconds is None:
        return "—"
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def _format_bytes(value):
    return "—" if value is None else f"{value / (1024 * 1024):.1f} MB"


class MobileMicFrame(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.controller = app.mobile_mic
        self._seen_version = -1
        self._log_seq = 0
        self._last_tick_full = 0.0
        self._after_id = None
        self._source_values = ()
        self._codec_values = ()
        self._device_choices = {}
        self._downloading = False
        self._cable_out = None
        self._cable_status = None
        self._vb_busy = False
        self._testing = False
        self._meter = AudioMeter()
        self._cameras = []
        self._camera_choices = {}
        self._camera = phone_camera.PhoneCamera(self.controller.log,
                                                on_change=lambda: self.app.call_in_ui(self._render_camera))
        voice = getattr(app, "mobile_voice", None)
        self._camera_follow = PhoneProcessFollower(
            self._camera, lambda: (self.controller.snapshot().get("device") or {}).get("serial"),
            self._start_camera_on, voice.say if voice else (lambda key: None),
            ("camera_started", "camera_stopped", "camera_error"), log=self.controller.log)
        self.setup_ui()
        self._load_settings_into_widgets()
        self.refresh_audio_outputs()
        self.refresh_vbcable()
        self._render_camera()
        self._schedule_tick(100)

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

    # ========================================================= settings
    def _load_settings_into_widgets(self):
        s = self.controller.settings
        self.mode_menu.set(self.app.tr(dict(MODE_LABELS)[s.connection_mode]))
        self._update_mode_hint(s.connection_mode)
        self.buffer_slider.set(s.audio_buffer)
        self._set_entry(self.entry_buffer, str(s.audio_buffer))
        self._set_entry(self.entry_output_buffer, str(s.audio_output_buffer))
        self.bitrate_slider.set(s.audio_bitrate)
        self.bitrate_value.configure(text=f"{s.audio_bitrate} kbps")
        self.var_require_audio.set(s.require_audio)
        for var, value in ((self.var_auto_detect, s.auto_detect), (self.var_auto_connect, s.auto_connect),
                           (self.var_auto_reconnect, s.auto_reconnect), (self.var_auto_start, s.auto_start),
                           (self.var_auto_connect_tcpip, s.auto_connect_after_tcpip), (self.var_remember, s.remember_device),
                           (self.var_remember_ip, s.remember_ip), (self.var_auto_detect_ip, s.auto_detect_ip)):
            var.set(value)
        self._set_entry(self.entry_ip, s.last_device_ip)
        self._set_entry(self.entry_tcpip_port, str(s.tcpip_port))
        self._set_entry(self.entry_timeout, str(s.connection_timeout))
        self._set_entry(self.entry_reconnect_limit, str(s.reconnect_max_attempts))
        self.var_failover.set(s.wifi_failover)
        self.var_voice.set(s.voice_alerts)
        self._set_entry(self.entry_usb_buffer, str(s.usb_audio_buffer))
        self._fill_camera_menus()
        self._set_entry(self.entry_pair_ip, s.last_device_ip)
        if s.connection_mode == "pairing":
            self._set_entry(self.entry_pair_conn_port, s.last_connection_port)
        self._refresh_option_lists(force=True)
        self._update_bitrate_visibility(s.audio_codec)

    @staticmethod
    def _set_entry(entry, value):
        entry.delete(0, "end")
        if value:
            entry.insert(0, value)

    def _commit(self, settings):
        settings = settings.normalized()
        self.controller.update_settings(settings)
        self.app.save_mobile_mic_settings(settings)

    def _on_mode_changed(self, label):
        mode = next((value for value, text in MODE_LABELS if self.app.tr(text) == label), "auto")
        self._update_mode_hint(mode)
        self._commit(replace(self.controller.settings, connection_mode=mode))

    def _update_mode_hint(self, mode):
        hints = {
            "auto": "Uses a USB phone when one is plugged in, otherwise the remembered Wi-Fi phone.",
            "usb": "Keep the phone plugged in with USB debugging on.",
            "usb_tcpip": "Plug in USB once and press USB to Wi-Fi (Automatic). A plugged-in USB cable is always used first; Wi-Fi is the fallback. Phones turn TCP/IP off after a restart.",
            "pairing": "Pair once with the 6-digit code; more secure than legacy TCP/IP.",
            "manual": "Connect to an IP and port you enter (the phone must already listen on it).",
        }
        self.mode_hint.configure(text=self.app.tr(hints.get(mode, "")))

    def _commit_tcpip_fields(self):
        current = self.controller.settings
        ip = self.entry_ip.get().strip()
        port_text = self.entry_tcpip_port.get().strip() or "5555"
        timeout_text = self.entry_timeout.get().strip() or "10"
        problems = []
        if ip and not valid_host(ip):
            problems.append(self.app.tr("Device IP Address is not valid."))
        if not port_text.isdigit() or not 1024 <= int(port_text) <= 65535:
            problems.append(self.app.tr("TCP/IP Port must be 1024–65535."))
        if not timeout_text.isdigit() or not TIMEOUT_MIN_S <= int(timeout_text) <= TIMEOUT_MAX_S:
            problems.append(self.app.tr("Connection Timeout must be 3–60 seconds."))
        if problems:
            self.controller.log("warning", " ".join(problems))
            self._set_entry(self.entry_tcpip_port, str(current.tcpip_port))
            self._set_entry(self.entry_timeout, str(current.connection_timeout))
            if ip and not valid_host(ip):
                self._set_entry(self.entry_ip, current.last_device_ip)
            return
        updated = replace(current, tcpip_port=int(port_text), connection_timeout=int(timeout_text),
                          last_device_ip=ip or current.last_device_ip)
        if updated != current:
            self._commit(updated)

    def _on_buffer_moved(self, value):
        self._set_entry(self.entry_buffer, str(clamp_buffer(value)))

    def _on_buffer_entry(self):
        value = clamp_buffer(self.entry_buffer.get())
        self.buffer_slider.set(value)
        self._set_entry(self.entry_buffer, str(value))
        self._on_audio_changed()

    def _apply_preset(self, value):
        self.buffer_slider.set(value)
        self._on_buffer_moved(value)
        self._on_audio_changed()

    def _on_audio_changed(self, _value=None):
        current = self.controller.settings
        source = self._value_for(self.source_menu.get(), AUDIO_SOURCES, current.audio_source)
        codec = self._value_for(self.codec_menu.get(), AUDIO_CODECS, current.audio_codec)
        updated = replace(
            current, audio_source=source, audio_codec=codec,
            audio_buffer=clamp_buffer(self.buffer_slider.get()),
            audio_output_buffer=clamp_output_buffer(self.entry_output_buffer.get()),
            audio_bitrate=clamp_bitrate(self.bitrate_slider.get()),
            require_audio=self.var_require_audio.get(),
        )
        self._set_entry(self.entry_output_buffer, str(updated.audio_output_buffer))
        self._update_bitrate_visibility(codec)
        if updated == current:
            return
        self._commit(updated)
        if self.controller.is_mic_active():
            self.controller.log("info", "Audio settings changed: press Restart Microphone to apply them.")

    def _update_bitrate_visibility(self, codec):
        if codec in BITRATE_CODECS:
            self.bitrate_row.grid()
            self.bitrate_slider.grid()
        else:
            self.bitrate_row.grid_remove()
            self.bitrate_slider.grid_remove()

    def _value_for(self, label, table, fallback):
        for value, text in table:
            if self._option_label(value, text) == label:
                return value
        return fallback

    def _option_label(self, value, text):
        label = self.app.tr(text)
        if value in ("mic", "raw"):
            label += " — " + self.app.tr("Default")
        return label

    def _on_toggle(self):
        settings = replace(
            self.controller.settings,
            auto_detect=self.var_auto_detect.get(),
            auto_connect=self.var_auto_connect.get(),
            auto_reconnect=self.var_auto_reconnect.get(),
            auto_start=self.var_auto_start.get(),
            auto_connect_after_tcpip=self.var_auto_connect_tcpip.get(),
            remember_device=self.var_remember.get(),
            remember_ip=self.var_remember_ip.get(),
            auto_detect_ip=self.var_auto_detect_ip.get(),
            voice_alerts=self.var_voice.get(),
        )
        self._commit(settings.privacy_filtered())

    def _on_failover_toggled(self):
        if self.var_failover.get() and not self._confirm_tcpip_security():
            self.var_failover.set(False)
            return
        self._commit(replace(self.controller.settings, wifi_failover=bool(self.var_failover.get())))
        if self.var_failover.get():
            self.controller.log("info", "Wi-Fi backup on: USB first, Wi-Fi when the cable is unplugged.")

    def _standby_text(self, value):
        if value.startswith("Ready ("):
            return self.app.tr("Wi-Fi backup ready") + value[5:]
        return self.app.tr(value)

    def _commit_usb_buffer(self):
        value = clamp_buffer(self.entry_usb_buffer.get() or self.controller.settings.usb_audio_buffer)
        self._set_entry(self.entry_usb_buffer, str(value))
        if value != self.controller.settings.usb_audio_buffer:
            self._commit(replace(self.controller.settings, usb_audio_buffer=value))

    def _refresh_option_lists(self, force=False, snapshot=None):
        snapshot = snapshot or self.controller.snapshot()
        settings = self.controller.settings
        sources = tuple(snapshot["audio_sources"]) or (settings.audio_source,)
        codecs = tuple(snapshot["audio_codecs"]) or (settings.audio_codec,)
        if not force and sources == self._source_values and codecs == self._codec_values:
            return
        self._source_values, self._codec_values = sources, codecs
        source_items = [(v, t) for v, t in AUDIO_SOURCES if v in sources]
        codec_items = [(v, t) for v, t in AUDIO_CODECS if v in codecs]
        self.source_menu.configure(values=[self._option_label(v, t) for v, t in source_items])
        self.codec_menu.configure(values=[self._option_label(v, t) for v, t in codec_items])
        chosen_source = settings.audio_source if settings.audio_source in sources else source_items[0][0]
        chosen_codec = settings.audio_codec if settings.audio_codec in codecs else codec_items[0][0]
        self.source_menu.set(self._option_label(chosen_source, dict(AUDIO_SOURCES)[chosen_source]))
        self.codec_menu.set(self._option_label(chosen_codec, dict(AUDIO_CODECS)[chosen_codec]))
        if snapshot["audio_sources"] and (chosen_source, chosen_codec) != (settings.audio_source, settings.audio_codec):
            self.controller.log("warning", "Saved audio option is not supported by this scrcpy; using a supported one.")
            self._commit(replace(settings, audio_source=chosen_source, audio_codec=chosen_codec))

    def reset_audio(self):
        self._commit(self.controller.settings.reset_audio())
        self._load_settings_into_widgets()

    def reset_settings(self):
        if not messagebox.askyesno(
            self.app.tr("Reset Settings"),
            self.app.tr("Reset Mobile Microphone settings to their defaults? Tool locations and the remembered device are kept."),
            parent=self,
        ):
            return
        current = self.controller.settings
        keep = {name: getattr(current, name) for name in (
            "adb_path", "scrcpy_path", "tcpip_warning_ack", "vbcable_pending_boot", "last_device_serial", "last_usb_serial", "last_connection",
            "last_device_ip", "last_connection_port", "last_mdns_name", "last_serialno", "last_manufacturer",
            "last_model", "last_name")}
        self._commit(replace(DEFAULTS, **keep))
        self._load_settings_into_widgets()

    # ========================================================== actions
    def _confirm_tcpip_security(self):
        settings = self.controller.settings
        if settings.tcpip_warning_ack:
            return True
        accepted = messagebox.askyesno(
            self.app.tr("Enable ADB TCP/IP"),
            self.app.tr("Legacy ADB TCP/IP lets any device on the same network try to connect to the phone's debugging "
                        "port until you disable it or restart the phone. Use it only on a private, trusted network. "
                        "Wireless debugging with pairing is more secure.\n\nContinue?"),
            icon="warning", parent=self,
        )
        if accepted:
            self._commit(replace(settings, tcpip_warning_ack=True))
        return accepted

    def _usb_to_wifi(self):
        self._commit_tcpip_fields()
        if self._confirm_tcpip_security():
            self.controller.usb_to_wifi()

    def _enable_tcpip(self):
        self._commit_tcpip_fields()
        if self._confirm_tcpip_security():
            self.controller.enable_tcpip()

    def _pair(self):
        code = self.entry_pair_code.get().strip()
        self.controller.pair(self.entry_pair_ip.get().strip(), self.entry_pair_port.get().strip(), code,
                             self.entry_pair_conn_port.get().strip())
        self.entry_pair_code.delete(0, "end")  # single use: not kept in the UI either

    def _connect_wireless(self):
        mode = self.controller.settings.connection_mode
        if mode == "usb_tcpip":
            host, port = self.entry_ip.get().strip(), self.entry_tcpip_port.get().strip()
        else:
            host, port = self.entry_pair_ip.get().strip(), self.entry_pair_conn_port.get().strip()
            if not host:
                host, port = self.entry_ip.get().strip(), port
        if host and not valid_host(host) or port and not valid_port(port):
            messagebox.showwarning(self.app.tr("Connect Wireless"), self.app.tr("Enter a valid IP address and port."),
                                   parent=self)
            return
        self.controller.connect_wireless(host, port)

    def _on_device_selected(self, label):
        self.controller.select_device(self._device_choices.get(label, ""))

    def _open_uri(self, uri):
        try:
            os.startfile(uri)
        except (AttributeError, OSError) as error:
            self.controller.log("error", f"Could not open {uri}: {error}")

    def route_to_cable(self):
        status = self._cable_status
        if status is not None and status.playback is not None and status.playback.active:
            if not self.controller.is_mic_active():
                messagebox.showinfo(self.app.tr("Send scrcpy Audio to CABLE Input"),
                                    self.app.tr("Start the microphone first: Windows only lists scrcpy while it plays audio."),
                                    parent=self)
                return
            self.controller.route_output(status.playback.endpoint_id, status.playback.friendly_name or "CABLE Input")
            return
        if status is not None and status.state == vbcable.NOT_INSTALLED:
            if messagebox.askyesno("VB-CABLE", self.app.tr("VB-CABLE is not installed. Install it now?"), parent=self):
                self.install_vbcable()
                return
        cable = self._cable_out
        if cable is None or not cable.endpoint_id:
            self.controller.log("warning", f"No virtual audio cable found. Opening {VB_CABLE_URL}")
            try:
                webbrowser.open(VB_CABLE_URL)
            except Exception as error:
                self.controller.log("error", f"Could not open {VB_CABLE_URL}: {error}")
            messagebox.showinfo(
                "VB-CABLE",
                self.app.tr("VB-CABLE is not installed. Install it from the page that just opened, restart Windows "
                            "if the installer asks, then press Refresh Audio Devices."),
                parent=self)
            return
        if not self.controller.is_mic_active():
            messagebox.showinfo(self.app.tr("Send scrcpy Audio to CABLE Input"),
                                self.app.tr("Start the microphone first: Windows only lists scrcpy while it plays audio."),
                                parent=self)
            return
        self.controller.route_output(cable.endpoint_id, cable.label)

    def _open_url(self, url):
        try:
            webbrowser.open(url)
        except Exception as error:
            self.controller.log("error", f"Could not open {url}: {error}")

    @staticmethod
    def _boot_time():
        try:
            import psutil

            return int(psutil.boot_time())
        except Exception:
            return 0

    def refresh_vbcable(self):
        pending = bool(self.controller.settings.vbcable_pending_boot) and \
            self.controller.settings.vbcable_pending_boot == self._boot_time()

        def worker():
            try:
                status = vbcable.detect(pending_reboot=pending)
            except Exception as error:
                status = vbcable.CableStatus(vbcable.INSTALL_FAILED, detail=str(error))
            self.app.call_in_ui(lambda: self._show_vbcable(status))

        threading.Thread(target=worker, name="vbcable-detect", daemon=True).start()

    def _show_vbcable(self, status):
        if self._vb_busy:
            return
        self._cable_status = status
        tr = self.app.tr
        colors = {vbcable.READY: COLORS["success"], vbcable.RESTART_REQUIRED: COLORS["warning"],
                  vbcable.DEVICE_DISABLED: COLORS["warning"], vbcable.INSTALL_FAILED: COLORS["danger"],
                  vbcable.NOT_INSTALLED: COLORS["danger"]}
        self.vb["state"].configure(text=tr(status.state) + (f"\n{tr(status.detail)}" if status.detail else ""),
                                   text_color=colors.get(status.state, COLORS["text"]))

        def describe(endpoint):
            if endpoint is None:
                return "—"
            text = f"{endpoint.friendly_name or endpoint.name}\n{tr(endpoint.state_name.capitalize())}"
            if endpoint.sample_rate:
                text += f" · {endpoint.sample_rate / 1000:g} kHz {endpoint.bits}-bit"
            return text

        self.vb["playback"].configure(text=describe(status.playback))
        self.vb["recording"].configure(text=describe(status.recording))
        self.vb["driver"].configure(text=" ".join(x for x in (status.provider, status.version) if x) or "—")
        installed = status.state in (vbcable.READY, vbcable.DEVICE_DISABLED, vbcable.RESTART_REQUIRED)
        self.btn_install_vb.configure(state="disabled" if installed else "normal")
        if status.state == vbcable.READY and self.controller.settings.vbcable_pending_boot:
            self._commit(replace(self.controller.settings, vbcable_pending_boot=0))

    def install_vbcable(self):
        if self._vb_busy:
            return
        if not messagebox.askyesno(
                self.app.tr("Install VB-CABLE"),
                self.app.tr("Install VB-CABLE Virtual Audio Driver by VB-Audio Software (donationware, "
                            "www.vb-cable.com)?\n\nWindows will ask for administrator permission and to trust the "
                            "VB-Audio driver. A restart may be needed. Streamer Suite runs the original VB-Audio "
                            "setup and never changes Windows security settings."),
                parent=self):
            return
        self._vb_busy = True
        self.btn_install_vb.configure(state="disabled")
        self.vb["state"].configure(text=self.app.tr(vbcable.INSTALLING), text_color=COLORS["text"])
        app_dir = get_app_dir()

        def progress(received, total):
            text = f"{received / 1024:.0f} / {total / 1024:.0f} KB" if total else f"{received / 1024:.0f} KB"
            self.app.call_in_ui(lambda: self.vb_progress.configure(text=self.app.tr("Downloading") + f" {text}"))

        def worker():
            try:
                status = vbcable.install(app_dir, progress=progress, cancel_event=self.app.shutdown_event,
                                         log=self.controller.log)
                error = None
            except vbcable.VbCableError as failure:
                status, error = None, failure
            except Exception as failure:
                status, error = None, vbcable.VbCableError(str(failure))
            self.app.call_in_ui(lambda: self._install_done(status, error))

        threading.Thread(target=worker, name="vbcable-install", daemon=True).start()

    def _install_done(self, status, error):
        self._vb_busy = False
        self.vb_progress.configure(text="")
        tr = self.app.tr
        if error is not None:
            self.controller.log("error", f"VB-CABLE installation failed: {error}")
            self._show_vbcable(vbcable.CableStatus(vbcable.INSTALL_FAILED, detail=str(error)))
            messagebox.showerror(tr("Install VB-CABLE"),
                                 f"{tr(str(error))}\n\n{tr(error.fix)}" if error.fix else tr(str(error)), parent=self)
            return
        self._show_vbcable(status)
        if status.state == vbcable.RESTART_REQUIRED:
            self._commit(replace(self.controller.settings, vbcable_pending_boot=self._boot_time()))
            self.controller.log("warning", "VB-CABLE installed; restart Windows to finish.")
            messagebox.showinfo(tr("Install VB-CABLE"),
                                tr("VB-CABLE was installed. Restart Windows to finish, then open Mobile Microphone "
                                   "again. Streamer Suite will not restart Windows for you."), parent=self)
        elif status.state == vbcable.READY:
            self.controller.log("info", "VB-CABLE is ready: CABLE Input and CABLE Output are available.")
            self.refresh_audio_outputs()

    # ------------------------------------------------------- phone webcam
    def _camera_settings(self):
        s = self.controller.settings
        return phone_camera.CameraSettings(camera_id=s.camera_id, facing=s.camera_facing, max_size=s.camera_max_size,
                                           aspect=s.camera_aspect, fps=s.camera_fps)

    def _fill_camera_menus(self):
        tr = self.app.tr
        s = self.controller.settings
        choices = {tr(label): ("", facing) for facing, label in phone_camera.FACINGS}
        for info in self._cameras:
            choices[info.label] = (info.camera_id, info.facing if info.facing in ("front", "back") else "front")
        self._camera_choices = choices
        self.camera_menu.configure(values=list(choices))
        current = next((label for label, value in choices.items()
                        if (s.camera_id and value[0] == s.camera_id) or (not s.camera_id and value == ("", s.camera_facing))),
                       tr("Front Camera"))
        self.camera_menu.set(current)
        self.camera_size_menu.configure(values=[label for _v, label in phone_camera.SIZES])
        self.camera_size_menu.set(dict(phone_camera.SIZES)[s.camera_max_size])
        self.camera_aspect_menu.configure(values=[tr(label) for _v, label in phone_camera.ASPECTS])
        self.camera_aspect_menu.set(tr(dict(phone_camera.ASPECTS)[s.camera_aspect]))
        self.camera_fps_menu.configure(values=[f"{fps} fps" for fps in phone_camera.FPS_CHOICES])
        self.camera_fps_menu.set(f"{s.camera_fps} fps")

    def _on_camera_changed(self):
        tr = self.app.tr
        camera_id, facing = self._camera_choices.get(self.camera_menu.get(), ("", "front"))
        size = next(v for v, label in phone_camera.SIZES if label == self.camera_size_menu.get())
        aspect = next(v for v, label in phone_camera.ASPECTS if tr(label) == self.camera_aspect_menu.get())
        fps = int(self.camera_fps_menu.get().split()[0])
        self._commit(replace(self.controller.settings, camera_id=camera_id, camera_facing=facing,
                             camera_max_size=size, camera_aspect=aspect, camera_fps=fps))
        if self._camera.active:
            self.controller.log("info", "Camera settings changed: press Stop Camera, then Start Camera to apply them.")

    def _camera_target(self):
        snap = self.controller.snapshot()
        serial = (snap.get("device") or {}).get("serial")
        return snap.get("scrcpy_path"), snap.get("adb_path"), serial

    def refresh_cameras(self):
        scrcpy_path, adb_path, serial = self._camera_target()
        if not scrcpy_path or not serial:
            messagebox.showinfo(self.app.tr("Phone Webcam"), self.app.tr("Connect the phone first."), parent=self)
            return
        self.btn_camera_list.configure(state="disabled")

        def worker():
            try:
                cameras, output = phone_camera.list_cameras(scrcpy_path, adb_path, serial)
                error = "" if cameras else (output.strip().splitlines() or ["No cameras listed"])[-1]
            except Exception as failure:
                cameras, error = [], str(failure)
            self.app.call_in_ui(lambda: self._cameras_listed(cameras, error))

        threading.Thread(target=worker, name="phone-camera-list", daemon=True).start()

    def _cameras_listed(self, cameras, error):
        self.btn_camera_list.configure(state="normal")
        self._cameras = cameras
        if error:
            self.controller.log("warning", f"Could not list phone cameras: {error}")
        else:
            self.controller.log("info", "Phone cameras: " + "; ".join(c.label for c in cameras))
        self._fill_camera_menus()

    def start_camera(self):
        scrcpy_path, adb_path, serial = self._camera_target()
        if not scrcpy_path or not serial:
            messagebox.showinfo(self.app.tr("Phone Webcam"), self.app.tr("Connect the phone first."), parent=self)
            return
        self.btn_camera_start.configure(state="disabled")
        self._camera_follow.started()
        threading.Thread(target=lambda: self._start_camera_on(serial), name="phone-camera-start", daemon=True).start()

    def _start_camera_on(self, serial):
        scrcpy_path, adb_path, _serial = self._camera_target()
        return self._camera.start(scrcpy_path, adb_path, serial, self._camera_settings(), self.controller.capabilities)

    def phone_busy(self):
        return self._camera.active

    def stop_camera(self):
        self._camera_follow.stopped()
        threading.Thread(target=self._camera.stop, name="phone-camera-stop", daemon=True).start()

    def open_obs(self):
        tr = self.app.tr
        path = phone_camera.obs_path()
        if not path:
            if messagebox.askyesno(tr("Phone Webcam"), tr("OBS Studio is not installed. Open the OBS download page?"),
                                   parent=self):
                self._open_url("https://obsproject.com/download")
            return
        if phone_camera.obs_running():
            messagebox.showinfo(tr("Phone Webcam"),
                                tr("OBS is already running. Press Start Virtual Camera in OBS (Controls panel)."),
                                parent=self)
            return
        try:
            phone_camera.launch_obs(path, start_virtual_camera=True)
            self.controller.log("info", "Opened OBS with --startvirtualcam")
        except OSError as error:
            self.controller.log("error", f"Could not open OBS: {error}")
        self.after(3000, self._render_camera)

    def _render_camera(self):
        tr = self.app.tr
        camera = self._camera
        colors = {phone_camera.RUNNING: COLORS["success"], phone_camera.FAILED: COLORS["danger"],
                  phone_camera.STARTING: COLORS["warning"]}
        text = tr(camera.state) + (f"\n{tr(camera.detail)}" if camera.detail else "")
        self.camera_info["state"].configure(text=text, text_color=colors.get(camera.state, COLORS["text"]))
        active = camera.active
        self.btn_camera_start.configure(state="disabled" if active else "normal")
        self.btn_camera_stop.configure(state="normal" if active else "disabled")
        if not phone_camera.obs_path():
            obs = tr("OBS Studio is not installed")
        elif not phone_camera.obs_virtual_camera_registered():
            obs = tr("OBS is installed; Virtual Camera is not registered yet (start it once in OBS)")
        else:
            obs = tr("Available") + (" · " + tr("OBS is running") if phone_camera.obs_running() else "")
        self.camera_info["obs"].configure(text=obs)

    def _commit_reconnect_limit(self):
        text = self.entry_reconnect_limit.get().strip()
        current = self.controller.settings
        if not text.isdigit() or int(text) > 100:
            self._set_entry(self.entry_reconnect_limit, str(current.reconnect_max_attempts))
            self.controller.log("warning", "Max Reconnect Attempts must be 0-100.")
            return
        if int(text) != current.reconnect_max_attempts:
            self._commit(replace(current, reconnect_max_attempts=int(text)))

    def _meter_endpoint(self):
        status = self._cable_status
        if status is None or status.playback is None or not status.playback.active:
            return ""
        return status.playback.endpoint_id

    def test_microphone(self):
        tr = self.app.tr
        endpoint = self._meter_endpoint()
        if not endpoint:
            messagebox.showinfo(tr("Test Microphone"), tr("VB-CABLE is not ready. Install or enable it first."),
                                parent=self)
            return
        if not self.controller.is_mic_active():
            messagebox.showinfo(tr("Test Microphone"), tr("Start the microphone first."), parent=self)
            return
        if self._testing:
            return
        self._testing = True
        self.btn_test.configure(state="disabled", text=tr("Speak into the phone… (5 s)"))

        def worker():
            peak = self._meter.measure(endpoint, 5.0, stop_event=self.app.shutdown_event)
            self.app.call_in_ui(lambda: self._test_done(peak))

        threading.Thread(target=worker, name="mobile-mic-test", daemon=True).start()

    def _test_done(self, peak):
        tr = self.app.tr
        self._testing = False
        self.btn_test.configure(state="normal", text=tr("Test Microphone"))
        level = to_dbfs(peak)
        if level > -50:
            message = tr("Signal received on CABLE Input") + f" (peak {level:.0f} dBFS). " + \
                tr("OBS and Discord receive it when CABLE Output is selected as their microphone.")
            self.controller.log("info", f"Microphone test: signal on CABLE Input, peak {level:.1f} dBFS")
            messagebox.showinfo(tr("Test Microphone"), message, parent=self)
        else:
            message = tr("No signal reached CABLE Input. Speak into the phone, then press Send scrcpy Audio to "
                         "CABLE Input or set scrcpy's output to CABLE Input in the Volume Mixer.")
            self.controller.log("warning", f"Microphone test: no signal on CABLE Input (peak {level:.1f} dBFS)")
            messagebox.showwarning(tr("Test Microphone"), message, parent=self)

    def _update_meter(self, running):
        endpoint = self._meter_endpoint() if running else ""
        if endpoint:
            self._meter.enable(endpoint)
            level = to_dbfs(self._meter.peak)
            self.level_bar.set((level + 60) / 60)
            self.level_value.configure(text=f"{level:.0f} dBFS" if level > -60 else "-∞ dBFS")
        else:
            if not self._testing:
                self._meter.disable()
            self.level_bar.set(0)
            self.level_value.configure(text="—")
        return bool(endpoint)

    def open_recording_devices(self):
        try:
            subprocess.Popen(["control.exe", "mmsys.cpl,,1"], shell=False, creationflags=CREATE_NO_WINDOW)
        except OSError as error:
            self.controller.log("error", f"Could not open Recording devices: {error}")

    def copy_command(self):
        command = self.controller.generated_command()
        if not command:
            return
        self.clipboard_clear()
        self.clipboard_append(command)
        self.app.notify_windows("Mobile Microphone", self.app.tr("Command copied to clipboard"))
        self.controller.log("info", "Generated command copied to clipboard")

    def _browse(self, tool):
        path = filedialog.askopenfilename(parent=self, title=f"{tool}.exe",
                                          filetypes=[(f"{tool}.exe", f"{tool}.exe"), ("Programs", "*.exe")])
        if not path:
            return
        if os.path.basename(path).lower() != f"{tool}.exe":
            if not messagebox.askyesno(tool, self.app.tr("The selected file is not named as expected. Use it anyway?"),
                                       parent=self):
                return
        field = "adb_path" if tool == "adb" else "scrcpy_path"
        self._commit(replace(self.controller.settings, **{field: os.path.abspath(path)}))
        self.controller.detect_dependencies()

    def download_scrcpy(self):
        if self._downloading:
            return
        self._downloading = True
        self.download_label.configure(text=self.app.tr("Checking the latest official release..."), text_color=COLORS["muted"])

        def lookup():
            try:
                asset = fetch_latest_asset()
            except Exception as error:
                message = str(error)
                self.app.call_in_ui(lambda: self._download_done(None, message))
                return
            self.app.call_in_ui(lambda: self._confirm_download(asset))

        threading.Thread(target=lookup, name="scrcpy-release", daemon=True).start()

    def _confirm_download(self, asset):
        size_mb = asset.size / (1024 * 1024) if asset.size else 0
        question = (f"{self.app.tr('Download scrcpy from the official GitHub release?')}\n\n"
                    f"{asset.name} ({asset.tag}, {size_mb:.1f} MB)\n{asset.url}\n\n"
                    f"SHA-256: {asset.sha256[:16]}…\n{self.app.tr('The file is verified before it is extracted.')}")
        if not messagebox.askyesno("scrcpy", question, parent=self):
            self._download_done(None, None)
            return
        app_dir = get_app_dir()

        def progress(received, total):
            text = f"{received / 1048576:.1f} / {total / 1048576:.1f} MB" if total else f"{received / 1048576:.1f} MB"
            self.app.call_in_ui(lambda: self.download_label.configure(text=self.app.tr("Downloading") + f" {text}"))

        def worker():
            try:
                path = download_scrcpy(asset, app_dir, progress=progress, cancel_event=self.app.shutdown_event)
            except (DependencyError, OSError, ValueError) as error:
                message = str(error)
                self.app.call_in_ui(lambda: self._download_done(None, message))
                return
            except Exception as error:
                message = str(error)
                self.app.call_in_ui(lambda: self._download_done(None, message))
                return
            self.app.call_in_ui(lambda: self._download_done(path, None))

        threading.Thread(target=worker, name="scrcpy-download", daemon=True).start()

    def _download_done(self, path, error):
        self._downloading = False
        if path:
            self.download_label.configure(text=self.app.tr("Installed") + f": {path}", text_color=COLORS["success"])
            self._commit(replace(self.controller.settings, scrcpy_path=path))
            self.controller.detect_dependencies()
        elif error:
            self.download_label.configure(text=self.app.tr("Download failed") + f": {error}", text_color=COLORS["danger"])
            self.controller.log("error", f"scrcpy download failed: {error}")
        else:
            self.download_label.configure(text="")

    def refresh_audio_outputs(self):
        def worker():
            try:
                endpoints, failure = audio_devices.list_endpoints(), None
            except Exception as error:
                endpoints, failure = [], str(error)
            self.app.call_in_ui(lambda: self._show_audio_outputs(endpoints, failure))

        threading.Thread(target=worker, name="audio-endpoints", daemon=True).start()

    def _show_audio_outputs(self, endpoints, failure):
        lines = []
        for flow, title in (("render", "Output"), ("capture", "Input")):
            items = [e for e in endpoints if e.flow == flow]
            lines.append(f"[{self.app.tr(title)}]")
            lines += [f"  {e.label}" for e in items] or ["  —"]
        if failure:
            lines.append(failure)
        self.output_box.configure(state="normal")
        self.output_box.delete("1.0", "end")
        self.output_box.insert("1.0", "\n".join(lines))
        self.output_box.configure(state="disabled")
        cable_out, cable_in = audio_devices.find_virtual_cable(endpoints)
        self._cable_out = cable_out
        if cable_out:
            self.cable_hint.configure(
                text=self.app.tr("Virtual cable found") + f": {cable_out.label}" + (f" → {cable_in.label}" if cable_in else ""),
                text_color=COLORS["success"])
        else:
            self.cable_hint.configure(
                text=self.app.tr("No virtual audio cable found. The phone's microphone will play on the current output. "
                                 "Use VB-CABLE or another audio routing tool if apps should receive it as a microphone."),
                text_color=COLORS["warning"])

    # =========================================================== status
    def _schedule_tick(self, delay):
        if self.app.shutdown_event.is_set():
            return
        try:
            self._after_id = self.after(delay, self._tick)
        except (RuntimeError, TclError):
            self._after_id = None

    def _tick(self):
        self._after_id = None
        visible = self.app._current_page == "mobilemic" and self.app._window_visible
        self._camera_follow.poll()  # also while hidden: follow USB <-> Wi-Fi
        metering = self._update_meter(visible and self.controller.is_mic_active())
        if visible:
            now = time.monotonic()
            version = self.controller.version
            if version != self._seen_version or now - self._last_tick_full >= 1.0:
                self._seen_version = version
                self._last_tick_full = now
                self._render(self.controller.snapshot())
                self._append_logs()
        self._schedule_tick((100 if metering else 300) if visible else 1500)

    def _append_logs(self):
        entries = self.controller.logs_since(self._log_seq)
        if not entries:
            return
        self._log_seq = entries[-1][0]
        lines = [f"{stamp} [{level.upper()}] {message}" for _seq, stamp, level, message in entries if level != "debug"]
        if not lines:
            return
        self.log_box.configure(state="normal")
        self.log_box.insert("end", "\n".join(lines) + "\n")
        count = int(self.log_box.index("end-1c").split(".")[0])
        if count > 1500:
            self.log_box.delete("1.0", f"{count - 1200}.0")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _clear_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def _render(self, s):
        tr = self.app.tr
        state = s["state"]
        bg, fg = STATE_STYLE.get(state, STATE_STYLE[ctl.DISCONNECTED])
        badge = tr(state)
        if state == ctl.RECONNECTING and s.get("next_retry_in") is not None:
            badge += f" ({s['next_retry_in']}s)"
        self.state_badge.configure(text=badge, fg_color=bg, text_color=fg)

        device = s["device"]
        status_text = tr(state)
        if s["message"] and state not in (ctl.STREAMING,):
            status_text += " · " + tr(s["message"])
        values = {
            "name": device.get("name"), "manufacturer": device.get("manufacturer"), "model": device.get("model"),
            "android": device.get("android"), "serial": device.get("serial"), "ip": device.get("ip"),
            "port": device.get("port"), "connection": tr(s["connection_type"]) if s["connection_type"] else "",
            "status": status_text, "authorization": tr(s["authorization"]) if s["authorization"] else "",
            "adb_version": s["adb_version"], "scrcpy_version": s["scrcpy_version"],
        }
        for key, value in values.items():
            self.info[key].configure(text=value or "—")

        choices = {}
        for row in s["devices"]:
            label = f"{row['model'] or row['serial']} · {row['connection'].upper()} · {row['state']}"
            if label in choices:
                label += f" ({row['serial']})"
            choices[label] = row["serial"]
        if choices != self._device_choices:
            self._device_choices = choices
            self.device_menu.configure(values=list(choices) or [tr("No devices")])
        selected = next((label for label, serial in choices.items() if serial == s["selected_serial"]), None)
        self.device_menu.set(selected or (next(iter(choices)) if choices else tr("No devices")))

        operation = s["operation"]
        if operation:
            self.progress.set(operation["step"] / max(1, operation["total"]))
            self.progress_label.configure(text=f"{tr(operation['name'])}: {operation['step']}/{operation['total']} "
                                               f"{tr(operation['label'])}", text_color=COLORS["text"])
        else:
            self.progress.set(1 if s["can_unplug_usb"] else 0)
            if s["can_unplug_usb"]:
                self.progress_label.configure(text=tr("Connected over Wi-Fi. You can unplug the USB cable."),
                                              text_color=COLORS["success"])
            elif state == ctl.USB_SETUP_REQUIRED:
                self.progress_label.configure(text=tr(s["message"]), text_color=COLORS["warning"])
            elif state == ctl.ERROR and s["error_reason"]:
                self.progress_label.configure(text=tr(s["error_reason"]) + (f" — {s['message']}" if s["message"] else ""),
                                              text_color=COLORS["danger"])
            else:
                self.progress_label.configure(text="")
        busy = bool(s["busy"] or operation)
        running = s["pid"] is not None
        active = state in (ctl.STARTING, ctl.STREAMING, ctl.RECONNECTING) or running
        self.btn_cancel.configure(state="normal" if busy or state in (ctl.RECONNECTING, ctl.WAITING_AUTH) else "disabled")
        for button in (self.btn_usb_to_wifi, self.btn_enable_tcpip, self.btn_disable_tcpip, self.btn_connect_usb,
                       self.btn_pair, self.btn_connect_wireless, self.btn_reconnect):
            button.configure(state="disabled" if busy else "normal")
        self.btn_start.configure(state="disabled" if active or busy else "normal")
        self.btn_stop.configure(state="normal" if active else "disabled")
        self.btn_restart.configure(state="normal" if running or state == ctl.STREAMING else "disabled")

        codec = dict(AUDIO_CODECS).get(s["audio_codec"], s["audio_codec"])
        source = dict(AUDIO_SOURCES).get(s["audio_source"], s["audio_source"])
        status = {
            "adb": tr(s["adb_status"]), "authorization": tr(s["authorization"]) if s["authorization"] else "—",
            "usb": tr(s["usb_status"]), "wireless": tr(s["wireless_status"]), "tcpip": tr(s["tcpip_status"]), "standby": self._standby_text(s.get("wifi_standby", "Off")),
            "ip": device.get("ip") or "—", "port": device.get("port") or "—",
            "scrcpy": tr(s["scrcpy_status"]),
            "output": tr(s["output_route"]) if s["output_route"] else tr("Not set by Streamer Suite"),
            "vbcable": tr(self._cable_status.state) if self._cable_status else "—",
            "cable_in": (self._cable_status.playback.friendly_name if self._cable_status and self._cable_status.playback
                         else "—"),
            "cable_out": (self._cable_status.recording.friendly_name if self._cable_status and self._cable_status.recording
                          else "—"),
            "signal": tr("Not measured (process running)") if running else "—",
            "source": tr(source), "codec": codec, "buffer": f"{s['audio_buffer']} ms",
            "duration": _format_duration(s["connected_seconds"]), "reconnects": str(s["reconnect_count"]),
            "cpu": f"{s['cpu']:.1f} %" if s["cpu"] is not None else "—", "ram": _format_bytes(s["ram"]),
            "error": s["last_error"] or "—",
        }
        for key, value in status.items():
            self.status[key].configure(text=value)
        self.status["error"].configure(text_color=COLORS["danger"] if s["last_error"] else COLORS["muted"])

        self.deps["adb"].configure(text=(s["adb_path"] or tr("Not found")) + (f"\n{s['adb_version']}" if s["adb_version"] else ""))
        self.deps["scrcpy"].configure(text=(s["scrcpy_path"] or tr("Not found")) +
                                      (f"\nscrcpy {s['scrcpy_version']}" if s["scrcpy_version"] else ""))
        self.deps["files"].configure(text=tr(s["scrcpy_files"]) if s["scrcpy_files"] else "—")
        self.command_label.configure(text=s["command"])
        self._refresh_option_lists(snapshot=s)

        if device.get("ip") and not self.entry_ip.get().strip() and self.focus_get() is not self.entry_ip._entry:
            self._set_entry(self.entry_ip, device["ip"])
        detected = s.get("detected_ip")
        if detected and detected != getattr(self, "_applied_detected_ip", None):
            self._applied_detected_ip = detected
            self._set_entry(self.entry_ip, detected)
            if not self.entry_pair_ip.get().strip():
                self._set_entry(self.entry_pair_ip, detected)

    def apply_language(self):
        self._source_values = ()
        self._seen_version = -1
        settings = self.controller.settings
        self.mode_menu.configure(values=[self.app.tr(label) for _v, label in MODE_LABELS])
        self.mode_menu.set(self.app.tr(dict(MODE_LABELS)[settings.connection_mode]))
        self._update_mode_hint(settings.connection_mode)
        self._refresh_option_lists(force=True)

    def shutdown(self):
        self._meter.shutdown()
        self._camera_follow.stopped()
        self._camera.stop()
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except (RuntimeError, TclError):
                pass
            self._after_id = None
