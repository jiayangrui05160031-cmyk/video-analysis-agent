from __future__ import annotations
import sys
from pathlib import Path
import click
from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown
from src.agent.orchestrator import VideoAnalysisAgent

console = Console()


@click.group()
def main():
    """video-analysis-agent: 自动多平台视频内容分析"""
    pass


@main.command()
@click.argument("url")
@click.option("--no-transcribe", is_flag=True, help="禁用音频转录 fallback")
@click.option("--output", "-o", default=None, help="保存 markdown 到文件")
@click.option("--raw", is_flag=True, help="只输出原始转录, 不调用 LLM")
def analyze(url: str, no_transcribe: bool, output: str | None, raw: bool):
    """分析一个视频链接"""
    console.print(Panel.fit(f"[bold cyan]video-analysis-agent[/]\n{url}", title="开始分析"))
    agent = VideoAnalysisAgent(enable_transcribe=not no_transcribe)
    platform = agent.dispatcher.detect_platform(url)
    if platform:
        console.print(f"[dim]检测到平台: {platform}[/]")
    else:
        console.print(f"[yellow]未识别平台, 尝试通用流程[/]")

    result = agent.analyze(url, summarize=not raw)
    if result.extraction.meta is None:
        console.print(f"[red]{result.error}[/]")
        sys.exit(1)
    if result.error and not result.extraction.has_transcript:
        console.print(f"[red]提取失败: {result.error}[/]")
        sys.exit(1)
    if result.extraction.error and result.extraction.has_transcript:
        console.print(f"[yellow]警告: {result.extraction.error}[/]")

    console.print(f"[green]✓ 转录来源: {result.extraction.transcript_source}[/]")
    console.print(f"[green]✓ 段落数: {len(result.extraction.segments)}[/]")

    if raw or not result.analysis:
        text = result.extraction.raw_transcript
        if output:
            Path(output).write_text(text, encoding="utf-8")
            console.print(f"[green]已保存原始转录: {output}[/]")
        else:
            console.print(text[:3000] + ("\n..." if len(text) > 3000 else ""))
        return

    md = result.analysis.to_markdown()
    if output:
        Path(output).write_text(md, encoding="utf-8")
        console.print(f"[green]✓ 已保存: {output}[/]")
    else:
        console.print(Markdown(md))


@main.command()
@click.argument("url")
def platforms(url: str):
    """检测 URL 属于哪个平台"""
    agent = VideoAnalysisAgent()
    p = agent.dispatcher.detect_platform(url)
    click.echo(p or "未识别")


@main.command()
def doctor():
    """环境诊断: 检查 ffmpeg / yt-dlp / whisper / LLM 配置"""
    import shutil, subprocess, os
    from src.llm.client import load_llm_config

    console.print("[bold]环境诊断[/]\n")
    checks = [
        ("ffmpeg", shutil.which("ffmpeg")),
        ("yt-dlp", shutil.which("yt-dlp")),
        ("OPENAI_API_KEY", "已配置" if os.getenv("OPENAI_API_KEY") else "未配置"),
        ("MINIMAX_API_KEY", "已配置" if os.getenv("MINIMAX_API_KEY") else "未配置"),
    ]
    cfg = load_llm_config()
    checks.append(("LLM provider", cfg.provider))
    for name, val in checks:
        icon = "[green]✓[/]" if val else "[red]✗[/]"
        console.print(f"{icon} {name}: {val}")

    if shutil.which("yt-dlp"):
        r = subprocess.run(["yt-dlp", "--version"], capture_output=True, text=True)
        console.print(f"[dim]  yt-dlp 版本: {r.stdout.strip()}[/]")
    try:
        from faster_whisper import WhisperModel  # noqa
        console.print("[green]✓[/] faster-whisper: 已安装")
    except ImportError:
        console.print("[red]✗[/] faster-whisper: 未安装 (转录功能不可用)")


if __name__ == "__main__":
    main()
