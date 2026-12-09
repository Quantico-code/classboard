# classboard

Turn an Outlook or Teams calendar export into a weekly study plan, on your own
machine. One file, no account, no API key.

Your week is in three places: the Outlook calendar, the Teams calendar, and a
list of work you have to do. Putting them together takes time you could spend
on the work. This tool reads the calendar files you already can export and a
small CSV of tasks, then prints one plan for each day.

## Contents

- [The problem](#the-problem)
- [Requirements](#requirements)
- [Install](#install)
- [The macOS app](#the-macos-app)
- [Quick start](#quick-start)
- [Examples](#examples)
- [Options](#options)
- [How it works](#how-it-works)
- [Limits](#limits)
- [Troubleshooting](#troubleshooting)
- [Tests](#tests)
- [Project layout](#project-layout)
- [Licence](#licence)
- [Credits](#credits)

## The problem

A calendar shows when you are in a lecture. It does not show when you will
write the essay. A task list shows the essay. It does not know that Tuesday is
full. You do the join in your head, every morning, and you forget something.

This tool does the join. It reads the fixed events, places the tasks on the day
they are due, and tells you when a day asks for more minutes than you have.

## Requirements

- Python 3.9 or newer. No packages to install.
- A calendar file exported from Outlook or Teams (`.ics`).
- Optional: a task CSV. The tool works with the calendar alone.

## Install

**1. Clone and run:**

```bash
git clone https://github.com/Quantico-code/classboard
cd classboard
python3 classboard.py examples/week.ics --tasks examples/tasks.csv --start 2026-12-14
```

**2. One file, no install:**

```bash
curl -fsSL https://raw.githubusercontent.com/Quantico-code/classboard/main/classboard.py -o classboard.py
python3 classboard.py week.ics
```

**3. Install as a command:**

```bash
pipx install git+https://github.com/Quantico-code/classboard
classboard week.ics
```

## The macOS app

```bash
./make-app.sh
open ClassBoard.app
```

The script builds `ClassBoard.app` with the Quanti icon and a `run.command`
file. The app opens a Terminal window in the repo folder and runs the tool with
no arguments, so it shows the plan for the files in that folder. Drag the app to
`/Applications` to keep it. If you move the repo, run `./make-app.sh` again,
because the app stores the full path.

Put your `week.ics` and `tasks.csv` in the repo folder, or run the command with
paths when you need another folder.

## Quick start

```bash
cd classboard
python3 classboard.py examples/week.ics --tasks examples/tasks.csv --start 2026-12-14
```

That prints five days of the sample week. For your own week, export the
calendar, then run:

```bash
python3 classboard.py my-week.ics --tasks tasks.csv
```

## Examples

**The sample week, five days:**

```bash
python3 classboard.py examples/week.ics --tasks examples/tasks.csv --start 2026-12-14 --days 5
```

```
Week of Mon 14 Dec 2026
Study budget: 120 min a day

Mon 14 Dec
  09:00-10:00   CS101 Lecture - Cells and membranes  (Room 2.1)
  14:00-15:30   CS101 Lab - Build a small parser  (Lab 3)
  [ ] Essay draft  90 min  CS101
  tasks: 90 of 120 min

Tue 15 Dec
  11:00-12:00   MA102 Lecture - Series and limits  (Room 1.4)
  [ ] Problem set 4  60 min  MA102
  tasks: 60 of 120 min

Wed 16 Dec
  all day       Reading day
  [ ] Read chapter 6  45 min  BI110
  tasks: 45 of 120 min

Thu 17 Dec
  free

Fri 18 Dec
  10:00-13:00   CH120 Lab - Titration  (Chem lab)
  [ ] Lab report  120 min  CH120
  tasks: 120 of 120 min
```

**A smaller study budget shows the overload:**

```bash
python3 classboard.py examples/week.ics --tasks examples/tasks.csv --start 2026-12-14 --days 1 --study 60
```

```
Week of Mon 14 Dec 2026
Study budget: 60 min a day

Mon 14 Dec
  09:00-10:00   CS101 Lecture - Cells and membranes  (Room 2.1)
  14:00-15:30   CS101 Lab - Build a small parser  (Lab 3)
  [ ] Essay draft  90 min  CS101
  tasks: 90 of 60 min  OVERLOADED by 30 min
```

**Write a Markdown copy for your notes:**

```bash
python3 classboard.py examples/week.ics --tasks examples/tasks.csv --start 2026-12-14 --md week.md
```

```
wrote week.md
```

The file starts like this:

```markdown
# Week of Mon 14 Dec 2026

## Mon 14 Dec

| Time | Item | Notes |
|---|---|---|
| 09:00-10:00 | CS101 Lecture - Cells and membranes | Room 2.1 |
| 14:00-15:30 | CS101 Lab - Build a small parser | Lab 3 |
| task | [ ] Essay draft | CS101, 90 min |
```

**JSON, for another script:**

```bash
python3 classboard.py examples/week.ics --tasks examples/tasks.csv --start 2026-12-14 --days 1 --json
```

```json
[
  {
    "date": "2026-12-14",
    "events": [
      {
        "summary": "CS101 Lecture - Cells and membranes",
        "start": "2026-12-14T09:00:00",
        "end": "2026-12-14T10:00:00",
        "location": "Room 2.1",
        "all_day": false
      }
    ],
    "tasks": [
      {
        "title": "Essay draft",
        "due": "2026-12-14T17:00:00",
        "minutes": 90,
        "priority": 1,
        "course": "CS101",
        "overdue": false
      }
    ],
    "task_minutes": 90,
    "study_minutes": 120,
    "overloaded": false
  }
]
```

The events list is cut here. The real output also has the 14:00 lab.

**No arguments, no files:** the tool prints how to export from Outlook and
Teams, then exits 0.

## Options

| Flag | Default | Meaning |
|---|---|---|
| `calendars` | `*.ics` in this folder | one or more calendar files |
| `--tasks PATH` | `tasks.csv` in this folder | task CSV |
| `--days N` | `7` | days to plan |
| `--study N` | `120` | study minutes a day |
| `--start YYYY-MM-DD` | today | first day of the plan |
| `--md PATH` | off | also write a Markdown file |
| `--json` | off | print JSON instead of text |

The task CSV has five columns:

```csv
title,due,minutes,priority,course
Essay draft,2026-12-14 17:00,90,1,CS101
Problem set 4,2026-12-15 12:00,60,2,MA102
```

`due` is `YYYY-MM-DD` or `YYYY-MM-DD HH:MM`. `priority` is 1 to 3, where 1 is
the most important. `minutes` and `priority` have defaults, so a two-column CSV
also works.

## How it works

1. The calendar file is unfolded: a line that starts with a space continues the
   line before it.
2. Each `VEVENT` is read. `DTSTART`, `DTEND`, `DURATION`, `SUMMARY` and
   `LOCATION` are used. A `VALUE=DATE` start makes an all-day event.
3. A time with a trailing `Z` is converted to local time. A `TZID` is read as
   local wall time, because the tool does not carry a time zone database.
4. The task CSV is read and sorted by due date.
5. For each day, events are sorted by time. Tasks due that day are added. On
   the first day, tasks that are already overdue are added and marked.
6. The task minutes are compared with the study budget. A day over the budget
   gets an `OVERLOADED` line.

## Limits

- It reads `.ics` files. It does not log in to Outlook or Teams. You export the
  file yourself.
- A `TZID` is treated as local time. If you travel, or your calendar uses a
  zone other than yours, the times can be wrong by the offset.
- Repeating events (`RRULE`) are not expanded. The tool shows the first
  instance only. Export a date range that covers the week you need.
- A task goes on its due day, not before it. The tool does not spread work
  across the days before a deadline.
- The study budget is the same for every day. It does not know that Wednesday
  is free and Friday is full.

## Troubleshooting

**The plan is empty.** The `.ics` file may hold no `VEVENT` blocks, or the
events are outside the days you asked for. Try `--days 14`, and open the file
to check that it has `BEGIN:VEVENT` lines.

**The times are wrong by an hour.** The file uses a `TZID` that is not your
local zone, or it uses UTC. The tool converts `Z` times and reads `TZID` times
as local. Export the calendar again with your own time zone.

**`error: bad due date`.** The `due` column must be `YYYY-MM-DD` or
`YYYY-MM-DD HH:MM`. A date like `14/12/2026` is not accepted.

**The same task shows twice.** The CSV has two rows with the same title and
date. Remove one. The tool does not merge rows.

**My repeating lecture appears once.** Outlook writes one `VEVENT` for the
series in many exports. Export the term dates, or add the lecture to the CSV as
a task.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

29 tests. No network needed. The fixtures are in the test file, so the suite
runs on a clean machine.

## Project layout

```
classboard/
  classboard.py            the whole tool
  examples/week.ics        a sample Outlook-style week
  examples/tasks.csv       four sample tasks
  tests/test_classboard.py
  make-app.sh              builds ClassBoard.app
  assets/icon.png          the app icon
  README.md
  LICENSE
  pyproject.toml
```

## Licence

The No-Selling Licence v1.0. Copyright (c) 2026 Quanti. Founded by Lucas Owen.
Free to use, not free to sell. See `LICENSE`.
Commercial use needs a written licence and the credit terms in section 4.

## Credits

- Python standard library only. No runtime dependencies.
- The iCalendar format is defined by [RFC 5545](https://www.rfc-editor.org/rfc/rfc5545)
  (IETF).
- Outlook and Microsoft Teams are products of Microsoft. This tool reads their
  export files and is not affiliated with Microsoft.
