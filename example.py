"\"\"\"video-analysis-agent 多场景示例 - 复制粘贴即可运行"\"\"\"
from pathlib import Path
from src.agent.orchestrator import VideoAnalysisAgent


def example_basic():
    """基础: 分析一个 YouTube 视频"""
    print("=== example 1: YouTube 基础 ===")
    agent = VideoAnalysisAgent(enable_transcribe=False)
    result = agent.analyze("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    if result.analysis:
        print(result.analysis.to_markdown()[:300])


def example_bilibili():
    """B 站视频 (有字幕才能拿完整分析)"""
    print("\n=== example 2: B站 ===")
    agent = VideoAnalysisAgent(enable_transcribe=True)
    result = agent.analyze("https://www.bilibili.com/video/BV1xx411c7mD")
    if result.extraction.meta:
        print(f"title: {result.extraction.meta.title}")
        print(f"author: {result.extraction.meta.author}")
        print(f"segments: {len(result.extraction.segments)}")


def example_ask_followup():
    """追问: 时间戳/关键词检索"""
    print("\n=== example 3: 追问 ===")
    agent = VideoAnalysisAgent(enable_transcribe=False)
    answer = agent.ask(
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "1分30秒讲了什么?"
    )
    print(answer)


def example_batch():
    """批量: 多个 URL 一并处理"""
    print("\n=== example 4: 批量 ===")
    urls = [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://www.bilibili.com/video/BV1GJ411x7h7",
    ]
    agent = VideoAnalysisAgent(enable_transcribe=False)
    for url in urls:
        result = agent.analyze(url, summarize=False)
        if result.extraction.meta:
            print(f"  {result.extraction.meta.platform:8s} | {result.extraction.meta.title[:30]:30s} | "
                  f"{len(result.extraction.segments)} 段 | {result.extraction.transcript_source}")


def example_save_md():
    """保存 markdown 报告到文件"""
    print("\n=== example 5: 保存 ===")
    agent = VideoAnalysisAgent(enable_transcribe=False)
    result = agent.analyze("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    if result.analysis:
        out = Path("data/example_report.md")
        out.parent.mkdir(exist_ok=True)
        out.write_text(result.analysis.to_markdown(), encoding="utf-8")
        print(f"saved {out} ({out.stat().st_size} bytes)")


def example_local_file():
    """本地视频文件直接转录 (mp4/mp3/wav)"""
    print("\n=== example 6: 本地文件 ===")
    from src.transcriber.local_whisper import LocalWhisperTranscriber
    tr = LocalWhisperTranscriber(model_size="tiny")
    sample = "data/cache/bbb_30s.wav"
    if Path(sample).exists():
        segs = tr.transcribe(sample, "bbb")
        print(f"  本地 wav 转录: {len(segs)} 段")
        for s in segs[:3]:
            print(f"    [{s.start:.1f}s] {s.text}")


if __name__ == "__main__":
    example_basic()
    example_bilibili()
    example_ask_followup()
    example_batch()
    example_save_md()
    example_local_file()
