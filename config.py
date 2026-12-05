"""User settings persistence for yt-dlp GUI."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

CONFIG_DIR = Path.home() / ".config" / "yt-dlp-gui"
CONFIG_PATH = CONFIG_DIR / "config.json"


def default_download_dir() -> str:
    downloads = Path.home() / "Downloads"
    if downloads.is_dir():
        return str(downloads)
    return str(Path.home())


@dataclass
class AppConfig:
    download_dir: str = ""
    merge_format: str = "auto"
    show_m3u8: bool = False
    embed_subs: bool = True

    def __post_init__(self) -> None:
        if not self.download_dir:
            self.download_dir = default_download_dir()
        if self.merge_format not in ("auto", "mp4", "mkv", "webm"):
            self.merge_format = "auto"


def load_config(path: Path = CONFIG_PATH) -> AppConfig:
    try:
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return AppConfig(
                    download_dir=str(data.get("download_dir") or default_download_dir()),
                    merge_format=str(data.get("merge_format") or "auto"),
                    show_m3u8=bool(data.get("show_m3u8", False)),
                    embed_subs=bool(data.get("embed_subs", True)),
                )
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        pass
    return AppConfig()


def save_config(config: AppConfig, path: Path = CONFIG_PATH) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(asdict(config), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        pass
