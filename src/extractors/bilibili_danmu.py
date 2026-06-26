"""B 站弹幕分析 - B 站特色功能

弹幕 = 视频实时评论, B 站核心特色.
- 爬取: 视频 cid → history 弹幕 XML API → 解析
- 分析: 高频词 / 时间分布 / 情感 (用 LLM)
"""
from __future__ import annotations
import re
import xml.etree.ElementTree as ET
from collections import Counter
import httpx
from datetime import datetime


def fetch_danmu(cid: int, max_count: int = 5000) -> list[dict]:
    """拉取 B 站视频弹幕 (history API, 最稳定)

    返回 [{"time_seconds": float, "text": "..."}]
    """
    url = f"https://comment.bilibili.com/{cid}.xml"
    try:
        r = httpx.get(url, timeout=15, headers={
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://www.bilibili.com"
        })
        if r.status_code != 200:
            return []
        # XML 解析
        root = ET.fromstring(r.text)
        danmu = []
        for d in root.findall("d"):
            p = d.attrib.get("p", "")
            # p 格式: "time,type,fontsize,color,..." 
            parts = p.split(",")
            if not parts:
                continue
            time_sec = float(parts[0])
            text = d.text or ""
            if text.strip():
                danmu.append({"time_seconds": time_sec, "text": text.strip()})
            if len(danmu) >= max_count:
                break
        return danmu
    except Exception as e:
        print(f"[warn] fetch_danmu failed: {e}")
        return []


def analyze_danmu(danmu: list[dict], language: str = "zh") -> dict:
    """分析弹幕: 高频词 / 时间分布 / 统计"""
    if not danmu:
        return {"total": 0, "top_words": [], "time_distribution": {}, "density_per_minute": 0}
    # 时间分布 (按分钟)
    minutes = [int(d["time_seconds"] // 60) for d in danmu]
    time_dist = dict(Counter(minutes))
    # 高频词 (中文 2-6 字)
    text_all = " ".join(d["text"] for d in danmu)
    words = re.findall(r"[\u4e00-\u9fff]{2,6}", text_all)
    stop = {"这个", "那个", "我们", "你", "可以", "就是", "现在", "因为", "所以", "什么", "怎么", "这样", "那个", "哈哈", "哈哈哈", "啊啊", "呵呵"}
    words = [w for w in words if w not in stop and len(w) >= 2]
    top_words = Counter(words).most_common(20)
    # 密度 (每分钟多少条)
    duration_min = (max(d["time_seconds"] for d in danmu) / 60) if danmu else 1
    density = len(danmu) / max(duration_min, 1)
    return {
        "total": len(danmu),
        "top_words": top_words,
        "time_distribution": time_dist,
        "density_per_minute": round(density, 1),
        "sample": danmu[:5],
    }


def danmu_to_markdown(analysis: dict) -> str:
    """弹幕分析 → markdown"""
    if analysis.get("total", 0) == 0:
        return "## 弹幕\n\n无弹幕数据\n"
    lines = [
        "## 弹幕分析",
        "",
        f"**总条数**: {analysis['total']}",
        f"**密度**: {analysis['density_per_minute']} 条/分钟",
        "",
        "### 高频词 (TOP 20)",
        "",
    ]
    for word, count in analysis["top_words"]:
        lines.append(f"- **{word}** × {count}")
    lines.append("")
    lines.append("### 时间分布 (按分钟)")
    lines.append("")
    lines.append("| 分钟 | 弹幕数 |")
    lines.append("|------|--------|")
    for minute in sorted(analysis["time_distribution"].keys())[:20]:
        lines.append(f"| {minute} | {analysis['time_distribution'][minute]} |")
    lines.append("")
    if analysis.get("sample"):
        lines.append("### 示例弹幕")
        lines.append("")
        for s in analysis["sample"][:5]:
            t = int(s["time_seconds"])
            lines.append(f"- [{t // 60:02d}:{t % 60:02d}] {s['text']}")
    lines.append("")
    return "\n".join(lines)
