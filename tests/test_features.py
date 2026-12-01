"""Semesters, settings, reminders, and calendar export."""

from datetime import date, datetime, timezone

from school_todo import ics, planner, reminders
from school_todo.model import Task
from school_todo.store import Settings


def task(due, title="Task", kind="assignment", **kw):
    return Task(due=due, course=kw.pop("course", "CS 150"), kind=kind, title=title, **kw)


# ---------------------------------------------------------------- terms
def test_terms_are_listed_newest_first():
    tasks = [task("2026-02-01"), task("2026-10-01"), task("2026-06-15"), task("2025-11-01")]
    assert planner.terms(tasks) == ["Fall 2026", "Summer 2026", "Spring 2026", "Fall 2025"]


def test_default_term_prefers_today():
    tasks = [task("2026-02-01"), task("2026-10-01")]
    assert planner.default_term(tasks, date(2026, 9, 1)) == "Fall 2026"
    assert planner.default_term([task("2026-02-01")], date(2026, 9, 1)) == "Spring 2026"
    assert planner.default_term([], date(2026, 9, 1)) == "Fall 2026"


def test_in_term_filters():
    spring, fall = task("2026-02-01", "Spring"), task("2026-10-01", "Fall")
    assert planner.in_term([spring, fall], "Fall 2026") == [fall]
    assert planner.in_term([spring, fall], planner.ALL_TERMS) == [spring, fall]


# ---------------------------------------------------------------- settings
def test_settings_round_trip_and_validation(tmp_path):
    path = tmp_path / "settings.json"
    settings = Settings.load(path)
    assert (settings.theme, settings.reminders, settings.reminder_hours) == ("system", True, 24)
    settings.theme, settings.reminder_hours, settings.notified = "dark", 6, ["a"]
    settings.save()
    again = Settings.load(path)
    assert (again.theme, again.reminder_hours, again.notified) == ("dark", 6, ["a"])

    path.write_text('{"theme": "neon", "reminder_hours": 9999}')
    clamped = Settings.load(path)
    assert clamped.theme == "system" and clamped.reminder_hours == 168


# ---------------------------------------------------------------- reminders
NOW = datetime(2026, 10, 6, 9, 0)


def test_due_soon_window_and_dedup():
    soon = task("2026-10-06", "Quiz", kind="quiz", time="14:40")
    tonight = task("2026-10-06", "Project")  # 23:59 by default
    later = task("2026-10-08", "Essay")
    done = task("2026-10-06", "Done", done=True)
    past = task("2026-10-05", "Yesterday")
    picked = reminders.due_soon([later, tonight, soon, done, past], NOW, hours=24)
    assert [t.title for t in picked] == ["Quiz", "Project"]
    assert reminders.due_soon([soon], NOW, 24, [reminders.reminder_key(soon)]) == []


def test_rescheduled_task_reminds_again():
    t = task("2026-10-06", "Quiz", time="14:40")
    key = reminders.reminder_key(t)
    t.time = "16:00"
    assert reminders.reminder_key(t) != key


def test_summaries():
    quiz = task("2026-10-06", "Quiz 7", kind="quiz", time="14:40")
    title, body = reminders.summarize([quiz], NOW)
    assert title == "Due today at 2:40 PM" and body == "CS 150: Quiz 7"
    exam = task("2026-10-07", "Midterm", kind="exam", time="18:00")
    assert reminders.summarize([exam], NOW)[0] == "Exam tomorrow at 6:00 PM"
    assert reminders.summarize([quiz, exam], NOW)[0] == "2 tasks due soon"


# ---------------------------------------------------------------- calendar export
def unfold(text):
    return text.replace("\r\n ", "")


def test_ics_structure_and_escaping():
    stamp = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)
    timed = task("2026-10-06", "Quiz 7; part, two", kind="quiz", time="14:40", notes="Bring a pencil\nand calculator")
    allday = task("2026-10-08", "Essay")
    exam = task("2026-10-09", "Midterm", kind="exam", time="18:00")
    text = ics.to_ics([allday, timed, exam], now=stamp)

    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    flat = unfold(text)
    assert flat.count("BEGIN:VEVENT") == 3
    assert "SUMMARY:[CS 150] Quiz 7\\; part\\, two" in flat
    assert "Bring a pencil\\nand calculator" in flat
    assert "DTSTART:20261006T141000\r\nDTEND:20261006T144000" in flat  # 30 minutes ending at the deadline
    assert "DTSTART;VALUE=DATE:20261008\r\nDTEND;VALUE=DATE:20261009" in flat
    assert "DTSTART:20261009T180000\r\nDTEND:20261009T200000" in flat  # exams start at their time
    assert f"UID:{timed.id}@school-todo" in flat
    assert "DTSTAMP:20261001T120000Z" in flat


def test_ics_folds_long_unicode_lines():
    long = task("2026-10-06", "Résumé workshop " * 12)
    lines = ics.to_ics([long]).split("\r\n")
    assert all(len(line.encode()) <= 75 for line in lines)
    assert "Résumé workshop " * 3 in unfold("\r\n".join(lines))
