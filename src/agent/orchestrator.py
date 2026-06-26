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
                 enable_transcribe: bool = True, asr: str = "auto"):
        """asr: 'auto' | 'local' | 'openai-api' | 'mock'"""
        self.llm = llm or LLMClient()
        self.transcriber = transcriber
        if enable_transcribe and not transcriber:
            self.transcriber = self._pick_asr(asr)
        self.dispatcher = Dispatcher(transcriber=self.transcriber)
        self.summarizer = Summarizer(llm=self.llm)

    @staticmethod
    def _pick_asr(mode: str):
        if mode == "mock":
            from src.transcriber.local_whisper import MockTranscriber
            return MockTranscriber()
        if mode == "openai-api":
            try:
                from src.transcriber.openai_whisper import OpenAIWhisperTranscriber
                tr = OpenAIWhisperTranscriber()
                tr._get_client()  # 提前验证 key
                return tr
            except Exception as e:
                print("[warn] OpenAI Whisper 不可用, 降级到本地: %s" % e)
        if mode in ("auto", "local"):
            try:
                from src.transcriber.local_whisper import LocalWhisperTranscriber
                return LocalWhisperTranscriber(model_size="base")
            except Exception:
                from src.transcriber.local_whisper import MockTranscriber
                return MockTranscriber()
        return None

    def analyze(self, url: str, summarize: bool = True, keyframes: int = 0,
                use_rule_chapters: bool = False) -> PipelineResult:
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
        # 关键帧 (可选, YouTube/B站 用 direct URL)
        if keyframes > 0 and extraction.has_transcript:
            try:
                from src.extractors.keyframe import extract_keyframes_uniform
                kfs = extract_keyframes_uniform(url, count=keyframes)
                extraction.keyframes = [{"timestamp": k["timestamp"], "size": k["size"]} for k in kfs]
            except Exception:
                pass
        if not summarize:
            return PipelineResult(extraction=extraction, analysis=None, error=None)
        try:
            analysis = self.summarizer.summarize(extraction)
            if extraction.keyframes:
                analysis.keyframes = extraction.keyframes
            # 规则 chapter 检测 (无 LLM, 覆盖)
            if use_rule_chapters:
                from src.extractors.chapter_detector import detect_chapters_rule_based
                rule_chapters = detect_chapters_rule_based(extraction.segments)
                if rule_chapters:
                    analysis.chapters = [Chapter(**c) for c in rule_chapters]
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
