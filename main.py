#!/usr/bin/env python3
"""Entry point for yt-dlp GUI."""

from __future__ import annotations

import tkinter as tk

from ui.app import YtDlpApp


def main() -> None:
    root = tk.Tk()
    YtDlpApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
