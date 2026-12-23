"""When the PC shuts itself down: a list of times, each repeating every day, on
chosen weekdays, or running once.

The whole list becomes one Windows Task Scheduler task with one trigger per
time, so it is always replaced as a whole. The task is registered from
XML instead of ``/sc once /sd <date>``, because schtasks reads that date in
the format of the Windows region (which differs between Thai and English PCs).
"""

import json
import os
import re
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta

TASK_NAME = "TDitbam_AutoShutdown"
CREATE_NO_WINDOW = 0x08000000
DAILY, WEEKLY, ONCE = "daily", "weekly", "once"
MODES = (DAILY, WEEKLY, ONCE)
# In datetime.weekday() order: key -> Task Scheduler element.
DAYS = {"mon": "Monday", "tue": "Tuesday", "wed": "Wednesday", "thu": "Thursday",
        "fri": "Friday", "sat": "Saturday", "sun": "Sunday"}
DEFAULT_TIME = "23:59"
MAX_SCHEDULES = 20


def clean_time(text):
    """"9:05" -> "09:05"; None when it is not a time."""
    match = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", (text or "").strip())
    return f"{int(match[1]):02}:{match[2]}" if match else None


@dataclass(frozen=True)
class ShutdownSchedule:
    enabled: bool = True
    mode: str = DAILY
    time: str = DEFAULT_TIME
    days: tuple = ()   # keys of DAYS, for WEEKLY
    date: str = ""     # YYYY-MM-DD, for ONCE

    @classmethod
    def from_dict(cls, data):
        """Read one saved entry; unknown or damaged values fall back to defaults."""
        mode, days = data.get("mode"), data.get("days") or ()
        return cls(
            enabled=data.get("enabled") is True,
            mode=mode if mode in MODES else DAILY,
            time=clean_time(str(data.get("time", ""))) or DEFAULT_TIME,
            days=tuple(day for day in DAYS if day in days),
            date=str(data.get("date") or ""),
        )

    def _at(self):
        return time.fromisoformat(self.time)

    def next_run(self, now=None):
        """The next shutdown (ignores ``enabled``), or None when there is none."""
        now = now or datetime.now()
        if self.mode == ONCE:
            try:
                moment = datetime.combine(date.fromisoformat(self.date), self._at())
            except ValueError:
                return None
            return moment if moment > now else None
        wanted = set(DAYS) if self.mode == DAILY else set(self.days)
        names = list(DAYS)
        for offset in range(8):
            moment = datetime.combine(now.date() + timedelta(days=offset), self._at())
            if moment > now and names[moment.weekday()] in wanted:
                return moment
        return None


def load_schedules(settings):
    """The saved list. Up to 3.12.4 there was a single daily time."""
    text = settings.get("shutdown_list", "")
    if text:
        try:
            entries = json.loads(text)
        except ValueError:
            entries = []
        if not isinstance(entries, list):
            entries = []
        return tuple(ShutdownSchedule.from_dict(entry) for entry in entries[:MAX_SCHEDULES] if isinstance(entry, dict))
    if str(settings.get("auto_shutdown", "false")).strip().lower() != "true":
        return ()
    return (ShutdownSchedule(time=clean_time(settings.get("shutdown_time", "")) or DEFAULT_TIME),)


def schedules_to_settings(schedules):
    return {"shutdown_list": json.dumps([asdict(schedule) for schedule in schedules]),
            "auto_shutdown": str(any(schedule.enabled for schedule in schedules)).lower()}


def next_shutdown(schedules, now=None):
    """The nearest shutdown of all switched-on times, or None."""
    now = now or datetime.now()
    return min((moment for s in schedules if s.enabled and (moment := s.next_run(now))), default=None)


def _trigger(schedule, start):
    boundary = f"<StartBoundary>{start:%Y-%m-%dT%H:%M:%S}</StartBoundary><Enabled>true</Enabled>"
    if schedule.mode == ONCE:
        return f"<TimeTrigger>{boundary}</TimeTrigger>"
    if schedule.mode == DAILY:
        repeat = "<ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>"
    else:
        days = "".join(f"<{DAYS[day]} />" for day in schedule.days)
        repeat = f"<ScheduleByWeek><DaysOfWeek>{days}</DaysOfWeek><WeeksInterval>1</WeeksInterval></ScheduleByWeek>"
    return f"<CalendarTrigger>{boundary}{repeat}</CalendarTrigger>"


def task_xml(schedules, now=None, command=r"%SystemRoot%\System32\shutdown.exe", arguments="/s /f /t 60"):
    now = now or datetime.now()
    triggers = "".join(_trigger(s, start) for s in schedules if s.enabled and (start := s.next_run(now)))
    if not triggers:
        raise ValueError("No shutdown is planned")
    # A missed time is skipped (StartWhenAvailable off): the PC must not shut
    # down right after it is switched on. Laptops on battery are included.
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>TDitbam Streamer Suite: automatic shutdown</Description></RegistrationInfo>
  <Triggers>{triggers}</Triggers>
  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>false</StartWhenAvailable>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author"><Exec><Command>{command}</Command><Arguments>{arguments}</Arguments></Exec></Actions>
</Task>
"""


def _schtasks(*arguments):
    return subprocess.run(["schtasks", *arguments], capture_output=True, text=True, errors="replace",
                          creationflags=CREATE_NO_WINDOW)


def sync_task(schedules, logger, run=_schtasks, task_name=TASK_NAME, make_xml=task_xml):
    """Create, replace or remove the Windows task (worker thread). True on success.

    A failed change leaves the previous task as it was."""
    if os.name != "nt":
        return True
    upcoming = next_shutdown(schedules)
    if upcoming is None:
        run("/delete", "/tn", task_name, "/f")
        if run("/query", "/tn", task_name).returncode == 0:
            logger.error("Could not remove the Auto-Shutdown task.")
            return False
        logger.info("Auto-Shutdown is off.")
        return True
    handle, path = tempfile.mkstemp(prefix="shutdown_task_", suffix=".xml")
    try:
        with os.fdopen(handle, "w", encoding="utf-16") as file:
            file.write(make_xml(schedules))
        result = run("/create", "/tn", task_name, "/xml", path, "/f")
    finally:
        os.remove(path)
    if result.returncode != 0:
        logger.error(f"Failed to schedule Auto-Shutdown: {(result.stderr or '').strip()}")
        return False
    count = sum(schedule.enabled for schedule in schedules)
    logger.info(f"Auto-Shutdown: {count} time(s) on, next: {upcoming:%Y-%m-%d %H:%M}")
    return True
