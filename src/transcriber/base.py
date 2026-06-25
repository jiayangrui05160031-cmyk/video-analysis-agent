from __future__ import annotations
import abc
from src.models.video import TranscriptSegment


class BaseTranscriber(abc.ABC):
    @abc.abstractmethod
    def transcribe(self, url: str, video_id: str) -> list[TranscriptSegment]:
        """下载音频并转录为 segments"""
        ...
