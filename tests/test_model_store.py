import csv
import json
from datetime import date

import pytest

from school_todo.model import Task, format_time, minutes_label, semester_label, short_date
from school_todo.store import TaskStore


def make(**overrides):
    values = {"due": "2026-10-06", "course": "CS 150", "kind": "assignment", "title": "Project 1"}
    values.update(overrides)
    return Task(**values)


def test_task_validates_fields():
    with pytest.raises(ValueError):
        make(due="10/06/2026")
    with pytest.raises(ValueError):
        make(kind="homework")
    with pytest.raises(ValueError):
        make(title="   ")


def test_task_defaults():
    task = make(kind="quiz")
    assert task.estimate == 45
    assert task.due_time == "23:59"
    assert task.checkable
    assert not make(kind="exam").checkable
    assert make(minutes=10).estimate == 10


def test_formatting_helpers():
    assert format_time("17:05") == "5:05 PM"
    assert format_time("bad") is None
    assert minutes_label(0) == "0 min"
    assert minutes_label(45) == "45 min"
    assert minutes_label(120) == "2 h"
    assert minutes_label(135) == "2 h 15 min"
    assert short_date(date(2026, 10, 6)) == "Oct 6"
    assert semester_label(date(2026, 9, 1)) == "Fall 2026"
    assert semester_label(date(2027, 2, 1)) == "Spring 2027"
    assert semester_label(date(2027, 7, 1)) == "Summer 2027"


def test_store_round_trip(tmp_path):
    path = tmp_path / "tasks.json"
    store = TaskStore(path)
    first, second = make(), make(title="Quiz 1", kind="quiz", due="2026-09-30")
    store.add(first, second)
    store.set_done(first.id, True)

    reloaded = TaskStore(path)
    assert [t.title for t in reloaded.tasks] == ["Project 1", "Quiz 1"]
    assert reloaded.get(first.id).done is True
    assert json.loads(path.read_text())["version"] == 1


def test_exams_cannot_be_marked_done(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    exam = make(kind="exam", title="Midterm")
    store.add(exam)
    store.set_done(exam.id, True)
    assert store.get(exam.id).done is False


def test_remove_and_course_order(tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    a = make(course="HIST 210", due="2026-10-10")
    b = make(course="BIO 101", due="2026-09-01")
    c = make(course="CS 150")
    store.add(a, b, c)
    assert store.courses() == ["BIO 101", "CS 150", "HIST 210"]
    assert store.remove(b.id) == [b]
    assert store.courses() == ["CS 150", "HIST 210"]


def test_corrupt_file_is_preserved(tmp_path):
    path = tmp_path / "tasks.json"
    path.write_text("{not json")
    with pytest.raises(RuntimeError):
        TaskStore(path)
    assert (tmp_path / "tasks.corrupt.json").exists()
    assert TaskStore(path).tasks == []


def test_export_csv_round_trips_through_importer(tmp_path):
    from school_todo import importer

    store = TaskStore(tmp_path / "tasks.json")
    store.add(make(time="17:00", minutes=90, notes="zip it"))
    out = tmp_path / "export.csv"
    assert store.export_csv(out) == 1
    rows = list(csv.DictReader(out.open(encoding="utf-8")))
    assert rows[0]["due_date"] == "2026-10-06"
    assert rows[0]["estimated_minutes"] == "90"

    found = importer.analyze_files([str(out)], [], use_model=False).items
    assert [(f.due, f.course, f.kind, f.title, f.time, f.minutes) for f in found] == [
        ("2026-10-06", "CS 150", "assignment", "Project 1", "17:00", 90)
    ]
