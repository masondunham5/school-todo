# School To Do

[![tests](https://github.com/masondunham5/school-todo/actions/workflows/tests.yml/badge.svg)](https://github.com/masondunham5/school-todo/actions/workflows/tests.yml)
[![release](https://img.shields.io/github/v/release/masondunham5/school-todo)](https://github.com/masondunham5/school-todo/releases/latest)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

A private, offline desktop planner for students. Track assignments, quizzes, labs, and exams across all your classes, see how heavy each week is, and import deadlines straight from a syllabus.

No account, no cloud, no telemetry: your tasks live in one JSON file on your computer.

![Demo: checking off a task, importing a syllabus, the weekly load view, and dark mode](docs/demo.gif)

## Download

**Windows:** grab `SchoolToDo-…-windows.exe` from the [latest release](https://github.com/masondunham5/school-todo/releases/latest) and double-click it. Nothing else to install.

> Windows may warn that the app is from an unknown publisher because it isn't code-signed. Click **More info → Run anyway**, or [run it from source](#run-from-source) instead.

## Features

- **One list for every class**: check tasks off with a click; exams show as reminder cards that can't be checked off
- **Views**: Overdue, Upcoming, This Week, and Completed, plus a per-class filter in the sidebar
- **Semesters**: switch terms from the top bar; past semesters stay browsable without cluttering the current one
- **Weekly load**: estimated hours per day and per class, so you can see a crunch week coming
- **Syllabus import**: pull dates out of PDFs, Word docs, spreadsheets, CSVs, web pages, and screenshots, then review every row before anything is added
- **Calendar export**: save upcoming work as an `.ics` file for Google Calendar, Outlook, or Apple Calendar, with a reminder on each event
- **Desktop reminders**: native notifications for work due in the next 24 hours (configurable) while the app is open
- **Dark mode**: light, dark, or match your system
- **Quick editing**: flexible dates (`Oct 6`, `10/6`, `tomorrow`), optional due times, time estimates, notes, and repeat-weekly tasks
- **Undo** for deletes and imports, and **CSV export** for backups

| Weekly load | Dark mode |
| --- | --- |
| ![Weekly load](docs/weekly-load.png) | ![Dark mode](docs/dark-mode.png) |

### Keyboard shortcuts

| Keys | Action |
| --- | --- |
| `↑` `↓` (or `j` `k`) | Move through the task list |
| `Space` (or `x`) | Check off the selected task |
| `Enter` (or `e`) | Edit the selected task |
| `Delete` | Delete the selected task (with undo) |
| `Ctrl+N` / `Ctrl+I` / `Ctrl+F` | Add a task / import files / search |
| `Ctrl+E` | Export CSV |
| `Ctrl+,` | Settings |
| `Alt+←` `Alt+→` | Previous / next week |

On macOS, use `⌘` instead of `Ctrl`.

## Importing a syllabus

Click **Import** (or press `Ctrl+I`) and choose one or more files.

| File | How it's read |
| --- | --- |
| `.csv`, `.xlsx` | Columns are matched by header (`due_date`, `course`, `type`, `title`, ...). See [`examples/sample_schedule.csv`](examples/sample_schedule.csv). |
| `.pdf`, `.docx`, `.txt`, `.md`, `.html` | Narrowed to the lines that contain dates, then read by a local AI model if one is running, or by pattern matching if not. |
| `.png`, `.jpg`, `.webp` | Needs a local vision model (see below). |

![Import review](docs/import-review.png)

Every row in the review window is labeled:

- **Found in file**: the date was verified in the source text
- **Double-check**: probably right
- **Unverified**: not confirmed in the text, so it's unchecked by default
- **Already listed**: matches a task you already have

Nothing is saved until you click **Import**, and the toast afterwards offers **Undo**.

### Optional: better extraction with a local model

If [Ollama](https://ollama.com) is running, syllabi are read by a local model, so your files never leave your computer. Every date the model returns is checked against the file's text.

```bash
ollama pull qwen3-vl:8b-instruct   # handles text and images
```

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `SCHOOL_TODO_MODEL` | auto | Force a specific Ollama model |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434/api` | Point to a different Ollama server |
| `SCHOOL_TODO_HOME` | per-OS app data folder | Store your data somewhere else, such as a synced folder |

## Where your data lives

| OS | Location |
| --- | --- |
| Windows | `%LOCALAPPDATA%\School To Do\` |
| macOS | `~/Library/Application Support/School To Do/` |
| Linux | `~/.local/share/school-todo/` |

The folder holds `tasks.json` (your tasks) and `settings.json` (theme and reminder preferences). **Settings → Open data folder** takes you there. Saves are atomic (written to a temp file, then swapped in), so a crash can't leave a half-written file. If the task file is ever unreadable, it's set aside as `tasks.corrupt.json` instead of being overwritten.

## Run from source

You need Python 3.10 or newer. The app itself uses only the standard library (Tkinter).

```bash
git clone https://github.com/masondunham5/school-todo.git
cd school-todo
python -m venv .venv
# Windows:  .venv\Scripts\activate      macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt   # optional: lets you import PDF and Excel files
python -m school_todo
```

On Windows you can also double-click `run.pyw` to open the app without a console window. To install it as a command instead, run `pip install ".[import]"`, then `school-todo`.

> **Linux:** if Tkinter is missing, install your distro's package (for example `sudo apt install python3-tk`). Desktop reminders use `notify-send` when it's available.

## Development

```bash
pip install -e ".[dev]"
python -m pytest          # 45 tests, including GUI tests that drive the real window
ruff check . && ruff format --check .
mypy
```

GitHub Actions runs linting, type checking, and the full test suite on Windows, macOS, and Linux. Pushing a version tag (`git tag v1.2.0 && git push --tags`) builds the Windows `.exe` and publishes a release.

| Script | What it does |
| --- | --- |
| `python tools/build_exe.py` | Builds `dist/SchoolToDo.exe` with PyInstaller |
| `python tools/make_media.py` | Regenerates the README screenshots and demo GIF from demo data |
| `python tools/make_icon.py` | Redraws the app icon |

### Project layout

```
school_todo/
  app.py        main window: sidebar, task cards, weekly load, keyboard navigation
  dialogs.py    add/edit task, settings, import progress, import review
  importer.py   date extraction from documents (no UI)
  planner.py    filtering, grouping, semesters, workload math (no UI)
  reminders.py  due-soon detection and native notifications
  ics.py        calendar (.ics) export
  store.py      JSON persistence, settings, and CSV export
  model.py      Task dataclass and formatting helpers
  theme.py      light/dark palettes, fonts, and shared widgets
tests/          pytest suite
tools/          build, screenshot, and icon scripts
```

## License

[MIT](LICENSE)
