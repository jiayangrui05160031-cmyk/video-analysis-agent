"""LLM-based subtitle translation (中 ↔ 英 / 其他语言) + 双语字幕合并"""
from __future__ import annotations
import re
from src.llm.client import LLMClient


TRANSLATE_SYSTEM_PROMPT = """你是 video-analysis-agent 的字幕翻译助手.

任务: 把视频字幕翻译成目标语言, 保持:
1. 原意 + 时序对齐 (段号 / 时间戳不变)
2. 口语化, 不机械直译
3. 术语/品牌名保留英文
4. 输出严格的 JSON 数组, 每个元素 {index: int, start: float, original: str, translated: str}
   - index 从 1 开始
   - start 是该段的开始秒数
   - 不要添加任何额外说明, 不要 markdown 围栏
"""


class Translator:
    def __init__(self, llm: LLMClient | None = None, target_lang: str = "en"):
        self.llm = llm or LLMClient()
        self.target_lang = target_lang

    def translate_segments(self, segments: list, target_lang: str | None = None) -> list[dict]:
        target = target_lang or self.target_lang
        if not segments:
            return []
        if self.llm.config.api_key == "mock":
            return [
                {"index": i + 1, "start": s.start, "original": s.text,
                 "translated": f"[mock-{target}] {s.text}"}
                for i, s in enumerate(segments)
            ]
        batch_size = 50
        all_results = []
        for batch_start in range(0, len(segments), batch_size):
            batch = segments[batch_start:batch_start + batch_size]
            lines = [f"{batch_start + i + 1}|{s.start:.2f}|{s.text}" for i, s in enumerate(batch)]
            user_msg = (
                f"目标语言: {target}\n\n"
                "字幕段 (index|start_sec|text), 保持顺序和 index:\n"
                + "\n".join(lines)
            )
            raw = self.llm.chat(TRANSLATE_SYSTEM_PROMPT, user_msg, temperature=0.3, max_tokens=4000)
            parsed = self._parse_translate(raw)
            if len(parsed) != len(batch):
                parsed = [
                    {"index": batch_start + i + 1, "start": batch[i].start,
                     "original": batch[i].text, "translated": f"[未翻译] {batch[i].text}"}
                    for i in range(len(batch))
                ]
            all_results.extend(parsed)
        return all_results

    def translate_to_srt(self, segments: list, target_lang: str | None = None,
                          bilingual: bool = False) -> str:
        results = self.translate_segments(segments, target_lang)
        lines = []
        for r in results:
            start = self._format_srt_time(r["start"])
            end = self._format_srt_time(r["start"] + 3)
            if bilingual:
                lines.append(f"{r['index']}\n{start} --> {end}\n{r['original']}\n{r['translated']}\n")
            else:
                lines.append(f"{r['index']}\n{start} --> {end}\n{r['translated']}\n")
        return "\n".join(lines)

    @staticmethod
    def _parse_translate(raw: str) -> list[dict]:
        import json
        from src.llm.client import LLMClient
        raw = LLMClient._strip_thinking(raw.strip())
        try:
            data = json.loads(raw)
            if isinstance(data, list):
                return data
        except Exception:
            pass
        m = re.search(r"\[[\s\S]*\]", raw)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                pass
        return []

    @staticmethod
    def _format_srt_time(sec: float) -> str:
        h = int(sec // 3600)
        mi = int((sec % 3600) // 60)
        s = int(sec % 60)
        ms = int((sec - int(sec)) * 1000)
        return f"{h:02d}:{mi:02d}:{s:02d},{ms:03d}"
