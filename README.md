# School To Do

A private, offline desktop planner for students. Track assignments, quizzes, labs, and exams across all your classes, see how heavy each week is, and import deadlines straight from a syllabus.

No account, no cloud, no telemetry: your tasks live in one JSON file on your computer.

![Upcoming tasks](docs/upcoming.png)

## Features

- **One list for every class**: check tasks off with a click; exams show as reminder cards that can't be checked off
- **Views**: Overdue, Upcoming, This Week, and Completed, plus a per-class filter in the sidebar
- **Weekly load**: estimated hours per day and per class, so you can see a crunch week coming
- **Syllabus import**: pull dates out of PDFs, Word docs, spreadsheets, CSVs, web pages, and screenshots, then review every row before anything is added
- **Quick editing**: flexible dates (`Oct 6`, `10/6`, `tomorrow`), optional due times, time estimates, notes, and repeat-weekly tasks
- **Undo** for deletes and imports, and **CSV export** for backups
- **Keyboard shortcuts**: `Ctrl+N` add, `Ctrl+I` import, `Ctrl+F` search, `Ctrl+E` export, `Alt+←/→` change week (`⌘` on macOS)

| Weekly load | Import review |
| --- | --- |
| ![Weekly load](docs/weekly-load.png) | ![Import review](docs/import-review.png) |

## Getting started

You need Python 3.10 or newer. The app itself uses only the standard library (Tkinter).

```bash
git clone https://github.com/masondunham5/school-todo.git
cd school-todo
python -m venv .venv
# Windows:  .venv\Scripts\activate      macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt   # optional: lets you import PDF and Excel files
python -m school_todo
```

On Windows you can also double-click `run.pyw` to open the app without a console window.

To install it as a command instead:

```bash
pip install ".[import]"
school-todo
```

> **Linux:** if Tkinter is missing, install your distro's package (for example `sudo apt install python3-tk`).

## Importing a syllabus

Click **Import** (or press `Ctrl+I`) and choose one or more files.

| File | How it's read |
| --- | --- |
| `.csv`, `.xlsx` | Columns are matched by header (`due_date`, `course`, `type`, `title`, ...). See [`examples/sample_schedule.csv`](examples/sample_schedule.csv). |
| `.pdf`, `.docx`, `.txt`, `.md`, `.html` | Narrowed to the lines that contain dates, then read by a local AI model if one is running, or by pattern matching if not. |
| `.png`, `.jpg`, `.webp` | Needs a local vision model (see below). |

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
| `SCHOOL_TODO_HOME` | per-OS app data folder | Store `tasks.json` somewhere else, such as a synced folder |

## Where your data lives

| OS | Location |
| --- | --- |
| Windows | `%LOCALAPPDATA%\School To Do\tasks.json` |
| macOS | `~/Library/Application Support/School To Do/tasks.json` |
| Linux | `~/.local/share/school-todo/tasks.json` |

Saves are atomic (written to a temp file, then swapped in), so a crash can't leave a half-written file. If the file is ever unreadable, it's set aside as `tasks.corrupt.json` instead of being overwritten.

## Project layout

```
school_todo/
  app.py        main window: sidebar, task cards, weekly load
  dialogs.py    add/edit task, import progress, import review
  importer.py   date extraction from documents (no UI)
  planner.py    filtering, grouping, workload math (no UI)
  store.py      JSON persistence and CSV export
  model.py      Task dataclass and formatting helpers
  theme.py      colors, fonts, and shared widgets
tests/          pytest suite for all non-UI logic
```

## Development

```bash
pip install -e ".[dev]"
python -m pytest
```

GitHub Actions runs the tests on Windows, macOS, and Linux.

## License

[MIT](LICENSE)
