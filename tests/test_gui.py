"""Drive the real Tk window: every view, dialog, and keyboard shortcut.

Skipped automatically when no display is available. On Linux CI it runs under xvfb.
"""

import time
import tkinter as tk
from datetime import date, timedelta
from pathlib import Path

import pytest

from school_todo import importer, planner, reminders, theme
from school_todo.model import Task
from school_todo.store import Settings, TaskStore

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def _retry(make, attempts=3):
    """Tk start-up can fail transiently when security software briefly locks its script files."""
    for attempt in range(attempts):
        try:
            return make()
        except tk.TclError as error:
            if "usable" not in str(error) or attempt == attempts - 1:
                raise
            time.sleep(0.5)
    raise AssertionError("unreachable")


def _display_available() -> bool:
    try:
        root = _retry(tk.Tk)
    except tk.TclError:
        return False
    root.destroy()
    return True


pytestmark = pytest.mark.skipif(not _display_available(), reason="no display for Tk")


def day(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


@pytest.fixture(scope="module")
def window(tmp_path_factory):
    """One window for the whole module: creating many Tk interpreters is slow and can be flaky."""
    from school_todo.app import App

    folder = tmp_path_factory.mktemp("gui")
    settings = Settings.load(folder / "settings.json")
    settings.theme, settings.reminders = "light", False
    app = _retry(lambda: App(TaskStore(folder / "tasks.json"), settings))
    yield app
    app.destroy()


@pytest.fixture
def app(window, tmp_path, monkeypatch):
    """Reset the shared window to fresh demo data before each test."""
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(reminders, "notify", lambda title, body: sent.append((title, body)) or True)
    store = TaskStore(tmp_path / "tasks.json")
    store.add(
        Task(day(-2), "CS 150", "assignment", "Overdue project"),
        Task(day(0), "CS 150", "quiz", "Quiz today", time="23:58"),
        Task(day(1), "BIO 101", "lab", "Lab tomorrow"),
        Task(day(3), "HIST 210", "exam", "Midterm", time="18:00"),
        Task(day(9), "BIO 101", "assignment", "Later essay", done=True),
    )
    settings = Settings.load(tmp_path / "settings.json")
    settings.theme = "light"
    theme.set_mode("light")
    window.store, window.settings = store, settings
    window.term = planner.default_term(store.tasks, date.today())
    window.course, window.view, window.selected_id = None, "Upcoming", None
    window.week = planner.week_start(date.today())
    window.rebuild()
    window.sent_notifications = sent
    window.update()
    yield window
    for child in window.winfo_children():
        if isinstance(child, tk.Toplevel):
            child.destroy()
    window.update()


def titles(app):
    return [card.task.title for card in app.live_cards()]


def press(app, key):
    app.focus_force()
    app.event_generate(key)
    app.update()


def test_views_and_filters(app):
    assert titles(app) == ["Quiz today", "Lab tomorrow", "Midterm"]
    app.go(view="Overdue")
    assert titles(app) == ["Overdue project"]
    app.go(view="Completed")
    assert titles(app) == ["Later essay"]
    app.go(view="Upcoming", course="BIO 101")
    assert titles(app) == ["Lab tomorrow"]
    app.go(view="Load", course=None)
    app.move(1)
    app.this_week()
    assert app.view == "Load"


def test_search(app):
    app.search_focus_in()
    app.query.set("lab")
    app.apply_search()
    assert titles(app) == ["Lab tomorrow"]
    app.clear_search()
    assert len(titles(app)) == 3


def test_keyboard_navigation_and_toggle(app):
    press(app, "<Down>")
    assert app.selected_id == app.live_cards()[0].task.id
    press(app, "<Down>")
    lab = app.store.get(app.selected_id)
    assert lab.title == "Lab tomorrow"
    press(app, "<space>")
    assert app.store.get(lab.id).done
    for _ in range(40):  # let the collapse animation finish
        app.after(15)
        app.update()
    assert "Lab tomorrow" not in titles(app)
    assert app.selected_id is not None  # selection moved to a neighbor
    press(app, "<Escape>")
    assert app.selected_id is None


def test_delete_and_undo(app):
    target = app.live_cards()[0].task
    app.delete_task(target)
    assert app.store.get(target.id) is None
    app.restore([target])
    assert app.store.get(target.id)


def test_add_dialog_with_repeat(app):
    from school_todo.dialogs import TaskDialog

    dialog = TaskDialog(app)
    dialog.title.insert(0, "Weekly reading")
    dialog.due.delete(0, "end")
    dialog.due.insert(0, "tomorrow")
    dialog.time.insert(0, "5pm")
    dialog.repeat.delete(0, "end")
    dialog.repeat.insert(0, "3")
    dialog.save()
    added = [t for t in app.store.tasks if t.title == "Weekly reading"]
    assert [t.due for t in added] == [day(1), day(8), day(15)]
    assert all(t.time == "17:00" for t in added)
    app.undo_add(added)
    assert not [t for t in app.store.tasks if t.title == "Weekly reading"]


def test_edit_dialog(app):
    from school_todo.dialogs import TaskDialog

    target = app.live_cards()[0].task
    dialog = TaskDialog(app, target)
    dialog.title.delete(0, "end")
    dialog.title.insert(0, "Renamed")
    dialog.save()
    assert app.store.get(target.id).title == "Renamed"


def test_import_review(app):
    from school_todo.dialogs import ImportReview

    result = importer.analyze_files([str(EXAMPLES / "sample_schedule.csv")], app.courses(), use_model=False)
    review = ImportReview(app, result)
    before = len(app.store.tasks)
    review.do_import()
    assert len(app.store.tasks) == before + 8


def test_terms(app):
    app.store.add(Task("2020-02-01", "OLD 100", "assignment", "Ancient history"))
    app.refresh()
    assert "Spring 2020" in app.term_box.cget("values")
    app.term_box.set("Spring 2020")
    app.on_term_selected()
    assert [b.cget("text").split("  ")[-1] for b in app.class_list.winfo_children()] == ["OLD 100"]
    app.go(view="Overdue")
    assert titles(app) == ["Ancient history"]


def test_dark_mode_rebuild_and_settings_dialog(app):
    from school_todo.dialogs import SettingsDialog

    dialog = SettingsDialog(app)
    dialog.mode.set("dark")
    dialog.save()
    assert theme.P.mode == "dark"
    assert app.cget("bg") == theme.DARK["bg"]
    assert app.settings.theme == "dark"
    assert len(titles(app)) == 3  # the list survived the rebuild


def test_reminders_fire_once(app):
    app.check_reminders(reschedule=False)
    assert len(app.sent_notifications) == 1
    assert "Quiz today" in app.sent_notifications[0][1]
    app.check_reminders(reschedule=False)
    assert len(app.sent_notifications) == 1


def test_welcome_screen(app):
    app.store.tasks = []
    app.refresh()
    labels = [w.cget("text") for w in app.body.winfo_children()[0].winfo_children() if isinstance(w, tk.Label)]
    assert "Welcome to School To Do" in labels
