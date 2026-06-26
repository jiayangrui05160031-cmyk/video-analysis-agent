from __future__ import annotations
import json
import re
from src.llm.client import LLMClient
from src.models.video import ExtractionResult, AnalysisResult, Chapter, KeyPoint


SYSTEM_PROMPT = """你是 video-analysis-agent 的内容分析专家。

输入是带时间戳的视频转录文本, 你需要输出严格 JSON (不要任何 markdown 包裹, 不要解释), 字段:
{
  "overall_summary": "3-6 句中文总体摘要, 覆盖视频主题+核心观点+结论",
  "topics": ["3-6 个主题标签, 中文短词"],
  "sentiment": "positive | neutral | negative",
  "chapters": [
    {"title": "章节标题", "start_seconds": 0.0, "end_seconds": 60.0, "summary": "这段讲了什么, 1-2 句"}
  ],
  "key_points": [
    {"text": "关键观点", "timestamp": 12.5, "importance": 3}
  ]
}

规则:
1. 时间戳必须是秒 (数字), 不是 "MM:SS"
2. chapters 3-8 个, 按视频自然段落切分, start/end 覆盖视频全程
3. key_points 5-10 个, importance 1-5 (5 最重要)
4. 严格 JSON, 不要 ```json 包裹, 不要解释
"""


ANSWER_SYSTEM_PROMPT = """你是 video-analysis-agent 的追问回答助手。
用户会问视频某段内容/某关键词, 你会拿到对应时间段的转录。
请基于给定片段, 用中文简洁回答 (3-6 句), 并指明对应时间戳。
不要编造片段外内容, 不知道就说"该片段未提及"。
"""


class Summarizer:
    def __init__(self, llm: LLMClient | None = None):
        self.llm = llm or LLMClient()

    def summarize(self, extraction: ExtractionResult) -> AnalysisResult:
        if not extraction.has_transcript:
            raise ValueError(f"无转录内容: {extraction.error}")
        transcript = extraction.raw_transcript
        if len(transcript) > 12_000:
            half = 6_000
            transcript = transcript[:half] + "\n... [中间省略] ...\n" + transcript[-half:]
        user_msg = (
            f"平台: {extraction.meta.platform}\n"
            f"标题: {extraction.meta.title}\n"
            f"作者: {extraction.meta.author}\n"
            f"时长(秒): {extraction.meta.duration}\n"
            f"转录来源: {extraction.transcript_source}\n\n"
            f"转录:\n{transcript}"
        )
        # retry 2 次 (从 shiqiang4521 学)
        last_err = None
        raw = ""
        for attempt in range(2):
            try:
                raw = self.llm.chat(SYSTEM_PROMPT, user_msg, temperature=0.3, max_tokens=4000)
                if raw and raw.strip():
                    break
            except Exception as e:
                last_err = e
                if attempt == 0:
                    continue
                raise
        if not raw:
            raise RuntimeError(f"LLM 返回空 (重试2次): {last_err}")
        data = self._parse_json(raw)
        return AnalysisResult(
            url=extraction.meta.url,
            platform=extraction.meta.platform,
            title=extraction.meta.title or extraction.meta.video_id,
            author=extraction.meta.author,
            duration_seconds=extraction.meta.duration,
            overall_summary=data.get("overall_summary", "").strip(),
            topics=data.get("topics", []),
            sentiment=data.get("sentiment", "neutral"),
            chapters=[Chapter(**c) for c in data.get("chapters", [])],
            key_points=[KeyPoint(**k) for k in data.get("key_points", [])],
            transcript_source=extraction.transcript_source,
        )

    def answer_question(self, extraction: ExtractionResult, question: str,
                         window_seconds: float = 60.0) -> str:
        """根据问题找相关时间段, 切片后让 LLM 回答"""
        matched = self._match_segments_by_question(extraction.segments, question, window_seconds)
        if not matched:
            return "未找到与问题相关的视频片段。"
        snippet = "\n".join(
            f"[{int(s.start // 60):02d}:{int(s.start % 60):02d}] {s.text}" for s in matched
        )
        user_msg = f"问题: {question}\n\n相关片段:\n{snippet}"
        return self.llm.chat(ANSWER_SYSTEM_PROMPT, user_msg, temperature=0.3, max_tokens=800)

    @staticmethod
    def _match_segments_by_question(segments, question: str, window: float):
        # 简单实现: 在 question 里找时间戳, 否则用首段
        import re
        m = re.search(r"(\d+):(\d+)", question)
        if m:
            target = int(m.group(1)) * 60 + int(m.group(2))
            near = [s for s in segments if abs(s.start - target) <= window]
            if near:
                return near
        # 关键词匹配
        keywords = re.findall(r"[\u4e00-\u9fffA-Za-z]+", question)
        keywords = [k for k in keywords if len(k) >= 2]
        if keywords:
            scored = []
            for s in segments:
                score = sum(1 for k in keywords if k in s.text)
                if score > 0:
                    scored.append((score, s))
            if scored:
                scored.sort(key=lambda x: -x[0])
                return [s for _, s in scored[:8]]
        return segments[:5]

    @staticmethod
    def _parse_json(raw: str) -> dict:
        """智能解析 LLM 返回 (处理 thinking 块 + 截断 + markdown 围栏)

        之前 bug: brace-matching fallback 把 raw[:500] 当 overall_summary.
        修复: brace 配对找最外层完整 {} (从后往前试, 第一个能 parse 的就是最大完整 JSON).
        """
        from src.llm.client import LLMClient
        raw = LLMClient._strip_thinking(raw.strip())
        if not raw:
            return {}
        # 完整 parse
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        # 截断场景: brace-matching 找最外层完整 {}
        depth = 0
        start = -1
        best_end = -1
        for i, c in enumerate(raw):
            if c == "{":
                if depth == 0:
                    start = i
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0 and start >= 0:
                    candidate = raw[start:i + 1]
                    try:
                        data = json.loads(candidate)
                        if isinstance(data, dict):
                            best_end = i + 1
                    except Exception:
                        pass
                    start = -1
        if best_end > 0:
            return json.loads(raw[:best_end])
        # 完全 parse 失败: 返回空 dict (不要把整段 raw 当 summary)
        return {
            "overall_summary": "",
            "topics": [],
            "chapters": [],
            "key_points": [],
            "sentiment": "neutral",
            "_parse_error": "LLM 输出无法 parse 为 JSON (可能是 thinking 块未剥离或输出被截断)",
        }
