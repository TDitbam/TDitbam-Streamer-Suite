"""When junk cleanup runs by itself: one Windows Task Scheduler task that starts
this program with ``--cleanup`` (no window, see optimizer_core/cleanup_run.py).

It replaced the timer inside Optimizer (up to 3.12.6), so it also runs while
Streamer Suite is closed.
"""

import json
import os
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, time, timedelta
from xml.sax.saxutils import escape

from . import elevation
from .shutdown_schedule import DAILY, DAYS, WEEKLY, clean_time, _schtasks

TASK_NAME = "TDitbam_AutoCleanup"
CLEANUP_FLAG = "--cleanup"
RAM_TASK_NAME = "TDitbam_FreeRam"
FREE_RAM_FLAG = "--free-ram"
SKIP_GAME_FLAG = "--skip-game"
HOURLY = "hours"
MODES = (DAILY, WEEKLY, HOURLY)
HOUR_CHOICES = (1, 2, 3, 4, 6, 8, 12)  # each divides a day, so the times stay the same
DEFAULT_TIME = "04:00"


@dataclass(frozen=True)
class CleanupSchedule:
    enabled: bool = False
    mode: str = DAILY
    time: str = DEFAULT_TIME
    days: tuple = ()        # keys of DAYS, for WEEKLY
    hours: int = 6          # for HOURLY, counted from midnight
    skip_game: bool = True  # leave the PC alone while a supported game runs

    @classmethod
    def from_dict(cls, data):
        """Read the saved schedule; unknown or damaged values fall back to defaults."""
        mode, hours, days = data.get("mode"), data.get("hours"), data.get("days")
        return cls(
            enabled=data.get("enabled") is True,
            mode=mode if mode in MODES else DAILY,
            time=clean_time(str(data.get("time", ""))) or DEFAULT_TIME,
            days=tuple(day for day in DAYS if day in days) if isinstance(days, (list, tuple)) else (),
            hours=hours if hours in HOUR_CHOICES else 6,
            skip_game=data.get("skip_game") is not False,
        )

    def next_run(self, now=None):
        """The next cleanup (ignores ``enabled``), or None when no day is chosen."""
        now = now or datetime.now()
        if self.mode == HOURLY:
            midnight = datetime.combine(now.date(), time())
            return midnight + timedelta(hours=(now.hour // self.hours + 1) * self.hours)
        wanted = set(DAYS) if self.mode == DAILY else set(self.days)
        names = list(DAYS)
        for offset in range(8):
            moment = datetime.combine(now.date() + timedelta(days=offset), time.fromisoformat(self.time))
            if moment > now and names[moment.weekday()] in wanted:
                return moment
        return None


def load_schedule(settings):
    try:
        data = json.loads(settings.get("cleanup_schedule", "") or "{}")
    except ValueError:
        data = {}
    return CleanupSchedule.from_dict(data if isinstance(data, dict) else {})


def store_schedule(settings, schedule):
    settings["cleanup_schedule"] = json.dumps(asdict(schedule))
    for old in ("auto_cleanup", "cleanup_interval", "last_cleanup"):
        settings.pop(old, None)


def schedule_from_timer(settings):
    """The old Optimizer timer as a schedule, or None when it never ran.

    That timer was on by default, so "on" alone does not mean that the user
    ever had automatic cleanup."""
    if settings.get("cleanup_schedule"):
        return None
    try:
        if settings.get("auto_cleanup", "").strip().lower() != "true" or float(settings.get("last_cleanup", 0)) <= 0:
            return None
        minutes = float(settings.get("cleanup_interval", 60))
    except ValueError:
        return None
    if minutes > HOUR_CHOICES[-1] * 60:
        return CleanupSchedule(enabled=True)
    hours = next(choice for choice in HOUR_CHOICES if choice * 60 >= minutes)
    return CleanupSchedule(enabled=True, mode=HOURLY, hours=hours)


def program_parts(flags):
    """(command, argument list) that starts this program with ``flags``, without a window."""
    if getattr(sys, "frozen", False):
        return sys.executable, list(flags)
    windowless = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    main_py = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
    return (windowless if os.path.isfile(windowless) else sys.executable), [main_py, *flags]


def _program(schedule):
    """(command, arguments) of the task."""
    command, arguments = program_parts([CLEANUP_FLAG] + ([SKIP_GAME_FLAG] if schedule.skip_game else []))
    return command, subprocess.list2cmdline(arguments)


def _user():
    # Named, because the task may be created through another administrator's UAC prompt.
    return "\\".join(filter(None, (os.environ.get("USERDOMAIN"), os.environ.get("USERNAME"))))


def task_xml(schedule, now=None, program=None, highest=True, what="automatic junk cleanup"):
    start = schedule.next_run(now)
    if start is None:
        raise ValueError("No cleanup is planned")
    command, arguments = program or _program(schedule)
    boundary = f"<StartBoundary>{start:%Y-%m-%dT%H:%M:%S}</StartBoundary><Enabled>true</Enabled>"
    if schedule.mode == HOURLY:
        trigger = (f"<TimeTrigger><Repetition><Interval>PT{schedule.hours}H</Interval></Repetition>"
                   f"{boundary}</TimeTrigger>")
    elif schedule.mode == DAILY:
        trigger = (f"<CalendarTrigger>{boundary}<ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>"
                   "</CalendarTrigger>")
    else:
        days = "".join(f"<{DAYS[day]} />" for day in schedule.days)
        trigger = (f"<CalendarTrigger>{boundary}<ScheduleByWeek><DaysOfWeek>{days}</DaysOfWeek>"
                   "<WeeksInterval>1</WeeksInterval></ScheduleByWeek></CalendarTrigger>")
    # Unlike a shutdown, a missed cleanup runs once the PC is on again.
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>TDitbam Streamer Suite: {escape(what)}</Description></RegistrationInfo>
  <Triggers>{trigger}</Triggers>
  <Principals><Principal id="Author"><UserId>{escape(_user())}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>{"HighestAvailable" if highest else "LeastPrivilege"}</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT1H</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author"><Exec><Command>{escape(command)}</Command><Arguments>{escape(arguments)}</Arguments></Exec></Actions>
</Task>
"""


def _change_task(*arguments):
    """schtasks with administrator rights: a UAC prompt when this process has none."""
    if elevation.is_admin():
        return _schtasks(*arguments).returncode == 0
    system = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    return elevation.run_elevated(os.path.join(system, "schtasks.exe"), arguments) == 0


def sync_task(schedule, logger, query=_schtasks, change=_change_task, task_name=TASK_NAME, make_xml=task_xml,
              label="Auto-Cleanup"):
    """Create, replace or remove the Windows task (worker thread). True on success."""
    if os.name != "nt":
        return True
    if not schedule.enabled:
        # Asked first: without a task there is nothing to need admin rights for.
        if query("/query", "/tn", task_name).returncode == 0 and not change("/delete", "/tn", task_name, "/f"):
            logger.error(f"Could not remove the {label} task.")
            return False
        logger.info(f"{label} is off.")
        return True
    handle, path = tempfile.mkstemp(prefix="cleanup_task_", suffix=".xml")
    try:
        with os.fdopen(handle, "w", encoding="utf-16") as file:
            file.write(make_xml(schedule))
        created = change("/create", "/tn", task_name, "/xml", path, "/f")
    finally:
        os.remove(path)
    if not created:
        logger.error(f"Failed to schedule {label}.")
        return False
    logger.info(f"{label} is on, next: {schedule.next_run():%Y-%m-%d %H:%M}")
    return True


def sync_ram_task(on, logger, query=_schtasks, change=_change_task):
    """The hourly RAM cleanup (optimizer_core/ram_cleanup.py), a task of its own."""
    def make_xml(schedule):
        command, arguments = program_parts([FREE_RAM_FLAG])
        return task_xml(schedule, program=(command, subprocess.list2cmdline(arguments)), what="hourly RAM cleanup")

    return sync_task(CleanupSchedule(enabled=on, mode=HOURLY, hours=1), logger, query, change,
                     RAM_TASK_NAME, make_xml, "RAM cleanup")
