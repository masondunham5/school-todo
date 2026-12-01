"""Colors, fonts, and small widget helpers shared by every window."""
from __future__ import annotations

import sys
import tkinter as tk
import zlib
from tkinter import font as tkfont, ttk

BG = "#f7f8fa"
SURFACE = "#ffffff"
CARD_HOVER = "#f5f9fe"
CARD_DONE = "#eef1f4"
BORDER = "#e3e8ee"
BORDER_HOVER = "#bcd7f2"
ACCENT = "#1681dc"
ACCENT_DARK = "#1473ca"
ACCENT_SOFT = "#e8f3ff"
TEXT = "#172033"
TEXT_MUTED = "#475467"
TEXT_FAINT = "#98a2b3"
DANGER = "#c14335"
TOAST_BG = "#172033"

TYPES = {
    "assignment": ("ASSIGNMENT", "#227fd3"),
    "quiz": ("QUIZ", "#9b5de5"),
    "exam": ("EXAM", "#e26d45"),
    "lab": ("LAB", "#2aa978"),
    "exercise": ("EXERCISE", "#169bb3"),
    "prep": ("PREP", "#7c8794"),
}
CONFIDENCE = {
    "high": ("Found in file", "#e7f6ee", "#23845a"),
    "check": ("Double-check", "#fff5e0", "#a86b00"),
    "low": ("Unverified", "#fdecea", "#b3402f"),
    "duplicate": ("Already listed", "#eef1f4", "#6b7480"),
}
COURSE_COLORS = ("#2386e8", "#8a59d8", "#ec9a28", "#2aa978", "#d4497a", "#0f9aa8",
                 "#7a6ff0", "#c9772b", "#4f8a3c", "#b0529f", "#3f7fbf", "#a8742a")
COURSE_ICONS = ("◆", "●", "▲", "■", "★", "◉", "◈", "▼")

FAMILY = "Segoe UI"


def init_fonts(root: tk.Misc) -> None:
    """Pick the nicest UI font installed on this platform."""
    global FAMILY
    installed = set(tkfont.families(root))
    preferred = {"win32": ("Segoe UI",), "darwin": ("SF Pro Text", "Helvetica Neue", "Helvetica")}
    for name in preferred.get(sys.platform, ()) + ("Inter", "Cantarell", "Ubuntu", "Noto Sans", "DejaVu Sans"):
        if name in installed:
            FAMILY = name
            return
    FAMILY = tkfont.nametofont("TkDefaultFont", root).actual("family")


def font(size: int = 10, bold: bool = False, **extra) -> tuple:
    style = ["bold"] if bold else []
    if extra.get("overstrike"):
        style.append("overstrike")
    return (FAMILY, size, *style) if style else (FAMILY, size)


def course_style(course: str, order: list[str]) -> tuple[str, str]:
    """A stable icon and color for a course. Courses in `order` get distinct colors."""
    index = order.index(course) if course in order else zlib.crc32(course.encode())
    return COURSE_ICONS[index % len(COURSE_ICONS)], COURSE_COLORS[index % len(COURSE_COLORS)]


def enable_crisp_windows_rendering() -> None:
    """Opt out of Windows' blurry DPI virtualization before Tk creates a window."""
    if sys.platform != "win32":
        return
    import ctypes
    for attempt in (lambda: ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)),
                    lambda: ctypes.windll.shcore.SetProcessDpiAwareness(2),
                    lambda: ctypes.windll.user32.SetProcessDPIAware()):
        try:
            attempt()
            return
        except (AttributeError, OSError):
            continue


def style_ttk(root: tk.Misc) -> None:
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        return
    style.layout("Slim.Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    style.configure("Slim.Vertical.TScrollbar", troughcolor=BG, background="#d3d9e1", bordercolor=BG,
                    lightcolor="#d3d9e1", darkcolor="#d3d9e1", relief="flat", gripcount=0, width=9, arrowsize=9)
    pressed = [("pressed", "#9fa9b6"), ("active", "#b6bfca")]
    style.map("Slim.Vertical.TScrollbar", background=pressed, lightcolor=pressed, darkcolor=pressed)
    style.configure("TCombobox", padding=5, fieldbackground=SURFACE, background=SURFACE, bordercolor="#d5dbe3",
                    lightcolor=SURFACE, darkcolor=SURFACE, arrowcolor="#526071")
    style.map("TCombobox", fieldbackground=[("readonly", SURFACE)], bordercolor=[("focus", "#9cc7ef")],
              selectbackground=[("readonly", SURFACE)], selectforeground=[("readonly", TEXT)])
    style.configure("Import.Horizontal.TProgressbar", troughcolor="#e5eaf0", background=ACCENT,
                    bordercolor="#e5eaf0", lightcolor=ACCENT, darkcolor=ACCENT, thickness=8)
    root.option_add("*TCombobox*Listbox.font", font(10))
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT_SOFT)
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT)


def hoverable(widget: tk.Widget, normal: str, hover: str, is_active=lambda: False) -> None:
    widget.bind("<Enter>", lambda _e: None if is_active() else widget.configure(bg=hover), add="+")
    widget.bind("<Leave>", lambda _e: None if is_active() else widget.configure(bg=normal), add="+")


def button(parent, text, command, kind="secondary", size=10, padx=18, pady=8) -> tk.Button:
    """kind: 'primary', 'secondary', 'danger', or 'link'."""
    normal, hover, fg, border = {
        "primary": (ACCENT, "#0f6fc2", "#ffffff", ACCENT),
        "secondary": (SURFACE, "#eef5fd", "#4b5563", "#d5dbe3"),
        "danger": (SURFACE, "#fdf0ee", DANGER, "#e3c1bc"),
        "link": (BG, "#eef3f8", ACCENT_DARK, BG),
    }[kind]
    widget = tk.Button(parent, text=text, command=command, bg=normal, fg=fg, activebackground=hover,
                       activeforeground=fg, relief="flat", bd=0, highlightthickness=0 if kind in ("primary", "link") else 1,
                       highlightbackground=border, font=font(size, bold=kind != "link"), padx=padx, pady=pady,
                       cursor="hand2", disabledforeground="#c9d2dc")
    hoverable(widget, normal, hover)
    return widget


def fit(text: str, measure: tkfont.Font, max_width: int) -> str:
    """Trim text with an ellipsis so it fits in max_width pixels."""
    if measure.measure(text) <= max_width:
        return text
    while text and measure.measure(text + "…") > max_width:
        text = text[:-1]
    return text.rstrip() + "…"


def rounded_rect(canvas: tk.Canvas, x1, y1, x2, y2, r, fill, outline=None) -> None:
    points = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
              x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    canvas.create_polygon(points, smooth=True, splinesteps=24, fill=fill, outline=outline or fill)
