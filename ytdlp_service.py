"""yt-dlp subprocess integration, JSON parsing, command building, and thumbnail fetching."""

from __future__ import annotations

import io
import json
import os
import re
import shlex
import shutil
import subprocess
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional

from PIL import Image

from models import (
    DownloadOptions,
    FormatItem,
    FormatKind,
    ProgressInfo,
    SubtitleOption,
    VideoInfo,
)

PROGRESS_PREFIX = "YTDLPGUI_PROGRESS|"
PROGRESS_TEMPLATE = (
    "download:"
    f"{PROGRESS_PREFIX}"
    "%(progress._percent_str)s|"
    "%(progress._speed_str)s|"
    "%(progress._eta_str)s|"
    "%(progress._total_bytes_str)s|"
    "%(progress._total_bytes_estimate_str)s"
)

PREFERRED_SUB_LANGS = ("uk", "uk-UA", "en", "en-US", "en-GB", "en-orig")


def find_ytdlp() -> Optional[str]:
    found = shutil.which("yt-dlp")
    if found:
        return found
    for candidate in ("/usr/local/bin/yt-dlp", "/usr/bin/yt-dlp"):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def find_ffmpeg() -> Optional[str]:
    return shutil.which("ffmpeg")


def _parse_version_tuple(name: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", name)
    return tuple(int(n) for n in nums) if nums else (0,)


def find_js_runtime() -> Optional[tuple[str, str]]:
    """Detect deno or node for YouTube EJS extraction."""
    deno = shutil.which("deno")
    if deno:
        return ("deno", deno)
    deno_home = Path.home() / ".deno" / "bin" / "deno"
    if deno_home.is_file() and os.access(deno_home, os.X_OK):
        return ("deno", str(deno_home))

    node = shutil.which("node")
    if node:
        return ("node", node)

    nvm_dir = Path.home() / ".nvm" / "versions" / "node"
    if nvm_dir.is_dir():
        candidates = [
            p / "bin" / "node"
            for p in nvm_dir.iterdir()
            if p.is_dir() and (p / "bin" / "node").is_file()
        ]
        if candidates:
            candidates.sort(key=lambda p: _parse_version_tuple(p.parent.parent.name), reverse=True)
            return ("node", str(candidates[0]))
    return None


def _base_ytdlp_args(
    ytdlp_bin: Optional[str] = None,
    js_runtime: Optional[tuple[str, str]] = None,
    cookies_file: Optional[str] = None,
) -> list[str]:
    binary = ytdlp_bin or find_ytdlp() or "yt-dlp"
    cmd = [binary, "--no-playlist", "--no-cache-dir"]
    rt = js_runtime if js_runtime is not None else find_js_runtime()
    if rt:
        cmd.extend(["--js-runtimes", f"{rt[0]}:{rt[1]}"])
    if cookies_file:
        cmd.extend(["--cookies", cookies_file])
    return cmd


def _to_int(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _to_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _is_none_codec(codec: Any) -> bool:
    return codec is None or str(codec).strip().lower() in ("", "none")


def _classify_format(raw: dict[str, Any]) -> Optional[FormatKind]:
    fmt_id = str(raw.get("format_id") or "").strip()
    ext = str(raw.get("ext") or "").strip().lower()
    note = str(raw.get("format_note") or "").strip().lower()
    resolution = str(raw.get("resolution") or "").strip().lower()
    vcodec = raw.get("vcodec")
    acodec = raw.get("acodec")

    # Filter storyboards and pure image formats
    if (
        ext in ("mhtml", "jpg", "jpeg", "png", "webp")
        or fmt_id.startswith("sb")
        or "storyboard" in note
        or resolution == "images"
    ):
        return None

    has_video = not _is_none_codec(vcodec)
    has_audio = not _is_none_codec(acodec)

    if has_video and has_audio:
        return "muxed"
    if has_video:
        return "video"
    if has_audio:
        return "audio"

    # Some generic extractors omit vcodec/acodec (both None rather than explicit "none")
    if vcodec is None and acodec is None:
        if resolution == "audio only" or ext in ("m4a", "mp3", "opus", "ogg", "wav", "flac", "aac"):
            return "audio"
        if ext:
            return "muxed"

    return None


def _extract_subtitles(data: dict[str, Any]) -> list[SubtitleOption]:
    manual_raw = data.get("subtitles") or {}
    auto_raw = data.get("automatic_captions") or {}

    def _build_list(mapping: dict[str, Any], is_auto: bool) -> list[SubtitleOption]:
        items: list[SubtitleOption] = []
        if not isinstance(mapping, dict):
            return items
        for lang_code, tracks in mapping.items():
            if not lang_code or lang_code == "live_chat":
                continue
            name = ""
            if isinstance(tracks, list):
                for track in tracks:
                    if isinstance(track, dict) and track.get("name"):
                        name = str(track["name"])
                        break
            items.append(SubtitleOption(lang_code=str(lang_code), name=name, is_auto=is_auto))
        return items

    def _lang_priority(opt: SubtitleOption) -> tuple[int, int, str]:
        auto_rank = 1 if opt.is_auto else 0
        try:
            pref_rank = PREFERRED_SUB_LANGS.index(opt.lang_code)
        except ValueError:
            pref_rank = len(PREFERRED_SUB_LANGS)
        return (auto_rank, pref_rank, opt.lang_code.lower())

    manual = _build_list(manual_raw, is_auto=False)
    auto = _build_list(auto_raw, is_auto=True)
    combined = manual + auto
    combined.sort(key=_lang_priority)
    return combined


def parse_video_info(data: dict[str, Any], fallback_url: str = "") -> VideoInfo:
    """Parse yt-dlp -J JSON output into structured VideoInfo."""
    if "formats" not in data and isinstance(data.get("entries"), list):
        for entry in data["entries"]:
            if isinstance(entry, dict):
                data = entry
                break

    raw_formats = data.get("formats") or []
    video_formats: list[FormatItem] = []
    audio_formats: list[FormatItem] = []
    muxed_formats: list[FormatItem] = []

    for raw in raw_formats:
        if not isinstance(raw, dict):
            continue
        fmt_id = str(raw.get("format_id") or "").strip()
        if not fmt_id:
            continue

        kind = _classify_format(raw)
        if kind is None:
            continue

        protocol = str(raw.get("protocol") or "").strip()
        format_note = str(raw.get("format_note") or "").strip()
        is_m3u8 = "m3u8" in protocol.lower() or "untested" in format_note.lower()

        item = FormatItem(
            format_id=fmt_id,
            ext=str(raw.get("ext") or "").strip(),
            kind=kind,
            resolution=str(raw.get("resolution") or "").strip(),
            width=_to_int(raw.get("width")),
            height=_to_int(raw.get("height")),
            fps=_to_float(raw.get("fps")),
            vcodec=str(raw.get("vcodec") or "none"),
            acodec=str(raw.get("acodec") or "none"),
            filesize=_to_int(raw.get("filesize")),
            filesize_approx=_to_int(raw.get("filesize_approx")),
            tbr=_to_float(raw.get("tbr")),
            vbr=_to_float(raw.get("vbr")),
            abr=_to_float(raw.get("abr")),
            asr=_to_int(raw.get("asr")),
            audio_channels=_to_int(raw.get("audio_channels")),
            language=str(raw.get("language") or "").strip(),
            format_note=format_note,
            protocol=protocol,
            is_m3u8_or_untested=is_m3u8,
        )

        if kind == "video":
            video_formats.append(item)
        elif kind == "audio":
            audio_formats.append(item)
        else:
            muxed_formats.append(item)

    video_formats.sort(
        key=lambda f: (
            f.height or 0,
            f.fps or 0.0,
            0 if f.is_m3u8_or_untested else 1,
            f.vbr or f.tbr or 0.0,
        ),
        reverse=True,
    )

    audio_formats.sort(
        key=lambda f: (
            0 if f.is_m3u8_or_untested else 1,
            round(f.abr or f.tbr or 0.0),
            1 if ("original" in f.format_note.lower() or "default" in f.format_note.lower()) else 0,
            1 if f.language.lower().startswith("uk") else 0,
            f.asr or 0,
        ),
        reverse=True,
    )

    muxed_formats.sort(
        key=lambda f: (
            f.height or 0,
            f.fps or 0.0,
            0 if f.is_m3u8_or_untested else 1,
            f.tbr or 0.0,
        ),
        reverse=True,
    )

    thumbnail_url = data.get("thumbnail")
    if not thumbnail_url and isinstance(data.get("thumbnails"), list) and data["thumbnails"]:
        last = data["thumbnails"][-1]
        if isinstance(last, dict):
            thumbnail_url = last.get("url")

    webpage_url = str(data.get("webpage_url") or fallback_url or "")

    return VideoInfo(
        url=fallback_url or webpage_url,
        title=str(data.get("title") or "Без назви"),
        uploader=str(data.get("uploader") or data.get("channel") or ""),
        duration=_to_float(data.get("duration")),
        thumbnail_url=str(thumbnail_url) if thumbnail_url else None,
        webpage_url=webpage_url,
        video_formats=video_formats,
        audio_formats=audio_formats,
        muxed_formats=muxed_formats,
        subtitles=_extract_subtitles(data),
    )


def build_fetch_command(
    url: str,
    ytdlp_bin: Optional[str] = None,
    js_runtime: Optional[tuple[str, str]] = None,
    cookies_file: Optional[str] = None,
) -> list[str]:
    cmd = _base_ytdlp_args(ytdlp_bin=ytdlp_bin, js_runtime=js_runtime, cookies_file=cookies_file)
    cmd.extend(["-J", "--no-warnings", "--", url])
    return cmd


def _build_format_args(options: DownloadOptions) -> list[str]:
    if options.mode == "best":
        return ["-f", "bv*+ba/b"]
    if options.mode == "mp3":
        return ["-f", "ba/b", "-x", "--audio-format", "mp3", "--audio-quality", "0"]

    if options.muxed_id:
        return ["-f", options.muxed_id]

    if options.video_id and options.audio_ids:
        expr = "+".join([options.video_id, *options.audio_ids])
        args = ["-f", expr]
        if len(options.audio_ids) > 1:
            args.append("--audio-multistreams")
        return args

    if options.video_id:
        return ["-f", options.video_id]

    if options.audio_ids:
        if len(options.audio_ids) == 1:
            return ["-f", options.audio_ids[0]]
        return ["-f", ",".join(options.audio_ids)]

    return []


def build_download_command(
    options: DownloadOptions,
    ytdlp_bin: Optional[str] = None,
    js_runtime: Optional[tuple[str, str]] = None,
) -> list[str]:
    cmd = _base_ytdlp_args(
        ytdlp_bin=ytdlp_bin,
        js_runtime=js_runtime,
        cookies_file=options.cookies_file,
    )
    cmd.extend([
        "--newline",
        "--no-colors",
        "--progress-template",
        PROGRESS_TEMPLATE,
        "-P",
        options.output_dir,
        "-o",
        "%(title)s.%(ext)s",
    ])
    cmd.extend(_build_format_args(options))

    if options.mode != "mp3" and options.merge_format in ("mp4", "mkv", "webm"):
        cmd.extend(["--merge-output-format", options.merge_format])

    if options.mode != "mp3" and options.download_subs and options.sub_lang:
        cmd.append("--write-auto-subs" if options.sub_is_auto else "--write-subs")
        cmd.extend(["--sub-langs", options.sub_lang])
        if options.embed_subs:
            cmd.append("--embed-subs")

    cmd.extend(["--", options.url])
    return cmd


def format_command_preview(options: DownloadOptions) -> str:
    """Build a compact human-readable preview of the yt-dlp command."""
    parts = ["yt-dlp"]
    if options.cookies_file:
        parts.extend(["--cookies", shlex.quote(Path(options.cookies_file).name)])
    parts.extend(_build_format_args(options))
    if options.mode != "mp3" and options.merge_format in ("mp4", "mkv", "webm"):
        parts.extend(["--merge-output-format", options.merge_format])
    if options.mode != "mp3" and options.download_subs and options.sub_lang:
        parts.append("--write-auto-subs" if options.sub_is_auto else "--write-subs")
        parts.extend(["--sub-langs", options.sub_lang])
        if options.embed_subs:
            parts.append("--embed-subs")
    parts.append(shlex.quote(options.url) if options.url else "URL")
    return " ".join(parts)


def parse_progress_line(line: str) -> Optional[ProgressInfo]:
    """Parse structured progress or yt-dlp stage lines."""
    stripped = line.strip()
    if not stripped:
        return None

    if stripped.startswith(PROGRESS_PREFIX):
        parts = stripped[len(PROGRESS_PREFIX):].split("|")
        if len(parts) >= 5:
            pct_str, speed, eta, total, total_est = [p.strip() for p in parts[:5]]
            percent: Optional[float] = None
            m = re.search(r"(\d+(?:\.\d+)?)", pct_str)
            if m:
                try:
                    percent = min(100.0, max(0.0, float(m.group(1))))
                except ValueError:
                    percent = None
            size = total if total and total != "N/A" else (total_est if total_est != "N/A" else "")
            return ProgressInfo(
                percent=percent,
                speed="" if speed == "N/A" else speed,
                eta="" if eta == "N/A" else eta,
                total_size=size,
                stage="Завантаження...",
            )

    if "[Merger]" in stripped or "Merging formats into" in stripped:
        return ProgressInfo(percent=99.0, stage="Об'єднання відео та аудіо (ffmpeg)...")
    if "[ExtractAudio]" in stripped:
        return ProgressInfo(percent=99.0, stage="Конвертація в MP3 (ffmpeg)...")
    if "[EmbedSubtitle]" in stripped:
        return ProgressInfo(percent=99.5, stage="Вбудовування субтитрів...")
    if "Writing video subtitles" in stripped:
        return ProgressInfo(stage="Завантаження субтитрів...")
    if "has already been downloaded" in stripped:
        return ProgressInfo(percent=100.0, stage="Файл вже завантажено")

    return None


def fetch_thumbnail_png_bytes(url: str, max_size: tuple[int, int] = (200, 112)) -> Optional[bytes]:
    """Download a thumbnail image and convert it to PNG bytes for tk.PhotoImage."""
    if not url:
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = resp.read()
        with Image.open(io.BytesIO(raw)) as img:
            img = img.convert("RGB")
            resampling = getattr(Image, "Resampling", Image).LANCZOS
            img.thumbnail(max_size, resampling)
            out = io.BytesIO()
            img.save(out, format="PNG")
            return out.getvalue()
    except Exception:
        return None


class YtDlpRunner:
    """Manages cancellable yt-dlp subprocess execution."""

    def __init__(self) -> None:
        self._process: Optional[subprocess.Popen[str]] = None

    def cancel(self) -> None:
        proc = self._process
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except OSError:
                    pass

    def fetch_video_info(self, url: str, cookies_file: Optional[str] = None) -> VideoInfo:
        ytdlp_bin = find_ytdlp()
        if not ytdlp_bin:
            raise RuntimeError("Програму yt-dlp не знайдено в системі (PATH).")

        cmd = build_fetch_command(url, ytdlp_bin=ytdlp_bin, cookies_file=cookies_file)
        self._process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        try:
            stdout, stderr = self._process.communicate()
            rc = self._process.returncode
        finally:
            self._process = None

        if rc != 0:
            err_lines = [ln.strip() for ln in stderr.splitlines() if ln.strip()]
            message = err_lines[-1] if err_lines else f"yt-dlp завершився з кодом {rc}"
            raise RuntimeError(message)

        try:
            data = json.loads(stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Не вдалося розібрати JSON-відповідь yt-dlp: {exc}") from exc

        return parse_video_info(data, fallback_url=url)

    def run_download(
        self,
        options: DownloadOptions,
        on_log: Callable[[str], None],
        on_progress: Callable[[ProgressInfo], None],
    ) -> int:
        ytdlp_bin = find_ytdlp()
        if not ytdlp_bin:
            raise RuntimeError("Програму yt-dlp не знайдено в системі (PATH).")

        Path(options.output_dir).mkdir(parents=True, exist_ok=True)
        cmd = build_download_command(options, ytdlp_bin=ytdlp_bin)
        on_log(f"$ {format_command_preview(options)}")

        self._process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        try:
            assert self._process.stdout is not None
            for raw_line in self._process.stdout:
                line = raw_line.rstrip("\r\n")
                progress = parse_progress_line(line)
                if progress:
                    on_progress(progress)
                if not line.startswith(PROGRESS_PREFIX):
                    on_log(line)
            return self._process.wait()
        finally:
            self._process = None
