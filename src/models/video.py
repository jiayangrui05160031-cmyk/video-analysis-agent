from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


@dataclass
class TranscriptSegment:
    text: str
    start: float  # seconds
    duration: float = 0.0

    @property
    def end(self) -> float:
        return self.start + self.duration


@dataclass
class VideoMeta:
    url: str
    platform: str
    video_id: str
    title: str = ""
    author: str = ""
    duration: int = 0
    description: str = ""
    thumbnail: str = ""
    upload_date: Optional[str] = None
    view_count: int = 0


@dataclass
class ExtractionResult:
    meta: VideoMeta
    segments: list[TranscriptSegment] = field(default_factory=list)
    raw_transcript: str = ""
    language: str = "zh"
    transcript_source: str = ""
    error: Optional[str] = None
    keyframes: list[dict] = field(default_factory=list)  # [{timestamp, data_uri, ...}]

    @property
    def has_transcript(self) -> bool:
        return len(self.segments) > 0


    def to_srt(self) -> str:
        """导出 SRT 字幕格式 (兼容 PotPlayer / VLC / YouTube 上传)"""
        lines = []
        for i, s in enumerate(self.segments, 1):
            start = self._format_srt_time(s.start)
            end = self._format_srt_time(s.end)
            lines.append(f"{i}\n{start} --> {end}\n{s.text}\n")
        return "\n".join(lines)

    def to_vtt(self) -> str:
        """导出 WebVTT 字幕格式 (HTML5 video 兼容)"""
        lines = ["WEBVTT", ""]
        for i, s in enumerate(self.segments, 1):
            start = self._format_vtt_time(s.start)
            end = self._format_vtt_time(s.end)
            lines.append(f"{i}\n{start} --> {end}\n{s.text}\n")
        return "\n".join(lines)

    @staticmethod
    def _format_srt_time(sec: float) -> str:
        h = int(sec // 3600)
        mi = int((sec % 3600) // 60)
        s = int(sec % 60)
        ms = int((sec - int(sec)) * 1000)
        return f"{h:02d}:{mi:02d}:{s:02d},{ms:03d}"

    @staticmethod
    def _format_vtt_time(sec: float) -> str:
        h = int(sec // 3600)
        mi = int((sec % 3600) // 60)
        s = int(sec % 60)
        ms = int((sec - int(sec)) * 1000)
        return f"{h:02d}:{mi:02d}:{s:02d}.{ms:03d}"
    

class Chapter(BaseModel):
    title: str
    start_seconds: float
    end_seconds: float
    summary: str


class KeyPoint(BaseModel):
    text: str
    timestamp: float
    importance: int = Field(ge=1, le=5, default=3)


class AnalysisResult(BaseModel):
    url: str
    platform: str
    title: str
    author: str
    duration_seconds: int
    overall_summary: str
    chapters: list[Chapter] = []
    key_points: list[KeyPoint] = []
    topics: list[str] = []
    sentiment: str = "neutral"
    transcript_source: str = ""
    keyframes: list[dict] = []
    generated_at: datetime = Field(default_factory=datetime.now)

    @staticmethod
    def _ts(sec: float) -> str:
        s = int(sec)
        if s >= 3600:
            return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"
        return f"{s // 60:02d}:{s % 60:02d}"

    def to_markdown(self) -> str:
        lines = [
            f"# {self.title}",
            f"**平台**: {self.platform} | **作者**: {self.author} | **时长**: {self._ts(self.duration_seconds)}",
            f"**链接**: {self.url}",
            "",
            "## 总体摘要",
            self.overall_summary,
            "",
        ]
        if self.topics:
            lines.append(f"**主题标签**: {', '.join('#' + t for t in self.topics)}")
            lines.append("")
        if self.chapters:
            lines.append("## 章节")
            for ch in self.chapters:
                lines.append(f"### [{self._ts(ch.start_seconds)}] {ch.title}")
                lines.append(ch.summary)
                lines.append("")
        if self.key_points:
            lines.append("## 关键要点")
            for kp in sorted(self.key_points, key=lambda x: x.timestamp):
                lines.append(f"- [{self._ts(kp.timestamp)}] {kp.text} {'⭐' * kp.importance}")
            lines.append("")
        if self.keyframes:
            lines.append("## 关键画面")
            # markdown 不直接支持 base64 内嵌, 这里只列时间戳 + 描述 (UI 可二次渲染)
            for kf in self.keyframes[:8]:
                ts = int(kf.get("timestamp", 0))
                lines.append(f"- [{ts // 60:02d}:{ts % 60:02d}] 关键帧 ({kf.get('size', 0) // 1024}KB)")
            lines.append("")
        lines.append(f"_转录来源: {self.transcript_source} | 生成时间: {self.generated_at.strftime('%Y-%m-%d %H:%M')}_")
        return "\n".join(lines)
