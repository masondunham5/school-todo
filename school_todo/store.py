"""JSON-file persistence. Everything lives in one file on this computer."""

from __future__ import annotations

import contextlib
import csv
import json
import os
import sys
import tempfile
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path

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


def atomic_write(path: Path, text: str) -> None:
    """Write to a temp file then swap it in, so a crash never leaves a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}-", suffix=path.suffix)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


@dataclass
class Settings:
    """User preferences, saved next to tasks.json."""

    theme: str = "system"  # system, light, or dark
    reminders: bool = True
    reminder_hours: int = 24  # notify when something is due within this many hours
    notified: list[str] = field(default_factory=list)  # reminder keys already sent
    path: Path | None = field(default=None, repr=False, compare=False)

    @classmethod
    def load(cls, path: Path | None = None) -> Settings:
        path = path or default_data_dir() / "settings.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = {}
        settings = cls(path=path)
        if raw.get("theme") in ("system", "light", "dark"):
            settings.theme = raw["theme"]
        settings.reminders = bool(raw.get("reminders", settings.reminders))
        with contextlib.suppress(TypeError, ValueError):
            settings.reminder_hours = max(1, min(168, int(raw.get("reminder_hours", settings.reminder_hours))))
        settings.notified = [str(k) for k in raw.get("notified", [])][-500:]
        return settings

    def save(self) -> None:
        if self.path is None:
            return
        data = {k: v for k, v in asdict(self).items() if k != "path"}
        data["notified"] = data["notified"][-500:]
        atomic_write(self.path, json.dumps(data, indent=2))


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
            with contextlib.suppress(OSError):
                self.path.replace(backup)
            raise RuntimeError(f"Your task file couldn't be read and was moved to {backup.name}.") from error
        self.tasks = []
        for raw in data.get("tasks", []):
            try:
                self.tasks.append(Task.from_dict(raw))
            except (TypeError, ValueError):
                continue

    def save(self) -> None:
        atomic_write(
            self.path, json.dumps({"version": SCHEMA_VERSION, "tasks": [t.to_dict() for t in self.tasks]}, indent=2)
        )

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
                writer.writerow(
                    [
                        t.due,
                        t.time or "",
                        t.course,
                        t.kind,
                        t.title,
                        "" if t.minutes is None else t.minutes,
                        t.notes,
                        "yes" if t.done else "",
                    ]
                )
        return len(rows)
