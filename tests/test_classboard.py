"""Tests for classboard. Run: python3 -m unittest discover -s tests -v"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import classboard  # noqa: E402

ICS = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:1
SUMMARY:CS101 Lecture
DTSTART;TZID=Europe/London:20261214T090000
DTEND;TZID=Europe/London:20261214T100000
LOCATION:Room 2.1
END:VEVENT
BEGIN:VEVENT
UID:2
SUMMARY:Reading day
DTSTART;VALUE=DATE:20261216
DTEND;VALUE=DATE:20261217
END:VEVENT
BEGIN:VEVENT
UID:3
SUMMARY:Lab
DTSTART:20261215T140000
DURATION:PT1H30M
END:VEVENT
END:VCALENDAR
"""


class TestIcs(unittest.TestCase):
    def test_unfold_joins_continuation(self):
        lines = classboard.unfold("SUMMARY:One long\r\n  title\r\nDTSTART:20260101")
        self.assertEqual(lines[0], "SUMMARY:One long title")
        self.assertEqual(len(lines), 2)

    def test_parse_basic_event(self):
        events = classboard.parse_ics(ICS)
        self.assertEqual(len(events), 3)
        first = events[0]
        self.assertEqual(first.summary, "CS101 Lecture")
        self.assertEqual(first.start, datetime(2026, 12, 14, 9, 0))
        self.assertEqual(first.end, datetime(2026, 12, 14, 10, 0))
        self.assertEqual(first.location, "Room 2.1")
        self.assertFalse(first.all_day)

    def test_all_day_event(self):
        events = classboard.parse_ics(ICS)
        reading = [e for e in events if e.summary == "Reading day"][0]
        self.assertTrue(reading.all_day)
        self.assertEqual(reading.start, datetime(2026, 12, 16, 0, 0))
        self.assertEqual(reading.end, datetime(2026, 12, 17, 0, 0))

    def test_duration_gives_end(self):
        events = classboard.parse_ics(ICS)
        lab = [e for e in events if e.summary == "Lab"][0]
        self.assertEqual(lab.end - lab.start, timedelta(minutes=90))
        self.assertEqual(lab.minutes, 90)

    def test_utc_value_converts_to_local(self):
        dt, all_day = classboard.parse_datetime("20261214T090000Z", {})
        want = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
        self.assertEqual(dt, want.astimezone().replace(tzinfo=None))
        self.assertFalse(all_day)

    def test_folded_summary_and_escapes(self):
        text = ("BEGIN:VEVENT\nSUMMARY:Long title that is\n  folded, with a comma\n"
                "DTSTART:20261214T090000\nEND:VEVENT\n")
        events = classboard.parse_ics(text)
        self.assertEqual(events[0].summary, "Long title that is folded, with a comma")

    def test_event_without_start_is_skipped(self):
        text = "BEGIN:VEVENT\nSUMMARY:No start\nEND:VEVENT\n"
        self.assertEqual(classboard.parse_ics(text), [])

    def test_bad_duration_raises(self):
        text = "BEGIN:VEVENT\nDTSTART:20261214T090000\nDURATION:PXY\nEND:VEVENT\n"
        with self.assertRaises(classboard.UsageError):
            classboard.parse_ics(text)


class TestTasks(unittest.TestCase):
    def test_parse_tasks(self):
        text = ("title,due,minutes,priority,course\n"
                "Essay,2026-12-14 17:00,90,1,CS101\n"
                "Read,2026-12-16,45,3,BI110\n")
        tasks = classboard.parse_tasks_csv(text)
        self.assertEqual(len(tasks), 2)
        self.assertEqual(tasks[0].title, "Essay")
        self.assertEqual(tasks[0].due, datetime(2026, 12, 14, 17, 0))
        self.assertEqual(tasks[0].minutes, 90)
        self.assertEqual(tasks[0].priority, 1)
        self.assertEqual(tasks[1].minutes, 45)

    def test_defaults_for_missing_columns(self):
        tasks = classboard.parse_tasks_csv("title,due\nRead,2026-12-16\n")
        self.assertEqual(tasks[0].minutes, classboard.DEFAULT_TASK_MINUTES)
        self.assertEqual(tasks[0].priority, 2)

    def test_bad_due_raises(self):
        with self.assertRaises(classboard.UsageError):
            classboard.parse_tasks_csv("title,due\nRead,next week\n")

    def test_missing_columns_raise(self):
        with self.assertRaises(classboard.UsageError):
            classboard.parse_tasks_csv("name,when\nRead,tomorrow\n")


class TestPlan(unittest.TestCase):
    def setUp(self):
        self.events = classboard.parse_ics(ICS)
        self.tasks = classboard.parse_tasks_csv(
            "title,due,minutes,priority,course\n"
            "Essay,2026-12-14 17:00,90,1,CS101\n"
            "Problem set,2026-12-15 12:00,60,2,MA102\n"
            "Old task,2026-12-10,30,1,CS101\n"
        )

    def test_plan_has_one_entry_per_day(self):
        plans = classboard.plan(self.events, self.tasks, date(2026, 12, 14), 3)
        self.assertEqual(len(plans), 3)
        self.assertEqual(plans[0].day, date(2026, 12, 14))
        self.assertEqual(plans[2].day, date(2026, 12, 16))

    def test_events_sorted_by_time(self):
        plans = classboard.plan(self.events, [], date(2026, 12, 14), 1)
        self.assertEqual([e.summary for e in plans[0].events], ["CS101 Lecture"])

    def test_overdue_task_on_first_day(self):
        plans = classboard.plan(self.events, self.tasks, date(2026, 12, 14), 2)
        titles = [t.title for t in plans[0].tasks]
        self.assertIn("Old task", titles)
        old = [t for t in plans[0].tasks if t.title == "Old task"][0]
        self.assertTrue(old.overdue)
        self.assertNotIn("Old task", [t.title for t in plans[1].tasks])

    def test_tasks_sorted_by_priority(self):
        plans = classboard.plan(self.events, self.tasks, date(2026, 12, 14), 1)
        priorities = [t.priority for t in plans[0].tasks]
        self.assertEqual(priorities, sorted(priorities))
        self.assertEqual(plans[0].tasks[0].priority, 1)

    def test_overload_flag(self):
        plans = classboard.plan(self.events, self.tasks, date(2026, 12, 14), 1,
                                study_minutes=60)
        self.assertTrue(plans[0].overloaded)
        self.assertEqual(plans[0].task_minutes, 120)

    def test_empty_day(self):
        plans = classboard.plan(self.events, [], date(2026, 12, 17), 1)
        self.assertEqual(plans[0].events, [])
        self.assertEqual(plans[0].tasks, [])
        self.assertFalse(plans[0].overloaded)


class TestRender(unittest.TestCase):
    def setUp(self):
        events = classboard.parse_ics(ICS)
        tasks = classboard.parse_tasks_csv(
            "title,due,minutes,priority,course\nEssay,2026-12-14 17:00,90,1,CS101\n")
        self.plans = classboard.plan(events, tasks, date(2026, 12, 14), 2)

    def test_text_has_day_and_task(self):
        out = classboard.render_text(self.plans, date(2026, 12, 14))
        self.assertIn("Mon 14 Dec", out)
        self.assertIn("[ ] Essay", out)
        self.assertIn("09:00-10:00", out)
        self.assertIn("Room 2.1", out)

    def test_markdown_table(self):
        out = classboard.render_md(self.plans, date(2026, 12, 14))
        self.assertIn("# Week of Mon 14 Dec 2026", out)
        self.assertIn("| Time | Item | Notes |", out)
        self.assertIn("[ ] Essay", out)

    def test_json_shape(self):
        data = json.loads(classboard.as_json(self.plans))
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]["date"], "2026-12-14")
        self.assertEqual(data[0]["events"][0]["summary"], "CS101 Lecture")
        self.assertEqual(data[0]["tasks"][0]["title"], "Essay")


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, self.old)

    def write(self, name, text):
        with open(name, "w", encoding="utf-8") as f:
            f.write(text)
        return name

    def run_main(self, argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = classboard.main(argv)
        return code, buf.getvalue()

    def test_cli_with_fixture(self):
        self.write("week.ics", ICS)
        code, out = self.run_main(["week.ics", "--start", "2026-12-14"])
        self.assertEqual(code, 0)
        self.assertIn("CS101 Lecture", out)
        self.assertIn("Mon 14 Dec", out)

    def test_cli_json(self):
        self.write("week.ics", ICS)
        code, out = self.run_main(["week.ics", "--start", "2026-12-14", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)[0]["date"], "2026-12-14")

    def test_cli_writes_markdown(self):
        self.write("week.ics", ICS)
        code, _ = self.run_main(["week.ics", "--start", "2026-12-14", "--md", "week.md"])
        self.assertEqual(code, 0)
        with open("week.md", encoding="utf-8") as f:
            self.assertIn("| Time | Item | Notes |", f.read())

    def test_cli_missing_file_exits_2(self):
        code, _ = self.run_main(["nope.ics"])
        self.assertEqual(code, 2)

    def test_cli_bad_start_exits_2(self):
        self.write("week.ics", ICS)
        code, _ = self.run_main(["week.ics", "--start", "14/12/2026"])
        self.assertEqual(code, 2)

    def test_no_args_prints_help(self):
        code, out = self.run_main([])
        self.assertEqual(code, 0)
        self.assertIn("Outlook", out)
        self.assertIn("tasks.csv", out)

    def test_no_args_uses_local_files(self):
        self.write("week.ics", ICS)
        self.write("tasks.csv", "title,due,minutes,priority,course\nEssay,2026-12-14,90,1,CS101\n")
        code, out = self.run_main(["--start", "2026-12-14"])
        self.assertEqual(code, 0)
        self.assertIn("Essay", out)

    def test_help_exits_zero(self):
        with self.assertRaises(SystemExit) as cm:
            classboard.main(["--help"])
        self.assertEqual(cm.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
