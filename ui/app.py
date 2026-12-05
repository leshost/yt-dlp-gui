"""Main Tkinter application window for yt-dlp GUI."""

from __future__ import annotations

import os
import queue
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Optional

from config import AppConfig, load_config, save_config
from models import DownloadMode, DownloadOptions, ProgressInfo, SubtitleOption, VideoInfo
from ui.format_list import FormatChecklist
from ui.theme import COLORS, FONTS, apply_theme
from ytdlp_service import (
    YtDlpRunner,
    fetch_thumbnail_png_bytes,
    find_ffmpeg,
    find_js_runtime,
    find_ytdlp,
    format_command_preview,
)

CONTAINER_CHOICES = [
    ("Авто", "auto"),
    ("MP4", "mp4"),
    ("MKV", "mkv"),
    ("WEBM", "webm"),
]

CYRILLIC_SHORTCUT_MAP = {
    "cyrillic_em": "<<Paste>>",   # м -> v
    "cyrillic_es": "<<Copy>>",    # с -> c
    "cyrillic_che": "<<Cut>>",    # ч -> x
    "cyrillic_ef": "select_all",  # ф -> a
}

APP_VERSION = "1.0.0"


class YtDlpApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"yt-dlp GUI v{APP_VERSION}")
        self.root.minsize(920, 660)
        self._center_window(1160, 790)

        apply_theme(self.root)

        self.config: AppConfig = load_config()
        self.runner = YtDlpRunner()
        self.video_info: Optional[VideoInfo] = None

        self._events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._busy_state: Optional[str] = None  # None | "fetching" | "downloading"
        self._cancel_requested = False
        self._fetch_token = 0
        self._thumb_photo: Optional[tk.PhotoImage] = None
        self._log_visible = False
        self._workspace_shown = False
        self._cookies_path: Optional[str] = None

        # Shared Tkinter variables
        self.url_var = tk.StringVar()
        self.show_m3u8_var = tk.BooleanVar(value=self.config.show_m3u8)
        self.download_dir_var = tk.StringVar(value=self.config.download_dir)
        self.merge_label_var = tk.StringVar(value=self._merge_code_to_label(self.config.merge_format))
        self.download_subs_var = tk.BooleanVar(value=False)
        self.embed_subs_var = tk.BooleanVar(value=self.config.embed_subs)
        self.sub_choice_var = tk.StringVar(value="")

        self._sub_map: dict[str, SubtitleOption] = {}

        # Build both views (start screen visible initially)
        self._container = ttk.Frame(self.root)
        self._container.pack(fill="both", expand=True)

        self._start_frame = self._build_start_view(self._container)
        self._workspace_frame = self._build_workspace_view(self._container)

        self._start_frame.pack(fill="both", expand=True)
        self._start_entry.focus_set()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_events()

    # ------------------------------------------------------------------
    # Window & helpers
    # ------------------------------------------------------------------
    def _center_window(self, width: int, height: int) -> None:
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def _merge_code_to_label(self, code: str) -> str:
        for label, val in CONTAINER_CHOICES:
            if val == code:
                return label
        return "Авто"

    def _merge_label_to_code(self, label: str) -> str:
        for lbl, val in CONTAINER_CHOICES:
            if lbl == label:
                return val
        return "auto"

    def _bind_entry_shortcuts(self, entry: ttk.Entry) -> None:
        def on_key(event: tk.Event) -> Optional[str]:
            if event.state & 0x4:  # Control key
                ks = event.keysym.lower()
                if ks == "a":
                    entry.selection_range(0, "end")
                    entry.icursor("end")
                    return "break"
                mapped = CYRILLIC_SHORTCUT_MAP.get(ks)
                if mapped == "select_all":
                    entry.selection_range(0, "end")
                    entry.icursor("end")
                    return "break"
                if mapped:
                    entry.event_generate(mapped)
                    return "break"
            return None

        entry.bind("<KeyPress>", on_key, add="+")

        menu = tk.Menu(entry, tearoff=0, bg=COLORS["surface_alt"], fg=COLORS["text"])
        menu.add_command(label="Вставити", command=lambda: self._paste_into_url(entry))
        menu.add_command(label="Копіювати", command=lambda: entry.event_generate("<<Copy>>"))
        menu.add_command(label="Очистити", command=lambda: self.url_var.set(""))

        def show_menu(event: tk.Event) -> None:
            menu.tk_popup(event.x_root, event.y_root)

        entry.bind("<Button-3>", show_menu)

    def _paste_into_url(self, target_entry: Optional[ttk.Entry] = None) -> None:
        try:
            text = self.root.clipboard_get().strip()
        except tk.TclError:
            return
        if text:
            self.url_var.set(text)
            if target_entry is not None:
                target_entry.focus_set()
                target_entry.icursor("end")

    def _save_current_config(self) -> None:
        self.config.download_dir = self.download_dir_var.get().strip() or self.config.download_dir
        self.config.merge_format = self._merge_label_to_code(self.merge_label_var.get())
        self.config.show_m3u8 = bool(self.show_m3u8_var.get())
        self.config.embed_subs = bool(self.embed_subs_var.get())
        save_config(self.config)

    # ------------------------------------------------------------------
    # Start screen
    # ------------------------------------------------------------------
    def _build_start_view(self, parent: tk.Widget) -> ttk.Frame:
        frame = ttk.Frame(parent)
        frame.grid_rowconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=0)
        frame.grid_rowconfigure(2, weight=1)
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_columnconfigure(1, weight=0)
        frame.grid_columnconfigure(2, weight=1)

        center = ttk.Frame(frame)
        center.grid(row=1, column=1, padx=32, pady=24)

        ttk.Label(center, text=f"yt-dlp GUI v{APP_VERSION}", style="Hero.TLabel").pack(pady=(0, 6))
        ttk.Label(
            center,
            text="Вставте посилання на відео з YouTube або іншого сайту та натисніть Enter",
            style="Muted.TLabel",
        ).pack(pady=(0, 20))

        input_row = ttk.Frame(center)
        input_row.pack(fill="x", pady=(0, 14))

        self._start_entry = ttk.Entry(input_row, textvariable=self.url_var, width=58, font=FONTS["body"])
        self._start_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self._start_entry.bind("<Return>", lambda _e: self._start_fetch())
        self._bind_entry_shortcuts(self._start_entry)

        self._start_paste_btn = ttk.Button(
            input_row,
            text="Вставити",
            command=lambda: self._paste_into_url(self._start_entry),
        )
        self._start_paste_btn.pack(side="left", padx=(0, 8))

        self._start_fetch_btn = ttk.Button(
            input_row,
            text="Отримати формати",
            style="Accent.TButton",
            command=self._start_fetch,
        )
        self._start_fetch_btn.pack(side="left")

        # Optional cookies.txt row on start screen
        cookies_row = ttk.Frame(center)
        cookies_row.pack(fill="x", pady=(0, 10))

        ttk.Label(cookies_row, text="Cookies (необов'язково):", style="Muted.TLabel").pack(side="left", padx=(0, 8))
        self._start_cookies_lbl = tk.Label(
            cookies_row,
            text="не обрано",
            bg=COLORS["bg"],
            fg=COLORS["text_dim"],
            font=FONTS["small"],
            anchor="w",
        )
        self._start_cookies_lbl.pack(side="left", padx=(0, 10))

        self._start_cookies_btn = ttk.Button(
            cookies_row,
            text="Обрати cookies.txt...",
            command=self._choose_cookies_file,
        )
        self._start_cookies_btn.pack(side="left", padx=(0, 6))

        self._start_cookies_clear_btn = ttk.Button(
            cookies_row,
            text="✕",
            width=3,
            command=self._clear_cookies_file,
            state="disabled",
        )
        self._start_cookies_clear_btn.pack(side="left")

        # Loading feedback area on start screen
        status_row = ttk.Frame(center)
        status_row.pack(fill="x", pady=(4, 0))

        self._start_progress = ttk.Progressbar(status_row, mode="indeterminate", length=420)
        self._start_status_lbl = ttk.Label(status_row, text="", style="Muted.TLabel")
        self._start_cancel_btn = ttk.Button(
            status_row,
            text="Скасувати",
            style="Danger.TButton",
            command=self._cancel_operation,
        )

        # Environment status line at bottom
        env_parts: list[str] = []
        env_parts.append("yt-dlp ✓" if find_ytdlp() else "yt-dlp ✗ (не знайдено)")
        env_parts.append("ffmpeg ✓" if find_ffmpeg() else "ffmpeg ✗ (об'єднання обмежене)")
        js_rt = find_js_runtime()
        env_parts.append(f"JS: {js_rt[0]} ✓" if js_rt else "JS runtime: не знайдено")

        ttk.Label(
            frame,
            text="   •   ".join(env_parts),
            style="Muted.TLabel",
        ).grid(row=2, column=1, sticky="s", pady=16)

        return frame

    # ------------------------------------------------------------------
    # Main workspace screen
    # ------------------------------------------------------------------
    def _build_workspace_view(self, parent: tk.Widget) -> ttk.Frame:
        frame = ttk.Frame(parent, padding=(14, 12))

        # 1. Top URL bar
        top_bar = ttk.Frame(frame)
        top_bar.pack(fill="x", pady=(0, 10))

        ttk.Label(top_bar, text="URL:", style="Muted.TLabel").pack(side="left", padx=(0, 8))
        self._top_entry = ttk.Entry(top_bar, textvariable=self.url_var, font=FONTS["body"])
        self._top_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self._top_entry.bind("<Return>", lambda _e: self._start_fetch())
        self._bind_entry_shortcuts(self._top_entry)

        self._top_paste_btn = ttk.Button(
            top_bar,
            text="Вставити",
            command=lambda: self._paste_into_url(self._top_entry),
        )
        self._top_paste_btn.pack(side="left", padx=(0, 6))

        self._top_cookies_btn = ttk.Button(
            top_bar,
            text="Cookies...",
            command=self._choose_cookies_file,
        )
        self._top_cookies_btn.pack(side="left", padx=(0, 4))

        self._top_cookies_clear_btn = ttk.Button(
            top_bar,
            text="✕",
            width=3,
            command=self._clear_cookies_file,
            state="disabled",
        )
        self._top_cookies_clear_btn.pack(side="left", padx=(0, 6))

        self._top_fetch_btn = ttk.Button(
            top_bar,
            text="Отримати формати",
            style="Accent.TButton",
            command=self._start_fetch,
        )
        self._top_fetch_btn.pack(side="left")

        # 2. Video Info Card + Quick Presets
        info_card = tk.Frame(
            frame,
            bg=COLORS["surface"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        info_card.pack(fill="x", pady=(0, 10))

        thumb_box = tk.Frame(info_card, bg=COLORS["input_bg"], width=200, height=112)
        thumb_box.pack_propagate(False)
        thumb_box.pack(side="left", padx=10, pady=10)

        self._thumb_label = tk.Label(
            thumb_box,
            text="Прев'ю",
            bg=COLORS["input_bg"],
            fg=COLORS["text_dim"],
            font=FONTS["small"],
        )
        self._thumb_label.pack(fill="both", expand=True)

        info_right = tk.Frame(info_card, bg=COLORS["surface"])
        info_right.pack(side="left", fill="both", expand=True, padx=(4, 12), pady=10)

        self._video_title_lbl = tk.Label(
            info_right,
            text="",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            font=FONTS["title"],
            anchor="w",
            justify="left",
            wraplength=760,
        )
        self._video_title_lbl.pack(fill="x", anchor="w")

        self._video_meta_lbl = tk.Label(
            info_right,
            text="",
            bg=COLORS["surface"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="w",
        )
        self._video_meta_lbl.pack(fill="x", anchor="w", pady=(4, 10))

        presets_row = tk.Frame(info_right, bg=COLORS["surface"])
        presets_row.pack(fill="x", anchor="w")

        self._best_btn = ttk.Button(
            presets_row,
            text="⚡ Найкраща якість",
            command=lambda: self._start_download(mode="best"),
        )
        self._best_btn.pack(side="left", padx=(0, 8))

        self._mp3_btn = ttk.Button(
            presets_row,
            text="♪ Тільки MP3",
            command=lambda: self._start_download(mode="mp3"),
        )
        self._mp3_btn.pack(side="left", padx=(0, 8))

        self._clear_sel_btn = ttk.Button(
            presets_row,
            text="Скинути вибір",
            command=self._clear_all_selections,
        )
        self._clear_sel_btn.pack(side="left")

        # 3. Filter & Command Preview Bar
        filter_bar = ttk.Frame(frame)
        filter_bar.pack(fill="x", pady=(0, 8))

        self._m3u8_chk = ttk.Checkbutton(
            filter_bar,
            text="Показати m3u8 / Untested",
            variable=self.show_m3u8_var,
            command=self._on_filter_toggle,
        )
        self._m3u8_chk.pack(side="left", padx=(0, 14))

        cmd_box = tk.Frame(
            filter_bar,
            bg=COLORS["surface_alt"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        cmd_box.pack(side="left", fill="x", expand=True)

        self._cmd_preview_lbl = tk.Label(
            cmd_box,
            text="Оберіть відео та/або аудіо формат нижче",
            bg=COLORS["surface_alt"],
            fg=COLORS["accent_hover"],
            font=FONTS["mono"],
            anchor="w",
            padx=8,
            pady=4,
        )
        self._cmd_preview_lbl.pack(fill="x")

        # 4. Format checklists area (expands vertically)
        self._formats_host = ttk.Frame(frame)
        self._formats_host.pack(fill="both", expand=True, pady=(0, 8))

        self._muxed_list = FormatChecklist(
            self._formats_host,
            title="Готові формати (Відео + Аудіо)",
            kind="muxed",
            multi_select=False,
            on_selection_change=self._on_muxed_selected,
            min_height=95,
        )

        self._split_pane = ttk.Panedwindow(self._formats_host, orient="horizontal")
        self._split_pane.pack(fill="both", expand=True)

        self._video_list = FormatChecklist(
            self._split_pane,
            title="Відео (video only)",
            kind="video",
            multi_select=False,
            on_selection_change=self._on_video_or_audio_selected,
            min_height=200,
        )
        self._audio_list = FormatChecklist(
            self._split_pane,
            title="Аудіо (audio only)",
            kind="audio",
            multi_select=True,
            on_selection_change=self._on_video_or_audio_selected,
            min_height=200,
        )
        self._split_pane.add(self._video_list, weight=1)
        self._split_pane.add(self._audio_list, weight=1)

        # 5. Subtitles bar
        subs_card = tk.Frame(
            frame,
            bg=COLORS["surface"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        subs_card.pack(fill="x", pady=(0, 8))

        subs_inner = tk.Frame(subs_card, bg=COLORS["surface"])
        subs_inner.pack(fill="x", padx=10, pady=6)

        self._subs_chk = ttk.Checkbutton(
            subs_inner,
            text="Завантажити субтитри:",
            style="Card.TCheckbutton",
            variable=self.download_subs_var,
            command=self._on_subs_toggle,
        )
        self._subs_chk.pack(side="left", padx=(0, 8))

        self._subs_combo = ttk.Combobox(
            subs_inner,
            textvariable=self.sub_choice_var,
            state="disabled",
            width=34,
        )
        self._subs_combo.pack(side="left", padx=(0, 12))
        self._subs_combo.bind("<<ComboboxSelected>>", lambda _e: self._update_command_preview())

        self._embed_subs_chk = ttk.Checkbutton(
            subs_inner,
            text="Вбудувати у відео",
            style="Card.TCheckbutton",
            variable=self.embed_subs_var,
            command=self._on_embed_subs_toggle,
        )
        self._embed_subs_chk.pack(side="left")

        self._subs_hint_lbl = tk.Label(
            subs_inner,
            text="",
            bg=COLORS["surface"],
            fg=COLORS["text_dim"],
            font=FONTS["small"],
        )
        self._subs_hint_lbl.pack(side="right")

        # 6. Download settings & action bar
        action_bar = ttk.Frame(frame)
        action_bar.pack(fill="x", pady=(0, 8))

        ttk.Label(action_bar, text="Папка:", style="Muted.TLabel").pack(side="left", padx=(0, 6))
        self._dir_entry = ttk.Entry(action_bar, textvariable=self.download_dir_var, width=20)
        self._dir_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self._browse_btn = ttk.Button(action_bar, text="Обрати...", command=self._choose_directory)
        self._browse_btn.pack(side="left", padx=(0, 6))

        self._open_dir_btn = ttk.Button(action_bar, text="Відкрити", command=self._open_directory)
        self._open_dir_btn.pack(side="left", padx=(0, 14))

        ttk.Label(action_bar, text="Контейнер:", style="Muted.TLabel").pack(side="left", padx=(0, 6))
        self._merge_combo = ttk.Combobox(
            action_bar,
            textvariable=self.merge_label_var,
            values=[lbl for lbl, _val in CONTAINER_CHOICES],
            state="readonly",
            width=8,
        )
        self._merge_combo.pack(side="left", padx=(0, 14))
        self._merge_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_merge_change())

        self._cancel_btn = ttk.Button(
            action_bar,
            text="Скасувати",
            style="Danger.TButton",
            command=self._cancel_operation,
            state="disabled",
        )
        self._cancel_btn.pack(side="right", padx=(6, 0))

        self._download_btn = ttk.Button(
            action_bar,
            text="⬇ Завантажити",
            style="Accent.TButton",
            command=lambda: self._start_download(mode="custom"),
            state="disabled",
        )
        self._download_btn.pack(side="right")

        # 7. Progress bar & collapsible log
        footer = ttk.Frame(frame)
        footer.pack(fill="x")

        prog_top = ttk.Frame(footer)
        prog_top.pack(fill="x", pady=(0, 4))

        self._status_lbl = ttk.Label(prog_top, text="Готово до роботи", style="Muted.TLabel")
        self._status_lbl.pack(side="left")

        self._log_toggle_btn = ttk.Button(
            prog_top,
            text="▶ Показати лог",
            command=self._toggle_log,
        )
        self._log_toggle_btn.pack(side="right")

        self._progress_bar = ttk.Progressbar(footer, mode="determinate", maximum=100.0)
        self._progress_bar.pack(fill="x", pady=(0, 4))

        # Collapsible log box
        self._log_frame = tk.Frame(
            footer,
            bg=COLORS["input_bg"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        self._log_text = tk.Text(
            self._log_frame,
            height=8,
            bg=COLORS["input_bg"],
            fg=COLORS["text_muted"],
            font=FONTS["mono"],
            bd=0,
            highlightthickness=0,
            wrap="word",
            state="disabled",
        )
        log_scroll = ttk.Scrollbar(self._log_frame, orient="vertical", command=self._log_text.yview)
        self._log_text.configure(yscrollcommand=log_scroll.set)
        log_scroll.pack(side="right", fill="y")
        self._log_text.pack(side="left", fill="both", expand=True, padx=6, pady=4)

        return frame

    # ------------------------------------------------------------------
    # View transitions & state management
    # ------------------------------------------------------------------
    def _show_workspace(self) -> None:
        if not self._workspace_shown:
            self._start_frame.pack_forget()
            self._workspace_frame.pack(fill="both", expand=True)
            self._workspace_shown = True

    def _set_busy(self, state: Optional[str], status_text: str = "") -> None:
        self._busy_state = state
        busy = state is not None

        # Start screen controls
        start_state = "disabled" if busy else "normal"
        self._start_entry.configure(state=start_state)
        self._start_paste_btn.configure(state=start_state)
        self._start_fetch_btn.configure(state=start_state)
        self._start_cookies_btn.configure(state=start_state)
        self._start_cookies_clear_btn.configure(state="disabled" if (busy or not self._cookies_path) else "normal")

        if state == "fetching" and not self._workspace_shown:
            self._start_progress.pack(pady=(6, 4))
            self._start_progress.start(12)
            self._start_status_lbl.configure(text=status_text or "Отримання списку форматів...")
            self._start_status_lbl.pack(pady=(0, 8))
            self._start_cancel_btn.pack()
        else:
            self._start_progress.stop()
            self._start_progress.pack_forget()
            self._start_status_lbl.pack_forget()
            self._start_cancel_btn.pack_forget()

        # Workspace controls
        self._top_entry.configure(state=start_state)
        self._top_paste_btn.configure(state=start_state)
        self._top_cookies_btn.configure(state=start_state)
        self._top_cookies_clear_btn.configure(state="disabled" if (busy or not self._cookies_path) else "normal")
        self._top_fetch_btn.configure(state=start_state)
        self._best_btn.configure(state=start_state)
        self._mp3_btn.configure(state=start_state)
        self._clear_sel_btn.configure(state=start_state)
        self._browse_btn.configure(state=start_state)
        self._dir_entry.configure(state=start_state)
        self._merge_combo.configure(state="disabled" if busy else "readonly")
        self._cancel_btn.configure(state="normal" if busy else "disabled")

        if state == "fetching":
            self._progress_bar.configure(mode="indeterminate")
            self._progress_bar.start(12)
        else:
            self._progress_bar.stop()
            self._progress_bar.configure(mode="determinate")
            if not busy and status_text:
                pass

        if status_text:
            self._status_lbl.configure(text=status_text)

        self._update_download_button_state()

    def _update_download_button_state(self) -> None:
        if self._busy_state is not None or self.video_info is None:
            self._download_btn.configure(state="disabled")
            return
        opts = self._build_current_options(mode="custom")
        self._download_btn.configure(state="normal" if opts.has_valid_selection() else "disabled")

    # ------------------------------------------------------------------
    # Format population & selection coordination
    # ------------------------------------------------------------------
    def _populate_video_info(self, info: VideoInfo) -> None:
        self.video_info = info
        self._show_workspace()

        self._video_title_lbl.configure(text=info.title)
        meta_parts: list[str] = []
        if info.uploader:
            meta_parts.append(f"Канал: {info.uploader}")
        if info.duration is not None:
            meta_parts.append(f"Тривалість: {info.duration_display}")
        meta_parts.append(
            f"Форматів: {len(info.video_formats)} відео, {len(info.audio_formats)} аудіо"
            + (f", {len(info.muxed_formats)} готових" if info.muxed_formats else "")
        )
        self._video_meta_lbl.configure(text="   •   ".join(meta_parts))

        # Thumbnail placeholder while fetching asynchronously
        self._thumb_photo = None
        self._thumb_label.configure(image="", text="Завантаження\nпрев'ю..." if info.thumbnail_url else "Без прев'ю")

        # Subtitles dropdown
        self._sub_map.clear()
        self.download_subs_var.set(False)
        if info.subtitles:
            labels = []
            for opt in info.subtitles:
                lbl = opt.display_label
                # Avoid duplicate labels if any
                if lbl in self._sub_map:
                    continue
                self._sub_map[lbl] = opt
                labels.append(lbl)
            self._subs_combo.configure(values=labels, state="disabled")
            self.sub_choice_var.set(labels[0] if labels else "")
            self._subs_chk.configure(state="normal")
            self._embed_subs_chk.configure(state="normal")
            self._subs_hint_lbl.configure(text=f"Доступно мов: {len(labels)}")
        else:
            self._subs_combo.configure(values=[], state="disabled")
            self.sub_choice_var.set("")
            self._subs_chk.configure(state="disabled")
            self._embed_subs_chk.configure(state="disabled")
            self._subs_hint_lbl.configure(text="Субтитри недоступні для цього відео")

        # Clear old selections & render formats
        self._video_list.clear_selection(notify=False)
        self._audio_list.clear_selection(notify=False)
        self._muxed_list.clear_selection(notify=False)
        self._refresh_format_lists()

    def _refresh_format_lists(self) -> None:
        if not self.video_info:
            return
        show_all = bool(self.show_m3u8_var.get())

        def filt(items):
            if show_all:
                return items
            return [f for f in items if not f.is_m3u8_or_untested]

        videos = filt(self.video_info.video_formats)
        audios = filt(self.video_info.audio_formats)
        muxed = filt(self.video_info.muxed_formats)

        hidden_v = len(self.video_info.video_formats) - len(videos)
        hidden_a = len(self.video_info.audio_formats) - len(audios)

        self._video_list.set_items(
            videos,
            empty_message=(
                f"Приховано {hidden_v} m3u8/Untested форматів"
                if hidden_v > 0
                else "Окремих відеопотоків немає"
            ),
        )
        self._audio_list.set_items(
            audios,
            empty_message=(
                f"Приховано {hidden_a} m3u8/Untested форматів"
                if hidden_a > 0
                else "Окремих аудіопотоків немає"
            ),
        )

        # Show or hide muxed formats section dynamically
        if muxed:
            self._muxed_list.set_items(muxed)
            if not self._muxed_list.winfo_ismapped():
                self._muxed_list.pack(fill="x", pady=(0, 8), before=self._split_pane)
        else:
            self._muxed_list.clear_selection(notify=False)
            if self._muxed_list.winfo_ismapped():
                self._muxed_list.pack_forget()

        self._update_command_preview()
        self._update_download_button_state()

    def _on_video_or_audio_selected(self) -> None:
        if self._video_list.selected_ids() or self._audio_list.selected_ids():
            self._muxed_list.clear_selection(notify=False)
        self._update_command_preview()
        self._update_download_button_state()

    def _on_muxed_selected(self) -> None:
        if self._muxed_list.selected_ids():
            self._video_list.clear_selection(notify=False)
            self._audio_list.clear_selection(notify=False)
        self._update_command_preview()
        self._update_download_button_state()

    def _clear_all_selections(self) -> None:
        self._video_list.clear_selection(notify=False)
        self._audio_list.clear_selection(notify=False)
        self._muxed_list.clear_selection(notify=False)
        self._update_command_preview()
        self._update_download_button_state()

    def _on_filter_toggle(self) -> None:
        self._save_current_config()
        self._refresh_format_lists()

    def _on_subs_toggle(self) -> None:
        enabled = bool(self.download_subs_var.get()) and bool(self._sub_map)
        self._subs_combo.configure(state="readonly" if enabled else "disabled")
        self._update_command_preview()

    def _on_embed_subs_toggle(self) -> None:
        self._save_current_config()
        self._update_command_preview()

    def _on_merge_change(self) -> None:
        self._save_current_config()
        self._update_command_preview()

    def _build_current_options(self, mode: DownloadMode = "custom") -> DownloadOptions:
        video_ids = self._video_list.selected_ids()
        audio_ids = self._audio_list.selected_ids()
        muxed_ids = self._muxed_list.selected_ids()

        sub_opt = self._sub_map.get(self.sub_choice_var.get())
        url = (self.video_info.webpage_url if self.video_info else "") or self.url_var.get().strip()

        return DownloadOptions(
            url=url,
            output_dir=self.download_dir_var.get().strip() or self.config.download_dir,
            mode=mode,
            video_id=video_ids[0] if video_ids else None,
            audio_ids=audio_ids,
            muxed_id=muxed_ids[0] if muxed_ids else None,
            merge_format=self._merge_label_to_code(self.merge_label_var.get()),
            download_subs=bool(self.download_subs_var.get()) and sub_opt is not None,
            sub_lang=sub_opt.lang_code if sub_opt else None,
            sub_is_auto=sub_opt.is_auto if sub_opt else False,
            embed_subs=bool(self.embed_subs_var.get()),
            cookies_file=self._cookies_path,
        )

    def _update_command_preview(self) -> None:
        opts = self._build_current_options(mode="custom")
        if not opts.has_valid_selection():
            self._cmd_preview_lbl.configure(
                text="Оберіть відео та/або аудіо формат нижче (або скористайтесь швидкими кнопками)",
                fg=COLORS["text_muted"],
            )
            return
        preview = format_command_preview(opts)
        if len(preview) > 110:
            preview = preview[:107] + "..."
        self._cmd_preview_lbl.configure(text=preview, fg=COLORS["accent_hover"])

    # ------------------------------------------------------------------
    # Directory & log helpers
    # ------------------------------------------------------------------
    def _choose_cookies_file(self) -> None:
        initial = str(Path(self._cookies_path).parent) if self._cookies_path else str(Path.home())
        if not os.path.isdir(initial):
            initial = str(Path.home())
        chosen = filedialog.askopenfilename(
            parent=self.root,
            initialdir=initial,
            title="Оберіть файл cookies.txt",
            filetypes=[("Cookies files", "*.txt"), ("All files", "*.*")],
        )
        if chosen:
            self._cookies_path = chosen
            self._refresh_cookies_ui()

    def _clear_cookies_file(self) -> None:
        self._cookies_path = None
        self._refresh_cookies_ui()

    def _refresh_cookies_ui(self) -> None:
        busy = self._busy_state is not None
        if self._cookies_path:
            name = Path(self._cookies_path).name
            short = name if len(name) <= 18 else name[:15] + "..."
            self._start_cookies_lbl.configure(text=name, fg=COLORS["accent_hover"])
            self._top_cookies_btn.configure(text=f"Cookies: {short}")
            clear_state = "disabled" if busy else "normal"
        else:
            self._start_cookies_lbl.configure(text="не обрано", fg=COLORS["text_dim"])
            self._top_cookies_btn.configure(text="Cookies...")
            clear_state = "disabled"
        self._start_cookies_clear_btn.configure(state=clear_state)
        self._top_cookies_clear_btn.configure(state=clear_state)
        self._update_command_preview()

    def _validate_cookies_file(self) -> bool:
        if self._cookies_path and not os.path.isfile(self._cookies_path):
            messagebox.showerror(
                "Файл cookies не знайдено",
                f"Обраний файл cookies більше не існує:\n{self._cookies_path}",
                parent=self.root,
            )
            return False
        return True

    def _choose_directory(self) -> None:
        initial = self.download_dir_var.get().strip() or str(Path.home())
        if not os.path.isdir(initial):
            initial = str(Path.home())
        chosen = filedialog.askdirectory(parent=self.root, initialdir=initial, title="Оберіть папку для збереження")
        if chosen:
            self.download_dir_var.set(chosen)
            self._save_current_config()

    def _open_directory(self) -> None:
        target = self.download_dir_var.get().strip() or self.config.download_dir
        Path(target).mkdir(parents=True, exist_ok=True)
        try:
            subprocess.Popen(["xdg-open", target])
        except OSError as exc:
            messagebox.showerror("Помилка", f"Не вдалося відкрити папку:\n{exc}", parent=self.root)

    def _toggle_log(self) -> None:
        self._log_visible = not self._log_visible
        if self._log_visible:
            self._log_frame.pack(fill="both", expand=False, pady=(4, 0))
            self._log_toggle_btn.configure(text="▼ Сховати лог")
        else:
            self._log_frame.pack_forget()
            self._log_toggle_btn.configure(text="▶ Показати лог")

    def _append_log(self, line: str) -> None:
        self._log_text.configure(state="normal")
        self._log_text.insert("end", line + "\n")
        self._log_text.see("end")
        self._log_text.configure(state="disabled")

    def _clear_log(self) -> None:
        self._log_text.configure(state="normal")
        self._log_text.delete("1.0", "end")
        self._log_text.configure(state="disabled")

    # ------------------------------------------------------------------
    # Async tasks: fetch formats, fetch thumbnail, download
    # ------------------------------------------------------------------
    def _start_fetch(self) -> None:
        if self._busy_state is not None:
            return
        url = self.url_var.get().strip()
        if not url:
            messagebox.showwarning("Порожнє посилання", "Вставте URL відео перед запуском.", parent=self.root)
            return
        if not self._validate_cookies_file():
            return

        cookies_file = self._cookies_path
        self._cancel_requested = False
        self._fetch_token += 1
        token = self._fetch_token
        self._set_busy("fetching", "Отримання списку форматів через yt-dlp...")

        def worker() -> None:
            try:
                info = self.runner.fetch_video_info(url, cookies_file=cookies_file)
                self._events.put(("fetch_ok", (token, info)))
                if info.thumbnail_url:
                    png_bytes = fetch_thumbnail_png_bytes(info.thumbnail_url)
                    self._events.put(("thumb_done", (token, png_bytes)))
            except Exception as exc:
                self._events.put(("fetch_err", (token, str(exc))))

        threading.Thread(target=worker, daemon=True).start()

    def _start_download(self, mode: DownloadMode) -> None:
        if self._busy_state is not None or self.video_info is None:
            return
        if not self._validate_cookies_file():
            return

        self._save_current_config()
        options = self._build_current_options(mode=mode)
        if not options.has_valid_selection():
            messagebox.showinfo(
                "Не обрано формат",
                "Позначте галочкою відео та/або аудіо формат перед завантаженням.",
                parent=self.root,
            )
            return

        if (options.mode == "mp3" or (options.video_id and options.audio_ids)) and not find_ffmpeg():
            messagebox.showwarning(
                "Не знайдено ffmpeg",
                "Для об'єднання відео з аудіо або конвертації в MP3 потрібен ffmpeg.",
                parent=self.root,
            )

        self._cancel_requested = False
        self._clear_log()
        self._progress_bar.configure(value=0.0)
        self._set_busy("downloading", "Підготовка до завантаження...")

        def worker() -> None:
            try:
                rc = self.runner.run_download(
                    options=options,
                    on_log=lambda line: self._events.put(("log", line)),
                    on_progress=lambda p: self._events.put(("progress", p)),
                )
                self._events.put(("download_done", rc))
            except Exception as exc:
                self._events.put(("download_err", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _cancel_operation(self) -> None:
        if self._busy_state is None:
            return
        self._cancel_requested = True
        self._status_lbl.configure(text="Скасування...")
        if not self._workspace_shown:
            self._start_status_lbl.configure(text="Скасування...")
        threading.Thread(target=self.runner.cancel, daemon=True).start()

    def _poll_events(self) -> None:
        try:
            while True:
                kind, payload = self._events.get_nowait()
                self._handle_event(kind, payload)
        except queue.Empty:
            pass
        self.root.after(50, self._poll_events)

    def _handle_event(self, kind: str, payload: Any) -> None:
        if kind == "fetch_ok":
            token, info = payload
            if token != self._fetch_token:
                return
            self._set_busy(None, "Формати завантажено. Оберіть потрібні потоки.")
            self._populate_video_info(info)
            return

        if kind == "fetch_err":
            token, err = payload
            if token != self._fetch_token:
                return
            was_cancelled = self._cancel_requested
            self._set_busy(None, "Отримання форматів скасовано" if was_cancelled else "Помилка отримання форматів")
            if not was_cancelled:
                messagebox.showerror("Помилка yt-dlp", err, parent=self.root)
            return

        if kind == "thumb_done":
            token, png_bytes = payload
            if token != self._fetch_token:
                return
            if not png_bytes:
                self._thumb_label.configure(image="", text="Без прев'ю")
                return
            try:
                self._thumb_photo = tk.PhotoImage(data=png_bytes)
                self._thumb_label.configure(image=self._thumb_photo, text="")
            except tk.TclError:
                self._thumb_label.configure(image="", text="Без прев'ю")
            return

        if kind == "log":
            self._append_log(str(payload))
            return

        if kind == "progress":
            info: ProgressInfo = payload
            if info.percent is not None:
                self._progress_bar.configure(value=info.percent)
            parts = [info.stage or "Завантаження..."]
            if info.percent is not None:
                parts.append(f"{info.percent:.1f}%")
            if info.total_size:
                parts.append(info.total_size)
            if info.speed:
                parts.append(info.speed)
            if info.eta:
                parts.append(f"ETA {info.eta}")
            self._status_lbl.configure(text="  •  ".join(parts))
            return

        if kind == "download_done":
            rc: int = payload
            was_cancelled = self._cancel_requested
            if was_cancelled:
                self._progress_bar.configure(value=0.0)
                self._set_busy(None, "Завантаження скасовано")
            elif rc == 0:
                self._progress_bar.configure(value=100.0)
                self._set_busy(None, f"Готово! Збережено у {self.download_dir_var.get().strip()}")
                messagebox.showinfo(
                    "Завантаження завершено",
                    f"Файл успішно збережено в папку:\n{self.download_dir_var.get().strip()}",
                    parent=self.root,
                )
            else:
                self._set_busy(None, f"Помилка завантаження (код {rc}). Перегляньте лог.")
                if not self._log_visible:
                    self._toggle_log()
                messagebox.showerror(
                    "Помилка завантаження",
                    f"yt-dlp завершився з кодом {rc}.\nДеталі показані у лозі внизу вікна.",
                    parent=self.root,
                )
            return

        if kind == "download_err":
            self._set_busy(None, "Помилка запуску завантаження")
            self._append_log(f"ERROR: {payload}")
            if not self._log_visible:
                self._toggle_log()
            messagebox.showerror("Помилка", str(payload), parent=self.root)

    def _on_close(self) -> None:
        self._save_current_config()
        self.runner.cancel()
        self.root.destroy()
