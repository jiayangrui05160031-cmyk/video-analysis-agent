from __future__ import annotations
import os
from dataclasses import dataclass
from typing import Optional


@dataclass
class LLMConfig:
    api_key: str
    base_url: str
    model: str
    provider: str = "custom"


def load_llm_config() -> LLMConfig:
    """从环境变量读 LLM 配置.

    优先级:
      1. OPENAI_* 变量 (推荐, 兼容所有 OpenAI 协议端点)
      2. MINIMAX_* 变量 (向后兼容老配置, 用户默认 MiniMax-M3)
      3. mock 兜底 (无 key 也能跑 pipeline, 只是摘要走模板)

    用户只需在 .env 填 OPENAI_API_KEY + OPENAI_BASE_URL + OPENAI_MODEL 三项,
    可对接: OpenAI / DeepSeek / 通义千问 / MiniMax / 自部署 vLLM / 等任何兼容服务.
    """
    # 优先 OPENAI_*
    if os.getenv("OPENAI_API_KEY"):
        return LLMConfig(
            api_key=os.environ["OPENAI_API_KEY"],
            base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            provider="openai-compatible",
        )
    # fallback: MINIMAX_* (项目历史默认)
    if os.getenv("MINIMAX_API_KEY"):
        return LLMConfig(
            api_key=os.environ["MINIMAX_API_KEY"],
            base_url=os.getenv("MINIMAX_BASE_URL", "https://api.minimaxi.com/v1"),
            model=os.getenv("MINIMAX_MODEL", "MiniMax-M3"),
            provider="minimax",
        )
    # mock 兜底: 没 key 时返回结构化模板摘要
    return LLMConfig(
        api_key="mock", base_url="http://localhost:0", model="mock-template", provider="mock",
    )


class LLMClient:
    def __init__(self, config: Optional[LLMConfig] = None):
        self.config = config or load_llm_config()
        self._client = None
        if self.config.provider != "mock":
            from openai import OpenAI
            self._client = OpenAI(api_key=self.config.api_key, base_url=self.config.base_url)

    def chat(self, system: str, user: str, temperature: float = 0.3, max_tokens: int = 4000) -> str:
        if not self._client:
            return self._mock_chat(system, user)
        r = self._client.chat.completions.create(
            model=self.config.model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        content = r.choices[0].message.content or ""
        return self._strip_thinking(content)

    @staticmethod
    def _strip_thinking(content: str) -> str:
        """剥离 reasoning/thinking 块 (MiniMax-M3 / DeepSeek-R1 等会输出思考过程)

        处理:
        - 思考过程 (DeepSeek/MiniMax reasoning)
        - 任意 tag (re.DOTALL)
        - <!-- ... --> HTML 注释
        - markdown 围栏
        """
        import re
        if not content:
            return content
        # 1) 任意 XML/HTML 标签块 (跨行, 非贪婪) — DeepSeek/MiniMax 风格
        content = re.sub(r"<([a-zA-Z][\w]*)\b[^>]*>[\s\S]*?</\1>", "", content)
        # 2) 自闭合标签
        content = re.sub(r"<[a-zA-Z][\w]*\b[^>]*/>", "", content)
        # 3) HTML 注释
        content = re.sub(r"<!--[\s\S]*?-->", "", content)
        # 4) markdown 围栏
        content = re.sub(r"^\s*```(?:json)?\s*", "", content)
        content = re.sub(r"\s*```\s*$", "", content)
        return content.strip()

    @staticmethod
    def _mock_chat(system: str, user: str) -> str:
        """没 key 时基于转录生成有结构的 fake 摘要, 演示价值更高

        仍返回严格 JSON 可解析, 但内容反映真实输入:
        - 从转录前几句抓 topic
        - 按段落估算 chapters
        - 从句子中提取 keyword 作 key_points
        - 时间戳用真实 segment 时间
        """
        import re, json, hashlib
        is_summary = "summariz" in system.lower() or "summary" in system.lower()

        if not is_summary:
            # 追问回答
            m = re.search(r"问题[::]\s*(.+?)\n", user)
            q = m.group(1).strip() if m else "相关问题"
            return "[mock] 配置 LLM API key 后将基于转录片段回答你的问题「%s」。" % q

        # 摘要任务: 解析 user msg 里的转录
        lines = user.split("\n")
        # 抽 "[MM:SS] 文本" 格式
        segs = []
        title_m = re.search(r"标题[::]\s*(.+?)\n", user)
        author_m = re.search(r"作者[::]\s*(.+?)\n", user)
        title = title_m.group(1).strip() if title_m else "未知"
        author = author_m.group(1).strip() if author_m else ""
        for line in lines:
            m = re.match(r"\[(\d+):(\d+)\]\s*(.+)", line.strip())
            if m:
                segs.append((int(m.group(1)) * 60 + int(m.group(2)), m.group(3).strip()))

        if not segs:
            return json.dumps({
                "overall_summary": "[mock] 无转录内容, 配置 LLM API key 后将输出真实摘要。",
                "topics": ["待配置"], "chapters": [], "key_points": [], "sentiment": "neutral",
            }, ensure_ascii=False)

        # 提取关键词 (中文 2-4 字高频)
        from collections import Counter
        text_all = "".join(s[1] for s in segs)
        words = re.findall(r"[\u4e00-\u9fff]{2,5}", text_all)
        # 过滤常见停用词
        stop = set(["这个", "那个", "我们", "你们", "他们", "可以", "就是", "现在", "因为", "所以",
                    "什么", "怎么", "这样", "那样", "如果", "但是", "然后", "还有", "或者", "应该"])
        keywords = [w for w in words if w not in stop]
        top = [w for w, _ in Counter(keywords).most_common(5)]
        if not top:
            top = ["内容", "主题"]

        # 按段落估算 chapters (每 ~25% 一段)
        total = segs[-1][0] if segs else 60
        n_chap = min(5, max(2, len(segs) // 8))
        chapters = []
        for i in range(n_chap):
            start = int(total * i / n_chap)
            end = int(total * (i + 1) / n_chap)
            chunk = [s for s in segs if start <= s[0] < end]
            chap_summary = " / ".join(s[1][:30] for s in chunk[:2])[:80] or "无内容"
            chap_title = "第%d部分" % (i + 1)
            if top:
                chap_title = " ".join(top[:2]) + " - 第%d段" % (i + 1)
            chapters.append({
                "title": chap_title,
                "start_seconds": float(start),
                "end_seconds": float(end),
                "summary": "[mock] " + chap_summary,
            })

        # 关键要点: 抽每段首句
        key_points = []
        for i, (ts, txt) in enumerate(segs[::max(1, len(segs) // 6)][:5]):
            key_points.append({
                "text": "[mock] " + txt[:60],
                "timestamp": float(ts),
                "importance": (i % 3) + 3,
            })

        # 总体摘要: 头两句 + 关键词
        head = " / ".join(s[1][:40] for s in segs[:2])
        summary = "[mock摘要] %s%s。本视频共 %d 段, 时长 %d 秒, 主题涉及 %s. 配置 LLM API key 后将输出真实 AI 摘要。" % (
            head[:80], "..." if len(head) > 80 else "", len(segs), total, ", ".join(top)
        )

        return json.dumps({
            "overall_summary": summary,
            "topics": top,
            "sentiment": "neutral",
            "chapters": chapters,
            "key_points": key_points,
        }, ensure_ascii=False)
