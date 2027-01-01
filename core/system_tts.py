"""System TTS switches: every system has its own pair.

``on``: its alerts are spoken. ``to_mic``: they also go into CABLE Input.
Until 3.12.8 one switch covered all systems; its value is the starting point
of each new one. The systems of the PC itself came later (``ADDED``): they start
on unless every older system was switched off.
"""

SECTION = "system_tts"
# key -> English title. The key is also the prefix of the system's phrases.
SYSTEMS = {
    "connection": "Phone connection",
    "mic": "Mobile Microphone",
    "share": "Screen Share",
    "sound": "Phone Sound",
    "camera": "Phone Webcam",
    "chat": "Bot Live Chat",
    "optimizer": "Optimizer",
    "cleanup": "File and RAM cleanup",
    "timer": "Shutdown timer",
    "app": "Program notices",
}
ADDED = ("chat", "optimizer", "cleanup", "timer", "app")


def system_of(phrase):
    """The system an alert belongs to; USB, Wi-Fi and lost phone are the connection."""
    prefix = phrase.split("_", 1)[0]
    return prefix if prefix in SYSTEMS else "connection"


class Switches:
    def __init__(self, config, alerts=True, to_mic=False):
        """``alerts`` and ``to_mic``: the old shared switches."""
        self._config = config
        self._on = {key: self._read(key, alerts) for key in SYSTEMS if key not in ADDED}
        wanted = any(self._on.values())
        self._on.update({key: self._read(key, wanted) for key in ADDED})
        self._to_mic = {key: self._read(key + "_mic", to_mic) for key in SYSTEMS}

    def _read(self, name, fallback):
        try:
            return self._config.getboolean(SECTION, name, fallback=fallback)
        except ValueError:
            return fallback

    def on(self, system):
        return self._on[system]

    def to_mic(self, system):
        return self._to_mic[system]

    def set(self, on, systems, to_mic=False):
        """Put ``systems`` in the config; the caller writes the file."""
        values = self._to_mic if to_mic else self._on
        values.update({key: bool(on) for key in systems})
        if not self._config.has_section(SECTION):
            self._config.add_section(SECTION)
        for key in SYSTEMS:
            self._config.set(SECTION, key, str(self._on[key]))
            self._config.set(SECTION, key + "_mic", str(self._to_mic[key]))
