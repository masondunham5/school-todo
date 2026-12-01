"""The task model and small formatting helpers shared by the UI and storage."""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, time as dtime

KINDS = ("assignment", "quiz", "exam", "lab", "exercise", "prep")

# Default effort per task type, in minutes. Exams are reminders, not checklist work.
DEFAULT_MINUTES = {"assignment": 120, "quiz": 45, "exam": 0, "lab": 120, "exercise": 60, "prep": 60}
DEFAULT_DUE_TIME = "23:59"


def new_id() -> str:
    return uuid.uuid4().hex[:12]


@dataclass
class Task:
    due: str                    # ISO date, YYYY-MM-DD
    course: str
    kind: str                   # one of KINDS
    title: str
    time: str | None = None     # 24-hour HH:MM, None means "end of day"
    minutes: int | None = None  # None means "use the default for this kind"
    notes: str = ""
    done: bool = False
    id: str = field(default_factory=new_id)

    def __post_init__(self) -> None:
        date.fromisoformat(self.due)  # raises ValueError on bad dates
        if self.kind not in KINDS:
            raise ValueError(f"Unknown task type: {self.kind!r}")
        self.title = self.title.strip()
        self.course = " ".join(self.course.split())
        if not self.title or not self.course:
            raise ValueError("A task needs a title and a course.")

    @property
    def due_date(self) -> date:
        return date.fromisoformat(self.due)

    @property
    def checkable(self) -> bool:
        """Exams are reminder cards and are intentionally not checkable."""
        return self.kind != "exam"

    @property
    def estimate(self) -> int:
        return DEFAULT_MINUTES[self.kind] if self.minutes is None else self.minutes

    @property
    def due_time(self) -> str:
        return self.time or DEFAULT_DUE_TIME

    def sort_key(self) -> tuple:
        return (self.due, self.due_time, self.course, self.title.lower())

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Task":
        known = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        return cls(**known)


# ---------------------------------------------------------------- formatting
def format_time(hhmm: str | None) -> str | None:
    """'17:00' -> '5:00 PM'."""
    if not hhmm:
        return None
    try:
        t = dtime.fromisoformat(hhmm)
    except ValueError:
        return None
    return t.strftime("%I:%M %p").lstrip("0")


def minutes_label(minutes: int) -> str:
    if not minutes:
        return "0 min"
    hours, rest = divmod(minutes, 60)
    if hours and rest:
        return f"{hours} h {rest} min"
    return f"{hours} h" if hours else f"{rest} min"


def estimate_label(minutes: int) -> str:
    return f"~ {minutes_label(minutes)}" if minutes else "No estimate"


def short_date(d: date) -> str:
    """'Oct 6' without platform-specific strftime flags."""
    return f"{d:%b} {d.day}"


def long_date(d: date) -> str:
    """'October 6'."""
    return f"{d:%B} {d.day}"


def semester_label(today: date) -> str:
    if today.month >= 8:
        return f"Fall {today.year}"
    if today.month <= 5:
        return f"Spring {today.year}"
    return f"Summer {today.year}"
