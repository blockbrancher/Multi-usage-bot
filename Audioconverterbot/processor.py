"""MediaProcessor — async FFmpeg wrapper for all file operations."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
from pathlib import Path

from .progress import ProgressTracker

logger = logging.getLogger(__name__)


class MediaProcessor:
    """Wraps every FFmpeg / ffprobe call behind an async interface.

    Each public method accepts filesystem paths, runs the corresponding
    FFmpeg pipeline in a subprocess, and returns the output path(s).
    """

    def __init__(self, download_path: str = "./downloads") -> None:
        self._download_path = Path(download_path)
        self._download_path.mkdir(parents=True, exist_ok=True)

    # ── internal helpers ──────────────────────────────────────────────

    @staticmethod
    async def _run_cmd(cmd: list[str]) -> tuple[int, str, str]:
        logger.info("Running: %s", " ".join(cmd))
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_b, stderr_b = await proc.communicate()
        return (
            proc.returncode or 0,
            stdout_b.decode(errors="replace"),
            stderr_b.decode(errors="replace"),
        )

    @staticmethod
    async def _ffprobe_json(input_path: str) -> dict:
        cmd = [
            "ffprobe", "-v", "quiet",
            "-print_format", "json",
            "-show_format", "-show_streams",
            input_path,
        ]
        rc, stdout, stderr = await MediaProcessor._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"ffprobe failed: {stderr}")
        return json.loads(stdout)

    @staticmethod
    def _ensure_dir(path: str) -> None:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)

    # ── probe / info ──────────────────────────────────────────────────

    async def get_duration(self, input_path: str) -> float:
        info = await self._ffprobe_json(input_path)
        return float(info.get("format", {}).get("duration", 0))

    async def get_media_info(self, input_path: str) -> str:
        info = await self._ffprobe_json(input_path)
        fmt = info.get("format", {})
        streams = info.get("streams", [])
        lines = [
            f"📁 **File:** {os.path.basename(input_path)}",
            f"📦 **Format:** {fmt.get('format_long_name', 'Unknown')}",
            f"⏱ **Duration:** {self.format_duration(float(fmt.get('duration', 0)))}",
            f"📏 **Size:** {ProgressTracker.format_bytes(int(fmt.get('size', 0)))}",
            f"🔢 **Bitrate:** {int(fmt.get('bit_rate', 0)) // 1000} kbps",
            f"🎞 **Streams:** {len(streams)}",
        ]
        for i, s in enumerate(streams):
            ct = s.get("codec_type", "unknown")
            cn = s.get("codec_name", "unknown")
            if ct == "video":
                w, h = s.get("width", "?"), s.get("height", "?")
                fps = s.get("r_frame_rate", "?")
                lines.append(
                    f"  Stream #{i}: Video — {cn} {w}x{h} @ {fps}",
                )
            elif ct == "audio":
                sr = s.get("sample_rate", "?")
                ch = s.get("channels", "?")
                lines.append(
                    f"  Stream #{i}: Audio — {cn} {sr}Hz {ch}ch",
                )
            elif ct == "subtitle":
                lines.append(f"  Stream #{i}: Subtitle — {cn}")
        return "\n".join(lines)

    async def get_stream_info(self, input_path: str) -> list[dict]:
        info = await self._ffprobe_json(input_path)
        return info.get("streams", [])

    async def remap_streams(
        self,
        input_path: str,
        output_path: str,
        stream_indices: list[int],
    ) -> str:
        """Re-mux *input_path* with streams reordered per *stream_indices*."""
        self._ensure_dir(output_path)
        cmd = ["ffmpeg", "-y", "-i", input_path]
        for idx in stream_indices:
            cmd += ["-map", f"0:{idx}"]
        cmd += ["-c", "copy", output_path]
        rc, _, stderr = await self._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"Stream remap failed: {stderr}")
        return output_path

    # ── trimming ──────────────────────────────────────────────────────

    async def trim_video(
        self, input_path: str, output_path: str, start: str, end: str,
    ) -> str:
        self._ensure_dir(output_path)
        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-ss", start, "-to", end,
            "-c", "copy", "-map", "0",
            output_path,
        ]
        rc, _, stderr = await self._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"FFmpeg trim failed: {stderr}")
        return output_path

    async def trim_video_by_duration(
        self, input_path: str, output_path: str, start: str, duration: str,
    ) -> str:
        self._ensure_dir(output_path)
        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-ss", start, "-t", duration,
            "-c", "copy", "-map", "0",
            output_path,
        ]
        rc, _, stderr = await self._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"FFmpeg trim failed: {stderr}")
        return output_path

    # ── audio operations ──────────────────────────────────────────────

    async def extract_audio(
        self, input_path: str, output_path: str, codec: str = "copy",
    ) -> str:
        self._ensure_dir(output_path)
        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-vn", "-acodec", codec,
            output_path,
        ]
        rc, _, stderr = await self._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"Audio extraction failed: {stderr}")
        return output_path

    async def convert_audio(
        self,
        input_path: str,
        output_path: str,
        codec: str = "libmp3lame",
        bitrate: str = "192k",
    ) -> str:
        self._ensure_dir(output_path)
        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-vn", "-acodec", codec, "-ab", bitrate,
            output_path,
        ]
        rc, _, stderr = await self._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"Audio conversion failed: {stderr}")
        return output_path

    async def remove_audio(self, input_path: str, output_path: str) -> str:
        self._ensure_dir(output_path)
        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-an", "-c:v", "copy",
            output_path,
        ]
        rc, _, stderr = await self._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"Remove audio failed: {stderr}")
        return output_path

    async def merge_audio_video(
        self, video_path: str, audio_path: str, output_path: str,
    ) -> str:
        self._ensure_dir(output_path)
        cmd = [
            "ffmpeg", "-y",
            "-i", video_path, "-i", audio_path,
            "-c:v", "copy", "-c:a", "aac",
            "-map", "0:v:0", "-map", "1:a:0",
            "-shortest",
            output_path,
        ]
        rc, _, stderr = await self._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"Merge audio/video failed: {stderr}")
        return output_path

    # ── video operations ──────────────────────────────────────────────

    async def merge_videos(
        self, input_paths: list[str], output_path: str,
    ) -> str:
        self._ensure_dir(output_path)
        list_file = output_path + ".list.txt"
        try:
            with open(list_file, "w") as fh:
                for p in input_paths:
                    fh.write(f"file '{p}'\n")
            cmd = [
                "ffmpeg", "-y",
                "-f", "concat", "-safe", "0",
                "-i", list_file,
                "-c", "copy",
                output_path,
            ]
            rc, _, stderr = await self._run_cmd(cmd)
            if rc != 0:
                raise RuntimeError(f"Video merge failed: {stderr}")
        finally:
            self._safe_remove(list_file)
        return output_path

    async def generate_sample(
        self, input_path: str, output_path: str, duration: int = 30,
    ) -> str:
        self._ensure_dir(output_path)
        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-t", str(duration),
            "-c", "copy", "-map", "0",
            output_path,
        ]
        rc, _, stderr = await self._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"Sample generation failed: {stderr}")
        return output_path

    async def optimize_video(
        self, input_path: str, output_path: str,
    ) -> str:
        self._ensure_dir(output_path)
        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-c:v", "libx264", "-preset", "medium", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart",
            output_path,
        ]
        rc, _, stderr = await self._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"Video optimisation failed: {stderr}")
        return output_path

    async def convert_video(
        self,
        input_path: str,
        output_path: str,
        vcodec: str = "libx264",
        acodec: str = "aac",
    ) -> str:
        self._ensure_dir(output_path)
        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-c:v", vcodec, "-c:a", acodec,
            "-movflags", "+faststart",
            output_path,
        ]
        rc, _, stderr = await self._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"Video conversion failed: {stderr}")
        return output_path

    async def merge_subtitle(
        self, video_path: str, subtitle_path: str, output_path: str,
    ) -> str:
        self._ensure_dir(output_path)
        cmd = [
            "ffmpeg", "-y",
            "-i", video_path, "-i", subtitle_path,
            "-c:v", "copy", "-c:a", "copy", "-c:s", "mov_text",
            "-map", "0:v", "-map", "0:a", "-map", "1:s",
            output_path,
        ]
        rc, _, stderr = await self._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"Subtitle merge failed: {stderr}")
        return output_path

    async def split_video(
        self, input_path: str, output_dir: str, segment_seconds: int = 60,
    ) -> list[str]:
        os.makedirs(output_dir, exist_ok=True)
        stem = Path(input_path).stem
        ext = Path(input_path).suffix
        pattern = os.path.join(output_dir, f"{stem}_%03d{ext}")
        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-c", "copy", "-map", "0",
            "-segment_time", str(segment_seconds),
            "-f", "segment", "-reset_timestamps", "1",
            pattern,
        ]
        rc, _, stderr = await self._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"Video split failed: {stderr}")
        return sorted(
            os.path.join(output_dir, f)
            for f in os.listdir(output_dir)
            if f.startswith(f"{stem}_")
        )

    # ── thumbnails / screenshots ──────────────────────────────────────

    async def extract_thumbnail(
        self,
        input_path: str,
        output_path: str,
        timestamp: str = "00:00:01",
    ) -> str:
        self._ensure_dir(output_path)
        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-ss", timestamp, "-vframes", "1",
            output_path,
        ]
        rc, _, stderr = await self._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"Thumbnail extraction failed: {stderr}")
        return output_path

    async def generate_screenshots(
        self, input_path: str, output_dir: str, count: int = 10,
    ) -> list[str]:
        os.makedirs(output_dir, exist_ok=True)
        duration = await self.get_duration(input_path)
        interval = duration / (count + 1)
        paths: list[str] = []
        for i in range(1, count + 1):
            ts = interval * i
            out = os.path.join(output_dir, f"screenshot_{i:03d}.jpg")
            await self.extract_thumbnail(
                input_path, out, self.format_duration(ts),
            )
            paths.append(out)
        return paths

    # ── stream manipulation ───────────────────────────────────────────

    async def map_streams(
        self, input_path: str, output_path: str, stream_indices: list[int],
    ) -> str:
        self._ensure_dir(output_path)
        cmd = ["ffmpeg", "-y", "-i", input_path]
        for idx in stream_indices:
            cmd.extend(["-map", f"0:{idx}"])
        cmd.extend(["-c", "copy", output_path])
        rc, _, stderr = await self._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"Stream mapping failed: {stderr}")
        return output_path

    async def remove_streams(
        self, input_path: str, output_path: str, remove_indices: list[int],
    ) -> str:
        streams = await self.get_stream_info(input_path)
        keep = [i for i in range(len(streams)) if i not in remove_indices]
        return await self.map_streams(input_path, output_path, keep)

    async def extract_stream(
        self, input_path: str, output_path: str, stream_index: int,
    ) -> str:
        self._ensure_dir(output_path)
        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-map", f"0:{stream_index}",
            "-c", "copy",
            output_path,
        ]
        rc, _, stderr = await self._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"Stream extraction failed: {stderr}")
        return output_path

    # ── archive ───────────────────────────────────────────────────────

    async def create_archive(
        self, input_paths: list[str], output_path: str,
    ) -> str:
        self._ensure_dir(output_path)
        cmd = ["zip", "-j", output_path, *input_paths]
        rc, _, stderr = await self._run_cmd(cmd)
        if rc != 0:
            raise RuntimeError(f"Archive creation failed: {stderr}")
        return output_path

    # ── helpers ───────────────────────────────────────────────────────

    @staticmethod
    def format_duration(seconds: float) -> str:
        h, remainder = divmod(int(seconds), 3600)
        m, s = divmod(remainder, 60)
        return f"{h}:{m:02d}:{s:02d}"

    @staticmethod
    def parse_time(time_str: str) -> float:
        """Convert ``H:MM:SS``, ``MM:SS``, or ``SS`` to seconds."""
        parts = [float(p) for p in time_str.strip().split(":")]
        if len(parts) == 3:
            return parts[0] * 3600 + parts[1] * 60 + parts[2]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]
        return parts[0]

    def work_path(self, filename: str) -> str:
        return str(self._download_path / filename)

    def cleanup(self, *paths: str) -> None:
        for p in paths:
            try:
                if os.path.isfile(p):
                    os.remove(p)
                elif os.path.isdir(p):
                    shutil.rmtree(p)
            except OSError:
                logger.warning("cleanup: could not remove %s", p)

    @staticmethod
    def _safe_remove(path: str) -> None:
        try:
            os.remove(path)
        except OSError:
            pass
