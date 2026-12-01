from datetime import date
from pathlib import Path

from school_todo import importer
from school_todo.importer import parse_date_input

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_parse_time():
    assert importer.parse_time("5pm") == "17:00"
    assert importer.parse_time("11:59 P.M.") == "23:59"
    assert importer.parse_time("17:30") == "17:30"
    assert importer.parse_time("noon") == "12:00"
    assert importer.parse_time("no time here") is None


def test_find_dates_formats():
    text = "Due 2026-10-06, Oct 7, 8th of October, and 10/9"
    assert [(h.month, h.day) for h in importer.find_dates(text)] == [(10, 6), (10, 7), (10, 8), (10, 9)]


def test_find_dates_ignores_scores():
    assert importer.find_dates("Worth 8/10 points") == []


def test_year_guesser_uses_document_year():
    years = importer.YearGuesser("Fall 2026 schedule. Final on Dec 14, 2026.", today=date(2026, 8, 20))
    assert years.resolve(9, 3) == date(2026, 9, 3)
    assert years.resolve(1, 10) == date(2027, 1, 10)


def test_guess_kind_and_course():
    assert importer.guess_kind("Midterm exam") == "exam"
    assert importer.guess_kind("Lab 4 report") == "lab"
    assert importer.guess_kind("Homework 3") == "assignment"
    assert importer.guess_course("CS 150 Syllabus", "syllabus.pdf", []) == "CS 150"
    assert importer.normalize_course("cs150", ["CS 150"]) == "CS 150"


def test_similar_titles():
    assert importer.similar_titles("Quiz 3 Lists and Files", "Quiz 3 Lists & Files")
    assert not importer.similar_titles("Quiz 3", "Quiz 4")


def test_chunk_blocks_splits_long_lines():
    chunks = importer.chunk_blocks(["x" * 120], limit=50)
    assert all(len(c) <= 50 for c in chunks)
    assert "".join(chunks) == "x" * 120


def test_csv_import_without_model():
    result = importer.analyze_files([str(EXAMPLES / "sample_schedule.csv")], [], use_model=False)
    assert len(result.items) == 8
    by_title = {f.title: f for f in result.items}
    lab = by_title["Lab 1 - Microscopy"]
    assert (lab.due, lab.course, lab.kind, lab.time, lab.confidence) == (
        "2026-09-09",
        "BIO 101",
        "lab",
        "14:40",
        "high",
    )
    assert by_title["Midterm 1"].kind == "exam"
    assert by_title["Primary source essay"].minutes == 240


def test_text_syllabus_pattern_matching(tmp_path):
    syllabus = tmp_path / "HIST 210 syllabus.txt"
    syllabus.write_text(
        "HIST 210 - American History, Fall 2026\n"
        "Office hours: Tuesdays\n"
        "Sep 14: Quiz 1 on the Early Republic\n"
        "Nov 26: Thanksgiving - no class\n"
        "Paper 2 due Oct 30 by 5pm\n",
        encoding="utf-8",
    )
    result = importer.analyze_files([str(syllabus)], [], use_model=False, today=date(2026, 9, 1))
    found = {(f.due, f.kind) for f in result.items}
    assert ("2026-09-14", "quiz") in found
    assert ("2026-10-30", "assignment") in found
    assert all("Thanksgiving" not in f.title for f in result.items)
    paper = next(f for f in result.items if f.due == "2026-10-30")
    assert paper.time == "17:00"
    assert paper.course == "HIST 210"


def test_unsupported_file_reports_message(tmp_path):
    odd = tmp_path / "notes.xyz"
    odd.write_text("Oct 6 quiz")
    result = importer.analyze_files([str(odd)], [], use_model=False)
    assert not result.items
    assert "isn't supported" in result.messages[0]


def test_parse_date_input():
    today = date(2026, 9, 1)
    assert parse_date_input("2026-10-06", today) == date(2026, 10, 6)
    assert parse_date_input("Oct 6", today) == date(2026, 10, 6)
    assert parse_date_input("10/6", today) == date(2026, 10, 6)
    assert parse_date_input("tomorrow", today) == date(2026, 9, 2)
    assert parse_date_input("someday", today) is None
