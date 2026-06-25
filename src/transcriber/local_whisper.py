from __future__ import annotations
import os
import tempfile
import subprocess
from pathlib import Path
from src.transcriber.base import BaseTranscriber
from src.models.video import TranscriptSegment


class LocalWhisperTranscriber(BaseTranscriber):
    """faster-whisper 本地转录: yt-dlp 抽音频 → faster-whisper 转录 → 清理临时文件"""

    def __init__(self, model_size: str = "base", device: str = "auto", compute_type: str = "default"):
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self._model = None

    def _load_model(self):
        if self._model is None:
            from faster_whisper import WhisperModel  # type: ignore
            kwargs = {}
            if self.device != "auto":
                kwargs["device"] = self.device
            if self.compute_type != "default":
                kwargs["compute_type"] = self.compute_type
            self._model = WhisperModel(self.model_size, **kwargs)
        return self._model

    # Whisper API / 火山 / OpenAI Whisper 限制 ~25MB, 留 1MB buffer
    MAX_AUDIO_BYTES = 24 * 1024 * 1024

    def transcribe(self, url: str, video_id: str) -> list[TranscriptSegment]:
        local_path = None
        if url.startswith("file://"):
            local_path = url[7:]
        elif url.startswith("/") or (len(url) > 1 and url[1] == ":"):
            local_path = url
        if local_path and Path(local_path).exists():
            return self._transcribe_file(local_path)

        tmp_dir = Path(tempfile.mkdtemp(prefix="video_agent_"))
        try:
            audio_path = tmp_dir / f"{video_id or 'audio'}.wav"
            r = subprocess.run(
                [
                    "yt-dlp", "-x", "--audio-format", "wav",
                    "--postprocessor-args", "ffmpeg:-ac 1 -ar 16000",
                    "-o", str(audio_path.with_suffix(".%(ext)s")),
                    "--no-warnings", url,
                ],
                capture_output=True, text=True, timeout=600,
            )
            if r.returncode != 0:
                raise RuntimeError(f"yt-dlp 抽音频失败: {(r.stderr or r.stdout)[:200]}")
            actual = audio_path.with_suffix(".wav")
            if not actual.exists():
                wavs = list(tmp_dir.glob("*.wav"))
                if not wavs:
                    raise RuntimeError("yt-dlp 未产出 wav 文件")
                actual = wavs[0]

            # 大文件自动切分 (>24MB 拆成 chunk 串行转录)
            if actual.stat().st_size > self.MAX_AUDIO_BYTES:
                return self._transcribe_chunked(actual)

            return self._transcribe_single(actual)
        finally:
            for p in tmp_dir.glob("*"):
                try:
                    p.unlink()
                except Exception:
                    pass
            try:
                tmp_dir.rmdir()
            except Exception:
                pass

    def _transcribe_single(self, audio_path: Path) -> list[TranscriptSegment]:
        model = self._load_model()
        segments_iter, info = model.transcribe(
            str(audio_path), beam_size=5, vad_filter=True, language="zh",
        )
        return [TranscriptSegment(text=seg.text.strip(), start=seg.start,
                                   duration=seg.end - seg.start)
                for seg in segments_iter]

    def _transcribe_chunked(self, audio_path: Path, chunk_seconds: int = 600) -> list[TranscriptSegment]:
        """长音频自动切分串行转录, 每段带时间偏移"""
        # 先获取时长
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
            capture_output=True, text=True, timeout=30,
        )
        try:
            total = float(probe.stdout.strip())
        except Exception:
            return self._transcribe_single(audio_path)

        chunks_dir = audio_path.parent / "chunks"
        chunks_dir.mkdir(exist_ok=True)
        all_segments: list[TranscriptSegment] = []
        offset = 0.0
        idx = 0
        try:
            while offset < total:
                chunk_path = chunks_dir / f"chunk_{idx:03d}.wav"
                r = subprocess.run(
                    ["ffmpeg", "-y", "-ss", str(offset), "-t", str(chunk_seconds),
                     "-i", str(audio_path), "-ac", "1", "-ar", "16000", str(chunk_path)],
                    capture_output=True, text=True, timeout=120,
                )
                if r.returncode != 0 or not chunk_path.exists():
                    break
                model = self._load_model()
                it, _ = model.transcribe(str(chunk_path), beam_size=5, vad_filter=True, language="zh")
                for seg in it:
                    all_segments.append(TranscriptSegment(
                        text=seg.text.strip(),
                        start=seg.start + offset,
                        duration=seg.end - seg.start,
                    ))
                offset += chunk_seconds
                idx += 1
                # 控制台进度
                print(f"  transcriber chunk {idx}/{(int(total)//chunk_seconds)+1}: {min(offset,total):.0f}/{total:.0f}s")
        finally:
            for p in chunks_dir.glob("*"):
                try:
                    p.unlink()
                except Exception:
                    pass
            try:
                chunks_dir.rmdir()
            except Exception:
                pass
        return all_segments



    def _transcribe_file(self, file_path: str) -> list[TranscriptSegment]:
        """直接转录本地文件 (mp4/mp3/wav/m4a 等)"""
        import shutil
        with tempfile.TemporaryDirectory(prefix="video_agent_") as td:
            td_path = Path(td)
            wav_out = td_path / (Path(file_path).stem + ".wav")
            r = subprocess.run(
                ["ffmpeg", "-y", "-i", file_path, "-vn", "-ac", "1", "-ar", "16000", str(wav_out)],
                capture_output=True, text=True, timeout=600,
            )
            if r.returncode != 0:
                raise RuntimeError(f"ffmpeg 转 wav 失败: {(r.stderr or '')[:200]}")
            model = self._load_model()
            segments_iter, info = model.transcribe(
                str(wav_out), beam_size=5, vad_filter=True, language="zh",
            )
            return [TranscriptSegment(text=seg.text.strip(), start=seg.start, duration=seg.end - seg.start)
                    for seg in segments_iter]

class MockTranscriber(BaseTranscriber):
    """测试/无环境时使用,直接返回固定文本让 pipeline 可跑通"""

    def transcribe(self, url: str, video_id: str) -> list[TranscriptSegment]:
        text = "这是 mock 转录文本,用于本地测试 pipeline 是否完整。实际生产用 faster-whisper。"
        return [TranscriptSegment(text=text, start=0.0, duration=10.0)]
