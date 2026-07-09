"""集成测试 - 需要网络。跑真实视频验证 extractor 端到端"""
import sys
from pathlib import Path as P

sys.path.insert(0, str(P(__file__).parent.parent))

from src.extractors.youtube import YouTubeExtractor
from src.extractors.bilibili import BilibiliExtractor
from src.agent.orchestrator import VideoAnalysisAgent
import pytest

pytestmark = pytest.mark.integration


def test_youtube_real():
    """Rick Astley - Never Gonna Give You Up (公开, 稳定字幕)"""
    ex = YouTubeExtractor()
    r = ex.extract("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert r.has_transcript, f"应该有字幕, error={r.error}"
    assert len(r.segments) > 30, f"段落太少: {len(r.segments)}"
    assert r.meta.duration > 100, f"时长异常: {r.meta.duration}"
    print(f"✓ YouTube Rick Astley: {len(r.segments)} 段, {r.meta.duration}s, "
          f"title={r.meta.title!r}, src={r.transcript_source}")


def test_bilibili_real():
    """B 站 extractor 元数据 (字幕取决于视频是否启用)"""
    ex = BilibiliExtractor()
    r = ex.extract("https://www.bilibili.com/video/BV1GJ411x7h7")
    assert r.meta.title, "应该拿到 title"
    assert r.meta.duration > 0, f"应该拿到 duration, error={r.error}"
    print(f"✓ B站: title={r.meta.title!r}, author={r.meta.author!r}, "
          f"duration={r.meta.duration}s, segments={len(r.segments)} (无字幕时为 0)")


def test_full_pipeline():
    """完整 pipeline: URL → 提取 → 转录 → LLM → markdown"""
    agent = VideoAnalysisAgent(enable_transcribe=False)
    r = agent.analyze("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert r.analysis is not None, f"应该有分析结果, error={r.error}"
    md = r.analysis.to_markdown()
    assert len(md) > 100, f"markdown 太短: {len(md)}"
    print(f"✓ 完整 pipeline: {len(md)} 字符 markdown")
    print("--- 前 200 字 ---")
    print(md[:200])


if __name__ == "__main__":
    print("=== YouTube 真实测试 ===")
    test_youtube_real()
    print("\n=== B站 真实测试 ===")
    test_bilibili_real()
    print("\n=== 完整 Pipeline ===")
    test_full_pipeline()
    print("\n✅ 所有集成测试通过")
