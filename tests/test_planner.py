from datetime import date

from school_todo.model import Task
from school_todo.planner import active_courses, day_label, filter_tasks, group_by_day, week_load, week_start

TODAY = date(2026, 10, 7)  # a Wednesday
WEEK = week_start(TODAY)


def task(due, title="Task", course="CS 150", kind="assignment", done=False, **kw):
    return Task(due=due, course=course, kind=kind, title=title, done=done, **kw)


TASKS = [
    task("2026-10-01", "Old project"),
    task("2026-10-02", "Old exam", kind="exam"),
    task("2026-10-03", "Finished", done=True),
    task("2026-10-07", "Due today", minutes=30),
    task("2026-10-09", "Lab 5", kind="lab", course="BIO 101"),
    task("2026-10-20", "Later quiz", kind="quiz"),
]


def titles(tasks):
    return [t.title for t in tasks]


def view(name, **kw):
    return titles(filter_tasks(TASKS, name, today=TODAY, week=WEEK, **kw))


def test_week_start_is_monday():
    assert week_start(TODAY) == date(2026, 10, 5)


def test_views():
    assert view("Overdue") == ["Old project"]  # exams are reminders, never "overdue"
    assert view("Upcoming") == ["Due today", "Lab 5", "Later quiz"]
    assert view("This Week") == ["Due today", "Lab 5"]
    assert view("Completed") == ["Finished"]


def test_course_and_search_filters():
    assert view("Upcoming", course="BIO 101") == ["Lab 5"]
    assert view("Upcoming", query="lab bio") == ["Lab 5"]
    assert view("Upcoming", query="nothing like this") == []


def test_day_labels_and_grouping():
    assert day_label(TODAY, TODAY) == "Today"
    assert day_label(date(2026, 10, 8), TODAY) == "Tomorrow"
    assert day_label(date(2026, 10, 6), TODAY) == "Yesterday"
    assert day_label(date(2026, 10, 20), TODAY) == "Tuesday, Oct 20"
    assert day_label(date(2027, 1, 5), TODAY) == "Tuesday, Jan 5, 2027"
    groups = group_by_day(TASKS[3:], TODAY)
    assert [name for name, _ in groups] == ["Today", "Friday, Oct 9", "Tuesday, Oct 20"]


def test_week_load_counts_only_open_work():
    load = week_load(TASKS, WEEK)
    assert load.open_tasks == 2
    assert load.minutes == 30 + 120
    assert load.by_day[date(2026, 10, 9)] == (120, 1)
    assert load.by_course["BIO 101"]["kinds"] == {"lab": 1}
    assert load.busiest_minutes == 120


def test_finished_classes_leave_the_sidebar():
    old, new = task("2026-08-01", course="OLD 100"), task("2026-10-10", course="NEW 200")
    assert active_courses([old, new], TODAY) == ["NEW 200"]
    assert active_courses([old], TODAY) == ["OLD 100"]  # never leave the sidebar empty
