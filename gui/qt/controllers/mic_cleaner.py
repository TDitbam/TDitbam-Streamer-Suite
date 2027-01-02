"""Clean microphone (Voice to Mic page): the real microphone without noise, into CABLE Input."""

from PySide6.QtCore import QTimer, Slot

from core import cable_output
from core.app_logger import get_logger
from core.mic_cleaner import MicCleaner, find_python, microphones, write_options
from core.mic_cleaner_process import tidy_options

from ..base import StateObject, as_bool

ON_KEY, DEVICE_KEY = "mic_clean", "mic_clean_device"  # config.ini [settings]
STRENGTH_KEY, BOOST_KEY, ENGINE_KEY = "mic_clean_strength", "mic_boost", "mic_clean_engine"
RETRY_MS = 5000
PROBLEMS = {
    "mic_missing": "This microphone is not connected:",
    "mic_lost": "The microphone stopped sending sound:",
    "mic_open": "Windows did not open the microphone. Check the microphone permission in Windows Settings.",
    "cable_missing": "VB-CABLE (CABLE Input) was not found. Install VB-CABLE from the Phone page.",
    "cable_open": "Windows did not open CABLE Input.",
    "not_installed": "The noise filter is not installed. Install Streamer Suite again.",
    "no_mic": "No microphone was found.",
    "failed": "The noise filter stopped.",
}


class MicCleanerController(StateObject):
    """State: ``on`` (the switch), ``status`` off/starting/running/problem, ``problem``,
    ``mic``, ``mics``, ``engine``, ``strength``, ``boost`` (percent), ``level_in`` and ``level_out`` (0-1), ``latency_ms``."""

    def __init__(self, app, cleaner=None):
        super().__init__(app)
        self.app = app
        self.logger = get_logger("Clean Mic")
        self._cleaner = cleaner or MicCleaner(lambda event: app.call_in_ui(lambda: self._handle(event)))
        self._retry = QTimer(self)
        self._retry.setSingleShot(True)
        self._retry.setInterval(RETRY_MS)
        self._retry.timeout.connect(self._start)
        self._logged = ""
        strength, boost, engine = tidy_options(app.config.get("settings", STRENGTH_KEY, fallback="full"),
                                               app.config.get("settings", BOOST_KEY, fallback=100),
                                               app.config.get("settings", ENGINE_KEY, fallback="hush"))
        self.update_state(strength=strength, boost=boost, engine=engine)
        self.update_state(on=app.config.getboolean("settings", ON_KEY, fallback=False), status="off", problem="",
                          mic=app.config.get("settings", DEVICE_KEY, fallback=""), mics=[],
                          level_in=0.0, level_out=0.0, latency_ms=0)

    def startup(self):
        """The switch was left on: clean the microphone again."""
        if self.get("on"):
            self._start()

    def shutdown(self):
        self._retry.stop()
        self._cleaner.stop()

    def page_shown(self, _first):
        self.refresh()

    def _save(self, key, value):
        if not self.app.config.has_section("settings"):
            self.app.config.add_section("settings")
        self.app.config.set("settings", key, str(value).replace("%", "%%"))
        self.app.write_config()

    @Slot()
    def refresh(self, done=None):
        """List the microphones in the background, then call ``done``."""
        def show(names):
            mic = self.get("mic") or (names[0] if names else "")
            if mic and mic not in names:
                names = names + [mic]  # unplugged now; the choice stays
            self.update_state(mics=names, mic=mic)
            if done is not None:
                done()

        def failed(error):
            self.logger.warning(f"Could not list the microphones: {error}")
            show([])

        self.app.run_task(microphones, show, failed)

    @Slot("QVariant")
    def setOn(self, on):
        on = as_bool(on)
        if on == self.get("on"):
            return
        self.update_state(on=on)
        self._save(ON_KEY, on)
        self._logged = ""
        if on:
            self._start()
        else:
            self._retry.stop()
            self._cleaner.stop()
            self.update_state(status="off", problem="", level_in=0.0, level_out=0.0)
            self.logger.info("Clean microphone is off.")

    @Slot(str)
    def setMic(self, mic):
        if not mic or mic == self.get("mic"):
            return
        self.update_state(mic=mic)
        self._save(DEVICE_KEY, mic)
        if self.get("on"):
            self._start()

    @Slot(str)
    def setEngine(self, engine):
        self._set_options(engine=engine)

    @Slot(str)
    def setStrength(self, strength):
        self._set_options(strength=strength)

    @Slot(float)
    def setBoost(self, percent):
        self._set_options(boost=percent)

    def _set_options(self, **change):
        strength, boost, engine = tidy_options(**{**{name: self.get(name) for name in ("strength", "boost", "engine")}, **change})
        for name, key, value in (("strength", STRENGTH_KEY, strength), ("boost", BOOST_KEY, boost), ("engine", ENGINE_KEY, engine)):
            if value != self.get(name):
                self.update_state({name: value})
                self._save(key, value)
        self._write_options()

    def _write_options(self):
        """A running filter follows within half a second."""
        try:
            write_options("pc", self.get("strength"), self.get("boost"), self.get("engine"))
        except OSError as error:
            self.logger.warning(f"Could not save the noise filter options: {error}")

    def toggleByKey(self):
        """Shortcut: the window may be hidden, so say the result."""
        self.setOn(not self.get("on"))
        self.app.notify_windows("Voice to Mic", self.app.tr(
            "Clean microphone is on" if self.get("on") else "Clean microphone is off"))

    def _start(self):
        self._retry.stop()
        if not self.get("on"):
            return
        if not find_python():
            return self._failed("not_installed")
        mic = self.get("mic")
        if not mic:  # never chosen: take the likeliest one
            self.update_state(status="starting", problem="")
            return self.refresh(self._first_choice)
        if cable_output.find_cable() is None:
            return self._failed("cable_missing")
        self.update_state(status="starting", problem="", level_in=0.0, level_out=0.0)
        self._write_options()
        try:
            self._cleaner.start(mic)
        except OSError as error:
            self._failed("failed", str(error))

    def _first_choice(self):
        mic = self.get("mic")
        if not mic:
            return self._failed("no_mic")
        self._save(DEVICE_KEY, mic)  # the same one next time, whatever is plugged in
        self._start()

    def _handle(self, event):
        if not self.get("on"):
            return  # still on its way when the switch was turned off
        kind = event.get("event")
        if kind == "ready":
            self._logged = ""
            self.update_state(status="running", problem="", latency_ms=int(event.get("latency_ms", 0)))
            self.logger.info(f"Clean microphone is on: {self.get('mic')} -> {event.get('engine')}, about {self.get('latency_ms')} ms later.")
        elif kind == "level":
            if self.app.page_active("voicemic"):
                self.update_state(level_in=float(event["mic"]), level_out=float(event["out"]))
        elif kind == "error":
            self._cleaner.stop()
            self._failed(event.get("code"), event.get("detail", ""))
        elif kind == "exit" and self.get("status") != "problem":  # else the reason is already shown
            self._failed("failed", event.get("detail", ""))

    def _failed(self, code, detail=""):
        """Show it, log it once, and try again while the switch is on."""
        if not self.get("on"):
            return
        code = code if code in PROBLEMS else "failed"
        text = self.app.tr(PROBLEMS[code])
        if code in ("mic_missing", "mic_lost"):
            text += " " + self.get("mic")
        self.update_state(status="problem", problem=text, level_in=0.0, level_out=0.0)
        if self._logged != code:
            self._logged = code
            self.logger.warning(f"Clean microphone: {PROBLEMS[code]} {detail}".strip())
        self._retry.start()
