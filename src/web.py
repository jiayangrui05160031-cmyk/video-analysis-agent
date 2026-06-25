from __future__ import annotations
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from src.agent.orchestrator import VideoAnalysisAgent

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
    url: str
    raw_only: bool = False


class AnalyzeResponse(BaseModel):
    url: str
    platform: str
    title: str
    author: str
    duration_seconds: int
    transcript_source: str
    overall_summary: str = ""
    topics: list[str] = []
    chapters: list[dict] = []
    key_points: list[dict] = []
    error: str | None = None
    markdown: str = ""


@app.get("/health")
def health():
    return {"status": "ok"}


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
