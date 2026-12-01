"""Colors, fonts, and small widget helpers shared by every window.

UI code reads colors from the palette `P` (for example `P.bg`, `P.text`) at the moment it
builds a widget. `set_mode()` swaps the palette in place, and the app rebuilds its widgets
to apply it. Course and task-type colors are brand colors and stay the same in both modes.
"""

from __future__ import annotations

import subprocess
import sys
import tkinter as tk
import zlib
from tkinter import font as tkfont
from tkinter import ttk
from typing import Any

LIGHT = {
    "bg": "#f7f8fa",
    "surface": "#ffffff",
    "surface_alt": "#edf1f5",  # search box, quiet fills
    "hover": "#f1f5fa",
    "card_done": "#eef1f4",
    "border": "#e3e8ee",
    "border_strong": "#d5dbe3",  # input outlines
    "border_hover": "#bcd7f2",
    "focus": "#9cc7ef",
    "accent": "#1681dc",
    "accent_hover": "#0f6fc2",
    "accent_dark": "#1473ca",  # accent used as text
    "accent_soft": "#e8f3ff",
    "today_border": "#b8d9f5",
    "on_accent": "#ffffff",
    "heading": "#101827",
    "text": "#172033",
    "text_muted": "#475467",
    "text_faint": "#8a94a3",
    "disabled": "#b3bdc9",
    "check_ring": "#9eabb9",
    "pill_done": "#aab2bc",
    "meter_track": "#e5eaf0",
    "danger": "#c14335",
    "danger_soft": "#fdecea",
    "danger_border": "#e3c1bc",
    "warn_bg": "#fff5e0",
    "warn_fg": "#7a5200",
    "exam_soft": "#fff4ef",
    "scroll_thumb": "#d3d9e1",
    "scroll_active": "#b6bfca",
    "scroll_pressed": "#9fa9b6",
    "toast_bg": "#172033",
    "toast_fg": "#ffffff",
    "toast_action": "#8cc8ff",
    "toast_hover": "#24304a",
}
DARK = {
    "bg": "#0f141b",
    "surface": "#171d26",
    "surface_alt": "#1f2732",
    "hover": "#1e2631",
    "card_done": "#131920",
    "border": "#29323e",
    "border_strong": "#36404d",
    "border_hover": "#355a80",
    "focus": "#3d7fc0",
    "accent": "#2b8ae8",
    "accent_hover": "#4a9ef2",
    "accent_dark": "#6cb4f7",
    "accent_soft": "#18283a",
    "today_border": "#2b5279",
    "on_accent": "#ffffff",
    "heading": "#f1f4f8",
    "text": "#e4e9f0",
    "text_muted": "#a6b0bd",
    "text_faint": "#6f7a88",
    "disabled": "#4a5462",
    "check_ring": "#5d6876",
    "pill_done": "#48525f",
    "meter_track": "#29323e",
    "danger": "#f0806f",
    "danger_soft": "#3a201d",
    "danger_border": "#6b332b",
    "warn_bg": "#352b12",
    "warn_fg": "#f1c96f",
    "exam_soft": "#35221b",
    "scroll_thumb": "#323b47",
    "scroll_active": "#434e5c",
    "scroll_pressed": "#596575",
    "toast_bg": "#e4e9f0",
    "toast_fg": "#0f141b",
    "toast_action": "#1473ca",
    "toast_hover": "#cfd7e1",
}


class Palette:
    """Attribute access to the active colors, e.g. `P.text`."""

    mode = "light"

    def __init__(self, colors: dict[str, str]):
        self.__dict__.update(colors)

    def __getattr__(self, name: str) -> str:  # only reached for unknown names
        raise AttributeError(f"Unknown palette color: {name}")


P = Palette(LIGHT)


def set_mode(mode: str) -> str:
    """Apply 'light', 'dark', or 'system'. Returns the resolved mode."""
    resolved = system_mode() if mode == "system" else mode
    P.__dict__.update(DARK if resolved == "dark" else LIGHT)
    P.mode = resolved
    return resolved


def system_mode() -> str:
    """The operating system's light/dark preference (light when unknown)."""
    try:
        if sys.platform == "win32":
            import winreg

            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            )
            return "light" if winreg.QueryValueEx(key, "AppsUseLightTheme")[0] else "dark"
        if sys.platform == "darwin":
            out = subprocess.run(
                ["defaults", "read", "-g", "AppleInterfaceStyle"], capture_output=True, text=True, timeout=2
            )
            return "dark" if "dark" in out.stdout.lower() else "light"
    except (OSError, subprocess.SubprocessError):
        pass
    return "light"


def style_titlebar(window: tk.Misc) -> None:
    """Match the Windows title bar to the palette (no-op elsewhere)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        value = ctypes.c_int(1 if P.mode == "dark" else 0)
        for attribute in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (new, then pre-20H1)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value), 4) == 0:
                break
    except (AttributeError, OSError, tk.TclError):
        pass


TYPES = {
    "assignment": ("ASSIGNMENT", "#227fd3"),
    "quiz": ("QUIZ", "#9b5de5"),
    "exam": ("EXAM", "#e26d45"),
    "lab": ("LAB", "#2aa978"),
    "exercise": ("EXERCISE", "#169bb3"),
    "prep": ("PREP", "#7c8794"),
}
CONFIDENCE = {  # label, light (bg, fg), dark (bg, fg)
    "high": ("Found in file", ("#e7f6ee", "#23845a"), ("#16321f", "#6fd39a")),
    "check": ("Double-check", ("#fff5e0", "#a86b00"), ("#352b12", "#f1c96f")),
    "low": ("Unverified", ("#fdecea", "#b3402f"), ("#3a201d", "#f0806f")),
    "duplicate": ("Already listed", ("#eef1f4", "#6b7480"), ("#1f2732", "#a6b0bd")),
}
COURSE_COLORS = (
    "#2386e8",
    "#8a59d8",
    "#ec9a28",
    "#2aa978",
    "#d4497a",
    "#0f9aa8",
    "#7a6ff0",
    "#c9772b",
    "#4f8a3c",
    "#b0529f",
    "#3f7fbf",
    "#a8742a",
)
COURSE_ICONS = ("◆", "●", "▲", "■", "★", "◉", "◈", "▼")

FAMILY = "Segoe UI"


def confidence_style(level: str) -> tuple[str, str, str]:
    label, light, dark = CONFIDENCE[level]
    return (label, *(dark if P.mode == "dark" else light))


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

    for attempt in (
        lambda: ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)),
        lambda: ctypes.windll.shcore.SetProcessDpiAwareness(2),
        lambda: ctypes.windll.user32.SetProcessDPIAware(),
    ):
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
    style.layout(
        "Slim.Vertical.TScrollbar",
        [
            (
                "Vertical.Scrollbar.trough",
                {"sticky": "ns", "children": [("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]},
            )
        ],
    )
    style.configure(
        "Slim.Vertical.TScrollbar",
        troughcolor=P.bg,
        background=P.scroll_thumb,
        bordercolor=P.bg,
        lightcolor=P.scroll_thumb,
        darkcolor=P.scroll_thumb,
        relief="flat",
        gripcount=0,
        width=9,
        arrowsize=9,
    )
    pressed = [("pressed", P.scroll_pressed), ("active", P.scroll_active)]
    style.map("Slim.Vertical.TScrollbar", background=pressed, lightcolor=pressed, darkcolor=pressed)
    style.configure(
        "TCombobox",
        padding=5,
        fieldbackground=P.surface,
        background=P.surface,
        foreground=P.text,
        bordercolor=P.border_strong,
        lightcolor=P.surface,
        darkcolor=P.surface,
        arrowcolor=P.text_muted,
        insertcolor=P.text,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", P.surface)],
        bordercolor=[("focus", P.focus)],
        selectbackground=[("readonly", P.surface), ("!readonly", P.accent_soft)],
        selectforeground=[("readonly", P.text), ("!readonly", P.text)],
        foreground=[("readonly", P.text)],
    )
    style.configure(
        "Import.Horizontal.TProgressbar",
        troughcolor=P.meter_track,
        background=P.accent,
        bordercolor=P.meter_track,
        lightcolor=P.accent,
        darkcolor=P.accent,
        thickness=8,
    )
    root.option_add("*TCombobox*Listbox.font", font(10))
    root.option_add("*TCombobox*Listbox.background", P.surface)
    root.option_add("*TCombobox*Listbox.foreground", P.text)
    root.option_add("*TCombobox*Listbox.selectBackground", P.accent_soft)
    root.option_add("*TCombobox*Listbox.selectForeground", P.text)


def hoverable(widget: Any, normal: str, hover: str, is_active=lambda: False) -> None:
    widget.bind("<Enter>", lambda _e: None if is_active() else widget.configure(bg=hover), add="+")
    widget.bind("<Leave>", lambda _e: None if is_active() else widget.configure(bg=normal), add="+")


def button(parent, text, command, kind="secondary", size=10, padx=18, pady=8) -> tk.Button:
    """kind: 'primary', 'secondary', 'danger', or 'link'."""
    normal, hover, fg, border = {
        "primary": (P.accent, P.accent_hover, P.on_accent, P.accent),
        "secondary": (P.surface, P.hover, P.text_muted, P.border_strong),
        "danger": (P.surface, P.danger_soft, P.danger, P.danger_border),
        "link": (P.bg, P.hover, P.accent_dark, P.bg),
    }[kind]
    widget = tk.Button(
        parent,
        text=text,
        command=command,
        bg=normal,
        fg=fg,
        activebackground=hover,
        activeforeground=fg,
        relief="flat",
        bd=0,
        highlightthickness=0 if kind in ("primary", "link") else 1,
        highlightbackground=border,
        font=font(size, bold=kind != "link"),
        padx=padx,
        pady=pady,
        cursor="hand2",
        disabledforeground=P.disabled,
    )
    hoverable(widget, normal, hover)
    return widget


def entry_options(size: int = 10) -> dict:
    """Shared look for text inputs."""
    return {
        "font": font(size),
        "relief": "flat",
        "highlightthickness": 1,
        "highlightbackground": P.border_strong,
        "highlightcolor": P.focus,
        "bg": P.surface,
        "fg": P.text,
        "insertbackground": P.text,
        "selectbackground": P.accent_soft,
        "selectforeground": P.text,
    }


def fit(text: str, measure: tkfont.Font, max_width: int) -> str:
    """Trim text with an ellipsis so it fits in max_width pixels."""
    if measure.measure(text) <= max_width:
        return text
    while text and measure.measure(text + "…") > max_width:
        text = text[:-1]
    return text.rstrip() + "…"


def rounded_rect(canvas: tk.Canvas, x1, y1, x2, y2, r, fill, outline=None) -> None:
    # fmt: off
    points = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
              x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    # fmt: on
    canvas.create_polygon(points, smooth=True, splinesteps=24, fill=fill, outline=outline or fill)
