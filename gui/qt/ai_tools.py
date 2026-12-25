"""What the AI Assistant may do in Streamer Suite.

The model can only pick from this list; it cannot run commands of its own.
Only the user's typed questions reach it, never viewers' chat messages.
Whatever changes something waits for the user's Allow (``Confirm``), with a
warning that says what it does. Only get_status answers at once.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Callable

import psutil

from core import reminders, shutdown_schedule as sched
from core.system_tts import SYSTEMS
from core.thai_time import find_times

from .tray_menu import PAGE_TITLES

# feature: ((what turning it on is called, warning), (the same for off))
FEATURES = {
    "bot_live_chat": (("Start Bot Live Chat", "The bot reads live chat aloud, so your stream may hear it."),
                      ("Stop Bot Live Chat", "Live chat is no longer read aloud.")),
    "optimizer": (("Start Optimizer", "Changes the CPU cores and priority of your games. It needs administrator rights."),
                  ("Stop Optimizer", "Your games are no longer optimized.")),
    "phone_microphone": (("Start Mobile Microphone", "The phone microphone opens: other people may hear you."),
                         ("Stop Mobile Microphone", "Other people no longer hear you through the phone.")),
    "screen_share": (("Start Screen Share", "Your phone screen appears on this PC, where your stream may show it."),
                     ("Stop Screen Share", "The phone screen window closes.")),
    "phone_sound": (("Start Phone Sound", "Phone sound plays on this PC, where your stream may hear it."),
                    ("Stop Phone Sound", "Phone sound no longer plays on this PC.")),
    "phone_webcam": (("Start Phone Webcam", "The phone camera opens: your stream may show it."),
                     ("Stop Phone Webcam", "The phone camera closes.")),
    "speak_reminders": (("Speak reminders", "Reminders are said out loud."),
                        ("Stop speaking reminders", "Reminders only show a silent notification.")),
    "hourly_ram_cleanup": (("Turn hourly RAM cleanup on", "A game may stutter for a moment each time. Windows may ask for administrator rights."),
                           ("Turn hourly RAM cleanup off", "Windows may ask for administrator rights.")),
}
# where: ((on, warning), (off, warning)); the system's name is put behind it
SYSTEM_TTS = {
    "alerts": (("Turn System TTS alerts on", "You hear when it starts, stops or has a problem."),
               ("Turn System TTS alerts off", "You no longer hear when it stops or has a problem.")),
    "microphone": (("Send System TTS into the microphone", "Other people in your call or stream hear the alerts too."),
                   ("Keep System TTS out of the microphone", "Only you hear the alerts.")),
}
REPEATS = {"once": sched.ONCE, "daily": sched.DAILY, "weekly": sched.WEEKLY}

PROMPT = (
    "\nYou can control Streamer Suite with the tools. When the user asks for something a tool does, call the tool; "
    "do not explain how to do it by hand. Never say that something was done unless a tool result says so. When a tool "
    "returns an error or the user did not allow it, say that and do not try again. Call the tool at once when the order is clear: the program itself asks the user for permission, so never ask for it yourself. Call no tool for ordinary questions. Call get_status before "
    "answering what is on or running, and before removing a reminder. Ask back when the time or the text is missing. "
    "What no tool covers you cannot do: say so and offer to open the page. "
    "Now it is {now}."
)


def with_clock_times(question):
    """The question for the model, with Thai clock times worked out."""
    times = "; ".join(f"{words} = {time}" for words, time in find_times(question))
    return f"{question}\n[Clock times: {times}]" if times else question


@dataclass
class Confirm:
    """Show ``action`` and ``warning``; ``run`` it when the user allows it."""
    action: str
    warning: str
    run: Callable


class ToolError(ValueError):
    """Goes back to the model, which can correct itself or tell the user."""


def _tool(name, description, required=(), /, **properties):
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties, "required": list(required)}}}


def _choice(values, description=""):
    return {"type": "string", "enum": list(values), "description": description}


_TEXT, _NUMBER = {"type": "string"}, {"type": "integer"}
_WHEN = {
    "time": {"type": "string", "description": "24-hour HH:MM, for example 14:30"},
    "repeat": _choice(REPEATS, "once unless the user asks for a repeating one"),
    "date": {"type": "string", "description": "YYYY-MM-DD, only for once; leave out for the next time that clock time comes"},
    "days": {"type": "array", "items": _choice(sched.DAYS), "description": "only for weekly"},
}

TOOLS = [
    _tool("get_status", "What is on or running, reminders with their numbers, shutdown times, shortcuts, CPU and RAM use."),
    _tool("set_feature", "Turn one feature on or off, for example start or stop Screen Share.", ("feature", "on"), feature=_choice(FEATURES), on={"type": "boolean"}),
    _tool("set_system_tts", "Spoken alerts (System TTS) of one system, or of all. It does not start or stop the system itself.",
          ("system", "on"), system=_choice(("all", *SYSTEMS)), on={"type": "boolean"},
          where=_choice(SYSTEM_TTS, "alerts: speak them or not (default). microphone: also send them into the microphone or not")),
    _tool("start_phone_microphone", "Connect the phone over USB or Wi-Fi and start its microphone.", ("connection",),
          connection=_choice(("usb", "wifi"))),
    _tool("open_page", "Show a page of the program.", ("page",), page=_choice(page for page, _title in PAGE_TITLES)),
    _tool("add_reminder", "Add a spoken reminder. Give time, or in_minutes for 'in N minutes'.", ("text",),
          text={"type": "string", "description": "what to say, in the user's language"},
          in_minutes=_NUMBER, **_WHEN,
          again_every_minutes={"type": "integer", "description": "say it again every N minutes until acknowledged"},
          for_minutes={"type": "integer", "description": "how long it is said again, up to 1440"}),
    _tool("remove_reminder", "Delete one reminder.", ("number",), number=_NUMBER),
    _tool("stop_reminding", "Acknowledge the reminder that is being repeated right now."),
    _tool("add_shutdown_time", "Shut the PC down automatically at a time.", ("time",), **_WHEN),
    _tool("turn_off_shutdown_times", "Switch every automatic shutdown time off."),
    _tool("run_shortcut", "Run one of the user's shortcuts.", ("name",), name=_TEXT),
    _tool("say_into_microphone", "Speak a text into the virtual microphone (Discord, games).", ("text",), text=_TEXT),
    _tool("clear_ram", "Clear cached RAM (standby list) now."),
    _tool("clean_junk_files", "Delete temporary files now."),
]


def _number(value, name):
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        raise ToolError(f"{name} must be a number") from None


def _nearest(value, choices):
    """The largest choice that is not above ``value`` (or the smallest there is)."""
    return max((n for n in choices if n <= value), default=min(choices))


class AppTools:
    """Runs a tool on the UI thread. Results are short English facts for the model."""

    def __init__(self, app):
        self.app = app

    def run(self, name, arguments):
        """A ``Confirm`` whose ``run`` returns (line shown to the user, result for the
        model), or those two at once when there is nothing to change."""
        if name not in {tool["function"]["name"] for tool in TOOLS}:
            raise ToolError(f"There is no tool named {name}")
        if not isinstance(arguments, dict):
            raise ToolError("The arguments must be an object")
        return getattr(self, "_" + name)(arguments)

    def _page(self, name):
        return self.app.controllers[name]

    # ------------------------------------------------------------ status
    def _switches(self):
        """feature: (is it on, turn it on or off)"""
        dashboard, mic, share = self._page("dashboard"), self._page("mobilemic"), self._page("screenshare")
        phone, settings = self.app.mobile_mic, self.app.app_settings
        return {
            "bot_live_chat": (dashboard.chat.running, lambda on: dashboard.toggleTts()),
            "optimizer": (dashboard.optimizer.running, lambda on: dashboard.toggleOptimizer()),
            "phone_microphone": (phone.is_mic_active(), lambda on: phone.toggle_mic()),
            "screen_share": (share.screen_active, lambda on: share.start() if on else share.stop()),
            "phone_sound": (share.sound_active, lambda on: share.startSound() if on else share.stopSound()),
            "phone_webcam": (mic.camera_active, lambda on: mic.startCamera() if on else mic.stopCamera()),
            "speak_reminders": (self._page("reminders").get("speak"), lambda on: self._page("reminders").setVoice("speak", on)),
            "hourly_ram_cleanup": (settings["ram_cleanup"], lambda on: self._page("ramcleanup").setEnabled(on)),
        }

    @staticmethod
    def _rows(page):
        return [f"{number}. {row['time']} {row['repeat']} {row.get('text', '')} ({'on' if row['enabled'] else 'off'})"
                for number, row in enumerate(page.get("items") or (), 1)]

    def _get_status(self, _arguments):
        memory, tts = psutil.virtual_memory(), self.app.system_tts
        return None, {
            "features": {name: "on" if on else "off" for name, (on, _turn) in self._switches().items()},
            "system_tts": {key: ("on, also into the microphone" if tts.to_mic(key) else "on") if tts.on(key) else "off" for key in SYSTEMS},
            "reminders": self._rows(self._page("reminders")),
            "reminding_now": self._page("reminders").get("ringing") or "",
            "shutdown_times": self._rows(self._page("shutdowntimer")),
            "shortcuts": [entry["name"] for entry in self._page("shortcuts").get("items") or ()],
            "cpu_percent": psutil.cpu_percent(None), "ram_used_percent": memory.percent,
            "ram_free_gb": round(memory.available / 1024 ** 3, 1),
        }

    # ---------------------------------------------------------- features
    @staticmethod
    def _on_or_off(on):
        if isinstance(on, str):
            on = {"true": True, "on": True, "false": False, "off": False}.get(on.strip().lower())
        if not isinstance(on, bool):
            raise ToolError("on must be true or false")
        return on

    def _set_system_tts(self, arguments):
        system, where, on = arguments.get("system"), arguments.get("where") or "alerts", self._on_or_off(arguments.get("on"))
        if system != "all" and system not in SYSTEMS:
            raise ToolError("system must be one of: all, " + ", ".join(SYSTEMS))
        if where not in SYSTEM_TTS:
            raise ToolError("where must be one of: " + ", ".join(SYSTEM_TTS))
        tts, to_mic = self.app.system_tts, where == "microphone"
        state = f"System TTS {where} of {system}: {'on' if on else 'off'}"
        if all((tts.to_mic if to_mic else tts.on)(key) == on for key in (SYSTEMS if system == "all" else (system,))):
            return None, f"{state} already; nothing changed."
        action, warning = SYSTEM_TTS[where][0 if on else 1]
        action = f"{self.app.tr(action)}: {self.app.tr(SYSTEMS.get(system, 'All systems'))}"

        def run():
            page = self._page("systemtts")
            if system == "all":
                (page.setAllMic if to_mic else page.setAll)(on)
            else:
                (page.setMic if to_mic else page.setOn)(system, on)
            return action, f"{state}."

        return Confirm(action, warning, run)

    def _set_feature(self, arguments):
        feature, on = arguments.get("feature"), arguments.get("on")
        if feature not in FEATURES:
            raise ToolError("feature must be one of: " + ", ".join(FEATURES))
        on = self._on_or_off(on)
        is_on, turn = self._switches()[feature]
        if bool(is_on) == on:
            return None, f"{feature} was already {'on' if on else 'off'}; nothing changed."
        action, warning = FEATURES[feature][0 if on else 1]

        def run():
            if bool(self._switches()[feature][0]) != on:  # it may have changed while the question was open
                turn(on)
            return action, (f"Asked the program to turn {feature} {'on' if on else 'off'}. It can take some seconds, "
                            "and the program shows a message if it does not work.")

        return Confirm(self.app.tr(action), warning, run)

    def _start_phone_microphone(self, arguments):
        connection, phone = arguments.get("connection"), self.app.mobile_mic
        if connection not in ("usb", "wifi"):
            raise ToolError("connection must be usb or wifi")
        action = f"Phone Mic: connect {'USB' if connection == 'usb' else 'Wi-Fi'} and start"

        def run():
            (phone.connect_usb_and_start if connection == "usb" else phone.connect_wireless_and_start)()
            return action, "Connecting; this takes some seconds."

        return Confirm(self.app.tr(action), FEATURES["phone_microphone"][0][1], run)

    def _open_page(self, arguments):
        titles = dict(PAGE_TITLES)
        if arguments.get("page") not in titles:
            raise ToolError("page must be one of: " + ", ".join(titles))
        page = arguments["page"]
        action = f"{self.app.tr('Open page')}: {self.app.tr(titles[page])}"

        def run():
            self.app.showPage(page)
            return action, f"The page {titles[page]} is open."

        return Confirm(action, "The program leaves this page. The chat stays here.", run)

    # ------------------------------------------------------------- times
    @staticmethod
    def _when(arguments, now=None):
        """Fields of a ``ShutdownSchedule``."""
        now = now or datetime.now()
        if arguments.get("in_minutes") not in (None, "", 0):
            minutes = _number(arguments["in_minutes"], "in_minutes")
            if not 1 <= minutes <= 60 * 24 * 60:
                raise ToolError("in_minutes must be between 1 and 86400")
            moment = now + timedelta(minutes=minutes)
            if moment.second or moment.microsecond:  # times are whole minutes: never too early
                moment += timedelta(minutes=1)
            return {"mode": sched.ONCE, "time": f"{moment:%H:%M}", "date": moment.date().isoformat()}
        time = sched.clean_time(str(arguments.get("time") or ""))
        if not time:
            raise ToolError("time must look like 14:30")
        mode = REPEATS.get(arguments.get("repeat") or "once")
        if mode is None:
            raise ToolError("repeat must be once, daily or weekly")
        if mode == sched.DAILY:
            return {"mode": mode, "time": time}
        if mode == sched.WEEKLY:
            wanted = arguments.get("days")
            days = tuple(day for day in sched.DAYS if day in wanted) if isinstance(wanted, list) else ()
            if not days:
                raise ToolError("weekly needs days: " + ", ".join(sched.DAYS))
            return {"mode": mode, "time": time, "days": days}
        if arguments.get("date"):
            try:
                day = date.fromisoformat(str(arguments["date"]))
            except ValueError:
                raise ToolError("date must look like 2027-01-31") from None
        else:
            day = now.date() + timedelta(days=f"{now:%H:%M}" >= time)
        if day == now.date() and time <= f"{now:%H:%M}":
            day += timedelta(days=1)  # "2 at night, tonight" often comes with today's date
        if day < now.date():
            raise ToolError(f"That time has passed. Now it is {now:%Y-%m-%d %H:%M}.")
        return {"mode": mode, "time": time, "date": day.isoformat()}

    def _check_time(self, page, entry):
        problem = page.cannot_append(entry)
        if problem:
            raise ToolError(problem)

    def _add_time(self, page, entry):
        self._check_time(page, entry)
        page.append(entry)

    def _when_text(self, page, entry):
        row = page._row(entry)
        return f"{row['time']} {row['repeat']}"

    def _add_reminder(self, arguments):
        text = reminders.clean_text(arguments.get("text"))
        if not text:
            raise ToolError("text is missing")
        extra = {}
        if arguments.get("again_every_minutes"):
            every = _nearest(_number(arguments["again_every_minutes"], "again_every_minutes"), reminders.EVERY[1:])
            lasts = _number(arguments.get("for_minutes") or 30, "for_minutes")
            extra = {"every": every, "duration": max(_nearest(lasts, reminders.LASTS),
                                                     min(n for n in reminders.LASTS if n >= every))}
        entry = reminders.Reminder(enabled=True, text=text, **self._when(arguments), **extra)
        page = self._page("reminders")
        self._check_time(page, entry)
        when = self._when_text(page, entry)

        def run():
            self._add_time(page, entry)
            if entry not in page._saved:
                raise ToolError("The reminder could not be saved")
            return f"{self.app.tr('Reminder added:')} {when} · {text}", f"Added: {when}, text: {text}"

        warning = ("It is said again and again until you press Got it." if entry.every
                   else "It is said out loud at that time, also during your stream.")
        return Confirm(f"{self.app.tr('Add a reminder:')} {when} · {text}", warning, run)

    def _remove_reminder(self, arguments):
        page = self._page("reminders")
        number, saved = _number(arguments.get("number"), "number"), page._saved
        if not 1 <= number <= len(saved):
            raise ToolError(f"There are {len(saved)} reminders")
        entry = saved[number - 1]

        def run():
            if entry not in page._saved:
                raise ToolError("The reminder is gone already")
            page.remove(page._saved.index(entry))
            return f"{self.app.tr('Reminder deleted:')} {entry.text}", "Deleted."

        return Confirm(f"{self.app.tr('Delete reminder:')} {entry.time} · {entry.text}", "It cannot be brought back.", run)

    def _stop_reminding(self, _arguments):
        page = self._page("reminders")
        if not page.get("ringing"):
            return None, "No reminder is repeating right now."

        def run():
            page.acknowledge()
            return "Got it, stop reminding", "It is quiet until its next time."

        return Confirm(self.app.tr("Got it, stop reminding"), "The reminder is quiet until its next time.", run)

    def _add_shutdown_time(self, arguments):
        page = self._page("shutdowntimer")
        entry = sched.ShutdownSchedule(enabled=True, **self._when({**arguments, "in_minutes": None}))
        self._check_time(page, entry)
        when = self._when_text(page, entry)

        def run():
            self._add_time(page, entry)
            return f"{self.app.tr('Shutdown time added:')} {when}", f"Asked Windows to shut down: {when}"

        return Confirm(f"{self.app.tr('Shut this PC down automatically:')} {when}",
                       "Every program is closed, even with unsaved work. Your stream or game ends too.", run)

    def _turn_off_shutdown_times(self, _arguments):
        page = self._page("shutdowntimer")
        if not any(row["enabled"] for row in page.get("items") or ()):
            return None, "No automatic shutdown was on."

        def run():
            if not page.all_off():
                raise ToolError("The list is being saved right now. Try again in a moment.")
            return "Switch every automatic shutdown time off", "Every shutdown time is being switched off."

        return Confirm(self.app.tr("Switch every automatic shutdown time off"), "The PC no longer shuts down by itself.", run)

    # ------------------------------------------------------------ others
    def _run_shortcut(self, arguments):
        page = self._page("shortcuts")
        entries = page.get("items") or ()
        wanted = str(arguments.get("name") or "").strip().casefold()
        found = [entry for entry in entries if entry["name"].casefold() == wanted]
        if not found:
            raise ToolError("No such shortcut. There are: " + (", ".join(entry["name"] for entry in entries) or "none"))
        entry = found[0]

        def run():
            page.run(entry["id"])
            return f"{self.app.tr('Shortcut started:')} {entry['name']}", "Started."

        return Confirm(f"{self.app.tr('Run shortcut:')} {entry['name']}",
                       "It opens or runs whatever you set in this shortcut.", run)

    def _say_into_microphone(self, arguments):
        text = " ".join(str(arguments.get("text") or "").split())[:500]
        if not text:
            raise ToolError("text is missing")

        def run():
            if not self._page("chat").speakToMic(text):
                raise ToolError("The text could not be spoken into the microphone; VB-CABLE may be missing")
            return f"{self.app.tr('Said into the microphone:')} {text}", "It is being spoken."

        return Confirm(f"{self.app.tr('Say into the microphone:')} {text}", "Other people in your call, game or stream hear it.", run)

    def _clear_ram(self, _arguments):
        def run():
            self._page("ramcleanup").clearNow()
            return "Clear cached RAM now", "Started. Windows may ask for administrator rights."

        return Confirm(self.app.tr("Clear cached RAM now"), "A game may stutter for a moment. Windows may ask for administrator rights.", run)

    def _clean_junk_files(self, _arguments):
        def run():
            self._page("optimizer").runCleanup()
            return "Junk cleanup started", "Started; the result appears in Optimizer > Cleanup."

        return Confirm(self.app.tr("Delete temporary files now"), "The files are deleted for good. The PC may be slower meanwhile.", run)
