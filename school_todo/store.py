"""JSON-file persistence. Everything lives in one file on this computer."""
from __future__ import annotations

import csv
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Iterable

from .model import Task

APP_DIR_NAME = "School To Do"
SCHEMA_VERSION = 1
CSV_FIELDS = ("due_date", "due_time", "course", "type", "title", "estimated_minutes", "notes", "done")


def default_data_dir() -> Path:
    """Per-user data folder. Override with the SCHOOL_TODO_HOME environment variable."""
    override = os.getenv("SCHOOL_TODO_HOME")
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        return Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / APP_DIR_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    return Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "school-todo"


class TaskStore:
    """Loads, mutates and saves the task list. Every mutation is saved immediately."""

    def __init__(self, path: Path | None = None):
        self.path = path or default_data_dir() / "tasks.json"
        self.tasks: list[Task] = []
        self.load()

    # ---------------------------------------------------------------- io
    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.tasks = []
            return
        except (OSError, json.JSONDecodeError) as error:
            # Keep the unreadable file for the user instead of overwriting it.
            backup = self.path.with_suffix(".corrupt.json")
            try:
                self.path.replace(backup)
            except OSError:
                pass
            raise RuntimeError(f"Your task file couldn't be read and was moved to {backup.name}.") from error
        self.tasks = []
        for raw in data.get("tasks", []):
            try:
                self.tasks.append(Task.from_dict(raw))
            except (TypeError, ValueError):
                continue

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"version": SCHEMA_VERSION, "tasks": [t.to_dict() for t in self.tasks]}, indent=2)
        # Write to a temp file then swap it in, so a crash never leaves a half-written file.
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".tasks-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    # ---------------------------------------------------------------- queries
    def get(self, task_id: str) -> Task | None:
        return next((t for t in self.tasks if t.id == task_id), None)

    def courses(self) -> list[str]:
        """Course names in first-seen order of their earliest task."""
        seen: dict[str, str] = {}
        for task in sorted(self.tasks, key=Task.sort_key):
            seen.setdefault(task.course, task.due)
        return list(seen)

    # ---------------------------------------------------------------- mutations
    def add(self, *tasks: Task) -> None:
        self.tasks.extend(tasks)
        self.save()

    def update(self, task: Task) -> None:
        for i, existing in enumerate(self.tasks):
            if existing.id == task.id:
                self.tasks[i] = task
                break
        else:
            self.tasks.append(task)
        self.save()

    def remove(self, *task_ids: str) -> list[Task]:
        ids = set(task_ids)
        removed = [t for t in self.tasks if t.id in ids]
        self.tasks = [t for t in self.tasks if t.id not in ids]
        self.save()
        return removed

    def set_done(self, task_id: str, done: bool) -> None:
        task = self.get(task_id)
        if task and task.checkable:
            task.done = done
            self.save()

    # ---------------------------------------------------------------- csv
    def export_csv(self, path: Path, tasks: Iterable[Task] | None = None) -> int:
        rows = sorted(tasks if tasks is not None else self.tasks, key=Task.sort_key)
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(CSV_FIELDS)
            for t in rows:
                writer.writerow([t.due, t.time or "", t.course, t.kind, t.title,
                                 "" if t.minutes is None else t.minutes, t.notes, "yes" if t.done else ""])
        return len(rows)
