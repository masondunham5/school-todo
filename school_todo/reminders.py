"""Desktop reminders for work that is due soon, using each OS's own notifications.

No extra packages: Windows uses PowerShell's built-in toast API, macOS uses
osascript, and Linux uses notify-send when it is installed. Reminders only fire
while the app is open; the in-app toast shows them too.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Iterable
from datetime import datetime, time, timedelta

from .model import Task, format_time

# Windows PowerShell's own app ID, so toasts work without registering an app.
_POWERSHELL_APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
_WINDOWS_TOAST = r"""
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$text = $xml.GetElementsByTagName('text')
$text.Item(0).AppendChild($xml.CreateTextNode($env:SCHOOL_TODO_TITLE)) > $null
$text.Item(1).AppendChild($xml.CreateTextNode($env:SCHOOL_TODO_BODY)) > $null
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:SCHOOL_TODO_APP).Show($toast)
"""


def due_at(task: Task) -> datetime:
    hour, minute = (int(part) for part in task.due_time.split(":"))
    return datetime.combine(task.due_date, time(hour, minute))


def reminder_key(task: Task) -> str:
    """Changes when the due date or time changes, so a rescheduled task reminds again."""
    return f"{task.id}@{task.due}T{task.due_time}"


def due_soon(tasks: Iterable[Task], now: datetime, hours: int, already: Iterable[str] = ()) -> list[Task]:
    """Open tasks (and exams) due between now and `hours` from now that haven't been reminded yet."""
    sent = set(already)
    horizon = now + timedelta(hours=hours)
    picked = [t for t in tasks if not t.done and now <= due_at(t) <= horizon and reminder_key(t) not in sent]
    return sorted(picked, key=due_at)


def when_text(task: Task, now: datetime) -> str:
    due = due_at(task)
    day = (
        "today"
        if due.date() == now.date()
        else "tomorrow"
        if due.date() == now.date() + timedelta(days=1)
        else f"{due:%A}"
    )
    return f"{day} at {format_time(task.due_time)}"


def summarize(tasks: list[Task], now: datetime) -> tuple[str, str]:
    """A notification title and body for one or more tasks."""
    first = tasks[0]
    if len(tasks) == 1:
        verb = "Exam" if first.kind == "exam" else "Due"
        return f"{verb} {when_text(first, now)}", f"{first.course}: {first.title}"
    names = ", ".join(t.title for t in tasks[:3]) + (f", +{len(tasks) - 3} more" if len(tasks) > 3 else "")
    return f"{len(tasks)} tasks due soon", f"Next: {first.title} ({when_text(first, now)}). Also: {names}"


def notify(title: str, body: str) -> bool:
    """Show a native notification without blocking. Returns False if none could be shown."""
    try:
        if sys.platform == "win32":
            env = dict(os.environ, SCHOOL_TODO_TITLE=title, SCHOOL_TODO_BODY=body, SCHOOL_TODO_APP=_POWERSHELL_APP_ID)
            subprocess.Popen(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-Command",
                    _WINDOWS_TOAST,
                ],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return True
        if sys.platform == "darwin":
            script = "on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv)\nend run"
            subprocess.Popen(
                ["osascript", "-e", script, title, body], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            return True
        if shutil.which("notify-send"):
            subprocess.Popen(["notify-send", "--app-name=School To Do", title, body])
            return True
    except OSError:
        pass
    return False
