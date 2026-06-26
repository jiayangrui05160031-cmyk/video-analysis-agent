"""基于规则的轻量 chapter 自动检测 (不依赖 LLM)

策略:
1. 固定时长切分 (每 N 秒一段)
2. 关键词密度切分 (相邻段 TF-IDF 余弦相似度低 → 切分)
3. 静音/停顿切分 (时间间隔 > 5 秒 → 切分)
"""
from __future__ import annotations
import re
from collections import Counter
from typing import Iterable


def detect_chapters_rule_based(segments: list, target_count: int = 5) -> list[dict]:
    """根据转录段自动检测章节 (无 LLM)

    返回 [{title, start_seconds, end_seconds, summary}]
    """
    if not segments:
        return []

    # 1) 静音/停顿切分
    boundaries = [0]
    for i, s in enumerate(segments):
        if i > 0:
            gap = s.start - (segments[i - 1].start + segments[i - 1].duration)
            if gap > 5:  # 停顿 > 5 秒
                boundaries.append(i)
    boundaries.append(len(segments))

    # 2) 关键词切分 (基于段文本特征变化)
    # 计算每个段的关键词 top-3
    seg_keywords = []
    for s in segments:
        words = re.findall(r"[\u4e00-\u9fffA-Za-z]{2,}", s.text)
        stop = {"这个", "那个", "我们", "你", "可以", "就是", "现在", "因为", "所以", "什么", "怎么"}
        words = [w for w in words if w not in stop and len(w) >= 2]
        top = [w for w, _ in Counter(words).most_common(5)]
        seg_keywords.append(set(top))

    # 相似度低 → 切分
    refined = [boundaries[0]]
    for i in range(1, len(boundaries)):
        start = refined[-1]
        end = boundaries[i]
        # 检查这个 chunk 内是否应该再切
        chunk_keywords = seg_keywords[start:end]
        if len(chunk_keywords) < 3:
            continue
        # 计算相邻 chunk 的关键词相似度
        first_kw = chunk_keywords[0]
        last_kw = chunk_keywords[-1]
        if first_kw and last_kw:
            overlap = len(first_kw & last_kw) / max(len(first_kw | last_kw), 1)
            if overlap < 0.2:  # 关键词变化大
                mid = (start + end) // 2
                refined.append(mid)
    refined.append(len(segments))
    refined = sorted(set(refined))

    # 3) 合并太短段 (< 2 段)
    merged = [refined[0]]
    for i in range(1, len(refined)):
        if refined[i] - merged[-1] < 2 and i < len(refined) - 1:
            continue
        merged.append(refined[i])

    # 4) 限制到 target_count (合并相邻段)
    while len(merged) - 1 > target_count:
        # 找最短的相邻段对合并
        sizes = [merged[i + 1] - merged[i] for i in range(len(merged) - 1)]
        min_idx = sizes.index(min(sizes))
        merged.pop(min_idx + 1)

    # 5) 生成 chapter 对象
    chapters = []
    for i in range(len(merged) - 1):
        start_seg = segments[merged[i]]
        end_seg = segments[merged[i + 1] - 1] if merged[i + 1] > 0 else start_seg
        chunk = segments[merged[i]:merged[i + 1]]
        # 标题: 取 chunk 第一句关键词
        first_text = chunk[0].text.strip()
        # 截短标题
        if len(first_text) > 30:
            title = first_text[:30] + "..."
        else:
            title = first_text
        # summary: chunk 文本拼接前 100 字
        all_text = " ".join(s.text for s in chunk[:5])
        summary = all_text[:150] + ("..." if len(all_text) > 150 else "")
        chapters.append({
            "title": title or f"章节 {i + 1}",
            "start_seconds": float(start_seg.start),
            "end_seconds": float(end_seg.start + end_seg.duration),
            "summary": summary,
        })
    return chapters
