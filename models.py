"""Data models for yt-dlp GUI."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional

FormatKind = Literal["video", "audio", "muxed"]
DownloadMode = Literal["custom", "best", "mp3"]


def format_bytes(num_bytes: Optional[int], approx: bool = False) -> str:
    if not num_bytes or num_bytes <= 0:
        return "—"
    prefix = "~" if approx else ""
    value = float(num_bytes)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024.0 or unit == "TiB":
            if unit == "B":
                return f"{prefix}{int(value)} {unit}"
            return f"{prefix}{value:.2f} {unit}" if unit == "GiB" else f"{prefix}{value:.1f} {unit}"
        value /= 1024.0
    return "—"


def format_duration(seconds: Optional[float]) -> str:
    if seconds is None or seconds < 0:
        return "—"
    total = int(round(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def shorten_codec(codec: str) -> str:
    if not codec or codec == "none":
        return "—"
    lower = codec.lower()
    if lower.startswith("av01"):
        return "av01"
    if lower.startswith("vp09") or lower == "vp9":
        return "vp9"
    if lower.startswith("vp08") or lower == "vp8":
        return "vp8"
    if lower.startswith("avc1") or lower.startswith("h264"):
        return "h264"
    if lower.startswith("hev1") or lower.startswith("hvc1"):
        return "h265"
    if lower.startswith("mp4a.40.2"):
        return "aac"
    if lower.startswith("mp4a.40.5"):
        return "he-aac"
    if lower.startswith("mp4a"):
        return "aac"
    if lower.startswith("opus"):
        return "opus"
    if lower.startswith("ec-3") or lower.startswith("ac-3"):
        return lower
    return codec[:12]


@dataclass
class FormatItem:
    format_id: str
    ext: str
    kind: FormatKind
    resolution: str = ""
    width: Optional[int] = None
    height: Optional[int] = None
    fps: Optional[float] = None
    vcodec: str = "none"
    acodec: str = "none"
    filesize: Optional[int] = None
    filesize_approx: Optional[int] = None
    tbr: Optional[float] = None
    vbr: Optional[float] = None
    abr: Optional[float] = None
    asr: Optional[int] = None
    audio_channels: Optional[int] = None
    language: str = ""
    format_note: str = ""
    protocol: str = ""
    is_m3u8_or_untested: bool = False

    @property
    def size_display(self) -> str:
        if self.filesize and self.filesize > 0:
            return format_bytes(self.filesize, approx=False)
        if self.filesize_approx and self.filesize_approx > 0:
            return format_bytes(self.filesize_approx, approx=True)
        return "—"

    @property
    def quality_display(self) -> str:
        if self.kind == "audio":
            return self.audio_desc_display
        parts: list[str] = []
        if self.height:
            label = f"{self.height}p"
            if self.fps and self.fps > 30:
                label += f"{int(round(self.fps))}"
            parts.append(label)
            if self.width:
                parts.append(f"({self.width}×{self.height})")
        elif self.resolution and self.resolution != "audio only":
            parts.append(self.resolution)
        elif self.format_note:
            parts.append(self.format_note)
        else:
            parts.append("—")
        if self.fps and self.fps <= 30 and self.height:
            parts.append(f"{int(round(self.fps))}fps")
        return " ".join(parts)

    @property
    def codec_display(self) -> str:
        if self.kind == "video":
            return shorten_codec(self.vcodec)
        if self.kind == "audio":
            return shorten_codec(self.acodec)
        v = shorten_codec(self.vcodec)
        a = shorten_codec(self.acodec)
        if v != "—" and a != "—":
            return f"{v}+{a}"
        return v if v != "—" else a

    @property
    def bitrate_display(self) -> str:
        val = self.abr if self.kind == "audio" else (self.vbr or self.tbr)
        if val is None:
            val = self.tbr
        if val and val > 0:
            return f"{int(round(val))}k"
        return "—"

    @property
    def audio_desc_display(self) -> str:
        parts: list[str] = []
        if self.language:
            parts.append(f"[{self.language}]")
        if self.format_note:
            parts.append(self.format_note)
        if not parts:
            ch = f"{self.audio_channels}ch" if self.audio_channels else ""
            asr = f"{int(round(self.asr / 1000))}kHz" if self.asr else ""
            meta = " ".join(x for x in (ch, asr) if x)
            return meta or "audio"
        return " ".join(parts)

    @property
    def proto_tag(self) -> str:
        if self.is_m3u8_or_untested:
            return "m3u8" if "m3u8" in self.protocol.lower() else "untested"
        return ""


@dataclass
class SubtitleOption:
    lang_code: str
    name: str
    is_auto: bool = False

    @property
    def display_label(self) -> str:
        suffix = " (auto)" if self.is_auto else ""
        if self.name and self.name.lower() != self.lang_code.lower():
            return f"{self.lang_code} — {self.name}{suffix}"
        return f"{self.lang_code}{suffix}"


@dataclass
class VideoInfo:
    url: str
    title: str
    uploader: str = ""
    duration: Optional[float] = None
    thumbnail_url: Optional[str] = None
    webpage_url: str = ""
    video_formats: list[FormatItem] = field(default_factory=list)
    audio_formats: list[FormatItem] = field(default_factory=list)
    muxed_formats: list[FormatItem] = field(default_factory=list)
    subtitles: list[SubtitleOption] = field(default_factory=list)

    @property
    def duration_display(self) -> str:
        return format_duration(self.duration)


@dataclass
class DownloadOptions:
    url: str
    output_dir: str
    mode: DownloadMode = "custom"
    video_id: Optional[str] = None
    audio_ids: list[str] = field(default_factory=list)
    muxed_id: Optional[str] = None
    merge_format: str = "auto"
    download_subs: bool = False
    sub_lang: Optional[str] = None
    sub_is_auto: bool = False
    embed_subs: bool = True
    cookies_file: Optional[str] = None

    def has_valid_selection(self) -> bool:
        if self.mode in ("best", "mp3"):
            return True
        return bool(self.muxed_id or self.video_id or self.audio_ids)


@dataclass
class ProgressInfo:
    percent: Optional[float] = None
    speed: str = ""
    eta: str = ""
    total_size: str = ""
    stage: str = ""
