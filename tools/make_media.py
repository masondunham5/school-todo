"""Regenerate the README screenshots and demo GIF from demo data.

    pip install pillow
    python tools/make_media.py

Runs on Windows or macOS (it captures the screen). The app window briefly opens on top
of everything; don't move the mouse over it while it runs. Your real tasks are untouched:
the demo uses a temporary data folder.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
sys.path.insert(0, str(ROOT))
os.environ["SCHOOL_TODO_HOME"] = tempfile.mkdtemp(prefix="school-todo-demo-")

from PIL import Image, ImageGrab  # noqa: E402

from school_todo import importer, reminders, theme  # noqa: E402
from school_todo.app import App  # noqa: E402
from school_todo.dialogs import ImportReview  # noqa: E402
from school_todo.model import Task  # noqa: E402
from school_todo.store import Settings, TaskStore  # noqa: E402

GIF_WIDTH = 900


def demo_tasks() -> list[Task]:
    today = date.today()

    def d(n: int) -> str:
        return (today + timedelta(days=n)).isoformat()

    return [
        Task(d(-2), "CS 150", "assignment", "Project 3 - Inventory Tracker", time="23:59", minutes=180),
        Task(d(-1), "BIO 101", "lab", "Lab 6 - Enzyme Kinetics", done=True),
        Task(d(0), "CS 150", "quiz", "Quiz 7 - Dictionaries", time="14:40"),
        Task(d(0), "HIST 210", "prep", "Read chapters 9 and 10", minutes=75, notes="Focus on the primary sources"),
        Task(d(1), "BIO 101", "exercise", "Problem Set 8"),
        Task(d(2), "MATH 220", "assignment", "Homework 11 - Eigenvalues", time="17:00", minutes=150),
        Task(d(3), "HIST 210", "exam", "Midterm 2", time="18:00"),
        Task(d(4), "CS 150", "lab", "Lab 10 - Recursion"),
        Task(d(5), "MATH 220", "quiz", "Quiz 9"),
        Task(d(8), "HIST 210", "assignment", "Primary source essay", minutes=240),
        Task(d(9), "BIO 101", "quiz", "Quiz: Cellular Respiration"),
        Task(d(12), "CS 150", "assignment", "Project 4 - Web Scraper", minutes=240),
    ]


def demo_csv() -> Path:
    """The sample schedule with its dates moved to start a week from today."""
    import csv

    source = ROOT / "examples" / "sample_schedule.csv"
    rows = list(csv.DictReader(source.open(encoding="utf-8")))
    first = min(date.fromisoformat(r["due_date"]) for r in rows)
    shift = date.today() + timedelta(days=7) - first
    for row in rows:
        row["due_date"] = (date.fromisoformat(row["due_date"]) + shift).isoformat()
    out = Path(os.environ["SCHOOL_TODO_HOME"]) / "syllabus.csv"
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return out


def main() -> None:
    reminders.notify = lambda title, body: True  # stay quiet while recording
    theme.enable_crisp_windows_rendering()
    store = TaskStore()
    store.add(*demo_tasks())
    settings = Settings.load()
    settings.theme, settings.reminders = "light", False
    app = App(store, settings)
    app.geometry("1320x820+40+40")
    frames: list[tuple[Image.Image, int]] = []

    def grab(widget=None) -> Image.Image:
        widget = widget or app
        widget.attributes("-topmost", True)
        widget.lift()
        for _ in range(6):
            widget.update()
            time.sleep(0.02)
        x, y = widget.winfo_rootx(), widget.winfo_rooty()
        return ImageGrab.grab(bbox=(x, y, x + widget.winfo_width(), y + widget.winfo_height()), all_screens=True)

    def frame(ms: int, widget=None) -> None:
        image = grab(widget)
        if widget is not None:  # center a dialog on a canvas the size of the main window
            canvas = grab().copy()
            canvas.paste(image, ((canvas.width - image.width) // 2, (canvas.height - image.height) // 2))
            image = canvas
        frames.append((image, ms))

    def wait(ms: int) -> None:
        end = time.monotonic() + ms / 1000
        while time.monotonic() < end:
            app.update()
            time.sleep(0.01)

    app.update()
    wait(400)
    grab().save(DOCS / "upcoming.png")
    frame(1600)

    # Keyboard: move down twice, check one off
    for _ in range(2):
        app.focus_force()
        app.event_generate("<Down>")
        frame(500)
    app.event_generate("<space>")
    frame(250)
    for _ in range(5):
        wait(70)
        frame(70)
    wait(500)
    frame(1000)

    # Import a syllabus (dates shifted to the coming weeks so nothing shows as overdue)
    result = importer.analyze_files([str(demo_csv())], app.courses(), use_model=False)
    review = ImportReview(app, result)
    review.win.geometry(f"1180x700+{app.winfo_rootx() + 70}+{app.winfo_rooty() + 60}")
    wait(300)
    grab(review.win).save(DOCS / "import-review.png")
    frame(2200, review.win)
    review.do_import()
    wait(200)
    frame(1400)

    # Weekly load
    app.toast_frame.place_forget()
    app.go(view="Load")
    wait(200)
    grab().save(DOCS / "weekly-load.png")
    frame(2000)

    # Dark mode
    settings.theme = "dark"
    app.apply_settings("light")
    app.go(view="Upcoming")
    wait(300)
    grab().save(DOCS / "dark-mode.png")
    frame(2200)

    app.destroy()
    scale = GIF_WIDTH / frames[0][0].width
    size = (GIF_WIDTH, round(frames[0][0].height * scale))
    images = [img.convert("RGB").resize(size, Image.LANCZOS) for img, _ in frames]
    quantized = [img.quantize(colors=255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for img in images]
    quantized[0].save(
        DOCS / "demo.gif",
        save_all=True,
        append_images=quantized[1:],
        duration=[ms for _, ms in frames],
        loop=0,
        optimize=True,
    )
    print(f"Wrote {len(frames)} frames to {DOCS / 'demo.gif'} and screenshots to {DOCS}")


if __name__ == "__main__":
    main()
