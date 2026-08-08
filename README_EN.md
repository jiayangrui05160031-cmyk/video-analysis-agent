<p align="right"><a href="README.md">Chinese</a> | <strong>English</strong></p>

# video-analysis-agent

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![GitHub Actions](.github/workflows/test.yml/badge.svg)](.github/workflows/test.yml)

> A multi-platform video analysis agent: give it a URL and get a structured explanation of the video.
> Supports YouTube, Bilibili, Douyin, and local media files.

**Pipeline:** transcript extraction → LLM summary → cross-video synthesis → translation → danmaku analysis.

## Quick start

### 1. Install

```bash
git clone https://github.com/jiayangrui05160031-cmyk/video-analysis-agent
cd video-analysis-agent
uv sync  # recommended; alternatively: pip install -e .
```

### 2. Configure an LLM

```bash
cp .env.example .env
```

Edit `.env` and choose one OpenAI-compatible provider. OpenAI, DeepSeek, Qwen, MiniMax, self-hosted vLLM, and Ollama are supported. Never commit real keys; `.env` is ignored by Git. See [SECURITY.md](SECURITY.md).

```dotenv
OPENAI_API_KEY=your-key
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o-mini
```

### 3. Run

```bash
# Check tools, LLM connectivity, and platform access
uv run video-agent doctor

# Analyze one video
uv run video-agent analyze "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

# Discover, analyze, and aggregate a topic
uv run video-agent e2e "physics lecture" --top-k 5

# Web UI and API docs at http://localhost:8000
uv run uvicorn src.web:app --port 8000
```

## CLI commands

```text
analyze        Analyze a URL; output srt/md/vtt/json/raw; optional translation
batch          Analyze URLs from a file with bounded concurrency
aggregate      Synthesize multiple URLs or Markdown analyses
discover       Search for videos by topic
e2e            Run discover → batch → aggregate
bili-series    Analyze a Bilibili series, danmaku, and synthesis
bili-user      Batch-analyze a creator profile (login cookies required)
bili-hot       Analyze Bilibili trending videos
watch          Poll URLs from a feed file
platforms      Detect the platform for a URL
doctor         Check the environment, LLM, and network integrations
```

## Web API and background jobs

Long-running analysis should use the asynchronous job API. Job creation returns `202 Accepted`; clients poll a status URL instead of holding one HTTP connection open. The synchronous `/analyze` endpoint remains available for compatibility.

```text
POST   /jobs                       Create a background analysis job
GET    /jobs/{id}                  Read queued/running/succeeded/failed/cancelled status
GET    /jobs?status=succeeded      List recent jobs with optional filtering
DELETE /jobs/{id}                  Cancel a job that has not started
POST   /analyze                    Run synchronous analysis
POST   /aggregate                  Build a multi-video synthesis
POST   /ask                        Ask a question about a video
POST   /platforms                  Detect YouTube/Bilibili/Douyin/unknown
POST   /translate                  Translate a transcript
GET    /transcript/{id}.{format}   Download SRT, VTT, or JSON
GET    /history                    Read SQLite history
GET    /docs                       Open Swagger UI
```

```bash
curl -i -X POST http://localhost:8000/jobs \
  -H "Content-Type: application/json" \
  -d '{"url":"https://www.youtube.com/watch?v=dQw4w9WgXcQ"}'

curl http://localhost:8000/jobs/<task-id>
```

Jobs run in a bounded thread pool and expose consistent result/error snapshots. A full queue returns `429`. The bundled manager targets single-process portfolio and lightweight deployments; multi-instance deployments can replace it with Redis plus Celery/RQ without changing the API contract.

## Supported inputs

| Platform | Captions | Metadata | ASR fallback | Notes |
| --- | --- | --- | --- | --- |
| YouTube | Three-level fallback | yt-dlp | faster-whisper | Public videos |
| Bilibili | API + yt-dlp | API | faster-whisper | Creator pages require login |
| Douyin | Cookie-dependent | yt-dlp | faster-whisper | Login generally required |
| Local files | — | — | Direct transcription | mp4/mp3/wav/m4a |

## ASR providers

| Provider | Option | Trade-off |
| --- | --- | --- |
| Existing captions | Default first choice | Fastest and free |
| OpenAI Whisper API | `--asr openai-api` | Fast, paid, no local model |
| Local faster-whisper | `--asr local` | Free and offline; downloads a model on first use |
| Mock | `--asr mock` | Instant, for tests and demos |

Outputs include `md`, `srt`, `vtt`, `json`, and `raw`. Add `--bilingual` for bilingual subtitles.

## Project layout

| Path | Purpose |
| --- | --- |
| `src/` | CLI, platform adapters, transcription, analysis, jobs, API, and persistence |
| `tests/` | Offline unit tests and opt-in integration tests |
| `outputs/` | Generated transcripts and analyses |
| `.env.example` | Provider configuration template |
| `pyproject.toml` / `uv.lock` | Reproducible Python environment |

## Testing

Default tests require neither platform access nor API keys:

```bash
uv sync --frozen
uv run pytest -q
```

Run real-platform tests explicitly:

```bash
uv run pytest -q --run-integration
```

GitHub Actions runs the complete offline suite to avoid failures caused by rate limits or external network instability.

## Design highlights

- Platform-specific extraction behind one analysis contract.
- Caption-first processing with ASR fallback.
- Structured LLM output with retry and validation.
- Cross-video aggregation and grounded follow-up questions.
- Background job lifecycle with bounded concurrency and cancellation.
- SQLite history plus downloadable transcript formats.

## Roadmap

- More resilient authenticated platform sessions.
- Distributed job execution for multi-instance deployments.
- Additional media sources and richer evaluation datasets.
- Improved speaker segmentation and long-video chunking.

## License and contributions

Released under the [MIT License](LICENSE). Issues and focused pull requests are welcome; please include tests for behavior changes.
