"""Export tasks as an iCalendar (.ics) file for Google Calendar, Outlook, or Apple Calendar."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta, timezone

from . import __version__
from .model import Task, estimate_label, format_time
from .theme import TYPES

PRODID = f"-//School To Do//{__version__}//EN"


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\n").replace("\n", "\\n")


def _fold(line: str) -> list[str]:
    """RFC 5545: lines longer than 75 octets continue on the next line after a space."""
    out: list[str] = []
    current = ""
    for char in line:
        if len((current + char).encode("utf-8")) > (75 if not out else 74):
            out.append(current)
            current = char
        else:
            current += char
    out.append(current)
    return [out[0]] + [" " + part for part in out[1:]]


def _event(task: Task, stamp: str) -> list[str]:
    label = TYPES[task.kind][0].title()
    details = [f"{label} for {task.course}"]
    if task.checkable and task.estimate:
        details.append(f"Estimated time: {estimate_label(task.estimate).lstrip('~ ')}")
    if task.notes:
        details.append(task.notes)
    lines = [
        "BEGIN:VEVENT",
        f"UID:{task.id}@school-todo",
        f"DTSTAMP:{stamp}",
        f"SUMMARY:{_escape(f'[{task.course}] {task.title}')}",
        f"DESCRIPTION:{_escape(chr(10).join(details))}",
        f"CATEGORIES:{_escape(label)}",
    ]
    if task.time:
        due = datetime.combine(task.due_date, datetime.strptime(task.time, "%H:%M").time())
        if task.kind == "exam":  # an exam's time is when it starts
            start, end = due, due + timedelta(hours=2)
        else:  # a short block that ends at the deadline
            start, end = due - timedelta(minutes=30), due
        lines += [f"DTSTART:{start:%Y%m%dT%H%M%S}", f"DTEND:{end:%Y%m%dT%H%M%S}"]
        trigger, when = "-PT24H", f"at {format_time(task.time)}"
    else:  # due by end of day: an all-day event
        lines += [
            f"DTSTART;VALUE=DATE:{task.due_date:%Y%m%d}",
            f"DTEND;VALUE=DATE:{task.due_date + timedelta(days=1):%Y%m%d}",
        ]
        trigger, when = "-PT12H", "today"
    lines += [
        "TRANSP:TRANSPARENT",
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        f"DESCRIPTION:{_escape(f'{task.title} is due {when}')}",
        f"TRIGGER:{trigger}",
        "END:VALARM",
        "END:VEVENT",
    ]
    return lines


def to_ics(tasks: Iterable[Task], now: datetime | None = None) -> str:
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN", "X-WR-CALNAME:School To Do"]
    for task in sorted(tasks, key=Task.sort_key):
        lines += _event(task, stamp)
    lines.append("END:VCALENDAR")
    return "\r\n".join(folded for line in lines for folded in _fold(line)) + "\r\n"
