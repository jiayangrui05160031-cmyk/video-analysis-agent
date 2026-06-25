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
    """优先级: OPENAI_API_KEY > MINIMAX_API_KEY > mock 兜底"""
    if os.getenv("OPENAI_API_KEY"):
        return LLMConfig(
            api_key=os.environ["OPENAI_API_KEY"],
            base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            provider="openai",
        )
    if os.getenv("MINIMAX_API_KEY"):
        return LLMConfig(
            api_key=os.environ["MINIMAX_API_KEY"],
            base_url=os.getenv("MINIMAX_BASE_URL", "https://api.minimaxi.com/v1"),
            model=os.getenv("MINIMAX_MODEL", "MiniMax-M3"),
            provider="minimax",
        )
    # mock 兜底: 没有 key 也能跑通, 只是返回结构化模板
    return LLMConfig(
        api_key="mock", base_url="http://localhost:0", model="mock", provider="mock",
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
        return r.choices[0].message.content or ""

    @staticmethod
    def _mock_chat(system: str, user: str) -> str:
        # 没有 key 时的兜底, 仍返回可解析 JSON
        if "video-summary-system" in system or "summariz" in system.lower():
            return (
                "{\n"
                '  "overall_summary": "[mock] 配置 LLM API key 后将输出真实摘要。",\n'
                '  "topics": ["待配置"],\n'
                '  "chapters": [],\n'
                '  "key_points": [],\n'
                '  "sentiment": "neutral"\n'
                "}"
            )
        return "[mock] 配置 LLM API key 后将输出真实回答。"
