"""Unit tests for yt-dlp GUI core logic."""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from config import AppConfig, load_config, save_config
from models import DownloadOptions, format_bytes, format_duration
from ytdlp_service import (
    PROGRESS_PREFIX,
    build_download_command,
    build_fetch_command,
    fetch_thumbnail_png_bytes,
    format_command_preview,
    parse_progress_line,
    parse_video_info,
)


SAMPLE_YTDLP_JSON = {
    "id": "testVideo123",
    "title": "Тестове відео YouTube",
    "uploader": "Test Channel",
    "duration": 3725,
    "webpage_url": "https://www.youtube.com/watch?v=testVideo123",
    "thumbnail": "https://i.ytimg.com/vi/testVideo123/maxresdefault.jpg",
    "formats": [
        {
            "format_id": "sb0",
            "ext": "mhtml",
            "resolution": "320x180",
            "vcodec": "none",
            "acodec": "none",
            "format_note": "storyboard",
            "protocol": "mhtml",
        },
        {
            "format_id": "234-1",
            "ext": "mp4",
            "resolution": "audio only",
            "vcodec": "none",
            "acodec": "unknown",
            "language": "uk",
            "format_note": "Untested, Українська - original (original)",
            "protocol": "m3u8_native",
        },
        {
            "format_id": "140-0",
            "ext": "m4a",
            "resolution": "audio only",
            "vcodec": "none",
            "acodec": "mp4a.40.2",
            "filesize": 32862371,
            "abr": 129.0,
            "asr": 44100,
            "audio_channels": 2,
            "language": "en-US",
            "format_note": "English (US), medium",
            "protocol": "https",
        },
        {
            "format_id": "140-1",
            "ext": "m4a",
            "resolution": "audio only",
            "vcodec": "none",
            "acodec": "mp4a.40.2",
            "filesize": 32862371,
            "abr": 129.0,
            "asr": 44100,
            "audio_channels": 2,
            "language": "uk",
            "format_note": "Ukrainian original (default), medium",
            "protocol": "https",
        },
        {
            "format_id": "312",
            "ext": "mp4",
            "width": 1920,
            "height": 1080,
            "fps": 50,
            "vcodec": "avc1.64002A",
            "acodec": "none",
            "filesize_approx": 1964947537,
            "vbr": 7741.0,
            "format_note": "Untested",
            "protocol": "m3u8_native",
        },
        {
            "format_id": "399",
            "ext": "mp4",
            "width": 1920,
            "height": 1080,
            "fps": 50,
            "vcodec": "av01.0.09M.08",
            "acodec": "none",
            "filesize": 312915722,
            "vbr": 1233.0,
            "format_note": "1080p50",
            "protocol": "https",
        },
        {
            "format_id": "400",
            "ext": "mp4",
            "width": 2560,
            "height": 1440,
            "fps": 50,
            "vcodec": "av01.0.12M.08",
            "acodec": "none",
            "filesize": 409458442,
            "vbr": 1613.0,
            "format_note": "1440p50",
            "protocol": "https",
        },
        {
            "format_id": "18",
            "ext": "mp4",
            "width": 640,
            "height": 360,
            "fps": 25,
            "vcodec": "avc1.42001E",
            "acodec": "mp4a.40.2",
            "filesize": 52428800,
            "tbr": 500.0,
            "format_note": "360p",
            "protocol": "https",
        },
    ],
    "subtitles": {
        "live_chat": [{"ext": "json"}],
        "de": [{"name": "German", "ext": "vtt"}],
        "uk": [{"name": "Ukrainian", "ext": "vtt"}],
    },
    "automatic_captions": {
        "en": [{"name": "English", "ext": "vtt"}],
        "fr": [{"name": "French", "ext": "vtt"}],
    },
}


class TestParsingAndModels(unittest.TestCase):
    def test_format_helpers(self) -> None:
        self.assertEqual(format_duration(3725), "1:02:05")
        self.assertEqual(format_duration(65), "1:05")
        self.assertEqual(format_bytes(1024 * 1024), "1.0 MiB")
        self.assertEqual(format_bytes(2 * 1024**3, approx=True), "~2.00 GiB")

    def test_parse_video_info_filters_and_sorts(self) -> None:
        info = parse_video_info(SAMPLE_YTDLP_JSON)
        self.assertEqual(info.title, "Тестове відео YouTube")
        self.assertEqual(info.duration_display, "1:02:05")

        # Storyboard sb0 must be excluded
        all_ids = [f.format_id for f in info.video_formats + info.audio_formats + info.muxed_formats]
        self.assertNotIn("sb0", all_ids)

        # Video sorting: 400 (1440p) > 399 (1080p https) > 312 (1080p m3u8)
        self.assertEqual([f.format_id for f in info.video_formats], ["400", "399", "312"])
        self.assertFalse(info.video_formats[1].is_m3u8_or_untested)
        self.assertTrue(info.video_formats[2].is_m3u8_or_untested)

        # Audio sorting: 140-1 (uk original https) > 140-0 (en-US https) > 234-1 (m3u8)
        self.assertEqual([f.format_id for f in info.audio_formats], ["140-1", "140-0", "234-1"])
        self.assertTrue(info.audio_formats[2].is_m3u8_or_untested)

        # Muxed format classified separately
        self.assertEqual([f.format_id for f in info.muxed_formats], ["18"])

        # Subtitles: live_chat removed, manual uk first, then manual de, then auto en, auto fr
        self.assertEqual(
            [(s.lang_code, s.is_auto) for s in info.subtitles],
            [("uk", False), ("de", False), ("en", True), ("fr", True)],
        )


class TestCommandBuilding(unittest.TestCase):
    URL = "https://www.youtube.com/watch?v=testVideo123"

    def test_fetch_command_includes_js_runtime(self) -> None:
        cmd = build_fetch_command(self.URL, ytdlp_bin="/usr/local/bin/yt-dlp", js_runtime=("node", "/usr/bin/node"))
        self.assertEqual(
            cmd,
            [
                "/usr/local/bin/yt-dlp",
                "--no-playlist",
                "--no-cache-dir",
                "--js-runtimes",
                "node:/usr/bin/node",
                "-J",
                "--no-warnings",
                "--",
                self.URL,
            ],
        )

    def test_custom_video_plus_audio(self) -> None:
        opts = DownloadOptions(
            url=self.URL,
            output_dir="/tmp/dl",
            mode="custom",
            video_id="399",
            audio_ids=["140-1"],
            merge_format="mp4",
        )
        cmd = build_download_command(opts, ytdlp_bin="yt-dlp", js_runtime=("node", "/bin/node"))
        self.assertIn("--no-cache-dir", cmd)
        self.assertEqual(cmd[cmd.index("-o") + 1], "%(title)s.%(ext)s")
        self.assertIn("-f", cmd)
        self.assertEqual(cmd[cmd.index("-f") + 1], "399+140-1")
        self.assertNotIn("--audio-multistreams", cmd)
        self.assertIn("--merge-output-format", cmd)
        self.assertEqual(cmd[cmd.index("--merge-output-format") + 1], "mp4")

        preview = format_command_preview(opts)
        self.assertIn("-f 399+140-1", preview)
        self.assertIn("--merge-output-format mp4", preview)

    def test_custom_multi_audio(self) -> None:
        opts = DownloadOptions(
            url=self.URL,
            output_dir="/tmp/dl",
            mode="custom",
            video_id="399",
            audio_ids=["140-1", "140-0"],
        )
        cmd = build_download_command(opts, ytdlp_bin="yt-dlp", js_runtime=("node", "/bin/node"))
        self.assertEqual(cmd[cmd.index("-f") + 1], "399+140-1+140-0")
        self.assertIn("--audio-multistreams", cmd)

    def test_mp3_preset_omits_merge_and_subs(self) -> None:
        opts = DownloadOptions(
            url=self.URL,
            output_dir="/tmp/dl",
            mode="mp3",
            merge_format="mp4",
            download_subs=True,
            sub_lang="uk",
            embed_subs=True,
        )
        cmd = build_download_command(opts, ytdlp_bin="yt-dlp", js_runtime=("node", "/bin/node"))
        self.assertIn("-x", cmd)
        self.assertIn("mp3", cmd)
        self.assertNotIn("--merge-output-format", cmd)
        self.assertNotIn("--write-subs", cmd)

    def test_best_preset_with_auto_subs(self) -> None:
        opts = DownloadOptions(
            url=self.URL,
            output_dir="/tmp/dl",
            mode="best",
            download_subs=True,
            sub_lang="uk",
            sub_is_auto=True,
            embed_subs=True,
        )
        cmd = build_download_command(opts, ytdlp_bin="yt-dlp", js_runtime=("node", "/bin/node"))
        self.assertEqual(cmd[cmd.index("-f") + 1], "bv*+ba/b")
        self.assertIn("--write-auto-subs", cmd)
        self.assertEqual(cmd[cmd.index("--sub-langs") + 1], "uk")
        self.assertIn("--embed-subs", cmd)

    def test_cookies_file_passed_to_fetch_and_download(self) -> None:
        fetch_cmd = build_fetch_command(
            self.URL,
            ytdlp_bin="yt-dlp",
            js_runtime=("node", "/bin/node"),
            cookies_file="/tmp/my_cookies.txt",
        )
        self.assertIn("--cookies", fetch_cmd)
        self.assertEqual(fetch_cmd[fetch_cmd.index("--cookies") + 1], "/tmp/my_cookies.txt")

        opts = DownloadOptions(
            url=self.URL,
            output_dir="/tmp/dl",
            mode="custom",
            video_id="399",
            audio_ids=["140-1"],
            cookies_file="/tmp/my_cookies.txt",
        )
        dl_cmd = build_download_command(opts, ytdlp_bin="yt-dlp", js_runtime=("node", "/bin/node"))
        self.assertIn("--cookies", dl_cmd)
        self.assertEqual(dl_cmd[dl_cmd.index("--cookies") + 1], "/tmp/my_cookies.txt")

        preview = format_command_preview(opts)
        self.assertIn("--cookies my_cookies.txt", preview)


class TestProgressAndConfig(unittest.TestCase):
    def test_parse_progress_structured_line(self) -> None:
        line = f"{PROGRESS_PREFIX} 45.2%| 8.31MiB/s|00:18|298.42MiB|N/A"
        p = parse_progress_line(line)
        self.assertIsNotNone(p)
        assert p is not None
        self.assertAlmostEqual(p.percent or 0.0, 45.2)
        self.assertEqual(p.speed, "8.31MiB/s")
        self.assertEqual(p.eta, "00:18")
        self.assertEqual(p.total_size, "298.42MiB")

    def test_parse_merger_stage(self) -> None:
        p = parse_progress_line('[Merger] Merging formats into "video.mp4"')
        self.assertIsNotNone(p)
        assert p is not None
        self.assertEqual(p.percent, 99.0)
        self.assertIn("ffmpeg", p.stage)

    def test_config_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            original = AppConfig(download_dir="/tmp/videos", merge_format="mp4", show_m3u8=True, embed_subs=False)
            save_config(original, cfg_path)
            loaded = load_config(cfg_path)
            self.assertEqual(loaded, original)

    def test_thumbnail_conversion_to_png(self) -> None:
        # Generate an in-memory JPEG and mock urlopen to verify Pillow -> PNG conversion
        src = io.BytesIO()
        Image.new("RGB", (640, 360), color=(40, 120, 220)).save(src, format="JPEG")
        jpeg_bytes = src.getvalue()

        class FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return jpeg_bytes

        with patch("urllib.request.urlopen", return_value=FakeResp()):
            png_bytes = fetch_thumbnail_png_bytes("https://example.com/thumb.jpg", max_size=(200, 112))

        self.assertIsNotNone(png_bytes)
        assert png_bytes is not None
        self.assertTrue(png_bytes.startswith(b"\x89PNG\r\n\x1a\n"))
        with Image.open(io.BytesIO(png_bytes)) as out_img:
            self.assertLessEqual(out_img.width, 200)
            self.assertLessEqual(out_img.height, 112)


if __name__ == "__main__":
    unittest.main()
