"""The main School To Do window."""
from __future__ import annotations

import sys
import tkinter as tk
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

from . import __version__, dialogs, planner, theme
from .model import KINDS, Task, estimate_label, format_time, long_date, minutes_label, new_id, semester_label, short_date
from .store import TaskStore
from .theme import (ACCENT, ACCENT_DARK, ACCENT_SOFT, BG, BORDER, BORDER_HOVER, CARD_DONE, CARD_HOVER, SURFACE,
                    TEXT, TEXT_FAINT, TEXT_MUTED, TOAST_BG, TYPES, font)

CARD_H = 72
PLACEHOLDER = "Search tasks  (Ctrl+F)"
MOD = "Command" if sys.platform == "darwin" else "Control"
_KEEP = object()


class App(tk.Tk):
    def __init__(self, store: TaskStore | None = None):
        super().__init__()
        self.withdraw()
        theme.init_fonts(self)
        if sys.platform == "win32":
            self.tk.call("tk", "scaling", 1.15)
        self.title("School To Do")
        self.geometry("1320x820")
        self.minsize(980, 620)
        self.configure(bg=BG)

        self.store = store or TaskStore()
        today = date.today()
        self.week = planner.week_start(today)
        self.course: str | None = None
        self.view = "Upcoming"
        self.query = tk.StringVar()
        self.placeholder = True
        self.importing = False
        self.extra_scrollers: list[tk.Canvas] = []
        self._search_job = None
        self._last_query = ""
        self._scroll_left = 0.0
        self._scroll_job = None
        self._toast_job = None
        self.f_title = tkfont.Font(family=theme.FAMILY, size=11, weight="bold")
        self.f_title_done = tkfont.Font(family=theme.FAMILY, size=11, weight="bold", overstrike=1)
        self.f_status = tkfont.Font(family=theme.FAMILY, size=10)
        self.f_status_bold = tkfont.Font(family=theme.FAMILY, size=10, weight="bold")
        self.f_pill = tkfont.Font(family=theme.FAMILY, size=9, weight="bold")

        theme.style_ttk(self)
        self.build()
        self.update_idletasks()
        self.refresh(reset_scroll=True)
        self.deiconify()

    # ================================================================ layout
    def build(self):
        shell = tk.Frame(self, bg=BG)
        shell.pack(fill="both", expand=True)
        self.build_sidebar(shell)
        self.main = tk.Frame(shell, bg=BG)
        self.main.pack(side="left", fill="both", expand=True)

        top = tk.Frame(self.main, bg=SURFACE, height=78, highlightbackground="#e7e9ee", highlightthickness=1)
        top.pack(fill="x")
        top.pack_propagate(False)
        self.search = tk.Entry(top, textvariable=self.query, bg="#edf1f5", fg="#8a94a3", relief="flat", font=font(11),
                               insertbackground="#26313f", highlightthickness=1, highlightbackground="#edf1f5",
                               highlightcolor="#9cc7ef")
        self.query.set(PLACEHOLDER)
        self.search.bind("<FocusIn>", self.search_focus_in)
        self.search.bind("<FocusOut>", self.search_focus_out)
        self.search.bind("<KeyRelease>", self.on_search)
        self.search.bind("<Escape>", self.clear_search)
        self.search.pack(side="left", padx=30, pady=20, fill="x", expand=True, ipady=6)
        tk.Label(top, text=semester_label(date.today()), bg=SURFACE, fg="#526071", font=font(10, bold=True)).pack(side="right", padx=30)

        content = tk.Frame(self.main, bg=BG)
        content.pack(fill="both", expand=True, padx=34, pady=27)
        title = tk.Frame(content, bg=BG)
        title.pack(fill="x")
        self.page_title = tk.Label(title, text="My To Do List", bg=BG, fg="#101827", font=font(23, bold=True))
        self.page_title.pack(anchor="w")
        self.heading = tk.Label(title, bg=BG, fg=TEXT_MUTED, font=font(11))
        self.heading.pack(anchor="w", pady=(3, 0))
        status = tk.Frame(title, bg=BG)
        status.pack(anchor="w", pady=(3, 0))
        self.subheading = tk.Label(status, bg=BG, fg=TEXT_MUTED, font=font(10))
        self.subheading.pack(side="left")
        self.overdue_link = tk.Label(status, bg=BG, fg="#c14335", font=font(10, bold=True), cursor="hand2")
        self.overdue_link.bind("<Button-1>", lambda _e: self.go(view="Overdue"))
        nav = tk.Frame(title, bg=BG)
        nav.pack(side="right", anchor="ne", pady=(0, 8))
        for text, command, kind, size, pady in (("‹", lambda: self.move(-1), "secondary", 13, 0),
                                                ("This week", self.this_week, "secondary", 9, 6),
                                                ("›", lambda: self.move(1), "secondary", 13, 0),
                                                ("⇪ Import", self.import_files, "secondary", 9, 6),
                                                ("+ Add task", self.add_task, "primary", 9, 6)):
            theme.button(nav, text, command, kind=kind, size=size, padx=13, pady=pady).pack(side="left", padx=3, fill="y")

        self.tabs = tk.Frame(content, bg=BG)
        self.tabs.pack(fill="x", pady=(22, 10))
        self.tab_widgets = {}
        for view in planner.VIEWS:
            self.build_tab(view)

        self.list_shell = tk.Frame(content, bg=BG)
        self.list_shell.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(self.list_shell, bg=BG, highlightthickness=0, yscrollincrement=1)
        scrollbar = ttk.Scrollbar(self.list_shell, orient="vertical", command=self.canvas.yview, style="Slim.Vertical.TScrollbar")
        self.body = tk.Frame(self.canvas, bg=BG)
        self.canvas.create_window((0, 0), window=self.body, anchor="nw", tags="tasks")
        self.canvas.bind("<Configure>", self.on_canvas_resize)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y", padx=(6, 0))

        self.bind_all("<MouseWheel>", self.on_wheel)
        self.bind_all("<Button-4>", lambda e: self.on_wheel(e, delta=120))   # Linux
        self.bind_all("<Button-5>", lambda e: self.on_wheel(e, delta=-120))
        self.bind(f"<{MOD}-f>", lambda _e: (self.search.focus_set(), "break")[1])
        self.bind(f"<{MOD}-n>", lambda _e: self.add_task())
        self.bind(f"<{MOD}-i>", lambda _e: self.import_files())
        self.bind(f"<{MOD}-e>", lambda _e: self.export_csv())
        self.bind("<Alt-Left>", lambda _e: self.move(-1))
        self.bind("<Alt-Right>", lambda _e: self.move(1))

        self.toast_frame = tk.Frame(self.main, bg=TOAST_BG, padx=18, pady=10)
        self.toast_text = tk.Label(self.toast_frame, bg=TOAST_BG, fg="#ffffff", font=font(10, bold=True))
        self.toast_text.pack(side="left")

    def build_sidebar(self, shell):
        self.sidebar = tk.Frame(shell, bg=SURFACE, width=230, highlightbackground="#e7e9ee", highlightthickness=1)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self.side_buttons: list[tuple[str | None, str, tk.Button]] = []
        tk.Label(self.sidebar, text="School To Do", bg=SURFACE, fg="#101827", font=font(18, bold=True)).pack(anchor="w", padx=24, pady=(28, 22))
        self.side_button("⌂  Dashboard", None, "Upcoming")
        self.section_label("MY CLASSES")
        self.class_list = tk.Frame(self.sidebar, bg=SURFACE)
        self.class_list.pack(fill="x")
        self.shown_courses: tuple[str, ...] | None = None
        self.section_label("VIEWS")
        self.side_button("▣  Upcoming", None, "Upcoming")
        self.side_button("▤  Weekly load", None, "Load")
        self.side_button("✓  Completed", None, "Completed")
        self.section_label("DATA")
        self.side_button("⇪  Import syllabus", command=self.import_files)
        self.side_button("⇩  Export CSV", command=self.export_csv)
        tk.Label(self.sidebar, text=f"v{__version__}  ·  data stays on this computer", bg=SURFACE, fg="#b3bdc9",
                 font=font(8)).pack(side="bottom", anchor="w", padx=25, pady=16)

    def section_label(self, text):
        tk.Label(self.sidebar, text=text, bg=SURFACE, fg="#667085", font=font(9, bold=True)).pack(anchor="w", padx=25, pady=(18, 6))

    def side_button(self, text, course=None, view=None, parent=None, command=None, compact=False):
        widget = tk.Button(parent or self.sidebar, text=text, command=command or (lambda: self.go(course=course, view=view)),
                           bg=SURFACE, fg="#293240", activebackground=ACCENT_SOFT, activeforeground=ACCENT_DARK, relief="flat",
                           bd=0, anchor="w", font=font(10 if compact else 11), padx=15, pady=5 if compact else 9, cursor="hand2")
        widget.active = False
        theme.hoverable(widget, SURFACE, "#f1f5fa", lambda b=widget: b.active)
        widget.pack(fill="x", padx=12, pady=2)
        if not command:
            self.side_buttons.append((course, view, widget))

    def build_tab(self, view):
        wrap = tk.Frame(self.tabs, bg=BG)
        wrap.pack(side="left", padx=(0, 8))
        widget = tk.Button(wrap, text=view, command=lambda: self.go(view=view), bg=BG, fg="#6d7480",
                           activebackground="#eef3f8", relief="flat", bd=0, font=font(9), padx=12, pady=7, cursor="hand2")
        widget.pack()
        line = tk.Frame(wrap, height=2, bg=BG)
        line.pack(fill="x")
        theme.hoverable(widget, BG, "#eef3f8")
        self.tab_widgets[view] = (widget, line)

    # ================================================================ courses
    def courses(self) -> list[str]:
        return self.store.courses()

    def course_style(self, course: str) -> tuple[str, str]:
        return theme.course_style(course, self.courses())

    def rebuild_class_list(self):
        names = tuple(planner.active_courses(self.store.tasks, date.today()))
        if names == self.shown_courses:
            return
        self.shown_courses = names
        self.side_buttons = [entry for entry in self.side_buttons if entry[2].master is not self.class_list]
        for child in self.class_list.winfo_children():
            child.destroy()
        if not names:
            tk.Label(self.class_list, text="Classes appear here once\nyou add or import tasks.", bg=SURFACE, fg=TEXT_FAINT,
                     font=font(9), justify="left").pack(anchor="w", padx=27, pady=4)
        for course in names:
            self.side_button(f"{self.course_style(course)[0]}  {course}", course, "Upcoming", parent=self.class_list,
                             compact=len(names) > 5)
        if self.course and self.course not in names:
            self.course = None

    def refresh_chrome(self):
        self.rebuild_class_list()
        matched = False
        for course, view, widget in self.side_buttons:
            widget.active = not matched and course == self.course and view == self.view
            matched = matched or widget.active
            widget.configure(bg=ACCENT if widget.active else SURFACE, fg="#fff" if widget.active else "#293240",
                             activebackground=ACCENT if widget.active else ACCENT_SOFT,
                             activeforeground="#fff" if widget.active else ACCENT_DARK)
        for view, (widget, line) in self.tab_widgets.items():
            on = view == self.view
            widget.configure(fg=ACCENT_DARK if on else "#6d7480", font=font(9, bold=on))
            line.configure(bg=ACCENT if on else BG)
        if self.view == "Load":
            self.tabs.pack_forget()
        elif not self.tabs.winfo_manager():
            self.tabs.pack(fill="x", pady=(22, 10), before=self.list_shell)

    # ================================================================ navigation
    def go(self, *, view: str | None = None, course: str | None | object = _KEEP):
        """Switch view and/or course filter. course=None means all classes."""
        if course is not _KEEP:
            self.course = course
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
            self.search.configure(fg="#26313f")

    def search_focus_out(self, _e=None):
        if not self.query.get():
            self.placeholder = True
            self.query.set(PLACEHOLDER)
            self.search.configure(fg="#8a94a3")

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
        path = filedialog.asksaveasfilename(parent=self, title="Export tasks", defaultextension=".csv",
                                            initialfile=f"school-todo-{date.today().isoformat()}.csv",
                                            filetypes=[("CSV file", "*.csv")])
        if not path:
            return
        try:
            count = self.store.export_csv(Path(path))
        except OSError as error:
            messagebox.showerror("Export failed", str(error), parent=self)
            return
        self.toast(f"Exported {count} tasks")

    def task_menu(self, event, task: Task):
        menu = tk.Menu(self, tearoff=0, font=font(10), activebackground=ACCENT_SOFT, activeforeground=TEXT, bd=0)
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
            tk.Button(self.toast_frame, text=action_label, command=run, bg=TOAST_BG, fg="#8cc8ff", activebackground="#24304a",
                      activeforeground="#b5dcff", relief="flat", bd=0, font=font(10, bold=True), cursor="hand2").pack(side="left", padx=(16, 0))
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
        self.body = tk.Frame(self.canvas, bg=BG)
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
            self.heading.config(text=f"{long_date(self.week)} – {long_date(end)}, {end.year}" if self.view == "This Week"
                                else f"{date.today():%A}, {long_date(date.today())}, {date.today().year}")
            self.render_list()
        self.canvas.itemconfigure("tasks", window=self.body)
        old.destroy()
        self.update_idletasks()
        self.sync_scrollregion()
        self.canvas.yview_moveto(offset / max(self.body.winfo_reqheight(), 1))

    def update_subheading(self):
        if self.view == "Load":
            return
        scope = [t for t in self.store.tasks if t.checkable and (not self.course or t.course == self.course)]
        done = sum(1 for t in scope if t.done)
        overdue = len(planner.filter_tasks(self.store.tasks, "Overdue", today=date.today(), week=self.week, course=self.course))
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
        rows = planner.filter_tasks(self.store.tasks, self.view, today=today, week=self.week, course=self.course, query=query)
        if not rows:
            empty = tk.Frame(self.body, bg=BG)
            empty.pack(fill="x", pady=60)
            tk.Label(empty, text="⌕" if query else "✓", bg=BG, fg="#b3bdc9", font=font(30)).pack()
            message = (f"No tasks match “{query}”." if query else
                       "You're all caught up." if self.view in ("Overdue", "Upcoming") else
                       "Nothing due this week." if self.view == "This Week" else "Nothing completed yet.")
            tk.Label(empty, text=message, bg=BG, fg="#7d8592", font=font(11)).pack(pady=(4, 0))
            return
        for name, tasks in planner.group_by_day(rows, today):
            header = tk.Frame(self.body, bg=BG)
            header.pack(fill="x", pady=(16, 4))
            color = ACCENT_DARK if name == "Today" else "#c14335" if self.view == "Overdue" else "#202734"
            tk.Label(header, text=name, bg=BG, fg=color, font=font(10, bold=True)).pack(side="left")
            tk.Label(header, text=f"  {len(tasks)}", bg=BG, fg=TEXT_FAINT, font=font(9)).pack(side="left")
            for task in tasks:
                self.make_card(task)

    def render_welcome(self):
        box = tk.Frame(self.body, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
        box.pack(fill="x", pady=(30, 0), ipady=24)
        tk.Label(box, text="Welcome to School To Do", bg=SURFACE, fg=TEXT, font=font(17, bold=True)).pack(pady=(18, 6))
        tk.Label(box, text="Import a syllabus, schedule, or spreadsheet and review the dates it finds,\n"
                           "or add your first assignment by hand.", bg=SURFACE, fg=TEXT_MUTED, font=font(10),
                 justify="center").pack()
        actions = tk.Frame(box, bg=SURFACE)
        actions.pack(pady=(18, 4))
        theme.button(actions, "⇪  Import a syllabus", self.import_files, kind="primary").pack(side="left", padx=5)
        theme.button(actions, "+  Add a task", self.add_task).pack(side="left", padx=5)
        tk.Label(box, text="Tip: Ctrl+I imports, Ctrl+N adds a task, Ctrl+F searches.".replace("Ctrl", "⌘" if MOD == "Command" else "Ctrl"),
                 bg=SURFACE, fg=TEXT_FAINT, font=font(9)).pack(pady=(14, 0))

    def render_load(self):
        tasks = [t for t in self.store.tasks if not self.course or t.course == self.course]
        load = planner.week_load(tasks, self.week)
        tk.Label(self.body, text="This week at a glance", bg=BG, fg=TEXT, font=font(15, bold=True)).pack(anchor="w", pady=(8, 12))
        overview = tk.Frame(self.body, bg=BG)
        overview.pack(fill="x", pady=(0, 18))
        for value, label, color in ((load.open_tasks, "open tasks", "#227fd3"),
                                    (minutes_label(load.minutes), "estimated time", "#7c8794"),
                                    (load.exams, "exam reminders", "#e26d45"),
                                    (load.prep, "prep blocks", "#7c8794")):
            card = tk.Frame(overview, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
            card.pack(side="left", padx=(0, 10), ipadx=21, ipady=14)
            tk.Label(card, text=str(value), bg=SURFACE, fg=color, font=font(19, bold=True)).pack(anchor="w")
            tk.Label(card, text=label, bg=SURFACE, fg="#5d6876", font=font(9)).pack(anchor="w")

        tk.Label(self.body, text="When the work is due", bg=BG, fg=TEXT, font=font(12, bold=True)).pack(anchor="w", pady=(2, 8))
        daily = tk.Frame(self.body, bg=BG)
        daily.pack(fill="x", pady=(0, 20))
        peak = load.busiest_minutes or 1
        for day, (minutes, count) in load.by_day.items():
            is_today = day == date.today()
            bg = "#eaf4ff" if is_today else SURFACE
            tile = tk.Frame(daily, bg=bg, highlightbackground="#b8d9f5" if is_today else BORDER, highlightthickness=1)
            tile.pack(side="left", fill="both", expand=True, padx=(0, 7), ipady=10)
            tk.Label(tile, text=day.strftime("%a"), bg=bg, fg=ACCENT_DARK if is_today else "#64748b", font=font(9, bold=True)).pack()
            tk.Label(tile, text=short_date(day), bg=bg, fg=TEXT, font=font(9)).pack(pady=(0, 7))
            meter = tk.Frame(tile, bg="#e5eaf0", height=6)
            meter.pack(fill="x", padx=13)
            meter.pack_propagate(False)
            tk.Frame(meter, bg="#2386e8", height=6).place(relwidth=minutes / peak, relheight=1)
            summary = minutes_label(minutes) if minutes else "Clear" if not count else "Reminder"
            tk.Label(tile, text=summary, bg=bg, fg=TEXT if count else "#8993a1", font=font(9, bold=True)).pack(pady=(8, 1))
            tk.Label(tile, text=f"{count} item{'s' if count != 1 else ''}", bg=bg, fg="#667085", font=font(8)).pack()

        if not load.by_course:
            tk.Label(self.body, text="Nothing open this week.", bg=BG, fg="#7d8592", font=font(11)).pack(anchor="w")
            return
        tk.Label(self.body, text="By class", bg=BG, fg=TEXT, font=font(12, bold=True)).pack(anchor="w", pady=(0, 7))
        for course, entry in load.by_course.items():
            icon, color = self.course_style(course)
            box = tk.Frame(self.body, bg=SURFACE, highlightbackground=BORDER, highlightthickness=1)
            box.pack(fill="x", pady=5)
            tk.Label(box, text=f"{icon}  {course}", bg=SURFACE, fg=color, font=font(11, bold=True)).pack(side="left", padx=16, pady=13)
            pieces = [f"{n} {TYPES[k][0].lower()}{'s' if n != 1 else ''}" for k in KINDS if (n := entry["kinds"].get(k))]
            tk.Label(box, text=" · ".join(pieces), bg=SURFACE, fg="#4b5563", font=font(10)).pack(side="left")
            tk.Label(box, text=minutes_label(entry["minutes"]), bg=SURFACE, fg="#526071", font=font(10, bold=True)).pack(side="right", padx=16)

    # ================================================================ task cards
    def make_card(self, task: Task):
        card = tk.Canvas(self.body, bg=BG, height=CARD_H, highlightthickness=0, cursor="hand2")
        card.task, card.hover, card.drawn_width, card.collapsing = task, False, 0, False
        card.pack(fill="x", pady=5)
        card.bind("<Configure>", lambda e, w=card: self.draw_card(w, e.width) if e.width != w.drawn_width else None)
        card.bind("<Enter>", lambda _e, w=card: self.set_hover(w, True))
        card.bind("<Leave>", lambda _e, w=card: self.set_hover(w, False))
        card.bind("<Button-1>", lambda e, w=card: self.card_click(w, e))
        card.bind("<Button-2>" if sys.platform == "darwin" else "<Button-3>", lambda e, t=task: self.task_menu(e, t))
        self.draw_card(card, self.canvas.winfo_width())

    def set_hover(self, card, on):
        if card.hover != on and not card.collapsing:
            card.hover = on
            self.draw_card(card, card.drawn_width)

    def card_click(self, card, event):
        if card.collapsing:
            return
        if event.x <= 48 and card.task.checkable:
            self.toggle_card(card)
        else:
            self.edit_task(card.task)

    def draw_card(self, card, width):
        if width < 420:
            return
        card.drawn_width = width
        card.delete("all")
        task: Task = card.task
        icon, color = self.course_style(task.course)
        type_name, type_color = TYPES[task.kind]
        completed, hover = task.done, card.hover
        right = width - 4
        fill = CARD_DONE if completed else CARD_HOVER if hover else SURFACE
        theme.rounded_rect(card, 2, 2, right, CARD_H - 4, 16, fill, BORDER_HOVER if hover else BORDER)

        if not task.checkable:
            card.create_oval(19, 26, 39, 46, outline=type_color, width=2, fill="#fff4ef")
            card.create_text(29, 36, text="!", fill=type_color, font=font(11, bold=True))
        else:
            ring = ACCENT if hover and not completed else "#9eabb9"
            card.create_oval(19, 26, 39, 46, outline=color if completed else ring, width=2,
                             fill=color if completed else ("#eef6ff" if hover else "#ffffff"))
            if completed:
                card.create_text(29, 36, text="✓", fill="#ffffff", font=font(11, bold=True))

        course_label = theme.fit(f"{icon}  {task.course}", self.f_pill, 150)
        course_width = max(123, 26 + self.f_pill.measure(course_label))
        theme.rounded_rect(card, 52, 23, 52 + course_width, 49, 13, "#a7afb9" if completed else color)
        card.create_text(52 + course_width / 2, 36, text=course_label, fill="#ffffff", font=self.f_pill)
        type_x = 62 + course_width
        type_width = max(58, 22 + self.f_pill.measure(type_name))
        theme.rounded_rect(card, type_x, 23, type_x + type_width, 49, 13, "#b4bbc4" if completed else type_color)
        card.create_text(type_x + type_width / 2, 36, text=type_name, fill="#ffffff", font=self.f_pill)

        if completed:
            status, status_font, status_color = "COMPLETED", self.f_status_bold, "#6f7b87"
        elif not task.checkable:
            status = "EXAM" + (f"  ·  {format_time(task.time)}" if task.time else "")
            status_font, status_color = self.f_status_bold, type_color
        else:
            status = f"{estimate_label(task.estimate)}  ·  Due {format_time(task.due_time)}"
            status_font, status_color = self.f_status, "#435063"
        if self.view in ("Completed", "Overdue") or self._last_query:
            status = f"{short_date(task.due_date)}  ·  {status}" if not completed else status
        card.create_text(right - 25, 36, text=status, fill=status_color, font=status_font, anchor="e")

        title_x = type_x + 13 + type_width
        title_font = self.f_title_done if completed else self.f_title
        title = theme.fit(task.title, title_font, right - 25 - status_font.measure(status) - 24 - title_x)
        card.create_text(title_x, 36, text=title, fill="#7c8794" if completed else TEXT, font=title_font, anchor="w")
        if task.notes and not completed:
            card.create_text(title_x + title_font.measure(title) + 8, 36, text="✎", fill=TEXT_FAINT, font=font(9), anchor="w")

    def toggle_card(self, card):
        task: Task = card.task
        self.store.set_done(task.id, not task.done)
        self.draw_card(card, card.drawn_width)
        self.update_subheading()
        leaves = (self.view in ("Upcoming", "Overdue") and task.done) or (self.view == "Completed" and not task.done)
        if leaves:
            card.collapsing = True
            card.configure(cursor="arrow")
            self.after(320, lambda: self.collapse(card, CARD_H))

    def collapse(self, card, height):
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
    App(store).mainloop()


if __name__ == "__main__":
    main()
