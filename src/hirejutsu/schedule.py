"""Running hirejutsu by itself with the Windows Task Scheduler, or cron on macOS and Linux."""

import os
import shlex
import subprocess
import sys
import tempfile
from datetime import datetime, time, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

from .errors import HirejutsuError

WINDOWS = sys.platform == "win32"
TASK_NAME = "hirejutsu"
WATCH_TASK_NAME = "hirejutsu-watch"
NOT_RUN_YET = "267011"
CRON_MARKER = "# hirejutsu"
WATCH_CRON_MARKER = "# hirejutsu-watch"
DAILY_DESCRIPTION = "Fetches new jobs and picks the best matches for your resume."
WATCH_DESCRIPTION = "Checks company career pages for new matching jobs."

TASK_XML = """\
<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>{description}</Description>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
{repetition}      <StartBoundary>{start}</StartBoundary>
{schedule}
    </CalendarTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{user}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <WakeToRun>{wake}</WakeToRun>
    <ExecutionTimeLimit>PT1H</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{command}</Command>
      <Arguments>{arguments}</Arguments>
      <WorkingDirectory>{folder}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>"""

EVERY_DAY = """\
      <ScheduleByDay>
        <DaysInterval>1</DaysInterval>
      </ScheduleByDay>"""

WEEKDAYS = """\
      <ScheduleByWeek>
        <DaysOfWeek>
          <Monday />
          <Tuesday />
          <Wednesday />
          <Thursday />
          <Friday />
        </DaysOfWeek>
        <WeeksInterval>1</WeeksInterval>
      </ScheduleByWeek>"""

# Windows puts the repetition before StartBoundary in the tasks it exports, so it goes there here too.
REPETITION = """\
      <Repetition>
        <Interval>PT{every}H</Interval>
        <Duration>{duration}</Duration>
        <StopAtDurationEnd>false</StopAtDurationEnd>
      </Repetition>
"""


def preview(home: Path, at: time, weekdays: bool = False, wake: bool = False) -> str:
    """What install would register: task XML on Windows, a crontab line elsewhere."""
    return task_xml(home, at, weekdays, wake) if WINDOWS else cron_line(home, at, weekdays)


def install(home: Path, at: time, weekdays: bool = False, wake: bool = False) -> None:
    """Register the daily run, replacing an earlier one."""
    if WINDOWS:
        _install_task(TASK_NAME, home, task_xml(home, at, weekdays, wake))
    else:
        _install_cron(cron_line(home, at, weekdays), CRON_MARKER)


def watch_preview(home: Path, start: time, end: time, every: int) -> str:
    """What install_watch would register: task XML on Windows, a crontab line elsewhere."""
    return watch_xml(home, start, end, every) if WINDOWS else watch_cron_line(home, start, end, every)


def install_watch(home: Path, start: time, end: time, every: int) -> None:
    """Register the watch, replacing an earlier one."""
    if WINDOWS:
        _install_task(WATCH_TASK_NAME, home, watch_xml(home, start, end, every))
    else:
        _install_cron(watch_cron_line(home, start, end, every), WATCH_CRON_MARKER)


def remove() -> bool:
    """Unregister the daily run. False when there was none."""
    return _remove_task() if WINDOWS else _remove_cron()


def remove_watch() -> bool:
    """Unregister the watch. False when there was none."""
    return _remove_task(WATCH_TASK_NAME) if WINDOWS else _remove_cron(WATCH_CRON_MARKER)


def status() -> list[tuple[str, str]] | None:
    """What the scheduler knows about the daily run, or None when it is not installed."""
    return _task_status() if WINDOWS else _cron_status()


def watch_status() -> list[tuple[str, str]] | None:
    """What the scheduler knows about the watch, or None when it is not installed."""
    return _task_status(WATCH_TASK_NAME) if WINDOWS else _cron_status(WATCH_CRON_MARKER)


def interpreter() -> Path:
    """The running Python, as pythonw.exe when there is one so no console window opens."""
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    return pythonw if pythonw.exists() else python


def first_run(at: time, now: datetime) -> datetime:
    # A start time already past would count as a missed run and fire as soon as the task is saved.
    start = datetime.combine(now.date(), at)
    return start if start > now else start + timedelta(days=1)


def task_xml(home: Path, at: time, weekdays: bool = False, wake: bool = False, now: datetime | None = None) -> str:
    """Task Scheduler definition of the daily run."""
    start = first_run(at, now or datetime.now())
    return _task_xml(home, "run --log", DAILY_DESCRIPTION, start, WEEKDAYS if weekdays else EVERY_DAY, wake=wake)


def watch_times(start: time, end: time, every: int) -> list[time]:
    """The times of day the watch runs: from start every `every` hours, until end at the latest."""
    first = start.hour * 60 + start.minute
    last = end.hour * 60 + end.minute
    return [time(minute // 60, minute % 60) for minute in range(first, last + 1, every * 60)]


def watch_start(start: time, end: time, now: datetime) -> datetime:
    # Starting today keeps today's checks that are still to come. One that was missed runs as soon as the task
    # is saved, which after today's window would be at night, so then the task starts tomorrow.
    first = datetime.combine(now.date(), start)
    return first if now.time() <= end else first + timedelta(days=1)


def watch_xml(home: Path, start: time, end: time, every: int, now: datetime | None = None, *,
              action: str = "watch --log", description: str = WATCH_DESCRIPTION) -> str:
    """Task Scheduler definition of the watch, which repeats through the window every day."""
    checks = len(watch_times(start, end, every))
    repetition = ""
    if checks > 1:
        # A minute past the last check, so it runs whether or not Windows counts the end of the duration.
        repetition = REPETITION.format(every=every, duration=f"PT{(checks - 1) * every}H1M")
    begin = watch_start(start, end, now or datetime.now())
    return _task_xml(home, action, description, begin, EVERY_DAY, repetition)


def _task_xml(home: Path, action: str, description: str, start: datetime, schedule: str, repetition: str = "",
              wake: bool = False) -> str:
    return TASK_XML.format(
        description=description,
        repetition=repetition,
        start=start.isoformat(),
        schedule=schedule,
        user=escape(f"{os.environ['USERDOMAIN']}\\{os.environ['USERNAME']}"),
        wake="true" if wake else "false",
        command=escape(str(interpreter())),
        arguments=escape(f'-m hirejutsu --home "{home}" {action}'),
        folder=escape(str(home)),
    )


def _install_task(name: str, home: Path, xml: str) -> None:
    # The task cannot start in a working directory that does not exist.
    home.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "hirejutsu.xml"
        path.write_text(xml, encoding="utf-16")
        _schtasks("/Create", "/TN", name, "/XML", str(path), "/F")


def _remove_task(name: str = TASK_NAME) -> bool:
    if _schtasks("/Query", "/TN", name, check=False).returncode:
        return False
    _schtasks("/Delete", "/TN", name, "/F")
    return True


def _task_status(name: str = TASK_NAME) -> list[tuple[str, str]] | None:
    result = _schtasks("/Query", "/TN", name, "/V", "/FO", "LIST", check=False)
    if result.returncode:
        return None
    fields = {}
    for line in result.stdout.splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    rows = [("Next run", fields.get("Next Run Time", "?"))]
    # Before the first run Windows reports a last run in 1999.
    if fields.get("Last Result") == NOT_RUN_YET:
        return rows + [("Last run", "never")]
    return rows + [("Last run", fields.get("Last Run Time", "?")), ("Last result", fields.get("Last Result", "?"))]


def _schtasks(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    # Its messages use the console code page, which differs between PCs.
    result = subprocess.run(["schtasks", *args], capture_output=True, text=True, errors="replace")
    if check and result.returncode:
        raise HirejutsuError(f"schtasks {args[0]} failed: {result.stderr.strip()}")
    return result


def cron_line(home: Path, at: time, weekdays: bool = False) -> str:
    """Crontab entry for the daily run, tagged so it can be found again."""
    command = shlex.join([sys.executable, "-m", "hirejutsu", "--home", str(home), "run", "--log"])
    return f"{at.minute} {at.hour} * * {'1-5' if weekdays else '*'} {command} {CRON_MARKER}"


def watch_cron_line(home: Path, start: time, end: time, every: int) -> str:
    """Crontab entry for the watch, tagged so it can be found again."""
    hours = ",".join(str(at.hour) for at in watch_times(start, end, every))
    command = shlex.join([sys.executable, "-m", "hirejutsu", "--home", str(home), "watch", "--log"])
    return f"{start.minute} {hours} * * * {command} {WATCH_CRON_MARKER}"


def _install_cron(entry: str, marker: str) -> None:
    lines = [line for line in _read_crontab() if not line.endswith(marker)]
    _write_crontab([*lines, entry])


def _remove_cron(marker: str = CRON_MARKER) -> bool:
    lines = _read_crontab()
    kept = [line for line in lines if not line.endswith(marker)]
    if kept == lines:
        return False
    _write_crontab(kept)
    return True


def _cron_status(marker: str = CRON_MARKER) -> list[tuple[str, str]] | None:
    ours = [line for line in _read_crontab() if line.endswith(marker)]
    return [("Crontab", ours[0])] if ours else None


def _read_crontab() -> list[str]:
    try:
        result = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
    except FileNotFoundError:
        raise HirejutsuError("crontab was not found. Install cron to run hirejutsu every morning.") from None
    # It also fails when the user has no crontab yet. Any other failure has to stop us
    # before we write a new crontab over theirs.
    if result.returncode and "no crontab" not in result.stderr:
        raise HirejutsuError(f"crontab -l failed: {result.stderr.strip()}")
    return result.stdout.splitlines()


def _write_crontab(lines: list[str]) -> None:
    text = "".join(f"{line}\n" for line in lines)
    result = subprocess.run(["crontab", "-"], input=text, capture_output=True, text=True)
    if result.returncode:
        raise HirejutsuError(f"crontab failed: {result.stderr.strip()}")
