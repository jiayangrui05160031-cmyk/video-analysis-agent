from __future__ import annotations
import re
import time
import json
import subprocess
import tempfile
import os
from pathlib import Path as FsPath
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import (
    TranscriptsDisabled, NoTranscriptFound, VideoUnavailable,
    IpBlocked, RequestBlocked, YouTubeRequestFailed, YouTubeTranscriptApiException,
)
from src.extractors.base import BaseExtractor
from src.models.video import ExtractionResult, TranscriptSegment


class YouTubeExtractor(BaseExtractor):
    platform = "youtube"

    def can_handle(self, url: str) -> bool:
        return bool(re.search(r"(youtube\.com|youtu\.be)", url, re.I))

    @staticmethod
    def extract_video_id(url: str) -> str | None:
        m = re.search(
            r"(?:youtube\.com/(?:watch\?v=|shorts/|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})",
            url,
        )
        return m.group(1) if m else None

    def extract(self, url: str, prefer_transcribe: bool = False) -> ExtractionResult:
        vid = self.extract_video_id(url)
        meta = self._make_meta(url, vid or "unknown")
        if not vid:
            return ExtractionResult(meta=meta, error="无法解析 YouTube video ID")

        # 1) 优先 youtube-transcript-api (快)
        try:
            result = self._extract_via_api(vid, meta, url)
            if result.has_transcript:
                return result
        except Exception:
            pass

        # 2) fallback: yt-dlp 字幕
        try:
            result = self._extract_via_ytdlp(url, vid, meta)
            if result.has_transcript:
                return result
        except Exception:
            pass

        # 3) fallback: 元数据 (即使没字幕也告知)
        try:
            self._fill_meta_via_ytdlp(url, meta)
        except Exception:
            pass
        return ExtractionResult(meta=meta, error="YouTube 字幕提取失败 (api + yt-dlp 均失败)")

    def _extract_via_api(self, vid: str, meta, url: str) -> ExtractionResult:
        api = YouTubeTranscriptApi()
        tl = api.list(vid)
        transcript = None
        for lang in ("zh-Hans", "zh-CN", "zh-Hant", "zh", "en", "en-US"):
            try:
                transcript = tl.find_manually_created_transcript([lang])
                break
            except Exception:
                pass
        if not transcript:
            for t in tl:
                transcript = t
                break
        if not transcript:
            raise NoTranscriptFound("no transcript")
        fetched = transcript.fetch()
        segments = [
            TranscriptSegment(text=s.text, start=s.start, duration=s.duration)
            for s in fetched
        ]
        meta.title = vid
        meta.duration = int(segments[-1].end) if segments else 0
        # 顺手用 yt-dlp 补全 meta (title/author/cover), 失败忽略
        try:
            self._fill_meta_via_ytdlp(url, meta)
        except Exception:
            pass
        raw = "\n".join(
            f"[{int(s.start // 60):02d}:{int(s.start % 60):02d}] {s.text}"
            for s in segments
        )
        return ExtractionResult(
            meta=meta, segments=segments, raw_transcript=raw,
            language=transcript.language_code, transcript_source="subtitle",
        )

    def _extract_via_ytdlp(self, url: str, vid: str, meta) -> ExtractionResult:
        with tempfile.TemporaryDirectory(prefix="yt_subs_") as td:
            td_path = FsPath(td)
            tmpl = str(td_path / f"{vid}.%(ext)s")
            for lang in ("en", "zh-Hans", "zh-CN", "zh", "zh-Hant"):
                try:
                    r = subprocess.run(
                        ["yt-dlp", "--write-auto-sub", "--write-sub",
                         "--sub-lang", lang, "--sub-format", "vtt/srt/best",
                         "--skip-download", "-o", tmpl, "--no-warnings", url],
                        capture_output=True, text=True, timeout=60,
                    )
                    sub_files = list(td_path.glob(f"{vid}*.vtt")) + list(td_path.glob(f"{vid}*.srt"))
                    if not sub_files:
                        continue
                    sub_file = sub_files[0]
                    text = sub_file.read_text(encoding="utf-8", errors="ignore")
                    segments = self._parse_vtt(text)
                    if not segments:
                        continue
                    self._fill_meta_via_ytdlp(url, meta)
                    meta.duration = int(segments[-1].end) if segments else meta.duration
                    raw = "\n".join(
                        f"[{int(s.start // 60):02d}:{int(s.start % 60):02d}] {s.text}"
                        for s in segments
                    )
                    return ExtractionResult(
                        meta=meta, segments=segments, raw_transcript=raw,
                        language=lang, transcript_source="subtitle-ytdlp",
                    )
                except Exception:
                    continue
        raise RuntimeError("yt-dlp subtitle fallback exhausted")

    @staticmethod
    def _parse_vtt(text: str) -> list[TranscriptSegment]:
        """极简 VTT 解析: 取 cue text, 跳过 NOTE/headers"""
        out = []
        blocks = re.split(r"\n\n+", text)
        for b in blocks:
            lines = [l.strip() for l in b.splitlines() if l.strip()]
            if not lines:
                continue
            if lines[0].startswith("NOTE") or lines[0].upper().startswith("WEBVTT"):
                continue
            ts_line = next((l for l in lines if "-->" in l), None)
            if not ts_line:
                continue
            m = re.match(r"(\d+):(\d+):(\d+)[.,](\d+)\s*-->\s*(\d+):(\d+):(\d+)[.,](\d+)", ts_line)
            if not m:
                m = re.match(r"(\d+):(\d+)[.,](\d+)\s*-->\s*(\d+):(\d+)[.,](\d+)", ts_line)
                if not m:
                    continue
                h1, m1, s1, h2, m2, s2 = (0, *map(int, m.groups()))
            else:
                h1, m1, s1, _, h2, m2, s2, _ = map(int, m.groups())
            start = h1 * 3600 + m1 * 60 + s1
            end = h2 * 3600 + m2 * 60 + s2
            content = " ".join(l for l in lines if "-->" not in l and not l.isdigit())
            content = re.sub(r"<[^>]+>", "", content).strip()
            if content:
                out.append(TranscriptSegment(text=content, start=float(start), duration=float(end - start)))
        return out

    @staticmethod
    def _fill_meta_via_ytdlp(url: str, meta) -> None:
        r = subprocess.run(
            ["yt-dlp", "--dump-json", "--no-download", "--no-warnings", url],
            capture_output=True, text=True, timeout=60,
        )
        if r.returncode != 0:
            return
        try:
            j = json.loads(r.stdout)
            meta.title = j.get("title") or meta.title
            meta.author = j.get("uploader") or j.get("channel") or meta.author
            if meta.duration == 0:
                meta.duration = int(j.get("duration") or 0)
            meta.description = j.get("description") or meta.description
            meta.thumbnail = j.get("thumbnail") or meta.thumbnail
            meta.upload_date = j.get("upload_date")
            meta.view_count = int(j.get("view_count") or 0)
        except Exception:
            pass
