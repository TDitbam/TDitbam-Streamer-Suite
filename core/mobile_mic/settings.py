"""Persistent Mobile Microphone settings stored in the app's config.ini.

The pairing code is deliberately not a field here: it is single-use and must
never be written to disk.
"""

from dataclasses import asdict, dataclass, fields, replace

from ..mic_cleaner_process import tidy_options
from .scrcpy import (
    AUDIO_CODECS, AUDIO_SOURCES, BITRATE_DEFAULT_KBPS, BUFFER_DEFAULT_MS, CONNECTION_MODES,
    OUTPUT_BUFFER_DEFAULT_MS, AudioSettings, clamp_bitrate, clamp_buffer, clamp_output_buffer,
    clamp_video_buffer,
)

SECTION = "mobile_microphone"
CONFIG_VERSION = 2
DEFAULT_TCPIP_PORT = 5555
TIMEOUT_MIN_S, TIMEOUT_MAX_S, TIMEOUT_DEFAULT_S = 3, 60, 10
RECONNECT_MAX_LIMIT, RECONNECT_DEFAULT = 100, 10  # 0 = no limit
USB_BUFFER_DEFAULT_MS = 10
SOUND_WIFI_BUFFER_DEFAULT_MS = 50  # scrcpy's own default: keeps phone sound close to the picture


@dataclass(frozen=True)
class MobileMicSettings:
    enabled: bool = True
    connection_mode: str = "auto"
    tcpip_port: int = DEFAULT_TCPIP_PORT
    connection_timeout: int = TIMEOUT_DEFAULT_S
    audio_source: str = "mic"
    audio_codec: str = "raw"
    audio_buffer: int = BUFFER_DEFAULT_MS
    audio_output_buffer: int = OUTPUT_BUFFER_DEFAULT_MS
    audio_bitrate: int = BITRATE_DEFAULT_KBPS
    require_audio: bool = True
    auto_detect: bool = True
    auto_detect_ip: bool = True
    auto_connect: bool = True
    auto_reconnect: bool = True
    reconnect_max_attempts: int = RECONNECT_DEFAULT
    # USB first, Wi-Fi standby: switch to Wi-Fi when USB is unplugged and back
    # to USB when it returns. Off until the user turns it on, because it keeps
    # ADB TCP/IP enabled on the phone.
    wifi_failover: bool = False
    usb_audio_buffer: int = USB_BUFFER_DEFAULT_MS  # audio buffer while on USB
    noise_filter: bool = False  # clean the phone microphone on this PC
    noise_engine: str = "hush"  # ENGINES of mic_cleaner_process
    noise_strength: str = "full"  # STRENGTHS of mic_cleaner_process
    mic_boost: int = 100  # volume in percent while the noise filter is on
    voice_alerts: bool = True  # spoken gTTS alerts for mobile events
    camera_id: str = ""
    camera_facing: str = "front"
    camera_max_size: int = 1920
    camera_aspect: str = "16:9"
    camera_fps: int = 30
    share_max_size: int = 1920  # Screen Share; 0 = phone resolution
    share_fps: int = 60
    share_bitrate: int = 8
    share_audio: str = "output"  # output | playback | dup | off
    share_control: bool = True
    share_stay_awake: bool = True
    share_screen_off: bool = False
    share_output_id: str = ""  # Windows render endpoint id, "" = default
    share_usb_video_buffer: int = 0  # Screen Share picture buffer (ms), 0 = none
    share_wifi_video_buffer: int = 0
    # Phone Sound on PC: its own buffers, or the microphone's when linked.
    share_same_buffer: bool = False
    share_usb_buffer: int = USB_BUFFER_DEFAULT_MS
    share_wifi_buffer: int = SOUND_WIFI_BUFFER_DEFAULT_MS
    vbcable_pending_boot: int = 0  # boot time when VB-CABLE was installed and a restart was pending
    auto_start: bool = False
    auto_connect_after_tcpip: bool = True
    remember_device: bool = True
    remember_ip: bool = True
    tcpip_warning_ack: bool = False
    adb_path: str = ""
    scrcpy_path: str = ""
    # Remembered device (cleared when remember_device / remember_ip is off).
    last_device_serial: str = ""
    last_usb_serial: str = ""
    last_connection: str = ""  # usb | usb_tcpip | pairing | manual
    last_device_ip: str = ""
    last_connection_port: str = ""
    last_mdns_name: str = ""
    last_serialno: str = ""
    last_manufacturer: str = ""
    last_model: str = ""
    last_name: str = ""

    def audio(self):
        return AudioSettings(
            connection_mode=self.connection_mode,
            audio_source=self.audio_source,
            audio_codec=self.audio_codec,
            audio_buffer=self.audio_buffer,
            audio_output_buffer=self.audio_output_buffer,
            audio_bitrate=self.audio_bitrate,
            require_audio=self.require_audio,
        )

    def sound_buffer(self, wireless):
        """Buffer (ms) of Phone Sound on PC on the given transport."""
        if self.share_same_buffer:
            return self.audio_buffer if wireless else self.usb_audio_buffer
        return self.share_wifi_buffer if wireless else self.share_usb_buffer

    def video_buffer(self, wireless):
        """Picture buffer (ms) of Screen Share on the given transport."""
        return self.share_wifi_video_buffer if wireless else self.share_usb_video_buffer

    @property
    def has_remembered_device(self):
        return bool(self.last_device_serial or self.last_device_ip or self.last_mdns_name or self.last_serialno)

    def forget_device(self):
        return replace(
            self, last_device_serial="", last_usb_serial="", last_connection="", last_mdns_name="",
            last_serialno="", last_manufacturer="", last_model="", last_name="",
        ).forget_ip()

    def forget_ip(self):
        return replace(self, last_device_ip="", last_connection_port="")

    def reset_audio(self):
        return replace(
            self,
            audio_source=DEFAULTS.audio_source, audio_codec=DEFAULTS.audio_codec,
            audio_buffer=DEFAULTS.audio_buffer, audio_output_buffer=DEFAULTS.audio_output_buffer,
            audio_bitrate=DEFAULTS.audio_bitrate, require_audio=DEFAULTS.require_audio,
        )

    def normalized(self):
        source_values = {value for value, _ in AUDIO_SOURCES}
        codec_values = {value for value, _ in AUDIO_CODECS}
        try:
            port = int(self.tcpip_port)
        except (TypeError, ValueError):
            port = DEFAULT_TCPIP_PORT
        try:
            timeout = int(self.connection_timeout)
        except (TypeError, ValueError):
            timeout = TIMEOUT_DEFAULT_S
        try:
            attempts = int(self.reconnect_max_attempts)
        except (TypeError, ValueError):
            attempts = RECONNECT_DEFAULT
        strength, boost, engine = tidy_options(self.noise_strength, self.mic_boost, self.noise_engine)
        return replace(
            self,
            noise_strength=strength, mic_boost=boost, noise_engine=engine,
            reconnect_max_attempts=max(0, min(RECONNECT_MAX_LIMIT, attempts)),
            usb_audio_buffer=clamp_buffer(self.usb_audio_buffer),
            share_usb_video_buffer=clamp_video_buffer(self.share_usb_video_buffer),
            share_wifi_video_buffer=clamp_video_buffer(self.share_wifi_video_buffer),
            share_usb_buffer=clamp_buffer(self.share_usb_buffer),
            share_wifi_buffer=clamp_buffer(self.share_wifi_buffer),
            camera_id=self.camera_id if str(self.camera_id).isdigit() else "",
            camera_facing=self.camera_facing if self.camera_facing in ("front", "back") else "front",
            camera_max_size=self.camera_max_size if self.camera_max_size in (1280, 1920, 2560) else 1920,
            camera_aspect=self.camera_aspect if self.camera_aspect in ("16:9", "4:3", "sensor") else "16:9",
            camera_fps=self.camera_fps if self.camera_fps in (15, 24, 30, 60) else 30,
            share_max_size=self.share_max_size if self.share_max_size in (0, 1280, 1920, 2560) else 1920,
            share_fps=self.share_fps if self.share_fps in (30, 60, 90, 120) else 60,
            share_bitrate=self.share_bitrate if self.share_bitrate in (4, 8, 16, 24) else 8,
            share_audio=self.share_audio if self.share_audio in ("output", "playback", "dup", "off") else "output",
            share_output_id=self.share_output_id if str(self.share_output_id).startswith("{0.0.0.") else "",
            connection_mode=self.connection_mode if self.connection_mode in CONNECTION_MODES else "auto",
            tcpip_port=port if 1024 <= port <= 65535 else DEFAULT_TCPIP_PORT,
            connection_timeout=max(TIMEOUT_MIN_S, min(TIMEOUT_MAX_S, timeout)),
            audio_source=self.audio_source if self.audio_source in source_values else "mic",
            audio_codec=self.audio_codec if self.audio_codec in codec_values else "raw",
            audio_buffer=clamp_buffer(self.audio_buffer),
            audio_output_buffer=clamp_output_buffer(self.audio_output_buffer),
            audio_bitrate=clamp_bitrate(self.audio_bitrate),
        )

    def privacy_filtered(self):
        settings = self
        if not settings.remember_device:
            settings = settings.forget_device()
        if not settings.remember_ip:
            settings = settings.forget_ip()
        return settings


DEFAULTS = MobileMicSettings()

# v1 (3.7.0 preview) key -> v2 key
RENAMED_KEYS = {
    "last_serial": "last_device_serial",
    "last_host": "last_device_ip",
    "last_port": "last_connection_port",
}
SECRET_KEYS = ("pairing_code", "pair_code")


def migrate(config):
    """Upgrade an older [mobile_microphone] section in place, keeping the
    user's choices. Returns True when something changed."""
    if not config.has_section(SECTION):
        return False
    try:
        version = config.getint(SECTION, "config_version", fallback=1)
    except ValueError:
        version = 1
    changed = False
    if version < 2:
        for old, new in RENAMED_KEYS.items():
            if config.has_option(SECTION, old):
                if not config.has_option(SECTION, new):
                    config.set(SECTION, new, config.get(SECTION, old))
                config.remove_option(SECTION, old)
        mode = config.get(SECTION, "connection_mode", fallback="auto")
        if mode == "wireless":
            mdns = config.get(SECTION, "last_mdns_name", fallback="")
            config.set(SECTION, "connection_mode", "pairing" if mdns else "manual")
        if config.get(SECTION, "last_connection", fallback="") == "wireless":
            mdns = config.get(SECTION, "last_mdns_name", fallback="")
            config.set(SECTION, "last_connection", "pairing" if mdns else "manual")
        config.set(SECTION, "config_version", str(CONFIG_VERSION))
        changed = True
    for secret in SECRET_KEYS:
        if config.has_option(SECTION, secret):
            config.remove_option(SECTION, secret)
            changed = True
    return changed


def load_settings(config):
    migrate(config)
    if not config.has_section(SECTION):
        return DEFAULTS
    values = {}
    for item in fields(MobileMicSettings):
        default = getattr(DEFAULTS, item.name)
        if not config.has_option(SECTION, item.name):
            continue
        try:
            if isinstance(default, bool):
                values[item.name] = config.getboolean(SECTION, item.name)
            elif isinstance(default, int):
                values[item.name] = config.getint(SECTION, item.name)
            else:
                values[item.name] = config.get(SECTION, item.name)
        except ValueError:
            continue
    # Up to 3.12.3 the phone sound used the microphone's USB buffer.
    values.setdefault("share_usb_buffer", values.get("usb_audio_buffer", DEFAULTS.usb_audio_buffer))
    return replace(DEFAULTS, **values).normalized().privacy_filtered()


def store_settings(config, settings):
    """Write ``settings`` into ``config`` (the caller saves the file)."""
    if not config.has_section(SECTION):
        config.add_section(SECTION)
    settings = settings.privacy_filtered()
    config.set(SECTION, "config_version", str(CONFIG_VERSION))
    for key, value in asdict(settings).items():
        config.set(SECTION, key, str(value))
    for stale in SECRET_KEYS + tuple(RENAMED_KEYS):
        if config.has_option(SECTION, stale):
            config.remove_option(SECTION, stale)
