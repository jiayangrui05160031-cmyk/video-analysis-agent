"""video-analysis-agent CLI - click 命令入口"""
from __future__ import annotations
import sys
import re
import json as _json
from pathlib import Path
import click
from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown
from rich.progress import Progress, SpinnerColumn, BarColumn, TextColumn, TimeElapsedColumn
from dotenv import load_dotenv
load_dotenv()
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
@click.option("--rule-chapters", is_flag=True, help="用规则检测章节 (不依赖 LLM, 快)")
def analyze(url: str, no_transcribe: bool, output: str | None, raw: bool, format: str, asr: str, keyframes: int, translate_to: str | None, bilingual: bool, no_cache: bool, rule_chapters: bool):
    """分析一个视频链接"""
    console.print(Panel.fit(f"[bold cyan]video-analysis-agent[/]\n{url}", title="开始分析"))
    agent = VideoAnalysisAgent(enable_transcribe=not no_transcribe, asr=asr)
    storage = Storage() if not no_cache else None
    if storage:
        cached = storage.get_cached(url)
        if cached:
            console.print("[dim]缓存命中,跳过分析[/]")
            fmt = "raw" if raw else format
            if fmt == "raw":
                content_out = cached.get("raw_transcript", "")
            elif fmt in ("srt", "vtt"):
                content_out = cached.get("transcript_" + fmt, "")
            elif fmt == "json":
                content_out = _json.dumps(cached, ensure_ascii=False, indent=2)
            else:
                content_out = cached.get("markdown", "")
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
    result = agent.analyze(url, summarize=not raw, keyframes=keyframes, use_rule_chapters=rule_chapters)
    if result.extraction.meta is None:
        console.print(f"[red]{result.error}[/]"); sys.exit(1)
    if result.error and not result.extraction.has_transcript:
        console.print(f"[red]提取失败: {result.error}[/]"); sys.exit(1)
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
        bilingual_tag = " (双语)" if bilingual else ""
        console.print(f"[green]OK 翻译到 {translate_to}{bilingual_tag}[/]", markup=False)
    if output:
        Path(output).write_text(content_out, encoding="utf-8")
        console.print(f"[green]OK 已保存 ({fmt}): {output}[/]", markup=False, highlight=False)
    else:
        console.print(content_out[:5000] + ("..." if len(content_out) > 5000 else ""))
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


def _probe(name: str, cmd: list, timeout: int = 10) -> tuple:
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
        icon = {"ok": "[green]OK[/]", "missing": "[red]missing[/]", "broken": "[red]broken[/]", "timeout": "[yellow]timeout[/]", "error": "[red]error[/]"}.get(status, "?")
        console.print(f"{icon} {name}: {msg}")
    cfg = load_llm_config()
    cfg_status = "已配置" if cfg.api_key != "mock" else "[yellow]未配置 (走 mock)[/]"
    console.print(f"  LLM provider: {cfg.provider} ({cfg_status})")
    if cfg.api_key != "mock":
        console.print(f"    base_url: {cfg.base_url}")
        console.print(f"    model: {cfg.model}")
    try:
        from faster_whisper import WhisperModel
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
    import time
    import signal
    from rich.table import Table
    feed_path = Path(feed)
    agent = VideoAnalysisAgent(enable_transcribe=False)
    stop = {"flag": False}

    def _stop(sig, frame):
        console.print("\n[yellow]退出 watch[/]")
        stop["flag"] = True
    signal.signal(signal.SIGINT, _stop)
    last_seen = {}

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
            if stop["flag"]: break
            _scan_once()
        except Exception as e:
            console.print(f"[red]scan error: {e}[/]")


@main.command()
@click.argument("batch_file", type=click.Path(exists=True))
@click.option("--format", "-f", default="md", type=click.Choice(["md", "srt", "vtt", "json", "raw"]), help="输出格式")
@click.option("--output-dir", "-o", default="data/batch", help="输出目录")
@click.option("--asr", default="auto", type=click.Choice(["auto", "local", "openai-api", "mock"]), help="ASR")
@click.option("--continue-on-error/--stop-on-error", default=True, help="遇错继续 or 终止")
@click.option("--concurrency", "-j", default=3, help="并发数 (1-5, 避免触发平台风控)")
def batch(batch_file: str, format: str, output_dir: str, asr: str, continue_on_error: bool, concurrency: int):
    """从文件批量分析 URL (每行一个 URL, # 开头是注释)"""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    file_path = Path(batch_file)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = [l.strip() for l in file_path.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
    console.print(Panel.fit(f"[bold cyan]批量分析 {len(lines)} 个 URL[/] (并发 {concurrency})", title="batch"))
    agent = VideoAnalysisAgent(enable_transcribe=(asr != "mock"), asr=asr)
    results = []

    def _process(url: str):
        try:
            r = agent.analyze(url, summarize=(format == "md"))
            if not r.extraction.meta:
                return url, f"FAILED: {r.error}"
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
            safe_id = re.sub(r"[\\/:*?\"<>|]", "_", r.extraction.meta.video_id)[:60]
            out_file = out_dir / f"{r.extraction.meta.platform}_{safe_id}.{format}"
            out_file.write_text(content, encoding="utf-8")
            return url, f"OK [{len(r.extraction.segments)} 段] -> {out_file.name}"
        except Exception as e:
            return url, f"ERROR: {type(e).__name__}: {e}"

    concurrency = max(1, min(concurrency, 5))
    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"),
                  BarColumn(), TextColumn("{task.completed}/{task.total}"),
                  TimeElapsedColumn(), console=console) as progress:
        task = progress.add_task("批量分析中", total=len(lines))
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            futures = {pool.submit(_process, url): url for url in lines}
            for fut in as_completed(futures):
                url = futures[fut]
                _, msg = fut.result()
                results.append((url, msg))
                progress.update(task, advance=1)
                if not msg.startswith("OK") and not continue_on_error:
                    pool.shutdown(wait=False, cancel_futures=True)
                    break
    ok = sum(1 for _, m in results if m.startswith("OK"))
    fail = len(results) - ok
    console.print(f"\n[bold]汇总[/]: {ok} 成功 / {fail} 失败 / 总 {len(lines)}")
    console.print(f"[dim]输出目录: {out_dir}[/]")


def _parse_md_back_to_results(text: str) -> list:
    """简易反向解析 md → AnalysisResult"""
    from src.models.video import AnalysisResult
    r = AnalysisResult(
        url="", platform="", title="", author="", duration_seconds=0,
        overall_summary="", transcript_source="cached"
    )
    m = re.search(r"^# (.+)$", text, re.M)
    if m: r.title = m.group(1).strip()
    m = re.search(r"\*\*平台\*\*:\s*(\S+)", text)
    if m: r.platform = m.group(1).strip()
    m = re.search(r"\*\*作者\*\*:\s*(.+?)(?:\s*\||\s*\n)", text)
    if m: r.author = m.group(1).strip()
    m = re.search(r"\*\*时长\*\*:\s*([\d:hms]+)", text)
    if m:
        parts = m.group(1).split(":")
        try:
            nums = [int(p) for p in parts]
            r.duration_seconds = nums[-1] if len(nums) == 1 else (nums[-2] * 60 + nums[-1]) if len(nums) == 2 else (nums[-3] * 3600 + nums[-2] * 60 + nums[-1])
        except Exception: pass
    m = re.search(r"\*\*链接\*\*:\s*(.+)", text)
    if m: r.url = m.group(1).strip()
    m = re.search(r"## 总体摘要\s*\n(.+?)(?:\n## |\Z)", text, re.DOTALL)
    if m: r.overall_summary = m.group(1).strip()
    m = re.search(r"主题标签\]\*:\s*(.+?)(?:\n|$)", text)
    if m: r.topics = [t.strip().lstrip("#") for t in m.group(1).split(",") if t.strip()]
    return [r]


@main.command()
@click.argument("inputs", nargs=-1, required=True)
@click.option("--output", "-o", default="data/aggregate/summary.md", help="综述输出路径")
@click.option("--asr", default="auto", type=click.Choice(["auto", "local", "openai-api", "mock"]), help="ASR")
@click.option("--concurrency", "-j", default=3, help="并发数 (1-5)")
@click.option("--title", default=None, help="综述标题")
def aggregate(inputs, output, asr, concurrency, title):
    """跨视频聚合: 输入多个 URL/或 .md 文件, 生成综述 markdown"""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from src.aggregator import Aggregator
    urls = [x for x in inputs if x.startswith("http")]
    md_files = [x for x in inputs if x.endswith(".md")]
    console.print(Panel.fit(f"[bold cyan]跨视频聚合[/]\nURLs: {len(urls)} | 已有 md: {len(md_files)}", title="aggregate"))
    results = []
    for f in md_files:
        try:
            results.extend(_parse_md_back_to_results(Path(f).read_text(encoding="utf-8")))
            console.print(f"[green]OK 加载[/] {f}")
        except Exception as e:
            console.print(f"[red]加载失败 {f}: {e}[/]")
    if urls:
        agent = VideoAnalysisAgent(enable_transcribe=(asr != "mock"), asr=asr)
        def _analyze(url):
            r = agent.analyze(url, summarize=True)
            return url, r
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"),
                      BarColumn(), TextColumn("{task.completed}/{task.total}"),
                      TimeElapsedColumn(), console=console) as progress:
            task = progress.add_task("分析 URL", total=len(urls))
            with ThreadPoolExecutor(max_workers=max(1, min(concurrency, 5))) as pool:
                futures = {pool.submit(_analyze, url): url for url in urls}
                for fut in as_completed(futures):
                    url, r = fut.result()
                    if r.analysis:
                        results.append(r.analysis)
                        console.print(f"[green]OK[/] {url}")
                    else:
                        console.print(f"[red]FAIL[/] {url}: {r.error}")
                    progress.update(task, advance=1)
    if not results:
        console.print("[red]没有可用结果[/]"); sys.exit(1)
    console.print(f"[dim]LLM 聚合 {len(results)} 个视频...[/]")
    agg = Aggregator()
    data = agg.aggregate(results)
    if title:
        data["title"] = title
    md = agg.to_markdown(data)
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    console.print(f"[green]OK 综述已保存: {output}[/] ({len(md)} chars)")
    console.print(f"[dim]视频数: {len(results)} | 章节: {sum(len(r.chapters) for r in results)} | 要点: {sum(len(r.key_points) for r in results)}[/]")


@main.command()
@click.argument("keyword")
@click.option("--top-k", "-k", default=5, help="返回 top K 视频")
@click.option("--platforms", "-p", default="youtube,bilibili", help="平台列表 (逗号分隔)")
@click.option("--output", "-o", default=None, help="保存 URL 列表到文件 (一行一个)")
@click.option("--json", "as_json", is_flag=True, help="输出 JSON 格式")
def discover(keyword, top_k, platforms, output, as_json):
    """关键词自动发现相关视频 (按 view_count + 字幕评分排序)

    用法:
      video-agent discover "李永乐 物理"
      video-agent discover "Transformer 论文" --top-k 10 -o urls.txt
    """
    from src.extractors.discover import Discoverer
    from rich.table import Table
    d = Discoverer()
    plats = [p.strip() for p in platforms.split(",")]
    candidates = d.search(keyword, top_k=top_k, platforms=plats)
    if not candidates:
        console.print(f"[red]没找到相关视频 (关键词: {keyword})[/]")
        sys.exit(1)
    if as_json:
        console.print(d.to_json(candidates))
    else:
        table = Table(title=f"关键词: {keyword} (top {len(candidates)})", show_header=True)
        table.add_column("#"); table.add_column("平台"); table.add_column("标题")
        table.add_column("作者"); table.add_column("时长"); table.add_column("播放")
        table.add_column("字幕"); table.add_column("评分")
        for i, c in enumerate(candidates, 1):
            m, s = divmod(int(c.duration or 0), 60)
            table.add_row(str(i), c.platform, c.title[:40], c.author[:15],
                          f"{m}:{s:02d}" if m < 60 else f"{m // 60}:{m % 60:02d}:{s:02d}",
                          f"{c.view_count // 1000}k" if c.view_count >= 1000 else str(c.view_count),
                          "[green]有[/]" if c.has_subtitles else "[dim]无[/]",
                          f"{c.score:.0f}")
        console.print(table)
    if output:
        Path(output).write_text("\n".join(c.url for c in candidates), encoding="utf-8")
        console.print(f"[green]OK URL 列表已保存: {output}[/] ({len(candidates)} 条)")





@main.command()
@click.argument("keyword")
@click.option("--top-k", default=5, help="发现 top K 视频")
@click.option("--title", default=None, help="综述标题 (默认 '关键词综述')")
@click.option("--output", "-o", default="data/e2e", help="输出目录")
@click.option("--concurrency", "-j", default=3, help="并发数")
@click.option("--asr", default="auto", type=click.Choice(["auto", "local", "openai-api", "mock"]), help="ASR")
def e2e(keyword, top_k, title, output, concurrency, asr):
    """一条龙: discover → batch → aggregate, 输出综述 markdown

    用法:
      video-agent e2e "李永乐 物理" --top-k 5
      video-agent e2e "Transformer 论文" --top-k 10 --title "Transformer 综述"
    """
    from src.extractors.discover import Discoverer
    from src.aggregator import Aggregator
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)

    # 1. 发现
    console.print(f"[bold cyan][1/3][/] 发现: {keyword}")
    d = Discoverer()
    candidates = d.search(keyword, top_k=top_k, platforms=["youtube", "bilibili"])
    if not candidates:
        console.print(f"[red]没找到视频[/]"); sys.exit(1)
    urls = [c.url for c in candidates]
    (out / "urls.txt").write_text("\n".join(urls), encoding="utf-8")
    console.print(f"[green]OK[/] 发现 {len(urls)} 个视频 → {out / 'urls.txt'}")

    # 2. 并发 batch
    console.print(f"[bold cyan][2/3][/] 并发分析 (并发 {concurrency})")
    md_dir = out / "md"
    md_dir.mkdir(exist_ok=True)
    agent = VideoAnalysisAgent(enable_transcribe=(asr != "mock"), asr=asr)

    def _analyze(url):
        try:
            r = agent.analyze(url, summarize=True)
            if r.analysis:
                safe = re.sub(r"[\\/:*?\"<>|]", "_", r.extraction.meta.video_id)[:60]
                (md_dir / f"{r.extraction.meta.platform}_{safe}.md").write_text(
                    r.analysis.to_markdown(), encoding="utf-8")
                return True
        except Exception as e:
            console.print(f"[red]FAIL[/] {url}: {e}")
        return False

    from concurrent.futures import ThreadPoolExecutor, as_completed
    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"),
                  BarColumn(), TextColumn("{task.completed}/{task.total}"),
                  TimeElapsedColumn(), console=console) as progress:
        task = progress.add_task("分析中", total=len(urls))
        with ThreadPoolExecutor(max_workers=max(1, min(concurrency, 5))) as pool:
            futures = {pool.submit(_analyze, u): u for u in urls}
            for fut in as_completed(futures):
                fut.result()
                progress.update(task, advance=1)

    # 3. aggregate
    console.print(f"[bold cyan][3/3][/] 聚合综述")
    md_files = sorted(md_dir.glob("*.md"))
    if not md_files:
        console.print(f"[red]没成功分析的 .md, 跳过聚合[/]"); sys.exit(1)
    results = []
    for f in md_files:
        results.extend(_parse_md_back_to_results(f.read_text(encoding="utf-8")))
    agg = Aggregator()
    data = agg.aggregate(results)
    if title:
        data["title"] = title
    else:
        data["title"] = f"{keyword} 综述 ({len(results)} 视频)"
    md = agg.to_markdown(data)
    summary_path = out / "summary.md"
    summary_path.write_text(md, encoding="utf-8")
    console.print(f"[green]OK 综述已保存: {summary_path}[/] ({len(md)} chars, {len(results)} 视频)")
    console.print(f"[bold]完成![/] 整个流程跑完, 综述在 [cyan]{summary_path}[/]")





@main.command()
@click.argument("mid_or_url_or_name")
@click.option("--limit", "-n", default=10, help="取前 N 个视频 (按播放数)")
@click.option("--output", "-o", default="data/bili_user", help="输出目录")
@click.option("--concurrency", "-j", default=3, help="并发数")
@click.option("--asr", default="local", type=click.Choice(["auto", "local", "openai-api", "mock"]))
@click.option("--aggregate/--no-aggregate", default=True)
def bili_user(mid_or_url_or_name, limit, output, concurrency, asr, aggregate):
    """B 站 UP 主主页视频批量分析

    用法:
      video-agent bili-user 15696074          # 李沐AIspace
      video-agent bili-user https://space.bilibili.com/15696074
      video-agent bili-user "罗翔说刑法"        # 按名字搜
    """
    from src.extractors.bilibili import BilibiliExtractor
    from src.aggregator import Aggregator
    from concurrent.futures import ThreadPoolExecutor, as_completed
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    ex = BilibiliExtractor()
    console.print(f"[bold cyan][1/3][/] 拿 UP 主视频: {mid_or_url_or_name}")
    videos = ex.get_user_videos(mid_or_url_or_name, limit=limit)
    if not videos:
        console.print(f"[red]没找到该 UP 主的视频[/]"); sys.exit(1)
    console.print(f"[green]OK[/] 找到 {len(videos)} 个视频")
    table = Table(title=f"UP 主 {mid_or_url_or_name} (top {len(videos)})")
    table.add_column("#"); table.add_column("标题"); table.add_column("播放")
    table.add_column("时长")
    for i, v in enumerate(videos, 1):
        dur = v.get("duration_seconds", 0)
        m, s = divmod(dur, 60)
        table.add_row(str(i), v.get("title", "")[:40],
                      f"{v.get('play', 0) // 1000}k",
                      f"{m}:{s:02d}" if m < 60 else f"{m // 60}:{m % 60:02d}:{s:02d}")
    console.print(table)
    urls = [f"https://www.bilibili.com/video/{v['bvid']}" for v in videos if v.get("bvid")]
    if not urls:
        console.print("[red]没拿到有效 BV 号[/]"); sys.exit(1)

    console.print(f"[bold cyan][2/3][/] 并发分析 {len(urls)} 视频")
    agent = VideoAnalysisAgent(enable_transcribe=(asr != "mock"), asr=asr)
    md_dir = out / "md"
    md_dir.mkdir(exist_ok=True)
    results = []

    def _analyze(url):
        try:
            r = agent.analyze(url, summarize=True)
            if r.analysis:
                bv = url.split("/")[-1]
                (md_dir / f"{bv}.md").write_text(r.analysis.to_markdown(), encoding="utf-8")
                return r.analysis
        except Exception as e:
            console.print(f"[red]FAIL[/] {url}: {e}")
        return None

    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"),
                  BarColumn(), TextColumn("{task.completed}/{task.total}"),
                  TimeElapsedColumn(), console=console) as progress:
        task = progress.add_task("分析中", total=len(urls))
        with ThreadPoolExecutor(max_workers=max(1, min(concurrency, 5))) as pool:
            futures = {pool.submit(_analyze, u): u for u in urls}
            for fut in as_completed(futures):
                r = fut.result()
                if r:
                    results.append(r)
                progress.update(task, advance=1)

    if not results:
        console.print("[red]没成功分析的视频[/]"); sys.exit(1)

    if aggregate and len(results) > 1:
        console.print(f"[bold cyan][3/3][/] 聚合综述 ({len(results)} 视频)")
        agg = Aggregator()
        data = agg.aggregate(results)
        data["title"] = f"{mid_or_url_or_name} UP 主综述 ({len(results)} 视频)"
        (out / "summary.md").write_text(agg.to_markdown(data), encoding="utf-8")
        console.print(f"[green]OK 综述: {out / 'summary.md'}[/]")
    console.print(f"[bold]完成![/] 输出: {out}")


@main.command()
@click.option("--limit", "-n", default=10, help="取前 N 个热门")
@click.option("--output", "-o", default="data/bili_hot", help="输出目录")
@click.option("--concurrency", "-j", default=3)
@click.option("--asr", default="auto", type=click.Choice(["auto", "local", "openai-api", "mock"]))
def bili_hot(limit, output, concurrency, asr):
    """B 站全站热门视频批量分析 (无需登录)"""
    from src.extractors.bilibili import BilibiliExtractor
    from src.aggregator import Aggregator
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    ex = BilibiliExtractor()
    console.print(f"[bold cyan][1/2][/] 拿 B 站热门 (top {limit})")
    videos = ex.get_hot_videos(limit=limit)
    if not videos:
        console.print(f"[red]拿不到热门 (可能被风控)[/]"); sys.exit(1)
    for i, v in enumerate(videos, 1):
        console.print(f"  [{i}] {v.get('title', '')[:50]} ({v.get('play', 0) // 1000}k 播放)")
    urls = [f"https://www.bilibili.com/video/{v['bvid']}" for v in videos if v.get("bvid")]

    console.print(f"[bold cyan][2/2][/] 并发分析 {len(urls)} 视频")
    agent = VideoAnalysisAgent(enable_transcribe=(asr != "mock"), asr=asr)
    md_dir = out / "md"
    md_dir.mkdir(exist_ok=True)
    from concurrent.futures import ThreadPoolExecutor, as_completed
    results = []

    def _analyze(url):
        try:
            r = agent.analyze(url, summarize=True)
            if r.analysis:
                bv = url.split("/")[-1]
                (md_dir / f"{bv}.md").write_text(r.analysis.to_markdown(), encoding="utf-8")
                return r.analysis
        except Exception as e:
            console.print(f"[red]FAIL[/] {url}: {e}")
        return None

    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"),
                  BarColumn(), TextColumn("{task.completed}/{task.total}"),
                  TimeElapsedColumn(), console=console) as progress:
        task = progress.add_task("分析中", total=len(urls))
        with ThreadPoolExecutor(max_workers=max(1, min(concurrency, 5))) as pool:
            futures = {pool.submit(_analyze, u): u for u in urls}
            for fut in as_completed(futures):
                r = fut.result()
                if r:
                    results.append(r)
                progress.update(task, advance=1)

    if not results:
        console.print("[red]没成功分析的[/]"); sys.exit(1)
    agg = Aggregator()
    data = agg.aggregate(results)
    data["title"] = f"B 站热门综述 ({len(results)} 视频)"
    (out / "summary.md").write_text(agg.to_markdown(data), encoding="utf-8")
    console.print(f"[green]OK 综述: {out / 'summary.md'}[/]")
@main.command()
@click.argument("bv_or_url")
@click.option("--output", "-o", default="data/bili_series", help="输出目录")
@click.option("--concurrency", "-j", default=3, help="并发数")
@click.option("--asr", default="local", type=click.Choice(["auto", "local", "openai-api", "mock"]), help="ASR")
@click.option("--aggregate/--no-aggregate", default=True, help="最后是否聚合综述")
@click.option("--with-danmu/--no-danmu", default=True, help="是否分析弹幕")
def bili_series(bv_or_url, output, concurrency, asr, aggregate, with_danmu):
    """B 站合集/多P/番剧分析: 一次跑完整组

    用法:
      video-agent bili-series BV1xxxxx
      video-agent bili-series https://www.bilibili.com/video/BV1xxxxx
    """
    from src.extractors.bilibili import BilibiliExtractor
    from src.aggregator import Aggregator
    from src.extractors.bilibili_danmu import fetch_danmu, analyze_danmu, danmu_to_markdown
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    ex = BilibiliExtractor()

    # 1. 探测系列
    console.print(f"[bold cyan][1/3][/] 探测合集: {bv_or_url}")
    series = ex.get_series_videos(bv_or_url)
    if not series:
        console.print(f"[yellow]该视频不是合集/多P/番剧, 单独分析当前 BV[/]")
        bvid = ex.extract_video_id(bv_or_url) or bv_or_url
        # 单独拿当前视频
        view = ex._client.get("https://api.bilibili.com/x/web-interface/view",
                                params={"bvid": bvid}).json()["data"]
        series = [{"bvid": bvid, "title": view["title"], "cid": view["cid"],
                   "duration": view["duration"], "aid": view["aid"]}]
    console.print(f"[green]OK[/] 找到 {len(series)} 个视频")
    for i, v in enumerate(series, 1):
        console.print(f"  [{i}] {v.get('title', '?')[:50]} ({v.get('duration', 0)}s)")

    # 2. 并发分析
    console.print(f"[bold cyan][2/3][/] 并发分析 (并发 {concurrency})")
    agent = VideoAnalysisAgent(enable_transcribe=(asr != "mock"), asr=asr)
    md_dir = out / "md"
    md_dir.mkdir(exist_ok=True)
    results = []

    def _analyze(v):
        bv = v.get("bvid", "")
        if not bv:
            return None
        try:
            r = agent.analyze(f"https://www.bilibili.com/video/{bv}", summarize=True)
            if r.analysis:
                # 弹幕
                danmu_md = ""
                if with_danmu and r.extraction.meta and v.get("cid"):
                    try:
                        ds = fetch_danmu(v["cid"], max_count=2000)
                        if ds:
                            analysis = analyze_danmu(ds)
                            danmu_md = danmu_to_markdown(analysis)
                    except Exception:
                        pass
                safe = re.sub(r"[\\/:*?\"<>|]", "_", bv)[:60]
                md = r.analysis.to_markdown()
                if danmu_md:
                    md += "\n\n" + danmu_md
                (md_dir / f"{safe}.md").write_text(md, encoding="utf-8")
                return r.analysis
        except Exception as e:
            console.print(f"[red]FAIL[/] {bv}: {e}")
        return None

    from concurrent.futures import ThreadPoolExecutor, as_completed
    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"),
                  BarColumn(), TextColumn("{task.completed}/{task.total}"),
                  TimeElapsedColumn(), console=console) as progress:
        task = progress.add_task("分析合集", total=len(series))
        with ThreadPoolExecutor(max_workers=max(1, min(concurrency, 5))) as pool:
            futures = {pool.submit(_analyze, v): v for v in series}
            for fut in as_completed(futures):
                result = fut.result()
                if result:
                    results.append(result)
                progress.update(task, advance=1)

    if not results:
        console.print("[red]没成功分析的视频[/]"); sys.exit(1)

    # 3. 聚合
    if aggregate and len(results) > 1:
        console.print(f"[bold cyan][3/3][/] 聚合综述 ({len(results)} 视频)")
        agg = Aggregator()
        data = agg.aggregate(results)
        data["title"] = f"{series[0].get('title', 'B站合集')[:30]} 综述 ({len(results)} 视频)"
        summary_path = out / "summary.md"
        summary_path.write_text(agg.to_markdown(data), encoding="utf-8")
        console.print(f"[green]OK 综述: {summary_path}[/]")
    else:
        console.print(f"[dim]跳过聚合 (单视频 or --no-aggregate)[/]")
    console.print(f"[bold]完成![/] 输出目录: {out}")


if __name__ == "__main__":
    main()
