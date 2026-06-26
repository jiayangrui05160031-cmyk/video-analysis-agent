"""自动发现相关视频: 关键词 → top K URL 列表

策略:
1. yt-dlp ytsearch:N 关键词 (返回 YouTube 视频, 质量稳定)
2. B 站 search API (匿名, 风控风险)
3. 去重 + 按 view_count/duration 评分 + 排序
4. 探测字幕存在性 (yt-dlp --list-subs)
5. 输出 top K URL 列表 (默认 5)

输出格式: JSON / text
"""
from __future__ import annotations
import re
import subprocess
import json
import httpx
from pathlib import Path
from dataclasses import dataclass, field, asdict


@dataclass
class VideoCandidate:
    url: str
    platform: str
    title: str
    author: str = ""
    duration: int = 0  # 秒
    view_count: int = 0
    has_subtitles: bool = False
    score: float = 0.0


class Discoverer:
    """关键词 → 候选视频 → 排序 top K"""

    def __init__(self, min_duration: int = 60, max_duration: int = 3600,
                 min_views: int = 100):
        self.min_duration = min_duration
        self.max_duration = max_duration
        self.min_views = min_views
        self._bili = httpx.Client(timeout=15, headers={
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://www.bilibili.com",
        })

    def search(self, keyword: str, top_k: int = 5, platforms: list[str] = None) -> list[VideoCandidate]:
        """关键词搜索, 返回 top K 候选"""
        if platforms is None:
            platforms = ["youtube", "bilibili"]
        candidates: list[VideoCandidate] = []
        if "youtube" in platforms:
            candidates.extend(self._search_youtube(keyword))
        if "bilibili" in platforms:
            candidates.extend(self._search_bilibili(keyword))
        # 过滤
        candidates = self._filter(candidates)
        # 探测字幕
        self._probe_subtitles(candidates)
        # 评分排序
        self._score(candidates)
        candidates.sort(key=lambda c: c.score, reverse=True)
        return candidates[:top_k]

    def _search_youtube(self, keyword: str) -> list[VideoCandidate]:
        """yt-dlp ytsearch (质量稳定, 不会触发风控)"""
        candidates = []
        try:
            r = subprocess.run(
                ["yt-dlp", "ytsearch15:" + keyword,
                 "--dump-json", "--flat-playlist", "--no-warnings"],
                capture_output=True, text=True, timeout=60,
            )
            for line in r.stdout.strip().split("\n"):
                if not line.strip():
                    continue
                try:
                    info = json.loads(line)
                except Exception:
                    continue
                url = info.get("url") or info.get("webpage_url") or ""
                if not url:
                    continue
                if not url.startswith("http"):
                    url = info.get("webpage_url_basename", "")
                    if url:
                        url = "https://www.youtube.com/watch?v=" + url
                # 过滤过短 url
                if "watch?v=" not in url:
                    continue
                candidates.append(VideoCandidate(
                    url=url,
                    platform="youtube",
                    title=re.sub(r"<[^>]+>", "", info.get("title", ""))[:100],
                    author=info.get("uploader") or info.get("channel", ""),
                    duration=int(info.get("duration") or 0),
                    view_count=int(info.get("view_count") or 0),
                ))
        except Exception as e:
            print(f"[warn] YouTube search failed: {e}")
        return candidates

    def _search_bilibili(self, keyword: str) -> list[VideoCandidate]:
        """B 站 web search API (匿名, 有风控)"""
        candidates = []
        try:
            r = self._bili.get(
                "https://api.bilibili.com/x/web-interface/search/type",
                params={"search_type": "video", "keyword": keyword,
                        "page": 1, "page_size": 15},
            )
            items = (r.json().get("data") or {}).get("result") or []
            for it in items:
                bv = it.get("bvid") or ""
                if not bv:
                    continue
                url = f"https://www.bilibili.com/video/{bv}"
                title = re.sub(r"<[^>]+>", "", it.get("title", ""))[:100]
                candidates.append(VideoCandidate(
                    url=url, platform="bilibili", title=title,
                    author=it.get("author", ""),
                    duration=int(it.get("duration", "").split(":")[0]) * 60 + int(it.get("duration", "").split(":")[1]) if ":" in str(it.get("duration", "")) else 0,
                    view_count=int(it.get("play", 0) or 0),
                ))
        except Exception as e:
            print(f"[warn] B站 search failed: {e}")
        return candidates

    def _filter(self, candidates: list[VideoCandidate]) -> list[VideoCandidate]:
        """过滤: 时长 + 播放量 + 去重"""
        seen = set()
        out = []
        for c in candidates:
            if c.duration > 0 and (c.duration < self.min_duration or c.duration > self.max_duration):
                continue
            if c.view_count > 0 and c.view_count < self.min_views:
                continue
            key = (c.platform, c.title[:50])
            if key in seen:
                continue
            seen.add(key)
            out.append(c)
        return out

    def _probe_subtitles(self, candidates: list[VideoCandidate]) -> None:
        """探测字幕存在性 (用 yt-dlp --list-subs, B站跳过 — API 已知空)"""
        for c in candidates[:10]:  # 只探测前 10 个, 省时间
            if c.platform != "youtube":
                continue
            try:
                r = subprocess.run(
                    ["yt-dlp", "--list-subs", "--no-warnings", c.url],
                    capture_output=True, text=True, timeout=15,
                )
                c.has_subtitles = ("Available subtitles" in r.stdout or
                                   "automatic captions" in r.stdout.lower())
            except Exception:
                c.has_subtitles = False

    def _score(self, candidates: list[VideoCandidate]) -> None:
        """评分: view_count (log) + has_subtitles 加分 + 时长合理加分"""
        import math
        for c in candidates:
            score = 0.0
            if c.view_count > 0:
                score += math.log10(c.view_count) * 10  # log10(1000)=30, log10(1M)=60
            if c.has_subtitles:
                score += 20  # 有字幕加分 (避免音频转录)
            # 时长 3-15 分钟最佳
            if 180 <= c.duration <= 900:
                score += 10
            elif c.duration > 0:
                score += 5
            c.score = score

    def to_json(self, candidates: list[VideoCandidate]) -> str:
        return json.dumps([asdict(c) for c in candidates], ensure_ascii=False, indent=2)
