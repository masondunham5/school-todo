"""View logic with no UI: filtering, grouping, and weekly workload summaries."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta

from .model import Task, semester_label

VIEWS = ("Overdue", "Upcoming", "This Week", "Completed")
FINISHED_AFTER_DAYS = 21  # a class leaves the sidebar three weeks after its last deadline


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def matches(task: Task, query: str) -> bool:
    if not query:
        return True
    haystack = f"{task.course} {task.title} {task.kind} {task.notes}".lower()
    return all(word in haystack for word in query.lower().split())


def filter_tasks(
    tasks: Iterable[Task], view: str, *, today: date, week: date, course: str | None = None, query: str = ""
) -> list[Task]:
    week_end = week + timedelta(days=6)
    out = []
    for task in tasks:
        if course and task.course != course:
            continue
        if not matches(task, query):
            continue
        due = task.due_date
        if view == "Overdue" and not (due < today and not task.done and task.checkable):
            continue
        if view == "Upcoming" and (due < today or task.done):
            continue
        if view == "This Week" and not (week <= due <= week_end):
            continue
        if view == "Completed" and not task.done:
            continue
        out.append(task)
    return sorted(out, key=Task.sort_key)


def day_label(due: date, today: date) -> str:
    if due == today:
        return "Today"
    if due == today + timedelta(days=1):
        return "Tomorrow"
    if due == today - timedelta(days=1):
        return "Yesterday"
    label = f"{due:%A, %b} {due.day}"
    return label if due.year == today.year else f"{label}, {due.year}"


def group_by_day(tasks: Iterable[Task], today: date) -> list[tuple[str, list[Task]]]:
    groups: dict[date, list[Task]] = {}
    for task in sorted(tasks, key=Task.sort_key):
        groups.setdefault(task.due_date, []).append(task)
    return [(day_label(day, today), items) for day, items in groups.items()]


def active_courses(tasks: list[Task], today: date) -> list[str]:
    """Courses with a deadline in the last three weeks or later. Falls back to all courses."""
    order: dict[str, date] = {}
    for task in sorted(tasks, key=Task.sort_key):
        order.setdefault(task.course, task.due_date)
    cutoff = today - timedelta(days=FINISHED_AFTER_DAYS)
    active = [c for c in order if any(t.course == c and t.due_date >= cutoff for t in tasks)]
    return active or list(order)


ALL_TERMS = "All terms"
_SEASON_ORDER = {"Spring": 0, "Summer": 1, "Fall": 2}


def term_sort_key(label: str) -> tuple[int, int]:
    season, _, year = label.partition(" ")
    return (int(year), _SEASON_ORDER.get(season, 0)) if year.isdigit() else (0, 0)


def terms(tasks: Iterable[Task]) -> list[str]:
    """Semesters that have tasks, newest first."""
    return sorted({semester_label(t.due_date) for t in tasks}, key=term_sort_key, reverse=True)


def default_term(tasks: list[Task], today: date) -> str:
    """The current semester if it has tasks, otherwise the newest one that does."""
    current = semester_label(today)
    available = terms(tasks)
    if not available or current in available:
        return current
    return available[0]


def in_term(tasks: Iterable[Task], term: str) -> list[Task]:
    if term == ALL_TERMS:
        return list(tasks)
    return [t for t in tasks if semester_label(t.due_date) == term]


@dataclass
class WeekLoad:
    start: date
    open_tasks: int = 0
    exams: int = 0
    prep: int = 0
    minutes: int = 0
    by_day: dict[date, tuple[int, int]] = field(default_factory=dict)  # day -> (minutes, count)
    by_course: dict[str, dict] = field(default_factory=dict)  # course -> {"minutes", "kinds": {kind: n}}

    @property
    def busiest_minutes(self) -> int:
        return max((m for m, _ in self.by_day.values()), default=0)


def week_load(tasks: Iterable[Task], start: date) -> WeekLoad:
    """Open (not completed) work due in the 7 days from `start`."""
    load = WeekLoad(start=start, by_day={start + timedelta(days=i): (0, 0) for i in range(7)})
    end = start + timedelta(days=6)
    for task in sorted(tasks, key=Task.sort_key):
        if task.done or not (start <= task.due_date <= end):
            continue
        if task.kind == "exam":
            load.exams += 1
        elif task.kind == "prep":
            load.prep += 1
        else:
            load.open_tasks += 1
        load.minutes += task.estimate
        minutes, count = load.by_day[task.due_date]
        load.by_day[task.due_date] = (minutes + task.estimate, count + 1)
        entry = load.by_course.setdefault(task.course, {"minutes": 0, "kinds": {}})
        entry["minutes"] += task.estimate
        entry["kinds"][task.kind] = entry["kinds"].get(task.kind, 0) + 1
    return load
