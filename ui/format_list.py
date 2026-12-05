"""Scrollable checkbox list widget for selecting yt-dlp formats."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable, Literal

from models import FormatItem, FormatKind
from ui.theme import COLORS, FONTS

AnchorType = Literal["w", "e", "center"]
RowWidget = tk.Frame | tk.Label


class FormatChecklist(tk.Frame):
    """A card-styled scrollable table with checkboxes on every row."""

    def __init__(
        self,
        parent: tk.Widget,
        title: str,
        kind: FormatKind,
        multi_select: bool = False,
        on_selection_change: Callable[[], None] | None = None,
        min_height: int = 180,
    ) -> None:
        super().__init__(
            parent,
            bg=COLORS["surface"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        self.kind = kind
        self.multi_select = multi_select
        self._on_selection_change = on_selection_change
        self._items: list[FormatItem] = []
        self._selected_ids: set[str] = set()
        self._row_widgets: dict[str, tuple[tk.Frame, list[RowWidget], tk.Label, FormatItem]] = {}

        # Header title bar
        top = tk.Frame(self, bg=COLORS["surface"])
        top.pack(fill="x", padx=10, pady=(8, 4))

        self._title_label = tk.Label(
            top,
            text=title,
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=FONTS["section"],
            anchor="w",
        )
        self._title_label.pack(side="left")

        hint_text = "можна кілька" if multi_select else "1 формат"
        self._count_label = tk.Label(
            top,
            text=f"0 ({hint_text})",
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="e",
        )
        self._count_label.pack(side="right")

        # Column headers
        self._columns = self._column_spec()
        header = tk.Frame(self, bg=COLORS["surface_alt"])
        header.pack(fill="x", padx=6, pady=(0, 2))
        self._configure_grid(header)
        for idx, (col_title, _width, anchor, _expand) in enumerate(self._columns):
            lbl = tk.Label(
                header,
                text=col_title,
                bg=COLORS["surface_alt"],
                fg=COLORS["text_muted"],
                font=FONTS["small"],
                anchor=anchor,
                padx=4,
                pady=4,
            )
            lbl.grid(row=0, column=idx, sticky="ew")

        # Scrollable canvas area
        body = tk.Frame(self, bg=COLORS["surface"])
        body.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        self._canvas = tk.Canvas(
            body,
            bg=COLORS["surface"],
            highlightthickness=0,
            bd=0,
            height=min_height,
        )
        self._scrollbar = ttk.Scrollbar(body, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=self._scrollbar.set)

        self._scrollbar.pack(side="right", fill="y")
        self._canvas.pack(side="left", fill="both", expand=True)

        self._inner = tk.Frame(self._canvas, bg=COLORS["surface"])
        self._window_id = self._canvas.create_window((0, 0), window=self._inner, anchor="nw")

        self._inner.bind("<Configure>", self._on_inner_configure)
        self._canvas.bind("<Configure>", self._on_canvas_configure)

        self._bind_scroll_recursive(self)

    def _column_spec(self) -> list[tuple[str, int, AnchorType, bool]]:
        # (Header, minsize_px, anchor, expand)
        if self.kind == "audio":
            return [
                ("", 28, "center", False),
                ("ID", 64, "w", False),
                ("Мова / Опис", 160, "w", True),
                ("Тип", 48, "w", False),
                ("Кодек", 58, "w", False),
                ("Бітрейт", 60, "e", False),
                ("Розмір", 76, "e", False),
            ]
        return [
            ("", 28, "center", False),
            ("ID", 64, "w", False),
            ("Якість", 155, "w", True),
            ("Тип", 48, "w", False),
            ("Кодек", 66, "w", False),
            ("Розмір", 78, "e", False),
            ("Бітрейт", 60, "e", False),
        ]

    def _configure_grid(self, frame: tk.Frame) -> None:
        for idx, (_title, minsize, _anchor, expand) in enumerate(self._columns):
            frame.grid_columnconfigure(idx, minsize=minsize, weight=1 if expand else 0)

    def _on_inner_configure(self, _event: tk.Event) -> None:
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))

    def _on_canvas_configure(self, event: tk.Event) -> None:
        self._canvas.itemconfigure(self._window_id, width=event.width)

    def _on_mousewheel(self, event: tk.Event) -> str:
        bbox = self._canvas.bbox("all")
        if not bbox or (bbox[3] - bbox[1]) <= self._canvas.winfo_height():
            return "break"
        if event.num == 4:
            self._canvas.yview_scroll(-3, "units")
        elif event.num == 5:
            self._canvas.yview_scroll(3, "units")
        elif getattr(event, "delta", 0):
            step = -1 if event.delta > 0 else 1
            self._canvas.yview_scroll(step * 3, "units")
        return "break"

    def _bind_scroll_recursive(self, widget: tk.Widget) -> None:
        widget.bind("<Button-4>", self._on_mousewheel, add="+")
        widget.bind("<Button-5>", self._on_mousewheel, add="+")
        widget.bind("<MouseWheel>", self._on_mousewheel, add="+")

    def set_items(self, items: list[FormatItem], empty_message: str = "Немає доступних форматів") -> None:
        self._items = list(items)
        valid_ids = {it.format_id for it in self._items}
        self._selected_ids.intersection_update(valid_ids)

        for child in self._inner.winfo_children():
            child.destroy()
        self._row_widgets.clear()

        hint_text = "можна кілька" if self.multi_select else "1 формат"
        self._count_label.configure(text=f"{len(self._items)} ({hint_text})")

        if not self._items:
            empty = tk.Label(
                self._inner,
                text=empty_message,
                bg=COLORS["surface"],
                fg=COLORS["text_dim"],
                font=FONTS["small"],
                pady=20,
            )
            empty.pack(fill="x")
            self._canvas.yview_moveto(0.0)
            return

        for idx, item in enumerate(self._items):
            self._create_row(idx, item)

        self._canvas.yview_moveto(0.0)

    def _row_values(self, item: FormatItem) -> list[str]:
        tag = f" [{item.proto_tag}]" if item.proto_tag else ""
        if self.kind == "audio":
            return [
                item.format_id,
                f"{item.audio_desc_display}{tag}",
                item.ext,
                item.codec_display,
                item.bitrate_display,
                item.size_display,
            ]
        return [
            item.format_id,
            f"{item.quality_display}{tag}",
            item.ext,
            item.codec_display,
            item.size_display,
            item.bitrate_display,
        ]

    def _row_base_bg(self, fmt_id: str, idx: int) -> str:
        if fmt_id in self._selected_ids:
            return COLORS["row_selected"]
        return COLORS["surface"] if idx % 2 == 0 else "#1c2029"

    def _create_row(self, idx: int, item: FormatItem) -> None:
        fmt_id = item.format_id
        selected = fmt_id in self._selected_ids
        bg = self._row_base_bg(fmt_id, idx)

        row = tk.Frame(self._inner, bg=bg, cursor="hand2")
        row.pack(fill="x", pady=1)
        self._configure_grid(row)

        chk_lbl = tk.Label(
            row,
            text="☑" if selected else "☐",
            bg=bg,
            fg=COLORS["accent_hover"] if selected else COLORS["text_muted"],
            font=("DejaVu Sans", 12),
            anchor="center",
            padx=2,
            pady=3,
        )
        chk_lbl.grid(row=0, column=0, sticky="ew")

        widgets: list[RowWidget] = [row, chk_lbl]
        values = self._row_values(item)

        for col_offset, value in enumerate(values):
            col_idx = col_offset + 1
            anchor = self._columns[col_idx][2]
            if col_offset == 0:
                font = FONTS["mono_bold"]
                fg = COLORS["accent_hover"] if selected else COLORS["text"]
            elif item.is_m3u8_or_untested:
                font = FONTS["small"]
                fg = COLORS["text_dim"]
            else:
                font = FONTS["small"]
                fg = COLORS["text"] if col_offset == 1 else COLORS["text_muted"]

            lbl = tk.Label(
                row,
                text=value,
                bg=bg,
                fg=fg,
                font=font,
                anchor=anchor,
                padx=4,
                pady=4,
            )
            lbl.grid(row=0, column=col_idx, sticky="ew")
            widgets.append(lbl)

        self._row_widgets[fmt_id] = (row, widgets, chk_lbl, item)

        def on_click(_event: tk.Event, fid: str = fmt_id) -> None:
            self.toggle(fid)

        def on_enter(_event: tk.Event, fid: str = fmt_id) -> None:
            if fid not in self._selected_ids:
                self._paint_row(fid, COLORS["row_hover"])

        def on_leave(_event: tk.Event, fid: str = fmt_id, row_idx: int = idx) -> None:
            self._paint_row(fid, self._row_base_bg(fid, row_idx))

        for w in widgets:
            w.bind("<Button-1>", on_click)
            w.bind("<Enter>", on_enter)
            w.bind("<Leave>", on_leave)
            self._bind_scroll_recursive(w)

    def _paint_row(self, fmt_id: str, bg: str) -> None:
        entry = self._row_widgets.get(fmt_id)
        if not entry:
            return
        _row, widgets, chk_lbl, _item = entry
        selected = fmt_id in self._selected_ids
        for w in widgets:
            w.configure(bg=bg)
        chk_lbl.configure(
            text="☑" if selected else "☐",
            fg=COLORS["accent_hover"] if selected else COLORS["text_muted"],
        )

    def _refresh_all_styles(self) -> None:
        for idx, item in enumerate(self._items):
            fid = item.format_id
            self._paint_row(fid, self._row_base_bg(fid, idx))

    def toggle(self, fmt_id: str) -> None:
        if fmt_id in self._selected_ids:
            self._selected_ids.remove(fmt_id)
        else:
            if not self.multi_select:
                self._selected_ids.clear()
            self._selected_ids.add(fmt_id)
        self._refresh_all_styles()
        if self._on_selection_change:
            self._on_selection_change()

    def clear_selection(self, notify: bool = False) -> None:
        if not self._selected_ids:
            return
        self._selected_ids.clear()
        self._refresh_all_styles()
        if notify and self._on_selection_change:
            self._on_selection_change()

    def selected_ids(self) -> list[str]:
        # Preserve display order
        return [it.format_id for it in self._items if it.format_id in self._selected_ids]
