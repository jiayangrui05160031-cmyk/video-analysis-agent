from __future__ import annotations
from dotenv import load_dotenv
load_dotenv()
from dotenv import load_dotenv
load_dotenv()
"""video-analysis-agent CLI - click 命令入口"""
import sys
import re
from pathlib import Path
import click
from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown
from src.agent.orchestrator import VideoAnalysisAgent
from src.storage import Storage

console = Console()


@click.group()
def main():
    """video-analysis-agent: 自动多平台视频内容分析"""
    pass


@main.command()
@click.argument("url")
@click.option("--no-transcribe", is_flag=True, help="禁用音频转录 fallback")
@click.option("--output", "-o", default=None, help="保存到文件")
@click.option("--raw", is_flag=True, help="只输出原始转录, 不调用 LLM")
@click.option("--format", "-f", default="md", type=click.Choice(["md", "srt", "vtt", "json", "raw"]), help="输出格式")
@click.option("--asr", default="auto", type=click.Choice(["auto", "local", "openai-api", "mock"]), help="ASR 提供方")
@click.option("--keyframes", "-k", default=0, help="关键帧数量 (0=不抽, 推荐 4-6)")
@click.option("--translate-to", default=None, help="翻译字幕到目标语言 (en/zh/ja/...), 需 LLM key")
@click.option("--bilingual/--no-bilingual", default=False, help="双语字幕 (原文 + 翻译)")
@click.option("--no-cache", is_flag=True, help="禁用缓存")
def analyze(url: str, no_transcribe: bool, output: str | None, raw: bool, format: str, asr: str, keyframes: int, translate_to: str | None, bilingual: bool, no_cache: bool):
    """分析一个视频链接"""
    console.print(Panel.fit(f"[bold cyan]video-analysis-agent[/]\n{url}", title="开始分析"))
    agent = VideoAnalysisAgent(enable_transcribe=not no_transcribe, asr=asr)
    storage = Storage() if not no_cache else None

    # 缓存命中检查
    if storage:
        cached = storage.get_cached(url)
        if cached:
            console.print("[dim]缓存命中,跳过分析[/]")
            if format in ("srt", "vtt"):
                content_out = cached.get("transcript_" + format, "")
            elif format == "json":
                import json as _json
                content_out = _json.dumps(cached, ensure_ascii=False, indent=2)
            elif format == "md":
                content_out = cached.get("markdown", "")
            else:
                content_out = cached.get("raw_transcript", "")
            if output:
                Path(output).write_text(content_out, encoding="utf-8")
                console.print(f"[green]OK 缓存 ({fmt}): {output}[/]", markup=False)
            else:
                console.print(content_out[:5000])
            return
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

    console.print(f"[green]OK 转录来源: {result.extraction.transcript_source}[/]")
    console.print(f"[green]OK 段落数: {len(result.extraction.segments)}[/]")

    fmt = "raw" if raw else format
    if fmt == "raw":
        content_out = result.extraction.raw_transcript
    elif fmt == "srt":
        content_out = result.extraction.to_srt()
    elif fmt == "vtt":
        content_out = result.extraction.to_vtt()
    elif fmt == "json":
        import json as _json
        content_out = _json.dumps({
            "meta": result.extraction.meta.__dict__,
            "segments": [{"text": s.text, "start": s.start, "duration": s.duration} for s in result.extraction.segments],
            "source": result.extraction.transcript_source,
            "language": result.extraction.language,
        }, ensure_ascii=False, indent=2)
    elif fmt == "md" and result.analysis:
        content_out = result.analysis.to_markdown()
    else:
        content_out = result.extraction.raw_transcript

    # 翻译
    if translate_to:
        from src.llm.translator import Translator
        translator = Translator(target_lang=translate_to)
        if fmt == "srt":
            content_out = translator.translate_to_srt(result.extraction.segments, translate_to, bilingual=bilingual)
        elif fmt == "vtt":
            content_out = translator.translate_to_srt(result.extraction.segments, translate_to, bilingual=bilingual).replace(",", ".")
        else:
            results = translator.translate_segments(result.extraction.segments, translate_to)
            if bilingual:
                content_out = "\n\n".join(f"[{r['index']:03d}]\n{r['original']}\n{r['translated']}" for r in results)
            else:
                content_out = "\n".join(f"[{r['index']:03d}] {r['translated']}" for r in results)
        bilingual_tag = " (双语)" if bilingual else ""; console.print(f"[green]OK 翻译到 {translate_to}{bilingual_tag}[/]", markup=False)

    if output:
        Path(output).write_text(content_out, encoding="utf-8")
        console.print(f"[green]OK 已保存 ({fmt}): {output}[/]", markup=False, highlight=False)
    else:
        console.print(content_out[:5000] + ("..." if len(content_out) > 5000 else ""))

    # 写缓存 + history
    if storage:
        try:
            storage.set_cached(url, {
                "meta": result.extraction.meta.__dict__,
                "platform": result.extraction.meta.platform,
                "title": result.extraction.meta.title,
                "markdown": result.analysis.to_markdown() if result.analysis else "",
                "raw_transcript": result.extraction.raw_transcript,
                "transcript_srt": result.extraction.to_srt(),
                "transcript_vtt": result.extraction.to_vtt(),
            })
            if result.analysis:
                storage.save_history(url, result.analysis.to_markdown(), result.analysis.overall_summary)
        except Exception as e:
            console.print(f"[dim]缓存写入失败: {e}[/]")


@main.command()
@click.argument("url")
def platforms(url: str):
    """检测 URL 属于哪个平台"""
    agent = VideoAnalysisAgent()
    p = agent.dispatcher.detect_platform(url)
    click.echo(p or "未识别")


def _probe(name: str, cmd: list[str], timeout: int = 10) -> tuple[str, str]:
    """真实跑命令探测 (从 Agent-Reach probe_command 学)"""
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
    """环境诊断: 真实跑命令探测"""
    from src.llm.client import load_llm_config
    console.print("[bold]环境诊断[/] (probe_command 风格)\n")
    probes = [("ffmpeg", ["ffmpeg", "-version"]), ("ffprobe", ["ffprobe", "-version"]), ("yt-dlp", ["yt-dlp", "--version"])]
    for name, cmd in probes:
        status, msg = _probe(name, cmd)
        icon = {"ok": "[green]OK[/]", "missing": "[red]missing[/]", "broken": "[red]broken[/]",
                "timeout": "[yellow]timeout[/]", "error": "[red]error[/]"}.get(status, "?")
        console.print(f"{icon} {name}: {msg}")
    cfg = load_llm_config()
    cfg_status = "已配置" if cfg.api_key != "mock" else "[yellow]未配置 (走 mock)[/]"
    console.print(f"  LLM provider: {cfg.provider} ({cfg_status})")
    if cfg.api_key != "mock":
        console.print(f"    base_url: {cfg.base_url}")
        console.print(f"    model: {cfg.model}")
    try:
        from faster_whisper import WhisperModel  # noqa
        console.print("[green]OK[/] faster-whisper: 已安装")
    except ImportError:
        console.print("[red]missing[/] faster-whisper: 未安装")
    import httpx
    try:
        r = httpx.get("https://www.youtube.com", timeout=5, follow_redirects=True)
        console.print(f"[green]OK[/] YouTube 可达: {r.status_code}")
    except Exception as e:
        console.print(f"[red]missing[/] YouTube 不可达: {type(e).__name__}")
    try:
        r = httpx.get("https://api.bilibili.com/x/web-interface/view?bvid=BV1GJ411x7h7", timeout=5, headers={"User-Agent": "Mozilla/5.0"})
        console.print(f"[green]OK[/] B站 API 可达: {r.status_code}")
    except Exception as e:
        console.print(f"[red]missing[/] B站 API 不可达: {type(e).__name__}")


@main.command()
@click.argument("feed", type=click.Path(exists=True))
@click.option("--interval", "-n", default=300, help="轮询间隔秒数")
@click.option("--once", is_flag=True, help="只跑一轮就退出")
def watch(feed: str, interval: int, once: bool):
    """订阅 feed 文件, 定期重新分析 URL, 转录变化时输出告警"""
    import time, signal
    from rich.table import Table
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
        lines = [l.strip() for l in feed_path.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
        console.print(f"[dim]扫描 {len(lines)} 个订阅, {time.strftime('%H:%M:%S')}[/]")
        changed = 0
        table = Table(show_header=True, header_style="bold")
        table.add_column("URL"); table.add_column("标题"); table.add_column("段落数"); table.add_column("状态")
        for line in lines:
            parts = [p.strip() for p in line.split("|", 1)]
            url = parts[0]
            try:
                r = agent.analyze(url, summarize=False)
                n = len(r.extraction.segments)
                title = r.extraction.meta.title or r.extraction.meta.video_id
                status = "[green]OK[/]" if r.extraction.has_transcript else f"[red]{r.extraction.error}[/]"
                prev = last_seen.get(url)
                if prev is not None and prev != n:
                    status = f"[yellow]变化 {prev}->{n}[/]"
                    changed += 1
                last_seen[url] = n
                table.add_row(url[:50], title[:30], str(n), status)
            except Exception as e:
                table.add_row(url[:50], "?", "?", f"[red]{e}[/]")
        console.print(table)
        if changed:
            console.print(f"[bold yellow]{changed} 个视频有变化[/]")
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


@main.command()
@click.argument("batch_file", type=click.Path(exists=True))
@click.option("--format", "-f", default="md", type=click.Choice(["md", "srt", "vtt", "json", "raw"]), help="输出格式")
@click.option("--output-dir", "-o", default="data/batch", help="输出目录")
@click.option("--asr", default="auto", type=click.Choice(["auto", "local", "openai-api", "mock"]), help="ASR")
@click.option("--continue-on-error/--stop-on-error", default=True, help="遇错继续 or 终止")
def batch(batch_file: str, format: str, output_dir: str, asr: str, continue_on_error: bool):
    """从文件批量分析 URL (每行一个 URL, # 开头是注释)"""
    import json as _json
    file_path = Path(batch_file)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = [l.strip() for l in file_path.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
    console.print(Panel.fit(f"[bold cyan]批量分析 {len(lines)} 个 URL[/]", title="batch"))
    agent = VideoAnalysisAgent(enable_transcribe=(asr != "mock"), asr=asr)
    results = []

    def _process(url: str) -> tuple[str, str]:
        try:
            r = agent.analyze(url, summarize=(format == "md"))
            if not r.extraction.meta:
                return (url, f"FAILED: {r.error}")
            if format == "md" and r.analysis:
                content = r.analysis.to_markdown()
            elif format == "srt":
                content = r.extraction.to_srt()
            elif format == "vtt":
                content = r.extraction.to_vtt()
            elif format == "json":
                content = _json.dumps({
                    "meta": r.extraction.meta.__dict__,
                    "segments": [{"text": s.text, "start": s.start} for s in r.extraction.segments],
                    "analysis": r.analysis.model_dump() if r.analysis else None,
                }, ensure_ascii=False, indent=2)
            else:
                content = r.extraction.raw_transcript
            safe_id = re.sub(r'[\\/:*?"<>|]', "_", r.extraction.meta.video_id)[:60]
            out_file = out_dir / f"{r.extraction.meta.platform}_{safe_id}.{format}"
            out_file.write_text(content, encoding="utf-8")
            return (url, f"OK [{len(r.extraction.segments)} 段] -> {out_file.name}")
        except Exception as e:
            return (url, f"ERROR: {type(e).__name__}: {e}")

    for i, url in enumerate(lines, 1):
        console.print(f"[dim][{i}/{len(lines)}][/] {url}")
        status, msg = _process(url)
        results.append((url, msg))
        icon = "[green]OK[/]" if msg.startswith("OK") else "[red]FAIL[/]"
        console.print(f"  {icon} {msg}")
        if not msg.startswith("OK") and not msg.startswith("FAILED") and not continue_on_error:
            break

    ok = sum(1 for _, m in results if m.startswith("OK"))
    fail = len(results) - ok
    console.print(f"\n[bold]汇总[/]: {ok} 成功 / {fail} 失败 / 总 {len(lines)}")
    console.print(f"[dim]输出目录: {out_dir}[/]")


if __name__ == "__main__":
    main()
