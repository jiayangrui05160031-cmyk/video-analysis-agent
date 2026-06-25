from __future__ import annotations
import re
import json
import subprocess
from src.extractors.base import BaseExtractor
from src.models.video import ExtractionResult, TranscriptSegment


class DouyinExtractor(BaseExtractor):
    platform = "douyin"

    def __init__(self, transcriber=None):
        self.transcriber = transcriber

    def can_handle(self, url: str) -> bool:
        return bool(re.search(r"(douyin\.com|iesdouyin\.com)", url, re.I))

    @staticmethod
    def extract_video_id(url: str) -> str | None:
        m = re.search(r"/(?:video|note)/(\d+)", url)
        if m:
            return m.group(1)
        m = re.search(r"(\d{15,25})", url)
        return m.group(1) if m else None

    @staticmethod
    def _yt_dlp_meta(url: str) -> dict:
        r = subprocess.run(
            ["yt-dlp", "--dump-json", "--no-download", "--no-warnings", url],
            capture_output=True, text=True, timeout=60,
        )
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout).strip()[:300])
        return json.loads(r.stdout)

    def extract(self, url: str, prefer_transcribe: bool = False) -> ExtractionResult:
        vid = self.extract_video_id(url)
        meta = self._make_meta(url, vid or "unknown")
        try:
            info = self._yt_dlp_meta(url)
            meta.title = info.get("title") or (info.get("description") or "")[:50]
            meta.author = info.get("uploader") or info.get("creator") or ""
            meta.duration = int(info.get("duration") or 0)
            meta.description = info.get("description") or ""
            meta.thumbnail = info.get("thumbnail") or ""
            meta.upload_date = info.get("upload_date")
            meta.view_count = int(info.get("view_count") or 0)
        except Exception as e:
            return ExtractionResult(meta=meta, error=f"yt-dlp 抖音元数据失败: {e}")

        # 抖音通常无字幕, 走转录
        if self.transcriber:
            try:
                segments = self.transcriber.transcribe(url, vid or "")
                raw = "\n".join(
                    f"[{int(s.start // 60):02d}:{int(s.start % 60):02d}] {s.text}"
                    for s in segments
                )
                return ExtractionResult(
                    meta=meta, segments=segments, raw_transcript=raw,
                    language="zh", transcript_source="transcribed",
                )
            except Exception as e:
                return ExtractionResult(meta=meta, error=f"抖音音频转录失败: {e}")
        return ExtractionResult(meta=meta, error="抖音无字幕,需要 transcriber 才能继续")
