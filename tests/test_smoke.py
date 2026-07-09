"""离线 smoke test: 不依赖网络/真实视频, 验证模块可导入 + dispatcher 路由"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.extractors.youtube import YouTubeExtractor
from src.extractors.bilibili import BilibiliExtractor
from src.extractors.douyin import DouyinExtractor
from src.extractors.dispatcher import Dispatcher
from src.transcriber.local_whisper import MockTranscriber
from src.llm.client import LLMClient, LLMConfig
from src.llm.summarizer import Summarizer
from src.models.video import ExtractionResult, TranscriptSegment, VideoMeta, AnalysisResult, Chapter, KeyPoint


def make_mock_llm():
    """Return an offline client regardless of configured API credentials."""
    return LLMClient(LLMConfig(
        api_key="mock",
        base_url="http://localhost:0",
        model="mock-template",
        provider="mock",
    ))


def test_youtube_url_parsing():
    ex = YouTubeExtractor()
    cases = [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/shorts/abc12345678", "abc12345678"),
        ("https://www.youtube.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ]
    for url, expected in cases:
        assert ex.extract_video_id(url) == expected, f"failed: {url}"
    print("✓ youtube URL 解析")


def test_bilibili_url_parsing():
    ex = BilibiliExtractor()
    cases = [
        ("https://www.bilibili.com/video/BV1xx411c7mD", "BV1xx411c7mD"),
        ("https://www.bilibili.com/video/av170001", "av170001"),
        ("https://b23.tv/abc123", None),  # 短链不含 BV/av, 正确返回 None
    ]
    for url, expected in cases:
        assert ex.extract_video_id(url) == expected, f"failed: {url} -> {ex.extract_video_id(url)}"
    print("✓ bilibili URL 解析")


def test_douyin_url_parsing():
    ex = DouyinExtractor()
    cases = [
        ("https://www.douyin.com/video/7123456789012345678", "7123456789012345678"),
    ]
    for url, expected in cases:
        assert ex.extract_video_id(url) == expected
    print("✓ douyin URL 解析")


def test_dispatcher_routing():
    d = Dispatcher(transcriber=MockTranscriber())
    cases = [
        ("https://youtu.be/abc", "youtube"),
        ("https://www.bilibili.com/video/BV1xx", "bilibili"),
        ("https://www.douyin.com/video/7123456789012345678", "douyin"),
    ]
    for url, expected in cases:
        assert d.detect_platform(url) == expected, f"failed: {url}"
    assert d.list_platforms() == ["youtube", "bilibili", "douyin"]
    print("✓ dispatcher 路由")


def test_llm_mock():
    """没 key 时也能跑通 pipeline"""
    llm = make_mock_llm()
    out = llm.chat("video-summary-system", "test transcript", temperature=0.3)
    assert "[mock]" in out or "summary" in out.lower()
    print("✓ LLM mock 兜底")


def test_summarizer_mock():
    """用 mock LLM + 假转录跑通 Summarizer"""
    llm = make_mock_llm()
    summ = Summarizer(llm=llm)
    segments = [
        TranscriptSegment(text="今天讲讲 Python 异步编程", start=0, duration=5),
        TranscriptSegment(text="asyncio 是核心库", start=5, duration=3),
        TranscriptSegment(text="await 关键字用于等待", start=8, duration=4),
    ]
    extraction = ExtractionResult(
        meta=VideoMeta(url="test", platform="mock", video_id="test", title="test", duration=12),
        segments=segments,
        raw_transcript="\n".join(s.text for s in segments),
        language="zh", transcript_source="mock",
    )
    result = summ.summarize(extraction)
    assert result.platform == "mock"
    assert result.overall_summary
    print(f"✓ Summarizer mock: {result.overall_summary[:60]}...")


def test_analysis_markdown():
    a = AnalysisResult(
        url="x", platform="test", title="T", author="A", duration_seconds=120,
        overall_summary="S", topics=["t1"], chapters=[
            Chapter(title="C1", start_seconds=0, end_seconds=60, summary="intro"),
        ], key_points=[KeyPoint(text="p1", timestamp=10)],
    )
    md = a.to_markdown()
    assert "# T" in md
    assert "总体摘要" in md
    assert "[00:10]" in md
    print("✓ AnalysisResult.to_markdown")


def test_answer_question_timestamp():
    llm = make_mock_llm()
    summ = Summarizer(llm=llm)
    segments = [
        TranscriptSegment(text="第一段:介绍背景", start=0, duration=30),
        TranscriptSegment(text="第二段:核心算法推导", start=30, duration=60),
        TranscriptSegment(text="第三段:实验结果", start=90, duration=30),
    ]
    extraction = ExtractionResult(
        meta=VideoMeta(url="t", platform="m", video_id="1", title="t", duration=120),
        segments=segments, raw_transcript="", language="zh", transcript_source="mock",
    )
    answer = summ.answer_question(extraction, "1分30秒讲了什么?")
    assert answer
    print(f"✓ 追问 (时间戳): {answer[:80]}")


if __name__ == "__main__":
    test_youtube_url_parsing()
    test_bilibili_url_parsing()
    test_douyin_url_parsing()
    test_dispatcher_routing()
    test_llm_mock()
    test_summarizer_mock()
    test_analysis_markdown()
    test_answer_question_timestamp()
    print("\n✅ 所有 smoke test 通过")
