"""System TTS switches of each system: page header, Dashboard, App Settings, shortcuts, tray."""

from PySide6.QtCore import Property, Slot

from core import cable_output
from core.system_tts import SYSTEMS

from ..base import StateObject, as_bool


class SystemTtsController(StateObject):
    """State: ``<system>`` and ``<system>_mic`` for each system, and ``on_count``."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self._switches = app.system_tts
        self._publish()

    # Constant, so the rows are not made anew at every change.
    systems = Property("QVariantList", lambda self: [{"key": key, "title": title} for key, title in SYSTEMS.items()],
                       constant=True)

    def prepare_voice(self):
        """Make the missing alert clips in the background, so that no alert waits for the internet."""
        self.app.run_task(self.app.mobile_voice.prepare_all)

    apply_language = prepare_voice  # each language has its own clips

    def _publish(self):
        values = {key: self._switches.on(key) for key in SYSTEMS}
        self.update_state(**values, **{key + "_mic": self._switches.to_mic(key) for key in SYSTEMS},
                          on_count=sum(values.values()))

    def _change(self, systems, on, to_mic):
        self._switches.set(on, systems, to_mic)
        self.app.write_config()
        self._publish()
        if on and not to_mic:
            self.prepare_voice()
        if to_mic and on and cable_output.find_cable() is None:
            self.app.inform("System TTS", self.app.tr(
                "VB-CABLE (CABLE Input) was not found. Install VB-CABLE from the Mobile Microphone page."))

    @Slot(str, "QVariant")
    def setOn(self, system, on):
        if system in SYSTEMS:
            self._change((system,), as_bool(on), False)

    @Slot(str, "QVariant")
    def setMic(self, system, on):
        if system in SYSTEMS:
            self._change((system,), as_bool(on), True)

    @Slot("QVariant")
    def setAll(self, on):
        self._change(SYSTEMS, as_bool(on), False)

    @Slot("QVariant")
    def setAllMic(self, on):
        self._change(SYSTEMS, as_bool(on), True)

    # Shortcuts and tray menu: the page may be hidden, so say the result.
    def toggle(self, system, to_mic=False):
        """``system`` is a key of SYSTEMS, or "" for all: any on turns all off."""
        systems = (system,) if system else tuple(SYSTEMS)
        is_on = self._switches.to_mic if to_mic else self._switches.on
        on = not any(is_on(key) for key in systems)
        self._change(systems, on, to_mic)
        tr = self.app.tr
        title = tr(SYSTEMS[system]) if system else tr("All systems")
        self.app.notify_windows("System TTS", f"{title}: " + tr(
            ("System TTS now goes into the microphone" if on else "System TTS now plays on the speakers only") if to_mic
            else ("System TTS is on" if on else "System TTS is off")))
