"""Modern dark theme configuration for Tkinter / ttk."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

COLORS = {
    "bg": "#161920",
    "surface": "#1f232c",
    "surface_alt": "#262b36",
    "row_hover": "#2d3342",
    "row_selected": "#233652",
    "border": "#313847",
    "text": "#e8ecf4",
    "text_muted": "#95a0b5",
    "text_dim": "#6e798f",
    "accent": "#4f8ff7",
    "accent_hover": "#659ef9",
    "accent_active": "#3a78de",
    "success": "#3ecf8e",
    "warning": "#f0b429",
    "danger": "#e05a5a",
    "danger_hover": "#eb6d6d",
    "input_bg": "#12151b",
}

FONTS = {
    "hero": ("DejaVu Sans", 22, "bold"),
    "title": ("DejaVu Sans", 12, "bold"),
    "section": ("DejaVu Sans", 10, "bold"),
    "body": ("DejaVu Sans", 10),
    "small": ("DejaVu Sans", 9),
    "mono": ("DejaVu Sans Mono", 9),
    "mono_bold": ("DejaVu Sans Mono", 9, "bold"),
}


def apply_theme(root: tk.Tk) -> ttk.Style:
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")

    root.configure(bg=COLORS["bg"])
    root.option_add("*TCombobox*Listbox.background", COLORS["surface"])
    root.option_add("*TCombobox*Listbox.foreground", COLORS["text"])
    root.option_add("*TCombobox*Listbox.selectBackground", COLORS["accent"])
    root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")

    style.configure(".", background=COLORS["bg"], foreground=COLORS["text"], font=FONTS["body"])
    style.configure("TFrame", background=COLORS["bg"])
    style.configure("Card.TFrame", background=COLORS["surface"])
    style.configure("Surface.TFrame", background=COLORS["surface_alt"])

    style.configure("TLabel", background=COLORS["bg"], foreground=COLORS["text"], font=FONTS["body"])
    style.configure("Muted.TLabel", background=COLORS["bg"], foreground=COLORS["text_muted"], font=FONTS["small"])
    style.configure("Hero.TLabel", background=COLORS["bg"], foreground=COLORS["text"], font=FONTS["hero"])
    style.configure("Card.TLabel", background=COLORS["surface"], foreground=COLORS["text"], font=FONTS["body"])
    style.configure("CardTitle.TLabel", background=COLORS["surface"], foreground=COLORS["text"], font=FONTS["title"])
    style.configure("CardMuted.TLabel", background=COLORS["surface"], foreground=COLORS["text_muted"], font=FONTS["small"])
    style.configure("Section.TLabel", background=COLORS["surface"], foreground=COLORS["text"], font=FONTS["section"])
    style.configure("Cmd.TLabel", background=COLORS["surface_alt"], foreground=COLORS["accent_hover"], font=FONTS["mono"])

    style.configure(
        "TEntry",
        fieldbackground=COLORS["input_bg"],
        foreground=COLORS["text"],
        insertcolor=COLORS["text"],
        bordercolor=COLORS["border"],
        lightcolor=COLORS["border"],
        darkcolor=COLORS["border"],
        padding=(10, 7),
    )
    style.map(
        "TEntry",
        bordercolor=[("focus", COLORS["accent"])],
        lightcolor=[("focus", COLORS["accent"])],
    )

    style.configure(
        "TButton",
        background=COLORS["surface_alt"],
        foreground=COLORS["text"],
        bordercolor=COLORS["border"],
        lightcolor=COLORS["surface_alt"],
        darkcolor=COLORS["surface_alt"],
        padding=(12, 6),
        font=FONTS["body"],
    )
    style.map(
        "TButton",
        background=[
            ("disabled", COLORS["surface"]),
            ("pressed", COLORS["border"]),
            ("active", COLORS["row_hover"]),
        ],
        foreground=[("disabled", COLORS["text_dim"])],
    )

    style.configure(
        "Accent.TButton",
        background=COLORS["accent"],
        foreground="#ffffff",
        bordercolor=COLORS["accent"],
        lightcolor=COLORS["accent"],
        darkcolor=COLORS["accent"],
        padding=(16, 7),
        font=("DejaVu Sans", 10, "bold"),
    )
    style.map(
        "Accent.TButton",
        background=[
            ("disabled", COLORS["surface_alt"]),
            ("pressed", COLORS["accent_active"]),
            ("active", COLORS["accent_hover"]),
        ],
        foreground=[("disabled", COLORS["text_dim"])],
    )

    style.configure(
        "Danger.TButton",
        background=COLORS["danger"],
        foreground="#ffffff",
        bordercolor=COLORS["danger"],
        padding=(12, 7),
        font=("DejaVu Sans", 10, "bold"),
    )
    style.map(
        "Danger.TButton",
        background=[
            ("disabled", COLORS["surface_alt"]),
            ("active", COLORS["danger_hover"]),
        ],
        foreground=[("disabled", COLORS["text_dim"])],
    )

    style.configure(
        "TCheckbutton",
        background=COLORS["bg"],
        foreground=COLORS["text"],
        indicatorbackground=COLORS["input_bg"],
        indicatorforeground=COLORS["accent"],
        padding=(4, 2),
    )
    style.map(
        "TCheckbutton",
        background=[("active", COLORS["bg"])],
        foreground=[("disabled", COLORS["text_dim"])],
    )

    style.configure(
        "Card.TCheckbutton",
        background=COLORS["surface"],
        foreground=COLORS["text"],
        indicatorbackground=COLORS["input_bg"],
        indicatorforeground=COLORS["accent"],
        padding=(4, 2),
    )
    style.map(
        "Card.TCheckbutton",
        background=[("active", COLORS["surface"])],
        foreground=[("disabled", COLORS["text_dim"])],
    )

    style.configure(
        "TCombobox",
        fieldbackground=COLORS["input_bg"],
        background=COLORS["surface_alt"],
        foreground=COLORS["text"],
        arrowcolor=COLORS["text"],
        bordercolor=COLORS["border"],
        padding=(6, 4),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", COLORS["input_bg"]), ("disabled", COLORS["surface"])],
        foreground=[("disabled", COLORS["text_dim"])],
    )

    style.configure(
        "Horizontal.TProgressbar",
        background=COLORS["accent"],
        troughcolor=COLORS["input_bg"],
        bordercolor=COLORS["border"],
        lightcolor=COLORS["accent"],
        darkcolor=COLORS["accent"],
        thickness=10,
    )

    style.configure(
        "Vertical.TScrollbar",
        background=COLORS["surface_alt"],
        troughcolor=COLORS["surface"],
        bordercolor=COLORS["surface"],
        arrowcolor=COLORS["text_muted"],
    )
    style.map("Vertical.TScrollbar", background=[("active", COLORS["border"])])

    style.configure("TPanedwindow", background=COLORS["bg"])
    style.configure("Sash", sashthickness=6, gripcount=0, background=COLORS["bg"])

    return style
