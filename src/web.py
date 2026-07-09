from __future__ import annotations
from pathlib import Path
from typing import Any
from fastapi import FastAPI, HTTPException, Query, Response, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from src.agent.orchestrator import VideoAnalysisAgent
from src.jobs import JobManager, JobStatus

app = FastAPI(title="video-analysis-agent", version="0.1.0")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)

_STATIC_DIR = Path(__file__).parent / "static"


@app.get("/", include_in_schema=False)
def index():
    from fastapi.responses import FileResponse
    return FileResponse(_STATIC_DIR / "index.html")

_agent: VideoAnalysisAgent | None = None


def get_agent() -> VideoAnalysisAgent:
    global _agent
    if _agent is None:
        _agent = VideoAnalysisAgent()
    return _agent


class AnalyzeRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    raw_only: bool = False


class AggregateRequest(BaseModel):
    urls: list[str]
    title: str | None = None
    asr: str = "auto"
    concurrency: int = 3


class AggregateResponse(BaseModel):
    title: str
    video_count: int
    markdown: str
    video_titles: list[str] = Field(default_factory=list)


@app.post("/aggregate", response_model=AggregateResponse)
def aggregate(req: AggregateRequest):
    """跨视频聚合: 接收多个 URL, 并发分析, LLM 生成综述 markdown

    用法: POST /aggregate {"urls": ["url1", "url2", ...], "title": "可选"}
    """
    if not req.urls:
        raise HTTPException(400, "urls 不能为空")
    if len(req.urls) > 10:
        raise HTTPException(400, "urls 最多 10 个 (避免 token 超限)")
    agent = get_agent()
    from src.aggregator import Aggregator
    agg = Aggregator()
    from concurrent.futures import ThreadPoolExecutor, as_completed
    results = []
    with ThreadPoolExecutor(max_workers=max(1, min(req.concurrency, 5))) as pool:
        def _analyze(url):
            r = agent.analyze(url, summarize=True)
            return url, r
        futures = {pool.submit(_analyze, url): url for url in req.urls}
        for fut in as_completed(futures):
            url, r = fut.result()
            if r.analysis:
                results.append(r.analysis)
    if not results:
        raise HTTPException(422, "所有 URL 分析失败")
    data = agg.aggregate(results)
    if req.title:
        data["title"] = req.title
    md = agg.to_markdown(data)
    return AggregateResponse(
        title=data.get("title", "跨视频综述"),
        video_count=len(results),
        markdown=md,
        video_titles=[r.title for r in results],
    )


class AnalyzeResponse(BaseModel):
    url: str
    platform: str
    title: str
    author: str
    duration_seconds: int
    transcript_source: str
    overall_summary: str = ""
    topics: list[str] = Field(default_factory=list)
    chapters: list[dict] = Field(default_factory=list)
    key_points: list[dict] = Field(default_factory=list)
    error: str | None = None
    markdown: str = ""


class JobCreated(BaseModel):
    id: str
    status: JobStatus
    status_url: str


class JobResponse(BaseModel):
    id: str
    status: JobStatus
    request: dict[str, Any]
    created_at: str
    updated_at: str
    result: dict[str, Any] | None = None
    error: str | None = None


_job_manager = JobManager()


def _analysis_payload(req: AnalyzeRequest) -> dict[str, Any]:
    """Execute one analysis and return the same contract as POST /analyze."""
    return analyze(req).model_dump()


@app.post(
    "/jobs",
    response_model=JobCreated,
    status_code=status.HTTP_202_ACCEPTED,
    responses={429: {"description": "The in-memory queue is full"}},
)
def create_analysis_job(req: AnalyzeRequest, response: Response):
    """Queue a video analysis and return immediately with a status URL."""
    agent = get_agent()
    if not agent.dispatcher.detect_platform(req.url):
        raise HTTPException(400, "暂不支持该平台")
    try:
        job = _job_manager.submit(
            req.model_dump(),
            lambda: _analysis_payload(req),
        )
    except RuntimeError as exc:
        raise HTTPException(429, str(exc)) from exc
    status_url = f"/jobs/{job['id']}"
    response.headers["Location"] = status_url
    return JobCreated(id=job["id"], status=job["status"], status_url=status_url)


@app.get("/jobs", response_model=list[JobResponse])
def list_analysis_jobs(
    job_status: JobStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
):
    return _job_manager.list(status=job_status, limit=limit)


@app.get("/jobs/{job_id}", response_model=JobResponse)
def get_analysis_job(job_id: str):
    job = _job_manager.get(job_id)
    if job is None:
        raise HTTPException(404, "任务不存在")
    return job


@app.delete("/jobs/{job_id}", response_model=JobResponse)
def cancel_analysis_job(job_id: str):
    job = _job_manager.cancel(job_id)
    if job is None:
        raise HTTPException(404, "任务不存在")
    if job["status"] == "running":
        raise HTTPException(409, "任务已开始运行，无法安全取消")
    return job


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/platforms")
def platforms_endpoint(req: AnalyzeRequest):
    """检测 URL 属于哪个平台 (CLI platforms 命令的 Web 版)"""
    agent = get_agent()
    p = agent.dispatcher.detect_platform(req.url)
    return {"url": req.url, "platform": p or "未识别"}


@app.get("/history")
def list_history(limit: int = 20):
    """历史分析列表"""
    from src.storage import Storage
    s = Storage()
    return {"items": s.list_history(limit=limit)}


@app.get("/transcript/{video_id}.{fmt}")
def download_transcript(video_id: str, fmt: str, url: str = ""):
    """直接下载 SRT/VTT/JSON 字幕文件 (无需 LLM)

    用法: GET /transcript/VIDEOID.srt?url=YOUTUBE_URL
    """
    if not url:
        raise HTTPException(400, "需要 url 查询参数")
    if fmt not in ("srt", "vtt", "json", "raw"):
        raise HTTPException(400, f"不支持的格式: {fmt}")
    agent = get_agent()
    r = agent.analyze(url, summarize=False)
    if not r.extraction.meta or not r.extraction.has_transcript:
        raise HTTPException(422, r.extraction.error or "无字幕")
    if fmt == "srt":
        content = r.extraction.to_srt()
        media_type = "application/x-subrip"
    elif fmt == "vtt":
        content = r.extraction.to_vtt()
        media_type = "text/vtt"
    elif fmt == "json":
        import json as _json
        content = _json.dumps({
            "meta": r.extraction.meta.__dict__,
            "segments": [{"text": s.text, "start": s.start, "duration": s.duration}
                         for s in r.extraction.segments],
            "source": r.extraction.transcript_source,
            "language": r.extraction.language,
        }, ensure_ascii=False, indent=2)
        media_type = "application/json"
    else:
        content = r.extraction.raw_transcript
        media_type = "text/plain"
    return Response(content=content, media_type=media_type,
                    headers={"Content-Disposition": f'attachment; filename="{video_id}.{fmt}"'})


class TranslateRequest(BaseModel):
    url: str
    target_lang: str = "zh"
    fmt: str = "srt"  # srt / vtt / json


@app.post("/translate", response_model=AnalyzeResponse)
def translate(req: TranslateRequest):
    """翻译字幕到目标语言 (需 LLM key)

    用法: POST /translate {"url": "...", "target_lang": "zh"}
    """
    if req.target_lang not in ("en", "zh", "ja", "ko", "fr", "de", "es", "ru"):
        raise HTTPException(400, f"不支持目标语言: {req.target_lang}")
    if req.fmt not in ("srt", "vtt", "json", "raw"):
        raise HTTPException(400, f"不支持格式: {req.fmt}")
    agent = get_agent()
    r = agent.analyze(req.url, summarize=False)
    if not r.extraction.meta or not r.extraction.has_transcript:
        raise HTTPException(422, r.extraction.error or "无字幕")
    from src.llm.translator import Translator
    translator = Translator(target_lang=req.target_lang)
    if req.fmt == "srt":
        content = translator.translate_to_srt(r.extraction.segments, req.target_lang)
    elif req.fmt == "vtt":
        content = translator.translate_to_srt(r.extraction.segments, req.target_lang).replace(",", ".")
    elif req.fmt == "json":
        import json as _json
        results = translator.translate_segments(r.extraction.segments, req.target_lang)
        content = _json.dumps(results, ensure_ascii=False, indent=2)
    else:
        results = translator.translate_segments(r.extraction.segments, req.target_lang)
        content = "\n".join(f"[{r['index']:03d}] {r['translated']}" for r in results)
    return Response(content=content, media_type="text/plain",
                    headers={"Content-Disposition":
                             f'attachment; filename="{r.extraction.meta.video_id}.{req.target_lang}.{req.fmt}"'})


@app.post("/analyze", response_model=AnalyzeResponse)
def analyze(req: AnalyzeRequest):
    agent = get_agent()
    platform = agent.dispatcher.detect_platform(req.url)
    if not platform:
        raise HTTPException(400, "暂不支持该平台")
    result = agent.analyze(req.url, summarize=not req.raw_only)
    if result.extraction.meta is None:
        raise HTTPException(400, result.error or "提取失败")
    if not result.extraction.has_transcript:
        raise HTTPException(422, result.extraction.error or "无字幕")
    out = AnalyzeResponse(
        url=req.url, platform=result.extraction.meta.platform,
        title=result.extraction.meta.title or result.extraction.meta.video_id,
        author=result.extraction.meta.author,
        duration_seconds=result.extraction.meta.duration,
        transcript_source=result.extraction.transcript_source,
        error=result.error,
    )
    if result.analysis:
        a = result.analysis
        out.overall_summary = a.overall_summary
        out.topics = a.topics
        out.chapters = [c.model_dump() for c in a.chapters]
        out.key_points = [k.model_dump() for k in a.key_points]
        out.markdown = a.to_markdown()
    return out


@app.post("/ask")
def ask(req: AnalyzeRequest):
    agent = get_agent()
    answer = agent.ask(req.url, "请总结视频主要内容")
    return {"url": req.url, "answer": answer}
