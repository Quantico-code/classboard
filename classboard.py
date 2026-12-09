#!/usr/bin/env python3
"""classboard - the school week, from Outlook and Teams.

Reads calendar files exported from Outlook or Teams and a CSV of tasks, then
prints a plan for the next few days. No account, no network, no key.
"""

from __future__ import annotations

import argparse
import csv
import glob
import io
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Dict, List, Optional, Sequence, Tuple

DEFAULT_DAYS = 7
DEFAULT_STUDY_MINUTES = 120
DEFAULT_TASK_MINUTES = 30

_DURATION_RE = re.compile(
    r"^P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$"
)
_ESCAPES = {"n": "\n", "N": "\n", ",": ",", ";": ";", "\\": "\\"}


class UsageError(Exception):
    """A problem with the input, not a bug."""


@dataclass
class Event:
    summary: str
    start: datetime
    end: datetime
    location: str = ""
    all_day: bool = False

    @property
    def minutes(self) -> int:
        return max(0, int((self.end - self.start).total_seconds() // 60))


@dataclass
class Task:
    title: str
    due: datetime
    minutes: int = DEFAULT_TASK_MINUTES
    priority: int = 2
    course: str = ""
    overdue: bool = False


@dataclass
class DayPlan:
    day: date
    events: List[Event] = field(default_factory=list)
    tasks: List[Task] = field(default_factory=list)
    study_minutes: int = DEFAULT_STUDY_MINUTES

    @property
    def task_minutes(self) -> int:
        return sum(t.minutes for t in self.tasks)

    @property
    def overloaded(self) -> bool:
        return self.task_minutes > self.study_minutes


# ---------------------------------------------------------------------------
# iCalendar
# ---------------------------------------------------------------------------

def unfold(text: str) -> List[str]:
    """Undo the RFC 5545 line folding (a leading space or tab continues)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    out: List[str] = []
    for line in text.split("\n"):
        if line[:1] in (" ", "\t") and out:
            out[-1] += line[1:]
        else:
            out.append(line)
    return out


def unescape(value: str) -> str:
    out: List[str] = []
    i = 0
    while i < len(value):
        ch = value[i]
        if ch == "\\" and i + 1 < len(value):
            nxt = value[i + 1]
            out.append(_ESCAPES.get(nxt, nxt))
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def split_property(line: str) -> Tuple[str, Dict[str, str], str]:
    """Split NAME;PARAM=VALUE:value. Colons inside quotes do not count."""
    in_quote = False
    cut = -1
    for i, ch in enumerate(line):
        if ch == '"':
            in_quote = not in_quote
        elif ch == ":" and not in_quote:
            cut = i
            break
    if cut < 0:
        return "", {}, ""
    head, value = line[:cut], line[cut + 1:]
    parts = head.split(";")
    name = parts[0].strip().upper()
    params: Dict[str, str] = {}
    for part in parts[1:]:
        if "=" in part:
            key, val = part.split("=", 1)
            params[key.strip().upper()] = val.strip().strip('"')
        elif part.strip():
            params[part.strip().upper()] = ""
    return name, params, value


def parse_duration(value: str) -> timedelta:
    m = _DURATION_RE.match(value.strip().upper())
    if not m:
        raise UsageError("bad DURATION value: %s" % value)
    weeks, days, hours, minutes, seconds = (int(g or 0) for g in m.groups())
    return timedelta(weeks=weeks, days=days, hours=hours,
                     minutes=minutes, seconds=seconds)


def parse_datetime(value: str, params: Dict[str, str]) -> Tuple[datetime, bool]:
    """Return (local naive datetime, is_all_day).

    A TZID is read as local wall time. A trailing Z is converted to local
    time. This keeps the tool free of a time zone database.
    """
    raw = value.strip()
    is_date = params.get("VALUE", "").upper() == "DATE"
    if is_date or ("T" not in raw and len(raw) >= 8):
        try:
            return datetime.strptime(raw[:8], "%Y%m%d"), True
        except ValueError:
            raise UsageError("bad date value: %s" % value)
    utc = raw.endswith("Z")
    body = raw[:-1] if utc else raw
    fmt = "%Y%m%dT%H%M%S" if len(body) >= 15 else "%Y%m%dT%H%M"
    try:
        dt = datetime.strptime(body[:15] if len(body) >= 15 else body, fmt)
    except ValueError:
        raise UsageError("bad date-time value: %s" % value)
    if utc:
        dt = dt.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
    return dt, False


def parse_ics(text: str) -> List[Event]:
    """Parse VEVENT blocks from an iCalendar file."""
    events: List[Event] = []
    current: Optional[Dict[str, object]] = None
    for line in unfold(text):
        stripped = line.strip()
        if stripped.upper() == "BEGIN:VEVENT":
            current = {}
            continue
        if stripped.upper() == "END:VEVENT":
            if current is not None:
                event = _event_from(current)
                if event is not None:
                    events.append(event)
            current = None
            continue
        if current is None:
            continue
        name, params, value = split_property(stripped)
        if not name:
            continue
        if name in ("DTSTART", "DTEND", "DURATION", "SUMMARY", "LOCATION"):
            current[name] = (params, value)
    events.sort(key=lambda e: (e.start, e.summary.lower()))
    return events


def _event_from(props: Dict[str, object]) -> Optional[Event]:
    if "DTSTART" not in props:
        return None
    params, value = props["DTSTART"]  # type: ignore[misc]
    start, all_day = parse_datetime(value, params)
    end: Optional[datetime] = None
    if "DTEND" in props:
        end_params, end_value = props["DTEND"]  # type: ignore[misc]
        end, _ = parse_datetime(end_value, end_params)
    elif "DURATION" in props:
        _, dur_value = props["DURATION"]  # type: ignore[misc]
        end = start + parse_duration(dur_value)
    if end is None:
        end = start + (timedelta(days=1) if all_day else timedelta(hours=1))
    if end < start:
        end = start
    summary = ""
    if "SUMMARY" in props:
        summary = unescape(props["SUMMARY"][1]).strip()  # type: ignore[index]
    location = ""
    if "LOCATION" in props:
        location = unescape(props["LOCATION"][1]).strip()  # type: ignore[index]
    return Event(summary=summary or "(no title)", start=start, end=end,
                 location=location, all_day=all_day)


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------

def parse_due(value: str) -> datetime:
    value = value.strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    raise UsageError("bad due date: %s (use YYYY-MM-DD or YYYY-MM-DD HH:MM)" % value)


def parse_tasks_csv(text: str) -> List[Task]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        return []
    fields = [f.strip().lower() for f in reader.fieldnames]
    if "title" not in fields or "due" not in fields:
        raise UsageError("tasks CSV needs a title column and a due column")
    tasks: List[Task] = []
    for row in reader:
        clean = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        title = clean.get("title", "")
        if not title:
            continue
        minutes = DEFAULT_TASK_MINUTES
        if clean.get("minutes"):
            try:
                minutes = int(float(clean["minutes"]))
            except ValueError:
                raise UsageError("bad minutes for task: %s" % title)
        priority = 2
        if clean.get("priority"):
            try:
                priority = int(clean["priority"])
            except ValueError:
                raise UsageError("bad priority for task: %s" % title)
        tasks.append(Task(
            title=title,
            due=parse_due(clean.get("due", "")),
            minutes=max(1, minutes),
            priority=min(3, max(1, priority)),
            course=clean.get("course", ""),
        ))
    tasks.sort(key=lambda t: (t.due, t.priority, t.title.lower()))
    return tasks


# ---------------------------------------------------------------------------
# Plan
# ---------------------------------------------------------------------------

def plan(events: Sequence[Event], tasks: Sequence[Task], start_date: date,
         days: int = DEFAULT_DAYS,
         study_minutes: int = DEFAULT_STUDY_MINUTES) -> List[DayPlan]:
    """Build one DayPlan per day. Overdue tasks go on the first day."""
    plans: List[DayPlan] = []
    for offset in range(days):
        day = start_date + timedelta(days=offset)
        day_events = [e for e in events if e.start.date() == day]
        day_events.sort(key=lambda e: (e.all_day is False, e.start))
        day_tasks: List[Task] = []
        for task in tasks:
            due_day = task.due.date()
            if due_day == day:
                day_tasks.append(task)
            elif offset == 0 and due_day < day:
                day_tasks.append(Task(
                    title=task.title, due=task.due, minutes=task.minutes,
                    priority=task.priority, course=task.course, overdue=True,
                ))
        day_tasks.sort(key=lambda t: (t.priority, t.due, t.minutes))
        plans.append(DayPlan(day=day, events=day_events, tasks=day_tasks,
                             study_minutes=study_minutes))
    return plans


def day_label(day: date) -> str:
    return day.strftime("%a %d %b")


def event_time(event: Event) -> str:
    if event.all_day:
        return "all day"
    return "%s-%s" % (event.start.strftime("%H:%M"), event.end.strftime("%H:%M"))


def render_text(plans: Sequence[DayPlan], start_date: date) -> str:
    lines = ["Week of %s" % start_date.strftime("%a %d %b %Y"),
             "Study budget: %d min a day" % (plans[0].study_minutes if plans else 0),
             ""]
    for p in plans:
        lines.append(day_label(p.day))
        if not p.events and not p.tasks:
            lines.append("  free")
        for e in p.events:
            row = "  %-13s %s" % (event_time(e), e.summary)
            if e.location:
                row += "  (%s)" % e.location
            lines.append(row)
        for t in p.tasks:
            row = "  [ ] %s  %d min" % (t.title, t.minutes)
            if t.course:
                row += "  %s" % t.course
            if t.overdue:
                row += "  OVERDUE"
            lines.append(row)
        if p.tasks:
            note = "  tasks: %d of %d min" % (p.task_minutes, p.study_minutes)
            if p.overloaded:
                note += "  OVERLOADED by %d min" % (p.task_minutes - p.study_minutes)
            lines.append(note)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_md(plans: Sequence[DayPlan], start_date: date) -> str:
    lines = ["# Week of %s" % start_date.strftime("%a %d %b %Y"), ""]
    for p in plans:
        lines.append("## %s" % day_label(p.day))
        lines.append("")
        if not p.events and not p.tasks:
            lines.append("Free.")
            lines.append("")
            continue
        lines.append("| Time | Item | Notes |")
        lines.append("|---|---|---|")
        for e in p.events:
            lines.append("| %s | %s | %s |" % (
                event_time(e), _md(e.summary), _md(e.location)))
        for t in p.tasks:
            notes = []
            if t.course:
                notes.append(t.course)
            notes.append("%d min" % t.minutes)
            if t.overdue:
                notes.append("overdue")
            lines.append("| task | [ ] %s | %s |" % (_md(t.title), ", ".join(notes)))
        if p.overloaded:
            lines.append("")
            lines.append("**Overloaded by %d min.**" % (p.task_minutes - p.study_minutes))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _md(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def as_json(plans: Sequence[DayPlan]) -> str:
    data = []
    for p in plans:
        data.append({
            "date": p.day.isoformat(),
            "events": [
                {"summary": e.summary, "start": e.start.isoformat(),
                 "end": e.end.isoformat(), "location": e.location,
                 "all_day": e.all_day}
                for e in p.events
            ],
            "tasks": [
                {"title": t.title, "due": t.due.isoformat(),
                 "minutes": t.minutes, "priority": t.priority,
                 "course": t.course, "overdue": t.overdue}
                for t in p.tasks
            ],
            "task_minutes": p.task_minutes,
            "study_minutes": p.study_minutes,
            "overloaded": p.overloaded,
        })
    return json.dumps(data, indent=2)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError as e:
        raise UsageError("cannot read %s: %s" % (path, e))


def find_defaults(folder: str) -> Tuple[List[str], Optional[str]]:
    calendars = sorted(glob.glob(os.path.join(folder, "*.ics")))
    tasks = os.path.join(folder, "tasks.csv")
    return calendars, tasks if os.path.exists(tasks) else None


def getting_started() -> str:
    return (
        "classboard - the school week, from Outlook and Teams.\n"
        "\n"
        "No calendar file found here. Do this:\n"
        "  1. Outlook: File > Export, or drag the calendar to the desktop.\n"
        "  2. Teams: open Calendar, then Download or Export.\n"
        "  3. Put the .ics file in this folder and run: classboard week.ics\n"
        "\n"
        "Add tasks in tasks.csv: title,due,minutes,priority,course\n"
        "Example: Essay draft,2026-12-14 17:00,90,1,CS101\n"
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="classboard",
        description="Turn an Outlook or Teams calendar export into a weekly study plan.",
    )
    p.add_argument("calendars", nargs="*", help=".ics files (default: *.ics here)")
    p.add_argument("--tasks", default=None, help="task CSV (default: tasks.csv here)")
    p.add_argument("--days", type=int, default=DEFAULT_DAYS,
                   help="days to plan (default: 7)")
    p.add_argument("--study", type=int, default=DEFAULT_STUDY_MINUTES,
                   help="study minutes a day (default: 120)")
    p.add_argument("--start", default=None,
                   help="first day, YYYY-MM-DD (default: today)")
    p.add_argument("--md", default=None, help="also write a Markdown file")
    p.add_argument("--json", action="store_true", help="print JSON")
    return p


def _run(args: argparse.Namespace) -> int:
    if args.days < 1:
        raise UsageError("--days must be 1 or more")
    if args.study < 0:
        raise UsageError("--study must be 0 or more")

    calendars = list(args.calendars)
    tasks_path = args.tasks
    if not calendars and not tasks_path:
        found, default_tasks = find_defaults(os.getcwd())
        calendars = found
        tasks_path = default_tasks
        if not calendars and not tasks_path:
            print(getting_started())
            return 0

    events: List[Event] = []
    for path in calendars:
        events.extend(parse_ics(read_text(path)))
    tasks: List[Task] = []
    if tasks_path:
        tasks = parse_tasks_csv(read_text(tasks_path))

    if args.start:
        try:
            start_date = datetime.strptime(args.start, "%Y-%m-%d").date()
        except ValueError:
            raise UsageError("--start must be YYYY-MM-DD")
    else:
        start_date = date.today()

    plans = plan(events, tasks, start_date, args.days, args.study)

    if args.json:
        print(as_json(plans))
    else:
        print(render_text(plans, start_date), end="")

    if args.md:
        try:
            with open(args.md, "w", encoding="utf-8") as f:
                f.write(render_md(plans, start_date))
        except OSError as e:
            raise UsageError("cannot write %s: %s" % (args.md, e))
        if not args.json:
            print("wrote %s" % args.md)
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _run(args)
    except UsageError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
