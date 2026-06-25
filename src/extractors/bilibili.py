from __future__ import annotations
import re
import httpx
from src.extractors.base import BaseExtractor
from src.models.video import ExtractionResult, TranscriptSegment


class BilibiliExtractor(BaseExtractor):
    platform = "bilibili"

    def __init__(self, transcriber=None):
        self.transcriber = transcriber
        self._client = httpx.Client(
            timeout=20,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://www.bilibili.com",
            },
        )

    def can_handle(self, url: str) -> bool:
        return bool(re.search(r"(bilibili\.com|b23\.tv|bilibili\.tv)", url, re.I))

    @staticmethod
    def extract_video_id(url: str) -> str | None:
        m = re.search(r"/(BV[1-9A-HJ-NP-Za-km-z]+|av\d+)", url)
        return m.group(1) if m else None

    def _resolve_bvid(self, vid: str) -> str:
        if vid.startswith("BV"):
            return vid
        aid = int(vid[2:]) if vid.startswith("av") else int(vid)
        r = self._client.get(
            "https://api.bilibili.com/x/web-interface/view", params={"aid": aid}
        )
        r.raise_for_status()
        return r.json()["data"]["bvid"]

    def _get_meta(self, bvid: str) -> dict:
        r = self._client.get(
            "https://api.bilibili.com/x/web-interface/view", params={"bvid": bvid}
        )
        r.raise_for_status()
        j = r.json()
        if j.get("code") != 0:
            raise ValueError(f"B站接口错误: {j.get('message')}")
        d = j["data"]
        return {
            "cid": d["cid"],
            "title": d["title"],
            "author": d["owner"]["name"],
            "duration": d["duration"],
            "desc": d.get("desc", ""),
            "pic": d.get("pic", ""),
        }

    def _get_subtitle(self, bvid: str, cid: int) -> tuple[list[TranscriptSegment], str]:
        r = self._client.get(
            "https://api.bilibili.com/x/player/v2",
            params={"bvid": bvid, "cid": cid},
        )
        r.raise_for_status()
        sub_info = r.json().get("data", {}).get("subtitle", {}).get("subtitles", [])
        if not sub_info:
            return [], ""
        preferred = ["zh-CN", "zh-Hans", "zh-Hant", "ai-zh", "en-US"]
        target = None
        for p in preferred:
            for s in sub_info:
                if s.get("lan") == p:
                    target = s
                    break
            if target:
                break
        if not target:
            target = sub_info[0]
        sub_url = "https:" + target["subtitle_url"]
        sub_json = self._client.get(sub_url).json()
        segs = [
            TranscriptSegment(
                text=item["content"],
                start=item["from"],
                duration=item["to"] - item["from"],
            )
            for item in sub_json.get("body", [])
        ]
        return segs, target.get("lan_doc", target.get("lan", ""))

    def extract(self, url: str, prefer_transcribe: bool = False) -> ExtractionResult:
        raw_vid = self.extract_video_id(url)
        meta = self._make_meta(url, raw_vid or "unknown")
        if not raw_vid:
            return ExtractionResult(meta=meta, error="无法解析 B 站视频 ID")
        try:
            bvid = self._resolve_bvid(raw_vid)
            meta.video_id = bvid
            info = self._get_meta(bvid)
            meta.title = info["title"]
            meta.author = info["author"]
            meta.duration = info["duration"]
            meta.description = info["desc"]
            meta.thumbnail = info["pic"]
            segments, lan = self._get_subtitle(bvid, info["cid"])
            source = "subtitle"
            if not segments and self.transcriber:
                segments = self.transcriber.transcribe(url, bvid)
                source = "transcribed"
            if not segments:
                return ExtractionResult(meta=meta, error="该视频无字幕且未配置 transcriber")
            raw = "\n".join(
                f"[{int(s.start // 60):02d}:{int(s.start % 60):02d}] {s.text}"
                for s in segments
            )
            return ExtractionResult(
                meta=meta, segments=segments, raw_transcript=raw,
                language=lan or "zh", transcript_source=source,
            )
        except Exception as e:
            return ExtractionResult(meta=meta, error=f"B站提取失败: {e}")
