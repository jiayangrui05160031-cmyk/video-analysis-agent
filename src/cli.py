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
@click.option("--asr", default="auto", type=click.Choice(["auto", "local", "openai-api", "mock"]), help="ASR 提供方")
@click.option("--keyframes", "-k", default=0, help="关键帧数量 (0=不抽, 推荐 4-6)")
def analyze(url: str, no_transcribe: bool, output: str | None, raw: bool, format: str, asr: str, keyframes: int):
    """分析一个视频链接"""
    console.print(Panel.fit(f"[bold cyan]video-analysis-agent[/]\n{url}", title="开始分析"))
    agent = VideoAnalysisAgent(enable_transcribe=not no_transcribe, asr=asr)
    platform = agent.dispatcher.detect_platform(url)
    if platform:
        console.print(f"[dim]检测到平台: {platform}[/]")
    else:
        console.print(f"[yellow]未识别平台, 尝试通用流程[/]")

    result = agent.analyze(url, summarize=not raw, keyframes=keyframes)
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


def _probe(name: str, cmd: list[str], timeout: int = 10) -> tuple[str, str]:
    """真实跑命令探测 (从 Agent-Reach probe_command 学). 返回 (status, message)"""
    import shutil
    import subprocess as _sp
    path = shutil.which(cmd[0])
    if not path:
        return "missing", f"{cmd[0]} 未安装"
    try:
        r = _sp.run(cmd, capture_output=True, text=True, timeout=timeout)
        if r.returncode == 0:
            return "ok", (r.stdout or "").strip()[:60]
        return "broken", (r.stderr or r.stdout or "").strip()[:60]
    except _sp.TimeoutExpired:
        return "timeout", f"{cmd[0]} {timeout}s 超时"
    except Exception as e:
        return "error", f"{type(e).__name__}: {e}"


@main.command()
def doctor():
    """环境诊断: 真实跑命令探测 (Agent-Reach probe 风格)"""
    from src.llm.client import load_llm_config

    console.print("[bold]环境诊断[/] (probe_command 风格)\n")

    # 真实跑命令
    probes = [
        ("ffmpeg", ["ffmpeg", "-version"]),
        ("ffprobe", ["ffprobe", "-version"]),
        ("yt-dlp", ["yt-dlp", "--version"]),
    ]
    for name, cmd in probes:
        status, msg = _probe(name, cmd)
        icon = {"ok": "[green]✓[/]", "missing": "[red]✗ missing[/]",
                "broken": "[red]✗ broken[/]", "timeout": "[yellow]⚠ timeout[/]",
                "error": "[red]✗ error[/]"}.get(status, "[red]?[/]")
        console.print(f"{icon} {name}: {msg}")

    cfg = load_llm_config()
    cfg_status = "已配置" if cfg.api_key != "mock" else "[yellow]未配置 (走 mock)[/]"
    console.print(f"  LLM provider: {cfg.provider} ({cfg_status})")
    if cfg.api_key != "mock":
        console.print(f"    base_url: {cfg.base_url}")
        console.print(f"    model: {cfg.model}")

    # faster-whisper 检查
    try:
        from faster_whisper import WhisperModel  # noqa
        console.print("[green]✓[/] faster-whisper: 已安装")
    except ImportError:
        console.print("[red]✗[/] faster-whisper: 未安装 (本地转录不可用, 可改 OpenAI Whisper API)")

    # 网络探测 (YouTube/B站 可达性)
    import httpx
    try:
        r = httpx.get("https://www.youtube.com", timeout=5, follow_redirects=True)
        console.print(f"[green]✓[/] YouTube 可达: {r.status_code}")
    except Exception as e:
        console.print(f"[red]✗[/] YouTube 不可达: {type(e).__name__}")
    try:
        r = httpx.get("https://api.bilibili.com/x/web-interface/view?bvid=BV1GJ411x7h7",
                      timeout=5, headers={"User-Agent": "Mozilla/5.0"})
        console.print(f"[green]✓[/] B站 API 可达: {r.status_code}")
    except Exception as e:
        console.print(f"[red]✗[/] B站 API 不可达: {type(e).__name__}")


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
