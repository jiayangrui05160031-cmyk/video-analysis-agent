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
@click.option("--format", "-f", default="md", type=click.Choice(["md", "srt", "vtt", "json", "raw"]), help="输出格式")
def analyze(url: str, no_transcribe: bool, output: str | None, raw: bool, format: str):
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

    # --raw 强制 raw, --format 也可指定
    fmt = "raw" if raw else format

    if fmt == "raw":
        text = result.extraction.raw_transcript
        content = text
    elif fmt == "srt":
        content = result.extraction.to_srt()
    elif fmt == "vtt":
        content = result.extraction.to_vtt()
    elif fmt == "json":
        import json as _json
        content = _json.dumps({
            "meta": result.extraction.meta.__dict__,
            "segments": [{"text": s.text, "start": s.start, "duration": s.duration} for s in result.extraction.segments],
            "source": result.extraction.transcript_source,
            "language": result.extraction.language,
        }, ensure_ascii=False, indent=2)
    elif fmt == "md" and result.analysis:
        content = result.analysis.to_markdown()
    else:
        content = result.extraction.raw_transcript

    if output:
        Path(output).write_text(content, encoding="utf-8")
        console.print(f"[green]✓ 已保存 ({fmt}): {output}[/]", markup=False, highlight=False)
    else:
        console.print(content[:5000] + ("\n..." if len(content) > 5000 else ""))
    return

    # fmt=md 已在上方处理, 不应到这里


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


import time
import signal
import sys
from pathlib import Path
import click
from rich.console import Console
from rich.table import Table
from src.agent.orchestrator import VideoAnalysisAgent

console = Console()


@main.command()
@click.argument("feed", type=click.Path(exists=True))
@click.option("--interval", "-n", default=300, help="轮询间隔秒数")
@click.option("--once", is_flag=True, help="只跑一轮就退出")
def watch(feed: str, interval: int, once: bool):
    """订阅 feed 文件, 定期重新分析 URL, 转录变化时输出告警.

    feed 文件格式 (每行一个):
        https://www.bilibili.com/video/BVxxx | 我的关注视频
        https://youtu.be/xxx
    """
    feed_path = Path(feed)
    agent = VideoAnalysisAgent(enable_transcribe=False)
    stop = {"flag": False}

    def _stop(sig, frame):
        console.print("\n[yellow]退出 watch[/]")
        stop["flag"] = True
    signal.signal(signal.SIGINT, _stop)

    last_seen: dict[str, int] = {}

    def _scan_once() -> int:
        if not feed_path.exists():
            console.print(f"[red]feed 文件不存在: {feed_path}[/]")
            return 0
        lines = [l.strip() for l in feed_path.read_text(encoding="utf-8").splitlines()
                 if l.strip() and not l.startswith("#")]
        console.print(f"[dim]扫描 {len(lines)} 个订阅, {time.strftime('%H:%M:%S')}[/]")
        changed = 0
        table = Table(show_header=True, header_style="bold")
        table.add_column("URL")
        table.add_column("标题")
        table.add_column("段落数")
        table.add_column("状态")
        for line in lines:
            parts = [p.strip() for p in line.split("|", 1)]
            url = parts[0]
            try:
                r = agent.analyze(url, summarize=False)
                n = len(r.extraction.segments)
                title = r.extraction.meta.title or r.extraction.meta.video_id
                status = "[green]✓[/]" if r.extraction.has_transcript else f"[red]✗ {r.extraction.error}[/]"
                prev = last_seen.get(url)
                if prev is not None and prev != n:
                    status = f"[yellow]⚡ 变化 {prev}→{n}[/]"
                    changed += 1
                last_seen[url] = n
                table.add_row(url[:50], title[:30], str(n), status)
            except Exception as e:
                table.add_row(url[:50], "?", "?", f"[red]✗ {e}[/]")
        console.print(table)
        if changed:
            console.print(f"[bold yellow]⚡ {changed} 个视频有变化[/]")
        return changed

    changed = _scan_once()
    if once:
        sys.exit(0 if changed == 0 else 2)
    while not stop["flag"]:
        try:
            time.sleep(interval)
            if stop["flag"]:
                break
            _scan_once()
        except Exception as e:
            console.print(f"[red]scan error: {e}[/]")

if __name__ == "__main__":
    main()
