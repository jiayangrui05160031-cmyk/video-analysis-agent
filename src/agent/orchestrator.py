from __future__ import annotations
from dataclasses import dataclass
from src.extractors.dispatcher import Dispatcher
from src.transcriber.local_whisper import LocalWhisperTranscriber, MockTranscriber
from src.llm.client import LLMClient
from src.llm.summarizer import Summarizer
from src.models.video import ExtractionResult, AnalysisResult


@dataclass
class PipelineResult:
    extraction: ExtractionResult
    analysis: AnalysisResult | None
    error: str | None


class VideoAnalysisAgent:
    """核心 orchestrator: URL → 平台提取 → 转录兜底 → LLM 结构化分析"""

    def __init__(self, transcriber=None, llm: LLMClient | None = None,
                 enable_transcribe: bool = True):
        self.llm = llm or LLMClient()
        self.transcriber = transcriber
        if enable_transcribe and not transcriber:
            try:
                self.transcriber = LocalWhisperTranscriber(model_size="base")
            except Exception:
                self.transcriber = MockTranscriber()
        self.dispatcher = Dispatcher(transcriber=self.transcriber)
        self.summarizer = Summarizer(llm=self.llm)

    def analyze(self, url: str, summarize: bool = True) -> PipelineResult:
        extractor = self.dispatcher.get_extractor(url)
        if not extractor:
            return PipelineResult(
                extraction=ExtractionResult(meta=None, error=f"暂不支持该 URL: {url}"),
                analysis=None, error="unsupported_platform",
            )
        extraction = extractor.extract(url, prefer_transcribe=True)
        if not extraction.has_transcript:
            return PipelineResult(
                extraction=extraction, analysis=None,
                error=extraction.error or "no_transcript",
            )
        if not summarize:
            return PipelineResult(extraction=extraction, analysis=None, error=None)
        try:
            analysis = self.summarizer.summarize(extraction)
        except Exception as e:
            return PipelineResult(extraction=extraction, analysis=None, error=f"LLM 失败: {e}")
        return PipelineResult(extraction=extraction, analysis=analysis, error=None)

    def ask(self, url: str, question: str) -> str:
        extractor = self.dispatcher.get_extractor(url)
        if not extractor:
            return "暂不支持该平台。"
        extraction = extractor.extract(url, prefer_transcribe=True)
        if not extraction.has_transcript:
            return f"无法获取字幕: {extraction.error}"
        return self.summarizer.answer_question(extraction, question)
