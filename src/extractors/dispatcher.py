from __future__ import annotations
import re
from src.extractors.base import BaseExtractor
from src.extractors.youtube import YouTubeExtractor
from src.extractors.bilibili import BilibiliExtractor
from src.extractors.douyin import DouyinExtractor


class Dispatcher:
    """URL → 平台 extractor 的路由"""

    def __init__(self, transcriber=None):
        self._extractors: list[BaseExtractor] = [
            YouTubeExtractor(),
            BilibiliExtractor(transcriber=transcriber),
            DouyinExtractor(transcriber=transcriber),
        ]
        self._by_platform = {ex.platform: ex for ex in self._extractors}

    def detect_platform(self, url: str) -> str | None:
        for ex in self._extractors:
            if ex.can_handle(url):
                return ex.platform
        return None

    def get_extractor(self, url: str) -> BaseExtractor | None:
        for ex in self._extractors:
            if ex.can_handle(url):
                return ex
        return None

    def list_platforms(self) -> list[str]:
        return [ex.platform for ex in self._extractors]
