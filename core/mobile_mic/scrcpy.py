"""scrcpy capability detection and audio-only command building."""

import re
import subprocess
from dataclasses import dataclass, field

from .process_utils import run_hidden

# (scrcpy value, UI label). Order is the order shown in the GUI.
AUDIO_SOURCES = (
    ("mic", "Microphone"),
    ("mic-unprocessed", "Unprocessed Microphone"),
    ("mic-voice-recognition", "Voice Recognition"),
    ("mic-voice-communication", "Voice Communication"),
    ("mic-camcorder", "Camcorder Microphone"),
)
AUDIO_CODECS = (
    ("raw", "Raw PCM"),
    ("flac", "FLAC"),
    ("opus", "Opus"),
    ("aac", "AAC"),
)
BUFFER_MIN_MS = 10
BUFFER_MAX_MS = 1000
BUFFER_STEP_MS = 10
BUFFER_DEFAULT_MS = 200
# Offered while the phone is on USB (microphone and Screen Share).
USB_BUFFER_CHOICES = (10, 20, 30, 50, 80, 100, 150, 200, 300, 500)
WIFI_BUFFER_CHOICES = (20, 30, 50, 80, 100, 150, 200, 300, 500, 1000)
PRESETS = (
    ("Ultra Low Latency", 30),
    ("Low Latency", 50),
    ("Balanced", 100),
    ("Stable", 200),
    ("Maximum Stability", 500),
)
# usb: USB ADB | usb_tcpip: legacy "adb tcpip" set up over USB |
# pairing: Android 11+ Wireless debugging | manual: connect to IP:port.
CONNECTION_MODES = ("auto", "usb", "usb_tcpip", "pairing", "manual")
WIRELESS_MODES = ("usb_tcpip", "pairing", "manual")
OUTPUT_BUFFER_MIN_MS, OUTPUT_BUFFER_MAX_MS, OUTPUT_BUFFER_DEFAULT_MS = 1, 100, 5
BITRATE_MIN_KBPS, BITRATE_MAX_KBPS, BITRATE_DEFAULT_KBPS = 32, 512, 128
# Raw PCM is uncompressed and FLAC is lossless: --audio-bit-rate has no effect.
BITRATE_CODECS = ("opus", "aac")
MIN_AUDIO_VERSION = (2, 0)


def usb_buffer_choices(current):
    """Menu entries for the USB buffer; keeps a custom saved value selectable."""
    return _buffer_choices(USB_BUFFER_CHOICES, current)


def wifi_buffer_choices(current):
    """Menu entries for the Wi-Fi buffer; keeps a custom saved value selectable."""
    return _buffer_choices(WIFI_BUFFER_CHOICES, current)


def clamp_video_buffer(value):
    """Picture buffer in ms; 0 shows every frame at once (scrcpy's default)."""
    try:
        value = int(round(float(value) / BUFFER_STEP_MS) * BUFFER_STEP_MS)
    except (TypeError, ValueError, OverflowError):
        return 0
    return max(0, min(BUFFER_MAX_MS, value))


def _buffer_choices(choices, current):
    return [{"key": ms, "label": f"{ms} ms"} for ms in sorted(set(choices) | {int(current)})]


@dataclass
class ScrcpyCapabilities:
    version: tuple = ()
    version_text: str = ""
    audio_sources: tuple = ()
    audio_codecs: tuple = ()
    options: set = field(default_factory=set)

    @property
    def supports_audio(self):
        return bool(self.version) and self.version >= MIN_AUDIO_VERSION and "audio-buffer" in self.options

    def has(self, option):
        return option in self.options


def parse_version(text):
    match = re.search(r"scrcpy\s+v?(\d+)\.(\d+)(?:\.(\d+))?", text or "", re.IGNORECASE)
    if not match:
        return ()
    return tuple(int(part) for part in match.groups() if part is not None)


def version_string(version):
    return ".".join(str(part) for part in version) if version else ""


def parse_capabilities(version_output, help_output):
    """Derive supported options from ``scrcpy --version`` and ``--help``."""
    version = parse_version(version_output) or parse_version(help_output)
    help_text = help_output or ""
    options = set(re.findall(r"--([a-z][a-z0-9-]+)", help_text))
    if help_text:
        sources = tuple(value for value, _label in AUDIO_SOURCES if f'"{value}"' in help_text)
        codec_line = re.search(r"Select an audio codec \(([^)]*)\)", help_text)
        if codec_line:
            names = set(re.findall(r"[a-z0-9]+", codec_line.group(1)))
            codecs = tuple(value for value, _label in AUDIO_CODECS if value in names)
        else:
            codecs = _codecs_for_version(version)
    else:
        sources = _sources_for_version(version)
        codecs = _codecs_for_version(version)
        options = _options_for_version(version)
    return ScrcpyCapabilities(
        version=version,
        version_text=version_string(version),
        audio_sources=sources,
        audio_codecs=codecs,
        options=options,
    )


def _sources_for_version(version):
    if not version or version < MIN_AUDIO_VERSION:
        return ()
    if version >= (3, 0):
        return tuple(value for value, _label in AUDIO_SOURCES)
    return ("mic",)


def _codecs_for_version(version):
    if not version or version < MIN_AUDIO_VERSION:
        return ()
    if version >= (2, 3):
        return ("raw", "flac", "opus", "aac")
    return ("raw", "opus", "aac")


def _options_for_version(version):
    options = set()
    if version and version >= MIN_AUDIO_VERSION:
        options |= {"no-video", "no-control", "audio-source", "audio-codec", "audio-buffer", "select-usb", "select-tcpip", "serial"}
    if version and version >= MIN_AUDIO_VERSION:
        options |= {"audio-output-buffer", "audio-bit-rate"}
    if version and version >= (2, 1):
        options.add("require-audio")
    if version and version >= (2, 5):
        options.add("no-window")
    return options


def detect_capabilities(scrcpy_path, runner=run_hidden):
    version = runner([scrcpy_path, "--version"], timeout=15)
    help_result = runner([scrcpy_path, "--help"], timeout=15)
    return parse_capabilities(version.output, help_result.stdout or help_result.output)


@dataclass
class AudioSettings:
    connection_mode: str = "auto"
    audio_source: str = "mic"
    audio_codec: str = "raw"
    audio_buffer: int = BUFFER_DEFAULT_MS
    audio_output_buffer: int = OUTPUT_BUFFER_DEFAULT_MS
    audio_bitrate: int = BITRATE_DEFAULT_KBPS
    require_audio: bool = True


def _clamp(value, low, high, default, step=1):
    try:
        value = int(round(float(value) / step) * step)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, value))


def clamp_output_buffer(value):
    return _clamp(value, OUTPUT_BUFFER_MIN_MS, OUTPUT_BUFFER_MAX_MS, OUTPUT_BUFFER_DEFAULT_MS)


def clamp_bitrate(value):
    return _clamp(value, BITRATE_MIN_KBPS, BITRATE_MAX_KBPS, BITRATE_DEFAULT_KBPS)


def clamp_buffer(value):
    try:
        value = int(round(float(value) / BUFFER_STEP_MS) * BUFFER_STEP_MS)
    except (TypeError, ValueError):
        return BUFFER_DEFAULT_MS
    return max(BUFFER_MIN_MS, min(BUFFER_MAX_MS, value))


def build_command(scrcpy_path, settings, capabilities=None, serial=None, connection=None):
    """Return the argument list for an audio-only scrcpy session.

    An explicit ``serial`` always wins (``-s``), which keeps multi-device
    setups deterministic. Without one, ``-d``/``-e`` select USB or TCP/IP.
    """
    caps = capabilities
    args = [scrcpy_path or "scrcpy"]
    if serial:
        args += ["-s", serial]
    else:
        mode = connection or settings.connection_mode
        if mode == "usb":
            args.append("-d")
        elif mode in WIRELESS_MODES:
            args.append("-e")
    args += ["--no-video", "--no-control"]
    if caps is None or caps.has("no-window"):
        args.append("--no-window")
    args += [
        f"--audio-source={settings.audio_source}",
        f"--audio-codec={settings.audio_codec}",
        f"--audio-buffer={clamp_buffer(settings.audio_buffer)}",
    ]
    output_buffer = clamp_output_buffer(settings.audio_output_buffer)
    if output_buffer != OUTPUT_BUFFER_DEFAULT_MS and (caps is None or caps.has("audio-output-buffer")):
        args.append(f"--audio-output-buffer={output_buffer}")
    if settings.audio_codec in BITRATE_CODECS and (caps is None or caps.has("audio-bit-rate")):
        args.append(f"--audio-bit-rate={clamp_bitrate(settings.audio_bitrate)}K")
    if settings.require_audio and (caps is None or caps.has("require-audio")):
        args.append("--require-audio")
    return args


def validate_settings(settings, capabilities):
    """Return a list of human-readable problems (empty when valid)."""
    problems = []
    if capabilities is None:
        return ["scrcpy was not found"]
    if not capabilities.supports_audio:
        problems.append("Installed scrcpy does not support audio forwarding (version 2.0 or newer is required)")
        return problems
    if settings.audio_source not in capabilities.audio_sources:
        problems.append(f"Audio source '{settings.audio_source}' is not supported by scrcpy {capabilities.version_text}")
    if settings.audio_codec not in capabilities.audio_codecs:
        problems.append(f"Audio codec '{settings.audio_codec}' is not supported by scrcpy {capabilities.version_text}")
    if settings.connection_mode not in CONNECTION_MODES:
        problems.append(f"Unknown connection mode '{settings.connection_mode}'")
    return problems


def display_command(args):
    return subprocess.list2cmdline([str(arg) for arg in args])


# Known scrcpy messages mapped to an actionable explanation for the user.
ERROR_HINTS = (
    ("not supported before android 11", "Audio capture requires Android 11 or newer."),
    ("could not find any adb device", "No ADB device found. Check the cable or Wireless debugging."),
    ("unauthorized", "Allow USB debugging on the phone, then try again."),
    ("more than one device", "Several devices are connected. Select one device."),
    ("audio source", "The selected audio source is not available on this phone."),
    ("cannot create encoder", "The phone cannot encode the selected codec. Try another codec."),
    ("could not open audio device", "Windows could not open the audio output device."),
    ("cable input was not found", "VB-CABLE (CABLE Input) was not found. Install VB-CABLE from the Phone page."),
    ("did not open cable input", "Windows did not open CABLE Input."),
    ("no sound from the phone", "The phone did not send any sound."),
    ("connection reset", "The connection to the phone was lost."),
)


def hint_for_line(line):
    lowered = (line or "").lower()
    for needle, hint in ERROR_HINTS:
        if needle in lowered:
            return hint
    return None
