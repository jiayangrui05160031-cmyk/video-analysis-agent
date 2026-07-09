"""Mock LLM 多场景验证: 不依赖真实 key, 验证 pipeline 各种输入都跑通"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.llm.client import LLMClient, LLMConfig
from src.llm.summarizer import Summarizer
from src.models.video import ExtractionResult, TranscriptSegment, VideoMeta


def make_extraction(text_segments, title="测试视频", platform="mock", source="mock"):
    segs = [TranscriptSegment(text=t, start=i * 5.0, duration=5.0) for i, t in enumerate(text_segments)]
    return ExtractionResult(
        meta=VideoMeta(url="x", platform=platform, video_id="x", title=title, duration=len(segs) * 5),
        segments=segs,
        raw_transcript="\n".join(f"[{i*5//60:02d}:{i*5%60:02d}] {s.text}" for i, s in enumerate(segs)),
        language="zh", transcript_source=source,
    )


def make_mock_llm():
    """Return an offline client regardless of the developer's shell environment."""
    return LLMClient(LLMConfig(
        api_key="mock",
        base_url="http://localhost:0",
        model="mock-template",
        provider="mock",
    ))


def test_short_transcript():
    ext = make_extraction(["简短介绍", "三个核心点", "总结"])
    s = Summarizer(llm=make_mock_llm())
    result = s.summarize(ext)
    assert result.overall_summary
    print(f"✓ 短转录: {result.overall_summary[:50]}")


def test_long_transcript_truncation():
    long_text = ["这是一段很长的转录内容, " * 50] * 200
    ext = make_extraction(long_text, title="长视频")
    s = Summarizer(llm=make_mock_llm())
    result = s.summarize(ext)
    assert result.overall_summary
    print(f"✓ 长转录 (200段截断): {result.overall_summary[:50]}")


def test_english_transcript():
    ext = make_extraction([
        "Welcome to this Python tutorial",
        "Today we learn async/await",
        "asyncio is the standard library",
        "Lets write a simple example",
    ], title="English Video", platform="youtube", source="subtitle")
    s = Summarizer(llm=make_mock_llm())
    result = s.summarize(ext)
    assert result.overall_summary
    print(f"✓ 英文转录: {result.overall_summary[:50]}")


def test_ask_by_timestamp():
    ext = make_extraction([
        "第一段:项目背景",
        "第二段:技术选型对比",
        "第三段:核心实现细节",
        "第四段:性能测试结果",
    ])
    s = Summarizer(llm=make_mock_llm())
    answer = s.answer_question(ext, "3分30秒讲了什么?")
    assert answer
    print(f"✓ 追问时间戳: {answer[:60]}")


def test_ask_by_keyword():
    ext = make_extraction([
        "我们讨论了 React 框架",
        "然后讲了 Vue 3 的新特性",
        "Angular 也提到了",
        "最后是 Svelte 的性能优势",
    ])
    s = Summarizer(llm=make_mock_llm())
    answer = s.answer_question(ext, "Vue 是什么?")
    assert answer
    print(f"✓ 追问关键词: {answer[:60]}")


def test_ask_no_match():
    ext = make_extraction(["仅一个无关段"])
    s = Summarizer(llm=make_mock_llm())
    answer = s.answer_question(ext, "完全不相关的内容XYZ123")
    assert answer
    print(f"✓ 追问无匹配: {answer[:60]}")


def test_markdown_various_durations():
    from src.models.video import AnalysisResult, Chapter, KeyPoint
    for dur_label, dur in [("短", 60), ("中", 600), ("长", 7200), ("超长", 36000)]:
        a = AnalysisResult(
            url="x", platform="t", title=f"{dur_label}视频", author="A",
            duration_seconds=dur, overall_summary=f"{dur_label}视频摘要",
            chapters=[Chapter(title="C", start_seconds=0, end_seconds=dur / 2, summary="前半段")],
            key_points=[KeyPoint(text=f"{dur_label}要点", timestamp=dur / 4)],
        )
        md = a.to_markdown()
        assert f"**时长**:" in md
    print("✓ markdown 渲染各种时长正常")


if __name__ == "__main__":
    test_short_transcript()
    test_long_transcript_truncation()
    test_english_transcript()
    test_ask_by_timestamp()
    test_ask_by_keyword()
    test_ask_no_match()
    test_markdown_various_durations()
    print("\n✅ 所有 mock 场景测试通过")
