"""Mobile Microphone page: Android phone -> scrcpy (audio only) -> Windows.

The page only reads the controller's snapshot and enqueues commands, so no
adb/scrcpy call ever runs on Tk's main thread.
"""

import os
import time
from dataclasses import replace
from tkinter import TclError, messagebox

import customtkinter as ctk

from core.mobile_mic import controller as ctl
from core.mobile_mic import camera as phone_camera
from core.mobile_mic.meter import AudioMeter
from core.mobile_mic.adb import valid_host, valid_port
from core.mobile_mic.follow import PhoneProcessFollower
from core.mobile_mic.scrcpy import (
    AUDIO_CODECS, AUDIO_SOURCES, BITRATE_CODECS, clamp_bitrate, clamp_buffer, clamp_output_buffer,
)
from core.mobile_mic.settings import DEFAULTS, TIMEOUT_MAX_S, TIMEOUT_MIN_S

from .ui_theme import COLORS

from .mobile_mic_camera import PhoneCameraMixin
from .mobile_mic_layout import MobileMicLayoutMixin
from .mobile_mic_tools import MobileMicToolsMixin
from .mobile_mic_common import MODE_LABELS, STATE_STYLE, _format_bytes, _format_duration


class MobileMicFrame(MobileMicToolsMixin, PhoneCameraMixin, MobileMicLayoutMixin, ctk.CTkFrame):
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

    def _commit_reconnect_limit(self):
        text = self.entry_reconnect_limit.get().strip()
        current = self.controller.settings
        if not text.isdigit() or int(text) > 100:
            self._set_entry(self.entry_reconnect_limit, str(current.reconnect_max_attempts))
            self.controller.log("warning", "Max Reconnect Attempts must be 0-100.")
            return
        if int(text) != current.reconnect_max_attempts:
            self._commit(replace(current, reconnect_max_attempts=int(text)))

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
