"""OpenAI Whisper API ASR provider - 替代/补充 faster-whisper 本地转录

无需下载 75MB+ 模型, 速度更快, 但需要 OPENAI_API_KEY 和上传文件 < 25MB.
自动切分大文件 (从 bili-summary transcribeAudio 学).
"""
from __future__ import annotations
import os
import tempfile
import subprocess
from pathlib import Path
from src.transcriber.base import BaseTranscriber
from src.models.video import TranscriptSegment


class OpenAIWhisperTranscriber(BaseTranscriber):
    """OpenAI Whisper API 转录器. 支持 verbose_json + segment timestamps."""

    MAX_BYTES = 24 * 1024 * 1024  # 25MB 上限, 留 1MB buffer
    CHUNK_SECONDS = 600  # 10 分钟一段

    def __init__(self, api_key: str | None = None, model: str = "whisper-1"):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.model = model
        self._client = None

    def _get_client(self):
        if self._client is None:
            from openai import OpenAI
            if not self.api_key:
                raise RuntimeError("OpenAI Whisper API 需要 OPENAI_API_KEY")
            self._client = OpenAI(api_key=self.api_key)
        return self._client

    def transcribe(self, url: str, video_id: str) -> list[TranscriptSegment]:
        # 本地路径 / file:// 直接走
        local_path = None
        if url.startswith("file://"):
            local_path = url[7:]
        elif url.startswith("/") or (len(url) > 1 and url[1] == ":"):
            local_path = url
        if local_path and Path(local_path).exists():
            return self._transcribe_file(local_path)

        # 走 yt-dlp 抽音频
        with tempfile.TemporaryDirectory(prefix="oai_whisper_") as td:
            td_path = Path(td)
            audio_tmpl = td_path / f"{video_id or 'audio'}.%(ext)s"
            r = subprocess.run(
                ["yt-dlp", "-x", "--audio-format", "mp3",
                 "-o", str(audio_tmpl), "--no-warnings", url],
                capture_output=True, text=True, timeout=600,
            )
            if r.returncode != 0:
                raise RuntimeError(f"yt-dlp 抽音频失败: {(r.stderr or r.stdout)[:200]}")
            mp3s = list(td_path.glob("*.mp3"))
            if not mp3s:
                raise RuntimeError("yt-dlp 未产出 mp3 文件")
            return self._transcribe_file(str(mp3s[0]))

    def _transcribe_file(self, file_path: str) -> list[TranscriptSegment]:
        size = Path(file_path).stat().st_size
        if size > self.MAX_BYTES:
            return self._transcribe_chunked(file_path)
        return self._transcribe_single(file_path)

    def _transcribe_single(self, file_path: str) -> list[TranscriptSegment]:
        client = self._get_client()
        with open(file_path, "rb") as f:
            resp = client.audio.transcriptions.create(
                file=f,
                model=self.model,
                response_format="verbose_json",
                timestamp_granularities=["segment"],
            )
        segs = []
        for s in (resp.segments or []):
            segs.append(TranscriptSegment(
                text=s.text.strip(), start=float(s.start), duration=float(s.end - s.start),
            ))
        if not segs and resp.text:
            segs.append(TranscriptSegment(text=resp.text.strip(), start=0.0, duration=0.0))
        return segs

    def _transcribe_chunked(self, file_path: str) -> list[TranscriptSegment]:
        """大文件自动切分串行转录"""
        with tempfile.TemporaryDirectory(prefix="oai_chunks_") as td:
            td_path = Path(td)
            chunks_dir = td_path / "chunks"
            chunks_dir.mkdir(exist_ok=True)
            all_segments: list[TranscriptSegment] = []

            # 查时长
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", file_path],
                capture_output=True, text=True, timeout=30,
            )
            try:
                total = float(probe.stdout.strip())
            except Exception:
                return self._transcribe_single(file_path)

            offset = 0.0
            idx = 0
            while offset < total:
                chunk_path = chunks_dir / f"chunk_{idx:03d}.mp3"
                r = subprocess.run(
                    ["ffmpeg", "-y", "-ss", str(offset), "-t", str(self.CHUNK_SECONDS),
                     "-i", file_path, "-ac", "1", "-ar", "16000",
                     "-b:a", "64k", str(chunk_path)],
                    capture_output=True, text=True, timeout=120,
                )
                if r.returncode != 0 or not chunk_path.exists():
                    break
                chunk_segs = self._transcribe_single(str(chunk_path))
                for s in chunk_segs:
                    s.start += offset
                all_segments.extend(chunk_segs)
                offset += self.CHUNK_SECONDS
                idx += 1
            return all_segments
