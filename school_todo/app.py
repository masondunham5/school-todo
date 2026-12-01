"""The main School To Do window."""

from __future__ import annotations

import sys
import tkinter as tk
from dataclasses import replace
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter import font as tkfont

from . import __version__, dialogs, ics, planner, reminders, theme
from .model import (
    KINDS,
    Task,
    estimate_label,
    format_time,
    long_date,
    minutes_label,
    new_id,
    short_date,
)
from .store import Settings, TaskStore
from .theme import TYPES, P, font

CARD_H = 72
PLACEHOLDER = "Search tasks  (Ctrl+F)"
MOD = "Command" if sys.platform == "darwin" else "Control"
_KEEP = object()
REMINDER_CHECK_MS = 5 * 60 * 1000


class TaskCard(tk.Canvas):
    """One task in the list, drawn on a canvas so it can have rounded corners."""

    def __init__(self, master: tk.Misc, task: Task):
        super().__init__(master, bg=P.bg, height=CARD_H, highlightthickness=0, cursor="hand2")
        self.task = task
        self.hover = False
        self.drawn_width = 0
        self.collapsing = False


class SideButton(tk.Button):
    """A sidebar entry that stays highlighted while its view is open."""

    active = False


class App(tk.Tk):
    def __init__(self, store: TaskStore | None = None, settings: Settings | None = None):
        super().__init__()
        self.withdraw()
        self.settings = settings or Settings.load()
        theme.set_mode(self.settings.theme)
        theme.init_fonts(self)
        if sys.platform == "win32":
            self.tk.call("tk", "scaling", 1.15)
        self.title("School To Do")
        icon = Path(__file__).with_name("assets") / "icon.png"
        if icon.exists():
            self._icon = tk.PhotoImage(file=str(icon))  # keep a reference so Tk doesn't drop it
            self.iconphoto(True, self._icon)
        self.geometry("1320x820")
        self.minsize(980, 620)
        self.configure(bg=P.bg)

        self.store = store or TaskStore()
        today = date.today()
        self.week = planner.week_start(today)
        self.term = planner.default_term(self.store.tasks, today)
        self.course: str | None = None
        self.view = "Upcoming"
        self.selected_id: str | None = None  # keyboard focus in the task list
        self.cards: list[TaskCard] = []
        self.query = tk.StringVar()
        self.placeholder = True
        self.importing = False
        self.extra_scrollers: list[tk.Canvas] = []
        self._search_job: str | None = None
        self._last_query = ""
        self._scroll_left = 0.0
        self._scroll_job: str | None = None
        self._toast_job: str | None = None
        self.f_title = tkfont.Font(family=theme.FAMILY, size=11, weight="bold")
        self.f_title_done = tkfont.Font(family=theme.FAMILY, size=11, weight="bold", overstrike=True)
        self.f_status = tkfont.Font(family=theme.FAMILY, size=10)
        self.f_status_bold = tkfont.Font(family=theme.FAMILY, size=10, weight="bold")
        self.f_pill = tkfont.Font(family=theme.FAMILY, size=9, weight="bold")

        theme.style_ttk(self)
        self.build()
        self.bind_keys()
        self.update_idletasks()
        self.refresh(reset_scroll=True)
        self.deiconify()
        theme.style_titlebar(self)
        self.after(2500, self.check_reminders)

    def rebuild(self):
        """Recreate every widget, e.g. after switching between light and dark mode."""
        for child in self.winfo_children():
            child.destroy()
        self.configure(bg=P.bg)
        theme.style_ttk(self)
        self.build()
        self.refresh(reset_scroll=True)
        theme.style_titlebar(self)

    # ================================================================ layout
    def build(self):
        shell = tk.Frame(self, bg=P.bg)
        shell.pack(fill="both", expand=True)
        self.build_sidebar(shell)
        self.main = tk.Frame(shell, bg=P.bg)
        self.main.pack(side="left", fill="both", expand=True)

        top = tk.Frame(self.main, bg=P.surface, height=78, highlightbackground=P.border, highlightthickness=1)
        top.pack(fill="x")
        top.pack_propagate(False)
        self.search = tk.Entry(
            top,
            textvariable=self.query,
            bg=P.surface_alt,
            fg=P.text_faint,
            relief="flat",
            font=font(11),
            insertbackground=P.text,
            highlightthickness=1,
            highlightbackground=P.surface_alt,
            highlightcolor=P.focus,
        )
        self.query.set(PLACEHOLDER)
        self.search.bind("<FocusIn>", self.search_focus_in)
        self.search.bind("<FocusOut>", self.search_focus_out)
        self.search.bind("<KeyRelease>", self.on_search)
        self.search.bind("<Escape>", self.clear_search)
        self.search.pack(side="left", padx=30, pady=20, fill="x", expand=True, ipady=6)
        self.term_box = ttk.Combobox(top, state="readonly", width=12, font=font(10, bold=True))
        self.term_box.bind("<<ComboboxSelected>>", self.on_term_selected)
        self.term_box.pack(side="right", padx=(0, 30))
        tk.Label(top, text="Term", bg=P.surface, fg=P.text_faint, font=font(9)).pack(side="right", padx=(0, 8))

        content = tk.Frame(self.main, bg=P.bg)
        content.pack(fill="both", expand=True, padx=34, pady=27)
        title = tk.Frame(content, bg=P.bg)
        title.pack(fill="x")
        self.page_title = tk.Label(title, text="My To Do List", bg=P.bg, fg=P.heading, font=font(23, bold=True))
        self.page_title.pack(anchor="w")
        self.heading = tk.Label(title, bg=P.bg, fg=P.text_muted, font=font(11))
        self.heading.pack(anchor="w", pady=(3, 0))
        status = tk.Frame(title, bg=P.bg)
        status.pack(anchor="w", pady=(3, 0))
        self.subheading = tk.Label(status, bg=P.bg, fg=P.text_muted, font=font(10))
        self.subheading.pack(side="left")
        self.overdue_link = tk.Label(status, bg=P.bg, fg=P.danger, font=font(10, bold=True), cursor="hand2")
        self.overdue_link.bind("<Button-1>", lambda _e: self.go(view="Overdue"))
        nav = tk.Frame(title, bg=P.bg)
        nav.pack(side="right", anchor="ne", pady=(0, 8))
        for text, command, kind, size, pady in (
            ("‹", lambda: self.move(-1), "secondary", 13, 0),
            ("This week", self.this_week, "secondary", 9, 6),
            ("›", lambda: self.move(1), "secondary", 13, 0),
            ("⇪ Import", self.import_files, "secondary", 9, 6),
            ("+ Add task", self.add_task, "primary", 9, 6),
        ):
            theme.button(nav, text, command, kind=kind, size=size, padx=13, pady=pady).pack(
                side="left", padx=3, fill="y"
            )

        self.tabs = tk.Frame(content, bg=P.bg)
        self.tabs.pack(fill="x", pady=(22, 10))
        self.tab_widgets = {}
        for view in planner.VIEWS:
            self.build_tab(view)

        self.list_shell = tk.Frame(content, bg=P.bg)
        self.list_shell.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(self.list_shell, bg=P.bg, highlightthickness=0, yscrollincrement=1)
        scrollbar = ttk.Scrollbar(
            self.list_shell, orient="vertical", command=self.canvas.yview, style="Slim.Vertical.TScrollbar"
        )
        self.body = tk.Frame(self.canvas, bg=P.bg)
        self.canvas.create_window((0, 0), window=self.body, anchor="nw", tags="tasks")
        self.canvas.bind("<Configure>", self.on_canvas_resize)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y", padx=(6, 0))

        self.toast_frame = tk.Frame(self.main, bg=P.toast_bg, padx=18, pady=10)
        self.toast_text = tk.Label(self.toast_frame, bg=P.toast_bg, fg=P.toast_fg, font=font(10, bold=True))
        self.toast_text.pack(side="left")

    def bind_keys(self):
        """Bound once on the window, so they survive rebuilds."""
        self.bind_all("<MouseWheel>", self.on_wheel)
        self.bind_all("<Button-4>", lambda e: self.on_wheel(e, delta=120))  # Linux
        self.bind_all("<Button-5>", lambda e: self.on_wheel(e, delta=-120))
        self.bind(f"<{MOD}-f>", self.focus_search)
        self.bind(f"<{MOD}-n>", lambda _e: self.add_task())
        self.bind(f"<{MOD}-i>", lambda _e: self.import_files())
        self.bind(f"<{MOD}-e>", lambda _e: self.export_csv())
        self.bind(f"<{MOD}-comma>", lambda _e: self.open_settings())
        self.bind("<Alt-Left>", lambda _e: self.move(-1))
        self.bind("<Alt-Right>", lambda _e: self.move(1))
        # List navigation: arrows or j/k move, Space checks off, Enter edits, Delete removes.
        for keys, action in (
            (("<Down>", "<j>"), lambda: self.move_selection(1)),
            (("<Up>", "<k>"), lambda: self.move_selection(-1)),
            (("<Home>",), lambda: self.move_selection(-10_000)),
            (("<End>",), lambda: self.move_selection(10_000)),
            (("<space>", "<x>"), self.toggle_selected),
            (("<Return>", "<e>"), self.edit_selected),
            (("<Delete>",), self.delete_selected),
            (("<Escape>",), self.clear_selection),
        ):
            for key in keys:
                self.bind(key, partial(self.list_key, action=action))

    def focus_search(self, _event=None) -> str:
        self.search.focus_set()
        return "break"

    def build_sidebar(self, shell):
        self.sidebar = tk.Frame(shell, bg=P.surface, width=230, highlightbackground=P.border, highlightthickness=1)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self.side_buttons: list[tuple[str | None, str | None, SideButton]] = []
        tk.Label(self.sidebar, text="School To Do", bg=P.surface, fg=P.heading, font=font(18, bold=True)).pack(
            anchor="w", padx=24, pady=(28, 22)
        )
        self.side_button("⌂  Dashboard", None, "Upcoming")
        self.section_label("MY CLASSES")
        self.class_list = tk.Frame(self.sidebar, bg=P.surface)
        self.class_list.pack(fill="x")
        self.shown_courses: tuple[str, ...] | None = None
        self.section_label("VIEWS")
        self.side_button("▣  Upcoming", None, "Upcoming")
        self.side_button("▤  Weekly load", None, "Load")
        self.side_button("✓  Completed", None, "Completed")
        self.section_label("DATA")
        self.side_button("⇪  Import syllabus", command=self.import_files, compact=True)
        self.side_button("▦  Export to calendar", command=self.export_ics, compact=True)
        self.side_button("⇩  Export CSV", command=self.export_csv, compact=True)
        tk.Label(
            self.sidebar,
            text=f"v{__version__}  ·  data stays on this computer",
            bg=P.surface,
            fg=P.disabled,
            font=font(8),
        ).pack(side="bottom", anchor="w", padx=25, pady=(4, 16))
        settings = tk.Frame(self.sidebar, bg=P.surface)
        settings.pack(side="bottom", fill="x")
        self.side_button("⚙  Settings", command=self.open_settings, parent=settings, compact=True)

    def section_label(self, text):
        tk.Label(self.sidebar, text=text, bg=P.surface, fg=P.text_muted, font=font(9, bold=True)).pack(
            anchor="w", padx=25, pady=(18, 6)
        )

    def side_button(self, text, course=None, view=None, parent=None, command=None, compact=False):
        widget = SideButton(
            parent or self.sidebar,
            text=text,
            command=command or (lambda: self.go(course=course, view=view)),
            bg=P.surface,
            fg=P.text,
            activebackground=P.accent_soft,
            activeforeground=P.accent_dark,
            relief="flat",
            bd=0,
            anchor="w",
            font=font(10 if compact else 11),
            padx=15,
            pady=5 if compact else 9,
            cursor="hand2",
        )
        theme.hoverable(widget, P.surface, P.hover, lambda: widget.active)
        widget.pack(fill="x", padx=12, pady=1 if compact else 2)
        if not command:
            self.side_buttons.append((course, view, widget))

    def build_tab(self, view):
        wrap = tk.Frame(self.tabs, bg=P.bg)
        wrap.pack(side="left", padx=(0, 8))
        widget = tk.Button(
            wrap,
            text=view,
            command=lambda: self.go(view=view),
            bg=P.bg,
            fg=P.text_faint,
            activebackground=P.hover,
            relief="flat",
            bd=0,
            font=font(9),
            padx=12,
            pady=7,
            cursor="hand2",
        )
        widget.pack()
        line = tk.Frame(wrap, height=2, bg=P.bg)
        line.pack(fill="x")
        theme.hoverable(widget, P.bg, P.hover)
        self.tab_widgets[view] = (widget, line)

    # ================================================================ courses
    def courses(self) -> list[str]:
        return self.store.courses()

    def course_style(self, course: str) -> tuple[str, str]:
        return theme.course_style(course, self.courses())

    def scoped(self) -> list[Task]:
        """Tasks in the selected term."""
        return planner.in_term(self.store.tasks, self.term)

    def on_term_selected(self, _event=None):
        self.term = self.term_box.get()
        self.course = None
        self.term_box.selection_clear()
        self.focus_set()
        self.refresh(reset_scroll=True)

    def rebuild_class_list(self):
        names = tuple(planner.active_courses(self.scoped(), date.today()))
        if names == self.shown_courses:
            return
        self.shown_courses = names
        self.side_buttons = [entry for entry in self.side_buttons if entry[2].master is not self.class_list]
        for child in self.class_list.winfo_children():
            child.destroy()
        if not names:
            tk.Label(
                self.class_list,
                text="Classes appear here once\nyou add or import tasks.",
                bg=P.surface,
                fg=P.text_faint,
                font=font(9),
                justify="left",
            ).pack(anchor="w", padx=27, pady=4)
        for course in names:
            self.side_button(
                f"{self.course_style(course)[0]}  {course}",
                course,
                "Upcoming",
                parent=self.class_list,
                compact=len(names) > 5,
            )
        if self.course and self.course not in names:
            self.course = None

    def refresh_chrome(self):
        available = planner.terms(self.store.tasks)
        if self.term not in available and self.term != planner.ALL_TERMS:
            available = sorted({*available, self.term}, key=planner.term_sort_key, reverse=True)
        self.term_box.configure(values=[*available, planner.ALL_TERMS])
        self.term_box.set(self.term)
        self.rebuild_class_list()
        matched = False
        for course, view, widget in self.side_buttons:
            widget.active = not matched and course == self.course and view == self.view
            matched = matched or widget.active
            widget.configure(
                bg=P.accent if widget.active else P.surface,
                fg=P.on_accent if widget.active else P.text,
                activebackground=P.accent if widget.active else P.accent_soft,
                activeforeground=P.on_accent if widget.active else P.accent_dark,
            )
        for view, (widget, line) in self.tab_widgets.items():
            on = view == self.view
            widget.configure(fg=P.accent_dark if on else P.text_faint, font=font(9, bold=on))
            line.configure(bg=P.accent if on else P.bg)
        if self.view == "Load":
            self.tabs.pack_forget()
        elif not self.tabs.winfo_manager():
            self.tabs.pack(fill="x", pady=(22, 10), before=self.list_shell)

    # ================================================================ navigation
    def go(self, *, view: str | None = None, course: str | None | object = _KEEP):
        """Switch view and/or course filter. course=None means all classes."""
        if course is not _KEEP:
            self.course = course if isinstance(course, str) else None
        if view:
            self.view = view
        self.refresh(reset_scroll=True)

    def move(self, weeks: int):
        self.week += timedelta(weeks=weeks)
        if self.view not in ("This Week", "Load"):
            self.view = "This Week"
        self.refresh(reset_scroll=True)

    def this_week(self):
        self.week = planner.week_start(date.today())
        if self.view not in ("This Week", "Load"):
            self.view = "This Week"
        self.refresh(reset_scroll=True)

    # ================================================================ search
    def search_text(self) -> str:
        return "" if self.placeholder else self.query.get().strip().lower()

    def search_focus_in(self, _e=None):
        if self.placeholder:
            self.placeholder = False
            self.query.set("")
            self.search.configure(fg=P.text)

    def search_focus_out(self, _e=None):
        if not self.query.get():
            self.placeholder = True
            self.query.set(PLACEHOLDER)
            self.search.configure(fg=P.text_faint)

    def on_search(self, _e=None):
        if self._search_job:
            self.after_cancel(self._search_job)
        self._search_job = self.after(140, self.apply_search)

    def apply_search(self):
        self._search_job = None
        if self.search_text() != self._last_query:
            self.refresh(reset_scroll=True)

    def clear_search(self, _e=None):
        self.query.set("")
        self.focus_set()
        self.search_focus_out()
        self.apply_search()

    # ================================================================ smooth scrolling
    def on_canvas_resize(self, event):
        self.canvas.itemconfigure("tasks", width=event.width)
        self.sync_scrollregion()

    def sync_scrollregion(self, _e=None):
        height = max(self.body.winfo_reqheight(), self.canvas.winfo_height())
        self.canvas.configure(scrollregion=(0, 0, self.canvas.winfo_width(), height))

    def on_wheel(self, event, delta=None):
        delta = delta if delta is not None else event.delta
        if sys.platform == "darwin":
            delta *= 40  # macOS reports small deltas
        try:
            widget = self.winfo_containing(event.x_root, event.y_root)
        except (KeyError, tk.TclError):
            return
        if widget is None:
            return
        target = None
        for canvas in [self.canvas] + self.extra_scrollers:
            try:
                path = str(canvas)
            except tk.TclError:
                continue
            if str(widget) == path or str(widget).startswith(path + "."):
                target = canvas
                break
        if target is None or not target.winfo_exists() or target.yview() == (0.0, 1.0):
            return
        if target is not self.canvas:
            target.yview_scroll(int(-delta / 120 * 60), "units")
            return
        if (self._scroll_left > 0) != (delta < 0):
            self._scroll_left = 0.0
        self._scroll_left += -delta / 120 * 95
        if self._scroll_job is None:
            self.scroll_step()

    def scroll_step(self):
        """Ease toward the target offset instead of jumping a whole notch."""
        remaining = self._scroll_left
        step = remaining * 0.24
        if abs(step) < 1:
            step = remaining if abs(remaining) < 1 else (1 if remaining > 0 else -1)
        pixels = int(round(step))
        before = self.canvas.yview()
        if pixels:
            self.canvas.yview_scroll(pixels, "units")
        self._scroll_left -= pixels
        if not pixels or self.canvas.yview() == before or abs(self._scroll_left) < 0.5:
            self._scroll_left = 0.0
            self._scroll_job = None
            return
        self._scroll_job = self.after(10, self.scroll_step)

    # ================================================================ actions
    def add_task(self):
        dialogs.TaskDialog(self)

    def edit_task(self, task: Task):
        dialogs.TaskDialog(self, task)

    def import_files(self):
        dialogs.import_files(self)

    def delete_task(self, task: Task):
        self.store.remove(task.id)
        self.refresh()
        self.toast(f"Deleted “{theme.fit(task.title, self.f_status, 260)}”", lambda: self.restore([task]))

    def restore(self, tasks: list[Task]):
        self.store.add(*tasks)
        self.refresh()
        self.toast("Restored")

    def undo_add(self, tasks: list[Task]):
        self.store.remove(*(t.id for t in tasks))
        self.refresh(reset_scroll=True)
        self.toast("Undone")

    def duplicate_to_next_week(self, task: Task):
        copy = replace(task, id=new_id(), done=False, due=(task.due_date + timedelta(weeks=1)).isoformat())
        self.store.add(copy)
        self.refresh()
        self.toast(f"Copied to {short_date(copy.due_date)}", lambda: self.undo_add([copy]))

    def export_csv(self):
        if not self.store.tasks:
            messagebox.showinfo("Nothing to export", "Add or import some tasks first.", parent=self)
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Export tasks",
            defaultextension=".csv",
            initialfile=f"school-todo-{date.today().isoformat()}.csv",
            filetypes=[("CSV file", "*.csv")],
        )
        if not path:
            return
        try:
            count = self.store.export_csv(Path(path))
        except OSError as error:
            messagebox.showerror("Export failed", str(error), parent=self)
            return
        self.toast(f"Exported {count} tasks")

    def export_ics(self):
        today = date.today()
        tasks = [t for t in self.store.tasks if not t.done and t.due_date >= today]
        if not tasks:
            messagebox.showinfo(
                "Nothing to export", "There are no upcoming open tasks to put on a calendar.", parent=self
            )
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Export to calendar",
            defaultextension=".ics",
            initialfile="school-todo.ics",
            filetypes=[("Calendar file", "*.ics")],
        )
        if not path:
            return
        try:
            Path(path).write_text(ics.to_ics(tasks), encoding="utf-8", newline="")
        except OSError as error:
            messagebox.showerror("Export failed", str(error), parent=self)
            return
        self.toast(f"Exported {len(tasks)} upcoming tasks. Import the file into your calendar app.")

    def open_settings(self):
        dialogs.SettingsDialog(self)

    def apply_settings(self, previous_mode: str):
        self.settings.save()
        if theme.set_mode(self.settings.theme) != previous_mode:
            self.rebuild()
        self.check_reminders(reschedule=False)

    # ================================================================ reminders
    def check_reminders(self, reschedule: bool = True):
        if reschedule:
            self.after(REMINDER_CHECK_MS, self.check_reminders)
        if not self.settings.reminders:
            return
        now = datetime.now()
        due = reminders.due_soon(self.store.tasks, now, self.settings.reminder_hours, self.settings.notified)
        if not due:
            return
        title, body = reminders.summarize(due, now)
        reminders.notify(title, body)
        self.toast(f"{title}: {due[0].title}" if len(due) == 1 else title)
        self.settings.notified.extend(reminders.reminder_key(t) for t in due)
        self.settings.save()

    # ================================================================ keyboard
    def list_key(self, event, action):
        """Run a list shortcut unless the user is typing in a field."""
        if isinstance(event.widget, (tk.Entry, tk.Text, tk.Spinbox, ttk.Combobox)) or self.view == "Load":
            return None
        action()
        return "break"

    def live_cards(self) -> list[TaskCard]:
        return [c for c in self.cards if c.winfo_exists() and not c.collapsing]

    def move_selection(self, step: int):
        cards = self.live_cards()
        if not cards:
            return
        ids = [c.task.id for c in cards]
        if self.selected_id in ids:
            index = max(0, min(len(ids) - 1, ids.index(self.selected_id) + step))
        else:
            index = 0 if step > 0 else len(ids) - 1
        self.select(cards[index])

    def select(self, card: TaskCard | None):
        previous = self.selected_id
        self.selected_id = card.task.id if card else None
        for other in self.live_cards():
            if other.task.id in (previous, self.selected_id):
                self.draw_card(other, other.drawn_width)
        if card:
            self.scroll_into_view(card)

    def selected_card(self) -> TaskCard | None:
        return next((c for c in self.live_cards() if c.task.id == self.selected_id), None)

    def scroll_into_view(self, card: TaskCard):
        self.update_idletasks()
        top, height = card.winfo_y(), card.winfo_height()
        view_top, view_height = self.canvas.canvasy(0), self.canvas.winfo_height()
        total = max(self.body.winfo_reqheight(), 1)
        if top - 40 < view_top:
            self.canvas.yview_moveto(max(0, top - 40) / total)
        elif top + height + 12 > view_top + view_height:
            self.canvas.yview_moveto((top + height + 12 - view_height) / total)

    def neighbor_id(self, card: TaskCard) -> str | None:
        """The card to select after this one leaves the list."""
        ids = [c.task.id for c in self.live_cards()]
        if card.task.id not in ids or len(ids) == 1:
            return None
        index = ids.index(card.task.id)
        return ids[index + 1] if index + 1 < len(ids) else ids[index - 1]

    def toggle_selected(self):
        card = self.selected_card()
        if card and card.task.checkable:
            neighbor = self.neighbor_id(card)  # before the card starts collapsing
            if self.toggle_card(card):
                self.selected_id = neighbor

    def edit_selected(self):
        card = self.selected_card()
        if card:
            self.edit_task(card.task)

    def delete_selected(self):
        card = self.selected_card()
        if card:
            self.selected_id = self.neighbor_id(card)
            self.delete_task(card.task)

    def clear_selection(self):
        if self.selected_id:
            self.select(None)

    def task_menu(self, event, task: Task):
        menu = tk.Menu(
            self,
            tearoff=0,
            font=font(10),
            bg=P.surface,
            fg=P.text,
            activebackground=P.accent_soft,
            activeforeground=P.text,
            bd=0,
        )
        if task.checkable:
            menu.add_command(label="Mark not done" if task.done else "Mark done", command=lambda: self.toggle(task))
        menu.add_command(label="Edit…", command=lambda: self.edit_task(task))
        menu.add_command(label="Copy to next week", command=lambda: self.duplicate_to_next_week(task))
        menu.add_separator()
        menu.add_command(label="Delete", command=lambda: self.delete_task(task))
        menu.tk_popup(event.x_root, event.y_root)

    def toggle(self, task: Task):
        self.store.set_done(task.id, not task.done)
        self.refresh()

    def toast(self, text, action=None, action_label="Undo"):
        if self._toast_job:
            self.after_cancel(self._toast_job)
        for child in self.toast_frame.winfo_children():
            if child is not self.toast_text:
                child.destroy()
        self.toast_text.configure(text=text)
        if action:

            def run():
                self.toast_frame.place_forget()
                action()

            tk.Button(
                self.toast_frame,
                text=action_label,
                command=run,
                bg=P.toast_bg,
                fg=P.toast_action,
                activebackground=P.toast_hover,
                activeforeground=P.toast_action,
                relief="flat",
                bd=0,
                font=font(10, bold=True),
                cursor="hand2",
            ).pack(side="left", padx=(16, 0))
        self.toast_frame.place(relx=0.5, rely=1.0, y=-28, anchor="s")
        self.toast_frame.lift()
        self._toast_job = self.after(9000 if action else 3500, self.toast_frame.place_forget)

    # ================================================================ rendering
    def refresh(self, reset_scroll=False):
        """Rebuild the list off-screen, then swap it in so there is no flicker."""
        if reset_scroll:
            self._scroll_left = 0.0
        offset = 0 if reset_scroll else self.canvas.canvasy(0)
        old = self.body
        self.cards = []
        self.body = tk.Frame(self.canvas, bg=P.bg)
        self.body.bind("<Configure>", self.sync_scrollregion)
        self.refresh_chrome()
        self._last_query = self.search_text()
        end = self.week + timedelta(days=6)
        self.page_title.config(text=self.course or "My To Do List")
        if self.view == "Load":
            self.heading.config(text=f"Workload: {long_date(self.week)} – {long_date(end)}, {end.year}")
            self.subheading.config(text="Open work only. Completed tasks are excluded from these counts.")
            self.overdue_link.pack_forget()
            self.render_load()
        else:
            self.heading.config(
                text=f"{long_date(self.week)} – {long_date(end)}, {end.year}"
                if self.view == "This Week"
                else f"{date.today():%A}, {long_date(date.today())}, {date.today().year}"
            )
            self.render_list()
        self.canvas.itemconfigure("tasks", window=self.body)
        old.destroy()
        self.update_idletasks()
        self.sync_scrollregion()
        self.canvas.yview_moveto(offset / max(self.body.winfo_reqheight(), 1))

    def update_subheading(self):
        if self.view == "Load":
            return
        scope = [t for t in self.scoped() if t.checkable and (not self.course or t.course == self.course)]
        done = sum(1 for t in scope if t.done)
        overdue = len(
            planner.filter_tasks(self.scoped(), "Overdue", today=date.today(), week=self.week, course=self.course)
        )
        self.subheading.config(text=f"{done} of {len(scope)} tasks completed" if scope else "No tasks yet")
        if overdue and self.view != "Overdue":
            self.overdue_link.config(text=f"   ·   {overdue} overdue ›")
            self.overdue_link.pack(side="left")
        else:
            self.overdue_link.pack_forget()

    def render_list(self):
        today = date.today()
        query = self._last_query
        self.update_subheading()
        if not self.store.tasks:
            return self.render_welcome()
        rows = planner.filter_tasks(
            self.scoped(), self.view, today=today, week=self.week, course=self.course, query=query
        )
        if not rows:
            empty = tk.Frame(self.body, bg=P.bg)
            empty.pack(fill="x", pady=60)
            tk.Label(empty, text="⌕" if query else "✓", bg=P.bg, fg=P.disabled, font=font(30)).pack()
            message = (
                f"No tasks match “{query}”."
                if query
                else f"Nothing in {self.term}."
                if not self.scoped()
                else "You're all caught up."
                if self.view in ("Overdue", "Upcoming")
                else "Nothing due this week."
                if self.view == "This Week"
                else "Nothing completed yet."
            )
            tk.Label(empty, text=message, bg=P.bg, fg=P.text_faint, font=font(11)).pack(pady=(4, 0))
            return
        for name, tasks in planner.group_by_day(rows, today):
            header = tk.Frame(self.body, bg=P.bg)
            header.pack(fill="x", pady=(16, 4))
            color = P.accent_dark if name == "Today" else P.danger if self.view == "Overdue" else P.text
            tk.Label(header, text=name, bg=P.bg, fg=color, font=font(10, bold=True)).pack(side="left")
            tk.Label(header, text=f"  {len(tasks)}", bg=P.bg, fg=P.text_faint, font=font(9)).pack(side="left")
            for task in tasks:
                self.make_card(task)

    def render_welcome(self):
        box = tk.Frame(self.body, bg=P.surface, highlightbackground=P.border, highlightthickness=1)
        box.pack(fill="x", pady=(30, 0), ipady=24)
        tk.Label(box, text="Welcome to School To Do", bg=P.surface, fg=P.text, font=font(17, bold=True)).pack(
            pady=(18, 6)
        )
        tk.Label(
            box,
            text="Import a syllabus, schedule, or spreadsheet and review the dates it finds,\n"
            "or add your first assignment by hand.",
            bg=P.surface,
            fg=P.text_muted,
            font=font(10),
            justify="center",
        ).pack()
        actions = tk.Frame(box, bg=P.surface)
        actions.pack(pady=(18, 4))
        theme.button(actions, "⇪  Import a syllabus", self.import_files, kind="primary").pack(side="left", padx=5)
        theme.button(actions, "+  Add a task", self.add_task).pack(side="left", padx=5)
        tk.Label(
            box,
            text="Tip: Ctrl+I imports, Ctrl+N adds a task, Ctrl+F searches, and arrow keys move through the list.".replace(
                "Ctrl", "⌘" if MOD == "Command" else "Ctrl"
            ),
            bg=P.surface,
            fg=P.text_faint,
            font=font(9),
        ).pack(pady=(14, 0))

    def render_load(self):
        tasks = [t for t in self.store.tasks if not self.course or t.course == self.course]  # a week can span terms
        load = planner.week_load(tasks, self.week)
        tk.Label(self.body, text="This week at a glance", bg=P.bg, fg=P.text, font=font(15, bold=True)).pack(
            anchor="w", pady=(8, 12)
        )
        overview = tk.Frame(self.body, bg=P.bg)
        overview.pack(fill="x", pady=(0, 18))
        for value, label, color in (
            (load.open_tasks, "open tasks", "#227fd3"),
            (minutes_label(load.minutes), "estimated time", P.text_faint),
            (load.exams, "exam reminders", "#e26d45"),
            (load.prep, "prep blocks", P.text_faint),
        ):
            card = tk.Frame(overview, bg=P.surface, highlightbackground=P.border, highlightthickness=1)
            card.pack(side="left", padx=(0, 10), ipadx=21, ipady=14)
            tk.Label(card, text=str(value), bg=P.surface, fg=color, font=font(19, bold=True)).pack(anchor="w")
            tk.Label(card, text=label, bg=P.surface, fg=P.text_muted, font=font(9)).pack(anchor="w")

        tk.Label(self.body, text="When the work is due", bg=P.bg, fg=P.text, font=font(12, bold=True)).pack(
            anchor="w", pady=(2, 8)
        )
        daily = tk.Frame(self.body, bg=P.bg)
        daily.pack(fill="x", pady=(0, 20))
        peak = load.busiest_minutes or 1
        for day, (minutes, count) in load.by_day.items():
            is_today = day == date.today()
            bg = P.accent_soft if is_today else P.surface
            tile = tk.Frame(
                daily, bg=bg, highlightbackground=P.today_border if is_today else P.border, highlightthickness=1
            )
            tile.pack(side="left", fill="both", expand=True, padx=(0, 7), ipady=10)
            tk.Label(
                tile,
                text=day.strftime("%a"),
                bg=bg,
                fg=P.accent_dark if is_today else P.text_muted,
                font=font(9, bold=True),
            ).pack()
            tk.Label(tile, text=short_date(day), bg=bg, fg=P.text, font=font(9)).pack(pady=(0, 7))
            meter = tk.Frame(tile, bg=P.meter_track, height=6)
            meter.pack(fill="x", padx=13)
            meter.pack_propagate(False)
            tk.Frame(meter, bg=P.accent, height=6).place(relwidth=minutes / peak, relheight=1)
            summary = minutes_label(minutes) if minutes else "Clear" if not count else "Reminder"
            tk.Label(tile, text=summary, bg=bg, fg=P.text if count else P.text_faint, font=font(9, bold=True)).pack(
                pady=(8, 1)
            )
            tk.Label(tile, text=f"{count} item{'s' if count != 1 else ''}", bg=bg, fg=P.text_muted, font=font(8)).pack()

        if not load.by_course:
            tk.Label(self.body, text="Nothing open this week.", bg=P.bg, fg=P.text_faint, font=font(11)).pack(
                anchor="w"
            )
            return
        tk.Label(self.body, text="By class", bg=P.bg, fg=P.text, font=font(12, bold=True)).pack(anchor="w", pady=(0, 7))
        for course, entry in load.by_course.items():
            icon, color = self.course_style(course)
            box = tk.Frame(self.body, bg=P.surface, highlightbackground=P.border, highlightthickness=1)
            box.pack(fill="x", pady=5)
            tk.Label(box, text=f"{icon}  {course}", bg=P.surface, fg=color, font=font(11, bold=True)).pack(
                side="left", padx=16, pady=13
            )
            pieces = [
                f"{n} {TYPES[k][0].lower()}{'s' if n != 1 else ''}" for k in KINDS if (n := entry["kinds"].get(k))
            ]
            tk.Label(box, text=" · ".join(pieces), bg=P.surface, fg=P.text_muted, font=font(10)).pack(side="left")
            tk.Label(
                box, text=minutes_label(entry["minutes"]), bg=P.surface, fg=P.text_muted, font=font(10, bold=True)
            ).pack(side="right", padx=16)

    # ================================================================ task cards
    def make_card(self, task: Task):
        card = TaskCard(self.body, task)
        card.pack(fill="x", pady=5)
        self.cards.append(card)

        def on_resize(event: tk.Event) -> None:
            if event.width != card.drawn_width:
                self.draw_card(card, event.width)

        card.bind("<Configure>", on_resize)
        card.bind("<Enter>", lambda _e: self.set_hover(card, True))
        card.bind("<Leave>", lambda _e: self.set_hover(card, False))
        card.bind("<Button-1>", lambda e: self.card_click(card, e))
        card.bind("<Button-2>" if sys.platform == "darwin" else "<Button-3>", lambda e: self.task_menu(e, task))
        self.draw_card(card, self.canvas.winfo_width())

    def set_hover(self, card: TaskCard, on: bool):
        if card.hover != on and not card.collapsing:
            card.hover = on
            self.draw_card(card, card.drawn_width)

    def card_click(self, card: TaskCard, event: tk.Event):
        if card.collapsing:
            return
        self.focus_set()  # take focus from the search box so list shortcuts work
        self.select(card)
        if event.x <= 48 and card.task.checkable:
            self.toggle_card(card)
        else:
            self.edit_task(card.task)

    def draw_card(self, card: TaskCard, width: int):
        if width < 420:
            return
        card.drawn_width = width
        card.delete("all")
        task: Task = card.task
        icon, color = self.course_style(task.course)
        type_name, type_color = TYPES[task.kind]
        completed, hover = task.done, card.hover
        right = width - 4
        fill = P.card_done if completed else P.hover if hover else P.surface
        selected = task.id == self.selected_id
        if selected:  # a 2px focus ring: the accent shape, then the card inset by 1px
            theme.rounded_rect(card, 1, 1, right + 1, CARD_H - 3, 17, P.accent)
        outline = P.accent if selected else P.border_hover if hover else P.border
        theme.rounded_rect(card, 2, 2, right, CARD_H - 4, 16, fill, outline)

        if not task.checkable:
            card.create_oval(19, 26, 39, 46, outline=type_color, width=2, fill=P.exam_soft)
            card.create_text(29, 36, text="!", fill=type_color, font=font(11, bold=True))
        else:
            ring = P.accent if hover and not completed else P.check_ring
            card.create_oval(
                19,
                26,
                39,
                46,
                outline=color if completed else ring,
                width=2,
                fill=color if completed else (P.accent_soft if hover else P.surface),
            )
            if completed:
                card.create_text(29, 36, text="✓", fill=P.on_accent, font=font(11, bold=True))

        course_label = theme.fit(f"{icon}  {task.course}", self.f_pill, 150)
        course_width = max(123, 26 + self.f_pill.measure(course_label))
        theme.rounded_rect(card, 52, 23, 52 + course_width, 49, 13, P.pill_done if completed else color)
        card.create_text(52 + course_width / 2, 36, text=course_label, fill=P.on_accent, font=self.f_pill)
        type_x = 62 + course_width
        type_width = max(58, 22 + self.f_pill.measure(type_name))
        theme.rounded_rect(card, type_x, 23, type_x + type_width, 49, 13, P.pill_done if completed else type_color)
        card.create_text(type_x + type_width / 2, 36, text=type_name, fill=P.on_accent, font=self.f_pill)

        if completed:
            status, status_font, status_color = "COMPLETED", self.f_status_bold, P.text_faint
        elif not task.checkable:
            status = "EXAM" + (f"  ·  {format_time(task.time)}" if task.time else "")
            status_font, status_color = self.f_status_bold, type_color
        else:
            status = f"{estimate_label(task.estimate)}  ·  Due {format_time(task.due_time)}"
            status_font, status_color = self.f_status, P.text_muted
        if self.view in ("Completed", "Overdue") or self._last_query:
            status = f"{short_date(task.due_date)}  ·  {status}" if not completed else status
        card.create_text(right - 25, 36, text=status, fill=status_color, font=status_font, anchor="e")

        title_x = type_x + 13 + type_width
        title_font = self.f_title_done if completed else self.f_title
        title = theme.fit(task.title, title_font, right - 25 - status_font.measure(status) - 24 - title_x)
        card.create_text(
            title_x, 36, text=title, fill=P.text_faint if completed else P.text, font=title_font, anchor="w"
        )
        if task.notes and not completed:
            card.create_text(
                title_x + title_font.measure(title) + 8, 36, text="✎", fill=P.text_faint, font=font(9), anchor="w"
            )

    def toggle_card(self, card: TaskCard):
        task: Task = card.task
        self.store.set_done(task.id, not task.done)
        self.draw_card(card, card.drawn_width)
        self.update_subheading()
        leaves = (self.view in ("Upcoming", "Overdue") and task.done) or (self.view == "Completed" and not task.done)
        if leaves:
            card.collapsing = True
            card.configure(cursor="arrow")
            self.after(320, lambda: self.collapse(card, CARD_H))
        return leaves

    def collapse(self, card: TaskCard, height: int):
        try:
            if not card.winfo_exists():
                return
        except tk.TclError:
            return
        height = int(height * 0.62)
        if height <= 3:
            self.refresh()
            return
        card.pack_configure(pady=max(0, int(5 * height / CARD_H)))
        card.configure(height=height)
        self.after(14, lambda: self.collapse(card, height))


def main() -> None:
    theme.enable_crisp_windows_rendering()
    try:
        store = TaskStore()
    except RuntimeError as error:
        root = tk.Tk()
        root.withdraw()
        messagebox.showwarning("School To Do", f"{error}\nStarting with an empty list.")
        root.destroy()
        store = TaskStore()
    App(store, Settings.load()).mainloop()


if __name__ == "__main__":
    main()
