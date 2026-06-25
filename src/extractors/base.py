from __future__ import annotations
import abc
from src.models.video import ExtractionResult, VideoMeta


class BaseExtractor(abc.ABC):
    platform: str = ""

    @abc.abstractmethod
    def can_handle(self, url: str) -> bool: ...

    @abc.abstractmethod
    def extract(self, url: str, prefer_transcribe: bool = False) -> ExtractionResult: ...

    def _make_meta(self, url: str, video_id: str) -> VideoMeta:
        return VideoMeta(url=url, platform=self.platform, video_id=video_id)
