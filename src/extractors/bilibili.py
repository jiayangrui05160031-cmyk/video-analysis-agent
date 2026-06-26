from __future__ import annotations
import re
import json
import subprocess
import tempfile
import httpx
from pathlib import Path
from src.extractors.base import BaseExtractor
from src.models.video import ExtractionResult, TranscriptSegment


class BilibiliExtractor(BaseExtractor):
    platform = "bilibili"

    # B 站可能出现的所有 lan code (含 AI 字幕变种)
    SUBTITLE_LAN_PRIORITY = [
        "zh-CN", "zh-Hans", "zh-CN-Hans", "zh-Hant", "zh-TW", "zh-HK",
        "ai-zh", "ai-zh-CN", "ai-zh-Hans",
        "zh-CN-yue", "yue-HK", "en-US", "en-GB", "ja", "ko",
    ]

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
            msg = j.get("message"); raise ValueError("B站接口错误: " + str(msg))
        d = j["data"]
        return {
            "cid": d["cid"],
            "title": d["title"],
            "author": d["owner"]["name"],
            "duration": d["duration"],
            "desc": d.get("desc", ""),
            "pic": d.get("pic", ""),
        }

    def _get_subtitle_via_api(self, bvid: str, cid: int) -> tuple[list[TranscriptSegment], str]:
        """B 站 API + JSON subtitle (优先)"""
        r = self._client.get(
            "https://api.bilibili.com/x/player/v2",
            params={"bvid": bvid, "cid": cid},
        )
        r.raise_for_status()
        sub_info = r.json().get("data", {}).get("subtitle", {}).get("subtitles", [])
        if not sub_info:
            return [], ""
        # 尝试所有 lan, 优先中文 (含 AI 字幕)
        chosen = None
        for lan in self.SUBTITLE_LAN_PRIORITY:
            for s in sub_info:
                if s.get("lan") == lan:
                    chosen = s
                    break
            if chosen:
                break
        if not chosen:
            chosen = sub_info[0]
        sub_url = "https:" + chosen["subtitle_url"]
        sub_json = self._client.get(sub_url).json()
        segs = [
            TranscriptSegment(
                text=item["content"],
                start=item["from"],
                duration=item["to"] - item["from"],
            )
            for item in sub_json.get("body", [])
        ]
        return segs, chosen.get("lan_doc", chosen.get("lan", ""))

    def _get_subtitle_via_ytdlp(self, url: str, bvid: str) -> list[TranscriptSegment]:
        """yt-dlp B 站字幕 fallback (Agent-Reach 说 B 站 yt-dlp 被 412 封,
        但 2026.06 版 yt-dlp 可能修了 — 试一下)"""
        with tempfile.TemporaryDirectory(prefix="bili_subs_") as td:
            td_path = Path(td)
            for lang in ("zh-Hans", "zh-CN", "zh", "en", "ai-zh"):
                try:
                    r = subprocess.run(
                        ["yt-dlp", "--write-auto-sub", "--write-sub",
                         "--sub-lang", lang, "--sub-format", "vtt/srt/best",
                         "--skip-download",
                         "-o", str(td_path / f"{bvid}.%(ext)s"),
                         "--no-warnings", url],
                        capture_output=True, text=True, timeout=60,
                    )
                    sub_files = (list(td_path.glob(f"{bvid}*.vtt")) +
                                 list(td_path.glob(f"{bvid}*.srt")))
                    if not sub_files:
                        continue
                    sub_file = sub_files[0]
                    text = sub_file.read_text(encoding="utf-8", errors="ignore")
                    segments = self._parse_vtt_or_srt(text)
                    if segments:
                        return segments
                except Exception:
                    continue
        return []


    def _download_via_official_api(self, url: str, bvid: str, cid: int, quality: int = 80) -> str:
        """通过 B 站官方 playurl API 拿视频直链 + 下载到临时目录

        绕过 yt-dlp B 站 412 风控. 匿名也能拿到视频 (qn=80 = 1080p, 默认).
        quality:
          16 = 360p (最低, 几乎必定有)
          32 = 480p
          64 = 720p
          80 = 1080p (默认, 匿名能拿到)
          112 = 1080p+ 高码率 (部分视频)
        返回下载的 wav 文件路径 (已用 ffmpeg 转 wav).
        """
        import tempfile
        r = self._client.get(
            "https://api.bilibili.com/x/player/playurl",
            params={"bvid": bvid, "cid": cid, "qn": quality, "fnval": 0, "fnver": 0, "fourk": 0}
        )
        r.raise_for_status()
        j = r.json()
        if j.get("code") != 0:
            raise RuntimeError(f"B 站 playurl API 错误: {j.get('message')}")
        durls = j.get("data", {}).get("durl", [])
        if not durls:
            raise RuntimeError("B 站 playurl API 没返回视频流")
        video_url = durls[0]["url"]
        # 下载到临时目录
        tmp_dir = Path(tempfile.mkdtemp(prefix="bili_audio_"))
        video_path = tmp_dir / "video.mp4"
        with self._client.stream("GET", video_url, timeout=120, follow_redirects=True) as resp:
            resp.raise_for_status()
            with open(video_path, "wb") as f:
                for chunk in resp.iter_bytes(8192):
                    f.write(chunk)
        # 转 wav
        wav_path = tmp_dir / "audio.wav"
        import subprocess as _sp
        rr = _sp.run(
            ["ffmpeg", "-y", "-i", str(video_path), "-vn", "-ac", "1", "-ar", "16000", str(wav_path)],
            capture_output=True, text=True, timeout=120
        )
        if rr.returncode != 0 or not wav_path.exists():
            raise RuntimeError(f"ffmpeg 转 wav 失败: {(rr.stderr or '')[:200]}")
        return str(wav_path)

    @staticmethod
    def _parse_vtt_or_srt(text: str) -> list[TranscriptSegment]:
        """极简 VTT/SRT 解析 (复用 youtube.py 的实现)"""
        from src.extractors.youtube import YouTubeExtractor
        return YouTubeExtractor._parse_vtt(text)

    def extract(self, url: str, prefer_transcribe: bool = False) -> ExtractionResult:
        raw_vid = self.extract_video_id(url)
        meta = self._make_meta(url, raw_vid or "unknown")
        if not raw_vid:
            return ExtractionResult(meta=meta, error="无法解析 B 站视频 ID")
        if raw_vid.startswith("av"):
            try:
                raw_vid = self._resolve_bvid(raw_vid)
                meta.video_id = raw_vid
            except Exception:
                return ExtractionResult(meta=meta, error="av 解析失败")
        try:
            info = self._get_meta(raw_vid)
            meta.title = info["title"]
            meta.author = info["author"]
            meta.duration = info["duration"]
            meta.description = info["desc"]
            meta.thumbnail = info["pic"]
            # 1) B 站 API 字幕
            segments, lan = self._get_subtitle_via_api(raw_vid, info["cid"])
            source = "subtitle"
            if not segments:
                # 2) yt-dlp fallback
                segments = self._get_subtitle_via_ytdlp(url, raw_vid)
                source = "subtitle-ytdlp"
            if not segments and self.transcriber and prefer_transcribe:
                # 3) 音频转录 fallback: 优先用官方 API 下载 (绕 yt-dlp 412)
                try:
                    wav_path = self._download_via_official_api(url, raw_vid, info["cid"])
                    segments = self.transcriber.transcribe(wav_path, raw_vid)
                    source = "transcribed-official-api"
                except Exception as e:
                    # 退化: yt-dlp + transcriber
                    segments = self.transcriber.transcribe(url, raw_vid)
                    source = "transcribed"
            if not segments:
                return ExtractionResult(
                    meta=meta,
                    error="该视频无字幕 (API/yt-dlp 均失败, 可启用 transcriber 兜底)",
                )
            raw = "\\n".join(
                f"[{int(s.start // 60):02d}:{int(s.start % 60):02d}] {s.text}"
                for s in segments
            )
            return ExtractionResult(
                meta=meta, segments=segments, raw_transcript=raw,
                language=lan or "zh", transcript_source=source,
            )
        except Exception as e:
            return ExtractionResult(meta=meta, error=f"B站提取失败: {e}")

    def get_series_videos(self, bvid_or_url: str) -> list[dict]:
        """B 站系列/合集视频列表

        返回 [{bvid, title, cid, duration, aid, ...}]
        支持: ugc_season (UP主合集) + 番剧 ss/ep
        """
        bvid = self.extract_video_id(bvid_or_url) if bvid_or_url.startswith("http") else bvid_or_url
        if not bvid:
            return []
        all_arcs = []
        try:
            r = self._client.get(
                "https://api.bilibili.com/x/web-interface/view",
                params={"bvid": bvid}
            )
            data = r.json().get("data", {})
            if not data:
                return []
            # 1) ugc_season (UP 主合集)
            ugc_season = data.get("ugc_season") or {}
            if ugc_season.get("id"):
                for section in ugc_season.get("sections", []):
                    for arc in section.get("arcs", []):
                        all_arcs.append({
                            "bvid": arc.get("bvid", ""),
                            "title": arc.get("title", ""),
                            "cid": arc.get("cid", 0),
                            "duration": arc.get("duration", 0),
                            "aid": arc.get("aid", 0),
                        })
            # 2) ugc_seasons (多 P)
            if not all_arcs:
                for s in (data.get("ugc_seasons") or []):
                    sid = s.get("id")
                    if sid:
                        rr = self._client.get(
                            "https://api.bilibili.com/x/polymer/web-space/seasons_archives_list",
                            params={"mid": data["owner"]["mid"], "season_id": sid, "sort_reverse": False}
                        )
                        for a in rr.json().get("data", {}).get("archives", []):
                            all_arcs.append({
                                "bvid": a.get("bvid", ""),
                                "title": a.get("title", ""),
                                "cid": 0,
                                "duration": a.get("duration", 0),
                                "aid": a.get("aid", 0),
                            })
            # 3) 番剧 ss/ep
            if not all_arcs:
                redirect_url = data.get("redirect_url", "")
                if "/bangumi/play/" in redirect_url:
                    ssid_m = re.search(r"ss(\d+)", redirect_url)
                    if ssid_m:
                        r2 = self._client.get(
                            "https://api.bilibili.com/pgc/web/season/sections",
                            params={"season_id": int(ssid_m.group(1))}
                        )
                        for section in r2.json().get("result", {}).get("main_section", {}).get("episodes", []):
                            all_arcs.append({
                                "bvid": "",
                                "title": section.get("title", ""),
                                "aid": section.get("aid", 0),
                                "cid": section.get("cid", 0),
                                "duration": section.get("duration", 0) * 1000,
                                "epid": section.get("id", 0),
                                "long_title": section.get("long_title", ""),
                            })
        except Exception as e:
            print(f"[warn] get_series_videos: {e}")
        return all_arcs
    def get_user_videos(self, mid_or_url: str, limit: int = 30) -> list[dict]:
        """B 站 UP 主主页视频列表

        mid: B 站 UID (数字)
        url: https://space.bilibili.com/<mid>/...
        返回 [{bvid, title, duration, play, ...}] 按播放数排序
        """
        # 解析 mid
        if mid_or_url.startswith("http"):
            m = re.search(r"/(\d+)", mid_or_url)
            if not m:
                return []
            mid = int(m.group(1))
        elif mid_or_url.isdigit():
            mid = int(mid_or_url)
        else:
            # 搜 UP 主名拿 mid (web API, 经常被风控)
            try:
                r = self._client.get(
                    "https://api.bilibili.com/x/web-interface/search/type",
                    params={"search_type": "bili_user", "keyword": mid_or_url, "page": 1}
                )
                j = r.json()
                results = (j.get("data") or {}).get("result") or []
                if not results:
                    print(f"[warn] B 站 search API 没找到 '{mid_or_url}', 试试 mid 或完整 URL")
                    return []
                mid = results[0].get("mid", 0)
                if not mid:
                    return []
            except Exception as e:
                print(f"[warn] UP 主搜索失败 (风控?): {e}")
                return []
        # 拿 UP 主投稿列表
        videos = []
        page = 1
        while len(videos) < limit:
            r = self._client.get(
                "https://api.bilibili.com/x/space/wbi/arc/search",
                params={"mid": mid, "pn": page, "ps": 30, "order": "click", "tid": 0}
            )
            j = r.json()
            if j.get("code") != 0:
                # 退回非 wbi (旧 API)
                r2 = self._client.get(
                    "https://api.bilibili.com/x/space/arc/search",
                    params={"mid": mid, "pn": page, "ps": 30, "order": "click", "tid": 0}
                )
                j = r2.json()
                if j.get("code") != 0:
                    break
            lst = (j.get("data") or {}).get("list", {}).get("vlist", [])
            if not lst:
                break
            for v in lst:
                videos.append({
                    "bvid": v.get("bvid", ""),
                    "title": re.sub(r"<[^>]+>", "", v.get("title", "")),
                    "author": v.get("author", ""),
                    "duration": v.get("length", "00:00"),
                    "play": v.get("play", 0),
                    "duration_seconds": self._parse_duration(v.get("length", "00:00")),
                })
                if len(videos) >= limit:
                    break
            if len(lst) < 30:
                break
            page += 1
        return videos

    @staticmethod
    def _parse_duration(s: str) -> int:
        """'12:34' → 754 秒"""
        try:
            parts = s.split(":")
            return sum(int(p) * (60 ** (len(parts) - 1 - i)) for i, p in enumerate(parts))
        except Exception:
            return 0

    def get_hot_videos(self, limit: int = 20) -> list[dict]:
        """B 站热门视频列表 (无需登录)

        返回 [{bvid, title, author, duration, play, score, ...}]
        """
        r = self._client.get("https://api.bilibili.com/x/web-interface/ranking/v2",
                              params={"rid": 0, "type": "all"})
        items = (r.json().get("data", {}).get("list") or [])
        videos = []
        for it in items[:limit]:
            videos.append({
                "bvid": it.get("bvid", ""),
                "title": re.sub(r"<[^>]+>", "", it.get("title", ""))[:80],
                "author": it.get("owner", {}).get("name", ""),
                "duration": it.get("duration", 0),
                "play": it.get("stat", {}).get("view", 0),
                "score": it.get("score", 0),
            })
        return videos

