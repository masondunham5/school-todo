"""Find dates and deadlines in syllabi, schedules, and spreadsheets.

Everything runs on this computer. Spreadsheets with labeled columns are read
directly. Other documents are narrowed to their date-bearing lines and read by
a local Ollama model when one is running; every date the model returns must
also appear in the source text, otherwise it is flagged for review. Without
Ollama, a pattern-matching fallback is used. Nothing is saved here: callers
get proposals that the user reviews first.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import os
import re
import threading
import urllib.error
import urllib.request
import zipfile
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from datetime import time as dtime
from difflib import SequenceMatcher
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

from .model import KINDS, format_time

__all__ = [
    "Found",
    "ImportResult",
    "ImportCancelled",
    "analyze_files",
    "parse_time",
    "format_time",
    "parse_date_input",
    "similar_titles",
    "SUPPORTED",
    "FILE_DIALOG_TYPES",
]
TEXT_TYPES = {".pdf", ".docx", ".txt", ".md", ".html", ".htm"}
SHEET_TYPES = {".xlsx", ".xlsm", ".csv"}
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp"}
SUPPORTED = TEXT_TYPES | SHEET_TYPES | IMAGE_TYPES
FILE_DIALOG_TYPES = [
    ("Class documents", " ".join(f"*{ext}" for ext in sorted(SUPPORTED | {".xlsm"}))),
    ("All files", "*.*"),
]
OLLAMA_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/api").rstrip("/")
PREFERRED_MODELS = ("qwen3-vl:8b-instruct", "qwen3-vl", "qwen3", "llama3.1:8b", "llama3", "gemma3")
VISION_FAMILIES = ("qwen3-vl", "qwen2.5vl", "gemma3", "llava", "llama3.2-vision", "minicpm-v")
CHUNK_CHARS = 5500


# confidence: "high" = verified, "check" = probably right, "low" = unverified (unchecked by default)
@dataclass
class Found:
    due: str
    title: str
    kind: str
    course: str | None = None
    time: str | None = None
    source: str = ""
    confidence: str = "check"
    minutes: int | None = None
    notes: str = ""
    origin: str = ""


@dataclass
class ImportResult:
    items: list[Found] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)
    used_model: str | None = None


class ImportCancelled(Exception):
    pass


# ---------------------------------------------------------------- dates & times
MONTH_RE = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
DATE_RES = (
    ("iso", re.compile(r"\b(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\b")),
    ("name_day", re.compile(rf"\b{MONTH_RE}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s*(20\d{{2}}))?", re.I)),
    ("day_name", re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{MONTH_RE}\b\.?(?:,?\s*(20\d{{2}}))?", re.I)),
    (
        "numeric",
        re.compile(r"(?<![\d/.:])(\d{1,2})/(\d{1,2})(?:/(\d{2}|20\d{2}))?(?![\d/%])(?!\s+(?:of|points?|pts)\b)", re.I),
    ),
)
TIME_RE = re.compile(
    r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)(?![a-z])|\b([01]?\d|2[0-3]):([0-5]\d)\b|\b(noon|midnight)\b", re.I
)
WEEKDAY_RE = re.compile(
    r"\b(mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:r(?:s(?:day)?)?)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)\b\.?,?",
    re.I,
)


@dataclass
class DateHit:
    start: int
    end: int
    month: int
    day: int
    year: int | None


def find_dates(text: str) -> list[DateHit]:
    hits: list[DateHit] = []
    taken: list[tuple[int, int]] = []
    for kind, pattern in DATE_RES:
        for m in pattern.finditer(text):
            if any(a < m.end() and m.start() < b for a, b in taken):
                continue
            g = m.groups()
            year: int | None
            try:
                if kind == "iso":
                    year, month, day = int(g[0]), int(g[1]), int(g[2])
                elif kind == "name_day":
                    month, day, year = MONTHS[g[0][:3].lower()], int(g[1]), int(g[2]) if g[2] else None
                elif kind == "day_name":
                    day, month, year = int(g[0]), MONTHS[g[1][:3].lower()], int(g[2]) if g[2] else None
                else:
                    month, day = int(g[0]), int(g[1])
                    year = None if not g[2] else (int(g[2]) + 2000 if len(g[2]) == 2 else int(g[2]))
                date(year or 2024, month, day)  # validates (2024 allows Feb 29)
            except (ValueError, KeyError):
                continue
            hits.append(DateHit(m.start(), m.end(), month, day, year))
            taken.append((m.start(), m.end()))
    return sorted(hits, key=lambda h: h.start)


class YearGuesser:
    """Pick a year for dates written without one."""

    def __init__(self, text: str, today: date | None = None):
        self.today = today or date.today()
        full = [
            date(h.year, h.month, h.day)
            for h in find_dates(text)
            if h.year and 2015 <= h.year <= 2040 and _valid(h.year, h.month, h.day)
        ]
        if full:
            full.sort()
            self.anchor = full[len(full) // 2]
        else:
            years = Counter(int(y) for y in re.findall(r"\b(20[2-3]\d)\b", text))
            self.anchor = (
                date(years.most_common(1)[0][0], 10, 1)
                if years and abs(years.most_common(1)[0][0] - self.today.year) > 1
                else self.today
            )

    def resolve(self, month: int, day: int, year: int | None = None) -> date | None:
        if year and _valid(year, month, day):
            return date(year, month, day)
        options = [
            date(y, month, day)
            for y in (self.anchor.year - 1, self.anchor.year, self.anchor.year + 1)
            if _valid(y, month, day)
        ]
        return min(options, key=lambda d: abs((d - self.anchor).days)) if options else None


def _squash(text: str) -> str:
    """Lowercase and drop everything but letters and digits, for fuzzy comparisons."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _valid(y: int, m: int, d: int) -> bool:
    try:
        date(y, m, d)
        return True
    except ValueError:
        return False


def parse_time(text: str | None) -> str | None:
    """'5pm', '11:59 PM', '17:00', 'noon' -> 'HH:MM'."""
    if not text:
        return None
    m = TIME_RE.search(text)
    if not m:
        return None
    if m.group(6):
        return "12:00" if m.group(6).lower() == "noon" else "23:59"
    if m.group(1):
        hour, minute = int(m.group(1)), int(m.group(2) or 0)
        if not 1 <= hour <= 12 or minute > 59:
            return None
        pm = m.group(3).lower().startswith("p")
        hour = (hour % 12) + (12 if pm else 0)
        return f"{hour:02d}:{minute:02d}"
    return f"{int(m.group(4)):02d}:{m.group(5)}"


def parse_date_input(text: str, today: date | None = None) -> date | None:
    """Accept 2026-10-06, 10/6, Oct 6, 6 October 2026, today, tomorrow."""
    text = text.strip().lower()
    today = today or date.today()
    if text in ("today", "tod"):
        return today
    if text in ("tomorrow", "tmr", "tom"):
        return today + timedelta(days=1)
    try:
        return date.fromisoformat(text)
    except ValueError:
        pass
    hits = find_dates(text)
    if not hits:
        return None
    hit = hits[0]
    return YearGuesser("", today).resolve(hit.month, hit.day, hit.year)


# ---------------------------------------------------------------- course & kind
COURSE_RE = re.compile(r"\b([A-Z]{2,4})[ \-]?(\d{3}[A-Z]?)(?:-([A-Z])\b)?(?![\d])")
NOT_COURSES = {"ISBN", "PAGE", "ROOM", "UTC", "EST", "EDT", "PDF", "HW", "PM", "AM", "COVID", "FAQ", "GPA", "ID"}
KIND_WORDS = (
    ("quiz", re.compile(r"\bquiz(?:zes)?\b", re.I)),
    ("exam", re.compile(r"\b(exams?|midterms?|final exams?|tests?)\b", re.I)),
    ("lab", re.compile(r"\blabs?\b", re.I)),
    ("exercise", re.compile(r"\b(exercises?|problem sets?|psets?|worksheets?)\b", re.I)),
    (
        "assignment",
        re.compile(
            r"\b(assignments?|homework|hw\s?\d+|projects?|papers?|essays?|reports?|presentations?|proposals?|submissions?|drafts?|due|deliverables?|reflections?|discussions? posts?|portfolio)\b",
            re.I,
        ),
    ),
    ("exam", re.compile(r"\bfinals?\b", re.I)),
    ("prep", re.compile(r"\b(readings?|read ch(?:apter)?s?|chapters?|videos?)\b", re.I)),
)
SKIP_RE = re.compile(
    r"\b(no class|no classes|holiday|spring break|fall break|thanksgiving|recess|office hours|university closed|reading day)\b",
    re.I,
)


def guess_kind(text: str, default: str | None = "assignment") -> str | None:
    for kind, pattern in KIND_WORDS:
        if pattern.search(text):
            return kind
    return default


def normalize_course(value: str | None, known: list[str]) -> str | None:
    if not value or not str(value).strip():
        return None
    value = " ".join(str(value).split())
    m = COURSE_RE.search(value.upper())
    code = (f"{m.group(1)} {m.group(2)}" + (f"-{m.group(3)}" if m.group(3) else "")) if m else value
    for name in known:
        if _squash(name) == _squash(code) or _squash(name).startswith(_squash(code)):
            return name
    return code


def guess_course(text: str, filename: str, known: list[str]) -> str | None:
    for source in (Path(filename).stem.replace("_", " "), text[:4000]):
        counts = Counter(
            f"{m.group(1)} {m.group(2)}" for m in COURSE_RE.finditer(source.upper()) if m.group(1) not in NOT_COURSES
        )
        if counts:
            return normalize_course(counts.most_common(1)[0][0], known)
    return None


# ---------------------------------------------------------------- file readers
class _HtmlText(HTMLParser):
    BLOCK = {"p", "div", "tr", "li", "br", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section", "article"}

    def __init__(self):
        super().__init__()
        self.out: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"} and self.skip:
            self.skip -= 1
        elif tag in {"td", "th"}:
            self.out.append(" | ")
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.out.append(" ".join(data.split()) + " ")


def _clean_lines(text: str) -> str:
    lines = []
    for line in text.splitlines():
        line = re.sub(r"[ \t]{3,}", " | ", line.strip())
        line = re.sub(r"\s+", " ", line).strip(" |")
        if line:
            lines.append(line)
    return "\n".join(lines)


def read_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise ValueError("Reading PDFs needs the pypdf package: pip install pypdf") from error
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            reader.decrypt("")
        pages = []
        for page in reader.pages:
            try:
                pages.append(page.extract_text(extraction_mode="layout") or "")
            except Exception:
                pages.append(page.extract_text() or "")
    except Exception as error:
        raise ValueError("This PDF couldn't be opened. It may be password protected or damaged.") from error
    text = _clean_lines("\n".join(pages))
    if len(text) < 40:
        raise ValueError(
            "This PDF has no selectable text (it's probably a scan). Take a screenshot of the schedule pages and import the image instead."
        )
    return text


def read_docx(path: Path) -> str:
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    try:
        with zipfile.ZipFile(path) as archive:
            root = ElementTree.fromstring(archive.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as error:
        raise ValueError("This Word file couldn't be read. Save it as a .docx (not .doc) and try again.") from error

    def text_of(el):
        return "".join(t.text or "" for t in el.iter(f"{{{ns['w']}}}t"))

    lines = []
    body = root.find("w:body", ns)
    for child in body if body is not None else []:
        tag = child.tag.split("}")[1]
        if tag == "p":
            lines.append(text_of(child))
        elif tag == "tbl":
            for row in child.iter(f"{{{ns['w']}}}tr"):
                lines.append(" | ".join(text_of(cell).strip() for cell in row.iter(f"{{{ns['w']}}}tc")))
    return _clean_lines("\n".join(lines))


def read_text_file(path: Path) -> str:
    raw = path.read_bytes().decode("utf-8", errors="replace")
    if path.suffix.lower() in {".html", ".htm"}:
        parser = _HtmlText()
        parser.feed(raw)
        raw = "".join(parser.out)
    return _clean_lines(raw)


def read_sheets(path: Path) -> list[tuple[str, list[list[object]]]]:
    if path.suffix.lower() == ".csv":
        raw = path.read_bytes().decode("utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(raw[:4000], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        rows: list[list[object]] = [list(row) for row in csv.reader(io.StringIO(raw), dialect)]
        return [(path.stem, rows)]
    try:
        from openpyxl import load_workbook
    except ImportError as error:
        raise ValueError("Reading Excel files needs the openpyxl package: pip install openpyxl") from error
    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except Exception as error:
        raise ValueError("This workbook couldn't be opened. Save it as a standard .xlsx file and try again.") from error
    return [(sheet.title, [list(row) for row in sheet.iter_rows(values_only=True)]) for sheet in workbook.worksheets]


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M") if value.time() != dtime() else value.strftime("%Y-%m-%d")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return " ".join(str(value).split())


def sheets_to_text(sheets) -> str:
    out = []
    for name, rows in sheets:
        lines = [" | ".join(_cell_text(c) for c in row).strip(" |") for row in rows]
        out.append(f"Sheet: {name}\n" + "\n".join(line for line in lines if line))
    return "\n\n".join(out)


# ---------------------------------------------------------------- spreadsheets (no model)
HEADER_WORDS = {
    "due": ("due date", "due", "deadline", "date", "when", "day"),
    "title": (
        "assignment",
        "deliverable",
        "due",
        "task",
        "title",
        "assessment",
        "item",
        "activity",
        "description",
        "name",
        "what",
        "topic",
    ),
    "course": ("course", "class", "subject"),
    "kind": ("type", "category", "kind"),
    "minutes": ("estimated minutes", "minutes", "estimate", "est"),
    "notes": ("notes", "note", "comments", "details"),
    "time": ("time", "due time"),
}


def _match_columns(header: list[str]) -> dict[str, int]:
    cols: dict[str, int] = {}
    cells = [cell.replace("_", " ").lower().strip() for cell in header]
    for role in ("minutes", "time", "due", "title", "course", "kind", "notes"):
        for word in HEADER_WORDS[role]:  # earlier words win, e.g. "Deliverable" beats "Topic"
            match = next(
                (
                    i
                    for i, words in enumerate(cells)
                    if words
                    and i not in cols.values()
                    and not (role == "time" and ("estimate" in words or "minute" in words))
                    and not (role == "due" and not re.search(r"date|deadline|when|day|^due$", words))
                    and (words == word or re.search(rf"\b{re.escape(word)}\b", words))
                ),
                None,
            )
            if match is not None:
                cols[role] = match
                break
    return cols


def _cell_date(value: object, years: YearGuesser) -> tuple[date | None, str | None]:
    if isinstance(value, datetime):
        return value.date(), (value.strftime("%H:%M") if value.time() != dtime() else None)
    if isinstance(value, date):
        return value, None
    text = _cell_text(value)
    hits = find_dates(text)
    if not hits:
        return None, None
    hit = hits[-1] if len(hits) > 1 and re.search(r"[-–]|to|through", text) else hits[0]  # ranges: use end date
    return years.resolve(hit.month, hit.day, hit.year), parse_time(text)


def items_from_sheets(sheets, origin: str, known: list[str], fallback_course: str | None) -> list[Found]:
    found: list[Found] = []
    years = YearGuesser(sheets_to_text(sheets))
    for _name, rows in sheets:
        header_at, cols = None, {}
        for i, row in enumerate(rows[:15]):
            candidate = _match_columns([_cell_text(c) for c in row])
            if "due" in candidate and ("title" in candidate or len([c for c in row if _cell_text(c)]) >= 2):
                header_at, cols = i, candidate
                break
        if header_at is None:
            continue
        for row in rows[header_at + 1 :]:

            def get(role, row=row, cols=cols):
                return row[cols[role]] if role in cols and cols[role] < len(row) else None

            due, time_ = _cell_date(get("due"), years)
            if not due:
                continue
            title = _cell_text(get("title"))
            if not title and "title" in cols:
                continue  # a schedule row with nothing due
            if not title:
                used = set(cols.values())
                title = " — ".join(
                    t for t in (_cell_text(c) for j, c in enumerate(row) if j not in used) if t and not find_dates(t)
                )[:90]
            if not title or SKIP_RE.search(title) and not guess_kind(title, None):
                continue
            kind_text = _cell_text(get("kind")).lower()
            kind = kind_text if kind_text in KINDS else guess_kind(f"{kind_text} {title}") or "assignment"
            minutes = get("minutes")
            try:
                minutes = int(float(minutes)) if minutes not in (None, "") else None
            except (TypeError, ValueError):
                minutes = None
            found.append(
                Found(
                    due=due.isoformat(),
                    title=title,
                    kind=kind,
                    course=normalize_course(_cell_text(get("course")), known) or fallback_course,
                    time=time_ or parse_time(_cell_text(get("time"))),
                    minutes=minutes,
                    notes=_cell_text(get("notes")),
                    source=" | ".join(t for t in (_cell_text(c) for c in row) if t)[:200],
                    confidence="high",
                    origin=origin,
                )
            )
    return found


# ---------------------------------------------------------------- unstructured text
def date_windows(text: str, before: int = 1, after: int = 2) -> list[str]:
    """Keep only lines near a date, so the model reads the schedule, not the policies."""
    lines = text.splitlines()
    keep: set[int] = set()
    for i, line in enumerate(lines):
        if find_dates(line):
            keep.update(range(max(0, i - before), min(len(lines), i + after + 1)))
    blocks, current, last = [], [], None
    for i in sorted(keep):
        if last is not None and i != last + 1:
            blocks.append("\n".join(current))
            current = []
        current.append(lines[i])
        last = i
    if current:
        blocks.append("\n".join(current))
    return blocks


def chunk_blocks(blocks: list[str], limit: int = CHUNK_CHARS) -> list[str]:
    chunks, current = [], ""
    for block in blocks:
        while len(block) > limit:
            cut = block.rfind("\n", 0, limit)
            if cut <= 0:
                cut = limit  # no line break to split on
            chunks.append((current + "\n...\n" + block[:cut]).strip() if current else block[:cut])
            current = ""
            block = block[cut:]
        if current and len(current) + len(block) > limit:
            chunks.append(current)
            current = ""
        current = f"{current}\n...\n{block}" if current else block
    if current:
        chunks.append(current)
    return chunks


def _clean_title(text: str) -> str:
    for hit in reversed(find_dates(text)):
        text = text[: hit.start] + " " + text[hit.end :]
    text = WEEKDAY_RE.sub(" ", text)
    text = TIME_RE.sub(" ", text)
    text = re.sub(r"\b(due|by|on|at|before)\b\s*:?", " ", text, flags=re.I)
    text = re.sub(r"\s*\|\s*", " · ", text)
    text = re.sub(r"\(\s*[,;\-–]?\s*\)", " ", text)
    text = re.sub(r"[,;]\s*\)", ")", text)
    text = re.sub(r"(\s*[,\-–:]\s*){2,}", ", ", text)
    text = re.sub(r"\s+", " ", text).strip(" -–—:,;.|·")
    text = text.lstrip(")").rstrip("(").strip()
    if text.count("(") > text.count(")"):
        text += ")"
    return text[:90].strip()


def _focus(line: str) -> str:
    """Narrow a table row to the cell that names the work, or prose to the dated sentence."""
    cells = [c.strip() for c in re.split(r"\s*\|\s*", line) if c.strip()]
    if len(cells) > 1:
        keyed = [c for c in cells if guess_kind(c, None)]
        if keyed:
            with_due = [c for c in keyed if re.search(r"\bdue\b", c, re.I)]
            chosen = with_due[0] if with_due else keyed[-1]
            dates = [c for c in cells if find_dates(c) and c != chosen]
            return f"{dates[0]} {chosen}" if dates and not find_dates(chosen) else chosen
        return " | ".join(c for c in cells if not re.fullmatch(r"[\d.%]+", c))
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", line)
    if len(sentences) > 1:
        dated = [s for s in sentences if find_dates(s)]
        if dated:
            return dated[0]
    return line


def items_by_pattern(text: str, origin: str, course: str | None, years: YearGuesser) -> list[Found]:
    found: list[Found] = []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        hits = find_dates(line)
        if not hits:
            continue
        context = line if len(_clean_title(line)) >= 4 else f"{line} {lines[i + 1] if i + 1 < len(lines) else ''}"
        context = _focus(context)
        kind = guess_kind(context, None)
        if not kind or (SKIP_RE.search(context) and kind == "assignment"):
            continue
        hit = hits[0]
        due = years.resolve(hit.month, hit.day, hit.year)
        title = _clean_title(context)
        if not due or len(title) < 3:
            continue
        found.append(
            Found(
                due=due.isoformat(),
                title=title,
                kind=kind,
                course=course,
                time=parse_time(line),
                source=line[:200],
                confidence="check",
                origin=origin,
            )
        )
    return found


ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "date": {"type": "string"},
                    "time": {"type": ["string", "null"]},
                    "type": {"type": "string", "enum": list(KINDS)},
                    "course": {"type": ["string", "null"]},
                    "source": {"type": "string"},
                },
                "required": ["title", "date", "time", "type", "course", "source"],
            },
        }
    },
    "required": ["items"],
}


def _prompt(chunk: str, course: str | None, today: date) -> str:
    return f"""Today is {today:%A, %B %d, %Y}. This text comes from a course document{f" for {course}" if course else ""}.
List every dated item a student must turn in, take, or prepare for: assignments, homework, projects, papers, quizzes, exams, labs, exercises, readings, presentations.

Rules:
- Only include items whose calendar date is written in the text. Never work out a date from a week number or from "next Tuesday".
- date: YYYY-MM-DD. If the text gives no year, use the most likely year for this school term.
- time: 24-hour HH:MM when a due time is written next to the item, otherwise null.
- type: assignment, quiz, exam, lab, exercise, or prep (prep means readings or preparation).
- title: short and specific, e.g. "Project 2 proposal" or "Midterm exam". Do not put the date in the title.
- course: the course code if the text names one for this item, otherwise null.
- source: copy the exact line of text that shows the item.
- Skip holidays, breaks, no-class days, office hours, and lecture topics with nothing due.
- If nothing qualifies, return an empty list.

Text:
{chunk}"""


def ollama_models(timeout: float = 2.0) -> list[str] | None:
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/tags", timeout=timeout) as response:
            return [m["name"] for m in json.load(response).get("models", [])]
    except (OSError, ValueError, KeyError):
        return None


def pick_model(names: list[str], vision: bool = False) -> str | None:
    chosen = os.getenv("SCHOOL_TODO_MODEL")
    if chosen and chosen in names:
        return chosen
    pool = [n for n in names if any(n.startswith(f) for f in VISION_FAMILIES)] if vision else names
    for preferred in PREFERRED_MODELS:
        for name in pool:
            if name.startswith(preferred):
                return name
    return pool[0] if pool else None


def ollama_items(
    model: str, prompt: str, images: list[str] | None = None, cancel: threading.Event | None = None
) -> list[dict]:
    message: dict[str, object] = {"role": "user", "content": prompt}
    if images:
        message["images"] = images
    body = json.dumps(
        {
            "model": model,
            "stream": False,
            "format": ITEM_SCHEMA,
            "keep_alive": "10m",
            "options": {"temperature": 0, "num_ctx": 12288},
            "messages": [
                {
                    "role": "system",
                    "content": "You extract academic deadlines from course documents and answer only with JSON.",
                },
                message,
            ],
        }
    ).encode()
    request = urllib.request.Request(f"{OLLAMA_URL}/chat", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=900) as response:
        content = json.load(response)["message"]["content"]
    if cancel and cancel.is_set():
        raise ImportCancelled
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", content, re.S)
        data = json.loads(match.group(0)) if match else {"items": []}
    return [item for item in data.get("items", []) if isinstance(item, dict)]


def _verify(
    raw: dict,
    chunk: str,
    chunk_dates: list[DateHit],
    years: YearGuesser,
    origin: str,
    course: str | None,
    known: list[str],
) -> Found | None:
    title = " ".join(str(raw.get("title") or "").split())[:90]
    try:
        proposed = date.fromisoformat(str(raw.get("date", ""))[:10])
    except ValueError:
        proposed = None
    source = " ".join(str(raw.get("source") or "").split())[:200]
    if not title or not proposed:
        return None
    # Strongest check: the line that names this task must carry the date.
    phrase = _squash(title)
    lines = chunk.splitlines()
    title_dates: list[DateHit] = []
    title_line = ""
    if len(phrase) >= 3:
        pattern = re.compile(
            rf"(?<!\d){re.escape(phrase)}(?!\d)" if phrase[0].isdigit() else rf"{re.escape(phrase)}(?!\d)"
        )
        for i, line in enumerate(lines):
            if pattern.search(_squash(line)):
                hits = find_dates(line) or (find_dates(lines[i - 1]) if i else [])
                if hits:
                    title_dates, title_line = hits, line
                    break
    if title_dates:
        match = [h for h in title_dates if (h.month, h.day) == (proposed.month, proposed.day)]
        hit = match[0] if match else title_dates[0]
        due = years.resolve(hit.month, hit.day, hit.year)
        if not due:
            return None
        kind = str(raw["type"]) if raw.get("type") in KINDS else guess_kind(title) or "assignment"
        return Found(
            due=due.isoformat(),
            title=title,
            kind=kind,
            course=normalize_course(raw.get("course"), known) or course,
            time=parse_time(raw.get("time")) or parse_time(title_line),
            source=title_line[:200],
            confidence="high" if match else "check",
            origin=origin,
        )
    # Otherwise re-derive the date from the quoted source line.
    source_hits = find_dates(source) if source else []
    same_day = [h for h in (source_hits or chunk_dates) if (h.month, h.day) == (proposed.month, proposed.day)]
    if same_day:
        hit = same_day[0]
        due = years.resolve(hit.month, hit.day, hit.year)
        confidence = "check" if source and _similar_in(source, chunk) else "low"
    else:
        due, confidence = proposed, "low"
    if not due:
        return None
    kind = str(raw["type"]) if raw.get("type") in KINDS else guess_kind(title) or "assignment"
    time_ = parse_time(raw.get("time")) or (
        str(raw.get("time")) if re.fullmatch(r"\d{2}:\d{2}", str(raw.get("time") or "")) else None
    )
    return Found(
        due=due.isoformat(),
        title=title,
        kind=kind,
        course=normalize_course(raw.get("course"), known) or course,
        time=time_,
        source=source,
        confidence=confidence,
        origin=origin,
    )


def _similar_in(snippet: str, text: str) -> bool:
    s, t = _squash(snippet), _squash(text)
    if not s:
        return False
    if s in t:
        return True
    probe = s[: max(12, len(s) // 2)]
    return probe in t


# ---------------------------------------------------------------- orchestration
def dedupe(items: list[Found]) -> list[Found]:
    rank = {"high": 0, "check": 1, "low": 2}
    best: dict[tuple, Found] = {}
    for item in items:
        key = (item.due, (item.course or "").lower(), re.sub(r"[^a-z0-9]", "", item.title.lower()))
        if key not in best or rank[item.confidence] < rank[best[key].confidence]:
            best[key] = item
    survivors = sorted(best.values(), key=lambda f: (f.due, f.course or "", f.title))
    out: list[Found] = []
    for item in survivors:
        twin = next(
            (
                o
                for o in out
                if o.due == item.due and (o.course or "") == (item.course or "") and similar_titles(o.title, item.title)
            ),
            None,
        )
        if twin is None:
            out.append(item)
        elif rank[item.confidence] < rank[twin.confidence]:
            out[out.index(twin)] = item
    return out


def similar_titles(a: str, b: str) -> bool:
    a, b = re.sub(r"[^a-z0-9 ]", "", a.lower()), re.sub(r"[^a-z0-9 ]", "", b.lower())
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    if re.findall(r"\d+", a) != re.findall(r"\d+", b):
        return False
    return SequenceMatcher(None, a, b).ratio() >= 0.75


def analyze_files(
    paths: list[str],
    known_courses: list[str],
    progress: Callable[[str, float], None] = lambda m, f: None,
    cancel: threading.Event | None = None,
    use_model: bool = True,
    today: date | None = None,
) -> ImportResult:
    today = today or date.today()
    result = ImportResult()
    names = ollama_models() if use_model else None
    if use_model and names is None:
        result.messages.append(
            "Ollama isn't running, so dates were found by pattern matching. Double-check these before importing."
        )
    total = len(paths)
    for index, raw_path in enumerate(paths):
        path = Path(raw_path)
        origin = path.name
        base = index / total
        share = 1 / total

        def check():
            if cancel and cancel.is_set():
                raise ImportCancelled

        check()
        progress(f"Reading {origin}…", base)
        suffix = path.suffix.lower()
        try:
            if suffix not in SUPPORTED:
                raise ValueError(
                    "That file type isn't supported. Use PDF, Word (.docx), Excel (.xlsx), CSV, text, web page, or an image."
                )
            if suffix in IMAGE_TYPES:
                model = pick_model(names or [], vision=True)
                if not model:
                    raise ValueError(
                        "Reading images needs Ollama running with a vision model (for example qwen3-vl or gemma3)."
                    )
                progress(f"Looking at {origin} with {model}…", base + share * 0.2)
                image = base64.b64encode(path.read_bytes()).decode()
                course = guess_course("", origin, known_courses)
                raws = ollama_items(
                    model, _prompt("(The schedule is in the attached image.)", course, today), [image], cancel
                )
                years = YearGuesser("", today)
                for raw in raws:
                    item = _verify(raw, "", [], years, origin, course, known_courses)
                    if item:
                        item.confidence = "check"
                        result.items.append(item)
                result.used_model = model
                continue
            if suffix in SHEET_TYPES:
                sheets = read_sheets(path)
                text = sheets_to_text(sheets)
                course = guess_course(text, origin, known_courses)
                direct = items_from_sheets(sheets, origin, known_courses, course)
                if direct:
                    result.items.extend(direct)
                    continue
            else:
                text = (
                    read_pdf(path)
                    if suffix == ".pdf"
                    else read_docx(path)
                    if suffix == ".docx"
                    else read_text_file(path)
                )
                course = guess_course(text, origin, known_courses)
            years = YearGuesser(text, today)
            blocks = date_windows(text)
            if not blocks:
                result.messages.append(f"{origin}: no dates were found in this file.")
                continue
            model = pick_model(names or []) if names else None
            if not model:
                result.items.extend(items_by_pattern("\n".join(blocks), origin, course, years))
                continue
            result.used_model = model
            chunks = chunk_blocks(blocks)
            for n, chunk in enumerate(chunks, start=1):
                check()
                progress(
                    f"Reading {origin} with {model} — part {n} of {len(chunks)}", base + share * (n - 1) / len(chunks)
                )
                try:
                    raws = ollama_items(model, _prompt(chunk, course, today), cancel=cancel)
                except (OSError, ValueError, KeyError) as error:
                    result.messages.append(
                        f"{origin}: the model failed on part {n} ({error}); used pattern matching there instead."
                    )
                    result.items.extend(items_by_pattern(chunk, origin, course, years))
                    continue
                chunk_dates = find_dates(chunk)
                for raw in raws:
                    item = _verify(raw, chunk, chunk_dates, years, origin, course, known_courses)
                    if item:
                        result.items.append(item)
                # The model sometimes skips rows; pattern matches fill gaps (dedupe keeps the model's version).
                result.items.extend(items_by_pattern(chunk, origin, course, years))
        except ImportCancelled:
            raise
        except ValueError as error:
            result.messages.append(f"{origin}: {error}")
        except Exception as error:  # keep other files going
            result.messages.append(f"{origin}: couldn't be read ({type(error).__name__}: {error}).")
    progress("Finishing up…", 1.0)
    result.items = dedupe(result.items)
    return result
