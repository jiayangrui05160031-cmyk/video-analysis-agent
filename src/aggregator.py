"""跨视频聚合: N 个视频摘要 → 综述 markdown 报告

策略:
1. 收集 N 个 AnalysisResult (每个: title/author/topics/chapters/key_points/overall_summary)
2. LLM 跨视频 prompt: 抽共同主题 / 立场对比 / 时间线 / 共识分歧
3. 输出综述 md, 含跨视频表格 + 时间线
"""
from __future__ import annotations
import re
from typing import Iterable
from src.llm.client import LLMClient
from src.models.video import AnalysisResult


AGGREGATE_SYSTEM_PROMPT = """你是 video-analysis-agent 的跨视频综述专家.

任务: 收到 N 个视频的摘要数据 (title/author/topics/chapters/key_points/overall_summary),
你生成一个结构化"综述" markdown.

要求:
1. 用中文输出
2. 章节结构:
   ## 共同主题 (跨视频高频出现, 3-6 个)
   ## 视频概览 (表格: 视频标题 | 作者 | 时长 | 核心立场)
   ## 关键论点对比 (表格: 论点 | 视频A观点 | 视频B观点)
   ## 时间线 (按视频顺序 + 时间戳列出关键发现)
   ## 共识 (3-5 条, 多视频共同支持的)
   ## 分歧/对立 (1-3 条, 不同视频的不同立场)
   ## 进一步阅读建议 (按主题分组)

3. 引用视频时用 [N] (N 从 1 开始), 引用具体时间戳用 [MM:SS]
4. 严格 JSON 输出 (不要 markdown 围栏), 字段:
{
  "common_topics": ["topic1", "topic2", ...],
  "video_overview": [{"index": 1, "title": "...", "author": "...", "duration_seconds": 0, "stance": "一句话核心立场"}],
  "key_arguments": [{"topic": "...", "viewpoints": [{"video_index": 1, "view": "..."}]}],
  "timeline": [{"video_index": 1, "timestamp_seconds": 0, "event": "..."}],
  "consensus": ["共识1", "共识2", ...],
  "divergences": ["分歧1", ...],
  "reading_suggestions": [{"topic": "...", "suggestions": ["..."]}]
}
"""


class Aggregator:
    def __init__(self, llm: LLMClient | None = None):
        self.llm = llm or LLMClient()

    def aggregate(self, results: list[AnalysisResult]) -> dict:
        if not results:
            return {}
        if len(results) == 1:
            # 单视频直接返回原 markdown
            return self._single_result_format(results[0])
        # 准备 prompt: 每个视频 1k 字符限制
        user_msg = self._build_user_msg(results)
        raw = self.llm.chat(AGGREGATE_SYSTEM_PROMPT, user_msg, temperature=0.3, max_tokens=4000)
        data = self._parse_json(raw)
        if not data:
            # fallback
            return self._fallback_format(results)
        # 加 raw 综述生成
        data["_results"] = results
        return data

    def to_markdown(self, data: dict) -> str:
        if not data:
            return ""
        lines = []
        title = data.get("title", "跨视频综述")
        lines.append(f"# {title}")
        lines.append(f"**视频数**: {len(data.get('_results', []))} | **生成时间**: {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M')}")
        lines.append("")

        overview = data.get("video_overview", [])
        if overview:
            lines.append("## 视频概览")
            lines.append("")
            lines.append("| # | 标题 | 作者 | 时长 | 核心立场 |")
            lines.append("|---|------|------|------|----------|")
            for v in overview:
                dur = v.get("duration_seconds", 0)
                m, s = divmod(int(dur), 60)
                dur_str = f"{m}:{s:02d}" if m < 60 else f"{m // 60}:{m % 60:02d}:{s:02d}"
                lines.append(f"| [{v.get('index', '?')}] | {v.get('title', '')} | {v.get('author', '')} | {dur_str} | {v.get('stance', '')} |")
            lines.append("")

        common_topics = data.get("common_topics", [])
        if common_topics:
            lines.append("## 共同主题")
            lines.append("")
            for t in common_topics:
                lines.append(f"- **{t}**")
            lines.append("")

        key_args = data.get("key_arguments", [])
        if key_args:
            lines.append("## 关键论点对比")
            lines.append("")
            for arg in key_args:
                lines.append(f"### {arg.get('topic', '?')}")
                lines.append("")
                lines.append("| 视频 | 观点 |")
                lines.append("|------|------|")
                for vp in arg.get("viewpoints", []):
                    vi = vp.get("video_index", "?")
                    lines.append(f"| [{vi}] | {vp.get('view', '')} |")
                lines.append("")

        timeline = data.get("timeline", [])
        if timeline:
            lines.append("## 时间线")
            lines.append("")
            for ev in timeline:
                vi = ev.get("video_index", "?")
                ts = int(ev.get("timestamp_seconds", 0))
                m, s = divmod(ts, 60)
                ts_str = f"{m:02d}:{s:02d}"
                lines.append(f"- [{vi}] [{ts_str}] {ev.get('event', '')}")
            lines.append("")

        consensus = data.get("consensus", [])
        if consensus:
            lines.append("## 共识")
            lines.append("")
            for c in consensus:
                lines.append(f"- ✅ {c}")
            lines.append("")

        divergences = data.get("divergences", [])
        if divergences:
            lines.append("## 分歧/对立")
            lines.append("")
            for d in divergences:
                lines.append(f"- ⚠️ {d}")
            lines.append("")

        reading = data.get("reading_suggestions", [])
        if reading:
            lines.append("## 进一步阅读建议")
            lines.append("")
            for r in reading:
                lines.append(f"### {r.get('topic', '?')}")
                for s in r.get("suggestions", []):
                    lines.append(f"- {s}")
                lines.append("")

        lines.append("---")
        lines.append("_由 video-analysis-agent 跨视频聚合生成_")
        return "\n".join(lines)

    def _build_user_msg(self, results: list[AnalysisResult]) -> str:
        parts = [f"# 视频综述输入 ({len(results)} 个视频)\n"]
        for i, r in enumerate(results, 1):
            parts.append(f"## 视频 [{i}]: {r.title}")
            parts.append(f"- 作者: {r.author}")
            parts.append(f"- 时长: {r.duration_seconds}s")
            parts.append(f"- URL: {r.url}")
            parts.append(f"- 平台: {r.platform}")
            parts.append(f"- 主题: {', '.join(r.topics) if r.topics else '(无)'}")
            parts.append(f"- 摘要: {r.overall_summary[:600]}")
            if r.chapters:
                parts.append(f"- 章节 ({len(r.chapters)} 个):")
                for ch in r.chapters[:6]:
                    parts.append(f"  - [{ch.start_seconds:.0f}s] {ch.title}: {ch.summary[:100]}")
            if r.key_points:
                parts.append(f"- 关键要点 ({len(r.key_points)} 个):")
                for kp in r.key_points[:8]:
                    parts.append(f"  - [{kp.timestamp:.0f}s] {kp.text[:100]}")
            parts.append("")
        return "\n".join(parts)

    def _single_result_format(self, r: AnalysisResult) -> dict:
        return {
            "title": f"单视频: {r.title}",
            "_results": [r],
            "video_overview": [{"index": 1, "title": r.title, "author": r.author,
                              "duration_seconds": r.duration_seconds, "stance": r.overall_summary[:80]}],
            "common_topics": r.topics,
            "key_arguments": [], "timeline": [], "consensus": [], "divergences": [],
            "reading_suggestions": [],
        }

    def _fallback_format(self, results: list[AnalysisResult]) -> dict:
        return {
            "title": f"跨视频综述 ({len(results)} 个)",
            "_results": results,
            "video_overview": [
                {"index": i + 1, "title": r.title, "author": r.author,
                 "duration_seconds": r.duration_seconds, "stance": r.overall_summary[:80]}
                for i, r in enumerate(results)
            ],
            "common_topics": list(set(t for r in results for t in r.topics))[:10],
            "key_arguments": [], "timeline": [], "consensus": [], "divergences": [],
            "reading_suggestions": [],
        }

    @staticmethod
    def _parse_json(raw: str) -> dict:
        import json
        from src.llm.client import LLMClient
        raw = LLMClient._strip_thinking(raw.strip())
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        return {}
