"""Modal windows: the task editor, settings, import progress, and import review."""

from __future__ import annotations

import contextlib
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from collections import Counter
from dataclasses import replace
from datetime import date, timedelta
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont
from typing import TYPE_CHECKING, Any

from . import importer, reminders, theme
from .importer import parse_date_input
from .model import DEFAULT_MINUTES, KINDS, Task, format_time, new_id
from .theme import P, font

if TYPE_CHECKING:
    from .app import App


# ---------------------------------------------------------------- shared window plumbing
def open_dialog(app: App, title: str) -> tk.Toplevel:
    dialog = tk.Toplevel(app)
    dialog.withdraw()
    dialog.title(title)
    dialog.configure(bg=P.bg)
    dialog.resizable(False, False)
    dialog.transient(app)
    dialog.bind("<Escape>", lambda _e: dialog.destroy())
    return dialog


def present(app: App, dialog: tk.Toplevel, on_enter, focus: tk.Misc) -> None:
    dialog.bind("<Return>", lambda e: None if isinstance(e.widget, tk.Text) else on_enter())
    dialog.update_idletasks()
    w, h = dialog.winfo_reqwidth(), dialog.winfo_reqheight()
    x = app.winfo_rootx() + (app.winfo_width() - w) // 2
    y = app.winfo_rooty() + (app.winfo_height() - h) // 3
    dialog.geometry(f"+{max(x, 0)}+{max(y, 0)}")
    dialog.deiconify()
    theme.style_titlebar(dialog)
    try:
        dialog.wait_visibility()
        dialog.grab_set()
    except tk.TclError:
        pass
    focus.focus_set()
    if isinstance(focus, tk.Entry):
        focus.icursor("end")
        focus.select_range(0, "end")


def entry(parent, value="", width=46) -> tk.Entry:
    widget = tk.Entry(parent, width=width, **theme.entry_options())
    widget.insert(0, value)
    return widget


def field_label(parent, text, hint=""):
    row = tk.Frame(parent, bg=P.bg)
    tk.Label(row, text=text, bg=P.bg, fg=P.text, font=font(9, bold=True)).pack(side="left")
    if hint:
        tk.Label(row, text=hint, bg=P.bg, fg=P.text_faint, font=font(8)).pack(side="left", padx=(6, 0))
    return row


def flag_error(widget: Any) -> None:
    with contextlib.suppress(tk.TclError):
        widget.configure(highlightbackground=P.danger_border)


# ---------------------------------------------------------------- task editor
class TaskDialog:
    """Add a new task (task=None) or edit an existing one."""

    def __init__(self, app: App, task: Task | None = None):
        self.app, self.task = app, task
        editing = task is not None
        self.win = open_dialog(app, "Edit task" if editing else "Add task")

        header = tk.Frame(self.win, bg=P.surface)
        header.pack(fill="x")
        tk.Label(
            header, text="Edit task" if editing else "New task", bg=P.surface, fg=P.text, font=font(16, bold=True)
        ).pack(anchor="w", padx=25, pady=(20, 2))
        tk.Label(header, text="Saved only on this computer.", bg=P.surface, fg=P.text_muted, font=font(9)).pack(
            anchor="w", padx=25, pady=(0, 16)
        )

        form = tk.Frame(self.win, bg=P.bg)
        form.pack(fill="both", expand=True, padx=25, pady=(4, 0))
        form.columnconfigure(0, weight=1, uniform="col")
        form.columnconfigure(1, weight=1, uniform="col")

        default_course = app.course or (app.courses()[0] if app.courses() else "")
        t = task or Task(
            due=date.today().isoformat(), course=default_course or "Course", kind="assignment", title="New"
        )

        self.title = self._field(form, 0, 0, "Task name", entry(form, t.title if editing else ""), span=2)
        self.course = self._field(form, 2, 0, "Course", ttk.Combobox(form, values=app.courses(), font=font(10)))
        self.course.set(t.course if editing else default_course)
        self.kind = self._field(
            form, 2, 1, "Type", ttk.Combobox(form, values=list(KINDS), state="readonly", font=font(10))
        )
        self.kind.set(t.kind)
        self.kind.bind("<<ComboboxSelected>>", self._kind_changed)
        self.due = self._field(form, 4, 0, "Due date", entry(form, t.due, width=20), hint="e.g. 2026-10-06 or Oct 6")
        self.time = self._field(
            form, 4, 1, "Due time", entry(form, format_time(t.time) or "", width=20), hint="blank = 11:59 PM"
        )
        self.minutes = self._field(form, 6, 0, "Estimated minutes", entry(form, str(t.estimate), width=20))
        self._minutes_touched = editing and t.minutes is not None
        self.minutes.bind("<Key>", lambda _e: setattr(self, "_minutes_touched", True))
        if not editing:
            spin = tk.Spinbox(form, from_=1, to=20, width=6, buttonbackground=P.surface, **theme.entry_options())
            self.repeat = self._field(form, 6, 1, "Repeat weekly", spin, hint="1 = just once")
        field_label(form, "Notes").grid(row=8, column=0, columnspan=2, sticky="w", pady=(12, 4))
        self.notes = tk.Text(form, width=50, height=4, wrap="word", padx=6, pady=5, **theme.entry_options())
        self.notes.insert("1.0", t.notes if editing else "")
        self.notes.grid(row=9, column=0, columnspan=2, sticky="ew")

        actions = tk.Frame(self.win, bg=P.bg)
        actions.pack(fill="x", padx=25, pady=(18, 22))
        if editing:
            theme.button(actions, "Delete", self.delete, kind="danger").pack(side="left")
        theme.button(actions, "Save" if editing else "Add task", self.save, kind="primary").pack(side="right")
        theme.button(actions, "Cancel", self.win.destroy).pack(side="right", padx=(0, 8))
        present(app, self.win, self.save, self.title)

    def _field(self, form, row, column, label, widget, span=1, hint=""):
        pad = (0, 8) if column == 0 and span == 1 else (8, 0) if column == 1 else 0
        field_label(form, label, hint).grid(row=row, column=column, columnspan=span, sticky="w", pady=(12, 4), padx=pad)
        widget.grid(row=row + 1, column=column, columnspan=span, sticky="ew", ipady=4, padx=pad)
        return widget

    def _kind_changed(self, _event=None):
        if not self._minutes_touched:
            self.minutes.delete(0, "end")
            self.minutes.insert(0, str(DEFAULT_MINUTES[self.kind.get()]))

    def _read(self) -> Task | None:
        problems = []
        title, course, kind = self.title.get().strip(), self.course.get().strip(), self.kind.get()
        due = parse_date_input(self.due.get())
        time_text = self.time.get().strip()
        due_time = importer.parse_time(time_text) if time_text else None
        if not title:
            problems.append("a task name")
            flag_error(self.title)
        if not course:
            problems.append("a course")
        if not due:
            problems.append("a due date like 2026-10-06 or Oct 6")
            flag_error(self.due)
        if time_text and not due_time:
            problems.append("a time like 5:00 PM (or leave it blank)")
            flag_error(self.time)
        try:
            minutes = max(0, int(self.minutes.get().strip() or 0))
        except ValueError:
            minutes = 0
            problems.append("a whole number of minutes")
            flag_error(self.minutes)
        if problems:
            messagebox.showerror("Check the task", "Please enter " + ", ".join(problems) + ".", parent=self.win)
            return None
        assert due is not None  # guaranteed by the checks above
        custom_minutes = None if minutes == DEFAULT_MINUTES[kind] and not self._minutes_touched else minutes
        base = self.task or Task(due=due.isoformat(), course=course, kind=kind, title=title)
        return replace(
            base,
            due=due.isoformat(),
            course=course,
            kind=kind,
            title=title,
            time=due_time,
            minutes=custom_minutes,
            notes=self.notes.get("1.0", "end-1c").strip(),
            done=base.done and kind != "exam",
        )

    def save(self):
        task = self._read()
        if not task:
            return
        if self.task:
            self.app.store.update(task)
            self.win.destroy()
            self.app.refresh()
            return
        try:
            weeks = max(1, min(52, int(self.repeat.get())))
        except ValueError:
            weeks = 1
        copies = [task] + [
            replace(task, id=new_id(), due=(task.due_date + timedelta(weeks=n)).isoformat()) for n in range(1, weeks)
        ]
        self.app.store.add(*copies)
        self.win.destroy()
        self.app.refresh()
        if weeks > 1:
            self.app.toast(f"Added {weeks} weekly tasks", lambda: self.app.undo_add(copies))

    def delete(self):
        self.win.destroy()
        if self.task:
            self.app.delete_task(self.task)


# ---------------------------------------------------------------- settings
def open_folder(path) -> None:
    """Show a folder in the system file browser."""
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


class SettingsDialog:
    def __init__(self, app: App):
        self.app = app
        settings = app.settings
        self.win = win = open_dialog(app, "Settings")

        header = tk.Frame(win, bg=P.surface)
        header.pack(fill="x")
        tk.Label(header, text="Settings", bg=P.surface, fg=P.text, font=font(16, bold=True)).pack(
            anchor="w", padx=25, pady=(20, 16)
        )
        body = tk.Frame(win, bg=P.bg)
        body.pack(fill="both", expand=True, padx=25, pady=(6, 0))

        self.section(body, "Appearance")
        self.mode = tk.StringVar(value=settings.theme)
        row = tk.Frame(body, bg=P.bg)
        row.pack(anchor="w")
        for value, label in (("system", "Match system"), ("light", "Light"), ("dark", "Dark")):
            tk.Radiobutton(
                row,
                text=label,
                value=value,
                variable=self.mode,
                bg=P.bg,
                fg=P.text,
                activebackground=P.bg,
                activeforeground=P.text,
                selectcolor=P.surface,
                font=font(10),
                cursor="hand2",
            ).pack(side="left", padx=(0, 14))

        self.section(body, "Reminders")
        self.reminders_on = tk.BooleanVar(value=settings.reminders)
        reminder_row = tk.Frame(body, bg=P.bg)
        reminder_row.pack(anchor="w")
        tk.Checkbutton(
            reminder_row,
            text="Notify me about work due within",
            variable=self.reminders_on,
            bg=P.bg,
            fg=P.text,
            activebackground=P.bg,
            activeforeground=P.text,
            selectcolor=P.surface,
            font=font(10),
            cursor="hand2",
        ).pack(side="left")
        self.hours = tk.Spinbox(
            reminder_row, from_=1, to=168, width=4, buttonbackground=P.surface, **theme.entry_options()
        )
        self.hours.delete(0, "end")
        self.hours.insert(0, str(settings.reminder_hours))
        self.hours.pack(side="left", padx=6, ipady=2)
        tk.Label(reminder_row, text="hours", bg=P.bg, fg=P.text, font=font(10)).pack(side="left")
        tk.Label(
            body,
            text="Reminders appear while School To Do is open.",
            bg=P.bg,
            fg=P.text_faint,
            font=font(9),
        ).pack(anchor="w", pady=(4, 0))
        theme.button(
            body, "Send a test notification", self.test_notification, kind="link", size=9, padx=0, pady=4
        ).pack(anchor="w", pady=(4, 0))

        self.section(body, "Your data")
        tk.Label(
            body,
            text=str(app.store.path.parent),
            bg=P.bg,
            fg=P.text_muted,
            font=font(9),
            wraplength=420,
            justify="left",
        ).pack(anchor="w")
        theme.button(
            body, "Open data folder", lambda: open_folder(app.store.path.parent), size=9, padx=12, pady=5
        ).pack(anchor="w", pady=(8, 0))

        actions = tk.Frame(win, bg=P.bg)
        actions.pack(fill="x", padx=25, pady=(22, 22))
        theme.button(actions, "Save", self.save, kind="primary").pack(side="right")
        theme.button(actions, "Cancel", win.destroy).pack(side="right", padx=(0, 8))
        present(app, win, self.save, win)

    @staticmethod
    def section(parent, text):
        tk.Label(parent, text=text.upper(), bg=P.bg, fg=P.text_muted, font=font(9, bold=True)).pack(
            anchor="w", pady=(16, 6)
        )

    def test_notification(self):
        if not reminders.notify("School To Do", "Notifications are working."):
            messagebox.showinfo(
                "Notifications unavailable",
                "This system has no notification tool School To Do can use. Reminders will still show inside the app.",
                parent=self.win,
            )

    def save(self):
        try:
            hours = max(1, min(168, int(self.hours.get())))
        except ValueError:
            flag_error(self.hours)
            return
        settings = self.app.settings
        previous_mode = theme.P.mode
        settings.theme = self.mode.get()
        settings.reminders = self.reminders_on.get()
        settings.reminder_hours = hours
        self.win.destroy()
        self.app.apply_settings(previous_mode)


# ---------------------------------------------------------------- import
def import_files(app: App) -> None:
    if getattr(app, "importing", False):
        return
    paths = filedialog.askopenfilenames(
        parent=app, title="Choose syllabi, schedules, or spreadsheets", filetypes=importer.FILE_DIALOG_TYPES
    )
    if not paths:
        return
    app.importing = True
    dialog = open_dialog(app, "Reading your files")
    cancel, started = threading.Event(), time.monotonic()
    messages: queue.Queue[tuple] = queue.Queue()
    state: dict[str, Any] = {"msg": "Starting…", "frac": 0.0, "shown": 0.0}

    box = tk.Frame(dialog, bg=P.bg)
    box.pack(fill="both", expand=True, padx=28, pady=(24, 12))
    tk.Label(box, text="Finding dates and deadlines", bg=P.bg, fg=P.text, font=font(14, bold=True)).pack(anchor="w")
    tk.Label(
        box,
        text=f"{len(paths)} file{'s' if len(paths) != 1 else ''}  ·  everything stays on this computer",
        bg=P.bg,
        fg=P.text_muted,
        font=font(9),
    ).pack(anchor="w", pady=(2, 16))
    status = tk.Label(box, text="Starting…", bg=P.bg, fg=P.text_muted, font=font(10), width=60, anchor="w")
    status.pack(anchor="w")
    bar = ttk.Progressbar(box, mode="determinate", maximum=1000, length=480, style="Import.Horizontal.TProgressbar")
    bar.pack(fill="x", pady=(10, 4))
    elapsed = tk.Label(box, text="", bg=P.bg, fg=P.text_faint, font=font(8))
    elapsed.pack(anchor="e")
    actions = tk.Frame(dialog, bg=P.bg)
    actions.pack(fill="x", padx=28, pady=(0, 20))

    def cancel_import():
        cancel.set()
        status.configure(text="Stopping after the current step…")

    theme.button(actions, "Cancel", cancel_import).pack(side="right")
    dialog.protocol("WM_DELETE_WINDOW", cancel_import)
    dialog.bind("<Escape>", lambda _e: cancel_import())
    known = app.courses()

    def work():
        try:
            result = importer.analyze_files(list(paths), known, lambda m, f: messages.put(("progress", m, f)), cancel)
            messages.put(("done", result))
        except importer.ImportCancelled:
            messages.put(("cancelled",))
        except Exception as error:  # surfaced to the user, never silently dropped
            messages.put(("error", f"{type(error).__name__}: {error}"))

    def finish(message):
        app.importing = False
        with contextlib.suppress(tk.TclError):
            dialog.grab_release()
        dialog.destroy()
        if message[0] == "error":
            messagebox.showerror("Import failed", message[1], parent=app)
        elif message[0] == "done":
            ImportReview(app, message[1])

    def poll():
        try:
            while True:
                message = messages.get_nowait()
                if message[0] == "progress":
                    state["msg"], state["frac"] = message[1], message[2]
                else:
                    finish(message)
                    return
        except queue.Empty:
            pass
        if not dialog.winfo_exists():
            return
        state["shown"] += (state["frac"] - state["shown"]) * 0.18
        bar["value"] = state["shown"] * 1000
        if not cancel.is_set():
            status.configure(text=state["msg"])
        elapsed.configure(text=f"{int(time.monotonic() - started)} s")
        app.after(50, poll)

    threading.Thread(target=work, daemon=True).start()
    present(app, dialog, lambda: None, dialog)
    poll()


class ImportReview:
    """Editable table of everything the importer found. Nothing is saved until Import."""

    def __init__(self, app: App, result: importer.ImportResult):
        self.app = app
        self.rows: list[dict[str, Any]] = []
        items = result.items
        if not items:
            messagebox.showinfo(
                "No dates found",
                "\n\n".join(result.messages) or "No dated assignments, quizzes, or exams were found in these files.",
                parent=app,
            )
            return
        for found in items:
            if any(
                t.due == found.due
                and (not found.course or t.course == found.course)
                and importer.similar_titles(t.title, found.title)
                for t in app.store.tasks
            ):
                found.confidence = "duplicate"

        self.win = win = tk.Toplevel(app)
        win.withdraw()
        win.title("Review imported dates")
        win.configure(bg=P.bg)
        win.transient(app)
        win.minsize(940, 480)
        height = min(780, max(540, app.winfo_height() - 40))
        self.width = width = min(1180, max(960, app.winfo_width() - 80))
        win.geometry(
            f"{width}x{height}+{app.winfo_rootx() + (app.winfo_width() - width) // 2}"
            f"+{max(0, app.winfo_rooty() + (app.winfo_height() - height) // 2)}"
        )

        header = tk.Frame(win, bg=P.surface, highlightbackground=P.border, highlightthickness=1)
        header.pack(fill="x")
        tk.Label(header, text="Review what was found", bg=P.surface, fg=P.text, font=font(16, bold=True)).pack(
            anchor="w", padx=26, pady=(18, 2)
        )
        origins = sorted({f.origin for f in items})
        how = (
            f"Read with your local model ({result.used_model})." if result.used_model else "Found by pattern matching."
        )
        tk.Label(
            header,
            text=f"{len(items)} dated items from {', '.join(origins)}.  {how}  Nothing is added until you click Import.",
            bg=P.surface,
            fg=P.text_muted,
            font=font(9),
            wraplength=width - 60,
            justify="left",
        ).pack(anchor="w", padx=26, pady=(0, 14))
        for note in result.messages:
            tk.Label(
                win,
                text="⚠  " + note,
                bg=P.warn_bg,
                fg=P.warn_fg,
                font=font(9),
                anchor="w",
                justify="left",
                wraplength=width - 80,
                padx=12,
                pady=7,
            ).pack(fill="x", padx=26, pady=(10, 0))

        self._toolbar(items)
        footer = tk.Frame(win, bg=P.bg)
        footer.pack(side="bottom", fill="x", padx=26, pady=(10, 18))
        self._table(items)

        self.count_label = tk.Label(footer, bg=P.bg, fg=P.text_muted, font=font(10))
        self.import_button = theme.button(footer, "Import", self.do_import, kind="primary")
        self.import_button.pack(side="right")
        theme.button(footer, "Cancel", self.close).pack(side="right", padx=(0, 8))
        self.count_label.pack(side="left")
        tk.Label(
            footer,
            text="Unchecked rows are already in your list or weren't confirmed in the file.",
            bg=P.bg,
            fg=P.text_faint,
            font=font(8),
        ).pack(side="left", padx=(14, 0))
        self.refresh_count()
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda _e: self.close())
        win.deiconify()
        try:
            win.wait_visibility()
            win.grab_set()
        except tk.TclError:
            pass

    def _toolbar(self, items):
        bar = tk.Frame(self.win, bg=P.bg)
        bar.pack(fill="x", padx=26, pady=(12, 6))
        tk.Label(bar, text="Course for checked rows", bg=P.bg, fg=P.text_muted, font=font(9, bold=True)).pack(
            side="left"
        )
        self.bulk_course = ttk.Combobox(bar, values=self.app.courses(), width=16, font=font(10))
        self.bulk_course.pack(side="left", padx=(8, 6))
        guesses = Counter(f.course for f in items if f.course)
        if guesses:
            self.bulk_course.set(guesses.most_common(1)[0][0])
        theme.button(bar, "Apply", self.apply_course, size=9, padx=12, pady=5).pack(side="left")
        theme.button(bar, "Select none", lambda: self.select(False), kind="link", size=9, padx=6, pady=4).pack(
            side="right"
        )
        theme.button(bar, "Select all", lambda: self.select(True), kind="link", size=9, padx=6, pady=4).pack(
            side="right"
        )

    def _table(self, items):
        shell = tk.Frame(self.win, bg=P.surface, highlightbackground=P.border, highlightthickness=1)
        shell.pack(fill="both", expand=True, padx=26)
        self.canvas = canvas = tk.Canvas(shell, bg=P.surface, highlightthickness=0)
        scrollbar = ttk.Scrollbar(shell, orient="vertical", command=canvas.yview, style="Slim.Vertical.TScrollbar")
        grid = tk.Frame(canvas, bg=P.surface)
        canvas.create_window((0, 0), window=grid, anchor="nw", tags="grid")
        grid.bind(
            "<Configure>",
            lambda _e: canvas.configure(
                scrollregion=(0, 0, canvas.winfo_width(), max(grid.winfo_reqheight(), canvas.winfo_height()))
            ),
        )
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure("grid", width=e.width))
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y", padx=(4, 2))
        self.app.extra_scrollers.append(canvas)

        grid.columnconfigure(5, weight=1)
        for column, text in enumerate(("", "Date", "Time", "Course", "Type", "Task", "")):
            tk.Label(grid, text=text.upper(), bg=P.surface, fg=P.text_faint, font=font(8, bold=True), anchor="w").grid(
                row=0, column=column, sticky="w", padx=(14 if column == 0 else 6, 6), pady=(10, 6)
            )
        entry_style = theme.entry_options()
        small = tkfont.Font(family=theme.FAMILY, size=8)

        def no_wheel(widget):  # scrolling the list must not spin comboboxes
            widget.bind("<MouseWheel>", lambda e: (self.app.on_wheel(e), "break")[1])

        for index, found in enumerate(items):
            r = index * 2 + 1
            row = {
                "found": found,
                "use": tk.BooleanVar(value=found.confidence in ("high", "check")),
                "due": tk.StringVar(value=found.due),
                "time": tk.StringVar(value=format_time(found.time) or ""),
                "course": tk.StringVar(value=found.course or ""),
                "kind": tk.StringVar(value=found.kind if found.kind in KINDS else "assignment"),
                "title": tk.StringVar(value=found.title),
            }
            row["use"].trace_add("write", self.refresh_count)
            tk.Checkbutton(
                grid,
                variable=row["use"],
                bg=P.surface,
                activebackground=P.surface,
                selectcolor=P.surface,
                cursor="hand2",
            ).grid(row=r, column=0, padx=(10, 2), pady=(8, 0))
            row["due_entry"] = tk.Entry(grid, textvariable=row["due"], width=11, **entry_style)
            row["due_entry"].grid(row=r, column=1, padx=6, pady=(8, 0), ipady=3, sticky="w")
            row["time_entry"] = tk.Entry(grid, textvariable=row["time"], width=9, **entry_style)
            row["time_entry"].grid(row=r, column=2, padx=6, pady=(8, 0), ipady=3, sticky="w")
            course_box = ttk.Combobox(
                grid, textvariable=row["course"], values=self.app.courses(), width=13, font=font(10)
            )
            course_box.grid(row=r, column=3, padx=6, pady=(8, 0), sticky="w")
            no_wheel(course_box)
            kind_box = ttk.Combobox(
                grid, textvariable=row["kind"], values=list(KINDS), state="readonly", width=10, font=font(10)
            )
            kind_box.grid(row=r, column=4, padx=6, pady=(8, 0), sticky="w")
            no_wheel(kind_box)
            row["title_entry"] = tk.Entry(grid, textvariable=row["title"], **entry_style)
            row["title_entry"].grid(row=r, column=5, padx=6, pady=(8, 0), ipady=3, sticky="ew")
            label, badge_bg, badge_fg = theme.confidence_style(found.confidence)
            tk.Label(grid, text=label, bg=badge_bg, fg=badge_fg, font=font(8, bold=True), padx=8, pady=2).grid(
                row=r, column=6, padx=(6, 14), pady=(8, 0), sticky="e"
            )
            source = (f"“{found.source}”  —  " if found.source else "") + found.origin
            tk.Label(
                grid,
                text=theme.fit(source, small, self.width - 260),
                bg=P.surface,
                fg=P.text_faint,
                font=font(8),
                anchor="w",
            ).grid(row=r + 1, column=1, columnspan=6, sticky="w", padx=6, pady=(2, 6))
            self.rows.append(row)

    def apply_course(self):
        value = self.bulk_course.get().strip()
        if value:
            for row in self.rows:
                if row["use"].get():
                    row["course"].set(value)

    def select(self, flag: bool):
        for row in self.rows:
            row["use"].set(flag)

    def refresh_count(self, *_):
        n = sum(1 for row in self.rows if row["use"].get())
        self.count_label.configure(text=f"{n} of {len(self.rows)} selected")
        self.import_button.configure(
            text=f"Import {n} task{'s' if n != 1 else ''}", state="normal" if n else "disabled"
        )

    def close(self):
        self.app.extra_scrollers = [c for c in self.app.extra_scrollers if c is not self.canvas]
        self.win.destroy()

    def do_import(self):
        bad, tasks = 0, []
        existing = {(t.due, t.course, t.kind, t.title) for t in self.app.store.tasks}
        for row in self.rows:
            for field_name in ("due_entry", "time_entry", "title_entry"):
                row[field_name].configure(bg=P.surface)
            if not row["use"].get():
                continue
            due = parse_date_input(row["due"].get())
            time_text = row["time"].get().strip()
            due_time = importer.parse_time(time_text) if time_text else None
            title, course = row["title"].get().strip(), row["course"].get().strip()
            if not due:
                row["due_entry"].configure(bg=P.danger_soft)
                bad += 1
            if time_text and not due_time:
                row["time_entry"].configure(bg=P.danger_soft)
                bad += 1
            if not title or not course:
                row["title_entry"].configure(bg=P.danger_soft)
                bad += 1
            if bad or due is None:
                continue
            found = row["found"]
            key = (due.isoformat(), course, row["kind"].get(), title)
            if key in existing:
                continue
            existing.add(key)
            note = f"Imported from {found.origin}" + (f": “{found.source}”" if found.source else "")
            if found.notes:
                note += f"\n{found.notes}"
            tasks.append(
                Task(
                    due=key[0],
                    course=course,
                    kind=key[2],
                    title=title,
                    time=due_time,
                    minutes=found.minutes,
                    notes=note,
                )
            )
        if bad:
            messagebox.showerror(
                "A few rows need fixing",
                "Highlighted rows need a date, a time like 5:00 PM (or blank), a task name, and a course.",
                parent=self.win,
            )
            return
        self.app.store.add(*tasks)
        self.close()
        self.app.go(course=None, view="Upcoming")
        self.app.toast(
            f"Imported {len(tasks)} task{'s' if len(tasks) != 1 else ''}",
            (lambda: self.app.undo_add(tasks)) if tasks else None,
        )
