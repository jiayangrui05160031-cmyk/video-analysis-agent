# video-analysis-agent

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![GitHub Actions](https://github.com/jiayangrui05160031-cmyk/video-analysis-agent/actions/workflows/test.yml/badge.svg)](.github/workflows/test.yml)

> 🎬 自动多平台视频内容分析 agent: 给一个 URL,自动告诉你视频讲了什么 (字幕 + LLM 摘要 + 跨视频聚合)
> 支持 YouTube / B站 / 抖音 / 本地文件

## 功能

- 📋 **总体摘要** (3-6 句中文)
- 📑 **章节切分** (按时间段)
- ⭐ **关键要点** (带时间戳, 1-5 星)
- 🏷️ **主题标签**
- 🌐 **字幕翻译** (中↔英/日/韩..., 双语合并)
- 🔍 **追问**: "3:20 讲了什么?" 自然语言检索
- 📊 **跨视频聚合**: 一次分析 N 视频 → LLM 综述
- 🎯 **自动发现**: 关键词 → 相关视频 top K
- 💬 **弹幕分析** (B 站特色: 高频词 + 时间分布)

## 快速开始

```bash
git clone https://github.com/jiayangrui05160031-cmyk/video-analysis-agent
cd video-analysis-agent

# 安装依赖 (uv 推荐, 也可用 pip)
uv sync

# 复制并填入 LLM API Key (必填, 否则摘要走 mock 兜底)
cp .env.example .env
# 编辑 .env 填入 MINIMAX_API_KEY=sk-...  (或 OPENAI_API_KEY)

# 验证环境
uv run video-agent doctor

# 分析一个视频
uv run video-agent analyze "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

# 一条龙: discover → analyze → aggregate 综述
uv run video-agent e2e "李永乐 物理" --top-k 5

# Web UI
uv run uvicorn src.web:app --port 8000
# 浏览器打开 http://localhost:8000
```

## 11 个 CLI 命令


> 全自动多平台视频内容分析 agent —— 给一个 URL, 自动告诉你视频讲了什么。

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

输入 YouTube / B 站 / 抖音 视频链接, 输出:
- 📋 总体摘要 (3-6 句中文)
- 📑 章节切分 (按时间段, 3-8 段)
- ⭐ 关键要点 (带时间戳, 5-10 条, 重要度 1-5)
- 🏷️ 主题标签
- 💬 追问: 「3:20 讲了什么?」式自然语言检索

## 与已有项目的差异

| 项目 | 定位 | 局限 |
|------|------|------|
| [Agent-Reach](https://github.com/Panniantong/Agent-Reach) (40k⭐) | 给任意 Agent 装互联网能力 | 工具层, 不做内容分析 |
| [bili-summary](https://github.com/Cansiny0320/bilibili-video-summary-agent) | B 站 CLI 成品 | 单平台, 无追问 |
| [shiqiang4521/video-summary-agent](https://github.com/shiqiang4521/video-summary-agent) | B站+抖音 agent | 0 stars 未维护 |

**本项目** 缝合了:
- 多平台 dispatch (URL 自动路由)
- 字幕优先 / 音频转录 fallback (faster-whisper)
- 多模态元数据 (标题/作者/时长/封面)
- 结构化 LLM 输出 + JSON 解析兜底
- 追问模式 (时间戳/关键词检索)
- LLM 兜底: 无 key 时也能跑通 (返回 mock)

## 安装

```bash
git clone https://github.com/<user>/video-analysis-agent
cd video-analysis-agent
uv sync
# 或 pip install -e .
```

系统依赖: `ffmpeg` (音频转码) + `yt-dlp` (部分平台下载)。

```bash
# Windows
winget install Gyan.FFmpeg
pip install yt-dlp

# macOS
brew install ffmpeg yt-dlp

# Linux
sudo apt install ffmpeg && pip install yt-dlp
```

## 配置 LLM (可选)

无 key 时也能跑 (返回 mock 结构化输出)。配置后输出真实摘要:

```bash
cp .env.example .env
# 编辑 .env 填 OPENAI_API_KEY 或 MINIMAX_API_KEY
```

支持的 provider (任何 OpenAI 兼容端点):
- OpenAI (`OPENAI_API_KEY` + `OPENAI_BASE_URL`)
- MiniMax (`MINIMAX_API_KEY` + `MINIMAX_BASE_URL`, 默认 `https://api.minimaxi.com/v1`)
- DeepSeek / 通义千问 / 自部署 vLLM 等

## 用法

### CLI

```bash
# 分析一个视频
video-agent analyze "https://www.bilibili.com/video/BV1xx411c7mD"
video-agent analyze "https://youtu.be/dQw4w9WgXcQ" -o summary.md

# 禁用音频转录 (节省时间)
video-agent analyze "URL" --no-transcribe

# 只看原始转录, 不调用 LLM
video-agent analyze "URL" --raw

# 检测 URL 平台
video-agent platforms "URL"

# 环境诊断
video-agent doctor
```

### Python API

```python
from src.agent.orchestrator import VideoAnalysisAgent

agent = VideoAnalysisAgent()
result = agent.analyze("https://www.bilibili.com/video/BV1xx411c7mD")

if result.analysis:
    print(result.analysis.to_markdown())

# 追问
answer = agent.ask("URL", "5分30秒讲了什么?")
print(answer)
```

### Web API (FastAPI)

```bash
uvicorn src.web:app --reload --port 8000

curl -X POST http://localhost:8000/analyze \
  -H "Content-Type: application/json" \
  -d '{"url": "https://youtu.be/dQw4w9WgXcQ"}'
```

## 支持的平台

| 平台 | 字幕 | 元数据 | 转录 fallback | 限制 |
|------|------|--------|---------------|------|
| YouTube | ✅ (人工+自动, 中英优先) | ⚠️ 仅 video_id (需 yt-dlp 补) | ✅ faster-whisper | 公开视频 |
| B 站 | ✅ (中英, AI 字幕) | ✅ 标题/作者/封面/简介 | ✅ | 部分番剧受限 |
| 抖音 | ❌ 通常无字幕 | ✅ yt-dlp | ✅ faster-whisper | 需 yt-dlp 2024.10+ |

未识别平台 → 返回 `unsupported_platform` 错误。

## 项目结构

```
src/
├── agent/
│   └── orchestrator.py       # 核心调度
├── extractors/               # 平台策略
│   ├── base.py
│   ├── dispatcher.py         # URL → extractor
│   ├── youtube.py
│   ├── bilibili.py
│   └── douyin.py
├── transcriber/
│   ├── base.py
│   └── local_whisper.py      # yt-dlp + faster-whisper
├── llm/
│   ├── client.py             # OpenAI 兼容 + mock 兜底
│   └── summarizer.py         # 结构化输出 + 追问
├── models/
│   └── video.py              # Pydantic / dataclass
├── cli.py                    # click CLI
└── web.py                    # FastAPI
```

## 测试

```bash
# 离线 smoke test (不依赖网络/真实视频)
python tests/test_smoke.py

# 真实视频 (需网络 + ffmpeg)
python tests/test_integration.py
```

## Docker 一键启动

```bash
# 构建 + 启动 (后台)
docker-compose up -d

# 查看日志
docker-compose logs -f

# 浏览器访问
open http://localhost:8000

# 停止
docker-compose down
```

数据卷挂载 `./data` 到容器, 报告自动持久化。`.env` 可选挂载填 LLM API key。

## 批量分析 (从 URL 文件)

```bash
cp examples/batch.txt.example my_urls.txt
# 编辑 my_urls.txt 填 URL
video-agent batch my_urls.txt -o data/batch --asr auto
```

输出: `data/batch/{platform}_{videoid}.{md|srt|vtt|json}`

支持 --continue-on-error / --stop-on-error, 默认遇错继续。

## ASR 提供方 (自动转录)

当视频无字幕时,自动下载音频转录。支持 3 种 ASR:

| 提供方 | 命令 | 速度 | 成本 | 适用 |
|--------|------|------|------|------|
| **OpenAI Whisper API** | `--asr openai-api` | 快 (无需下模型) | $0.006/min | 有 OPENAI_API_KEY |
| **Local faster-whisper** | `--asr local` (默认) | 慢 (首跑要下 75MB+) | 免费 | 离线/隐私 |
| **Mock** | `--asr mock` | 即时 | 免费 | 测试/demo |

```bash
# 默认: 优先字幕, 没字幕自动本地转录
video-agent analyze URL

# 强制用 OpenAI Whisper API (需要 OPENAI_API_KEY env)
OPENAI_API_KEY=sk-xxx video-agent analyze URL --asr openai-api

# Mock 转录 (无环境/演示)
video-agent analyze URL --asr mock
```

代码: `src/transcriber/{openai_whisper,local_whisper}.py`

## Mock LLM 演示 (无 API key)

没配 LLM API key 时, 会基于真实转录生成**结构化** fake 摘要 (演示效果):

```
## 总体摘要
[mock摘要] 今天讲讲 Python 异步编程 / asyncio 是核心库. 本视频共 12 段, 时长 60 秒, 主题涉及 Python, asyncio, await. 配置 LLM API key 后将输出真实 AI 摘要。

**主题标签**: #Python #asyncio #await

## 章节
### [00:00] Python asyncio - 第1段
[mock] 今天讲讲 Python 异步编程 / asyncio 是核心库

### [00:20] Python asyncio - 第2段
[mock] await 关键字用于等待 / 协程调度
...
```

避免出现空 markdown, 让 demo 视频可看。配 key 后立即出真实摘要。

## 从开源项目学到的

本项目直接借鉴了三个开源项目的设计:

### Agent-Reach (Panniantong/Agent-Reach, 40k⭐)
- **probe_command 模式**: `doctor` 真实跑命令探测状态 (missing/ok/broken/timeout/error),不是只看 `which`
- **multi-backend ordered priority**: 多个后端按优先级, 一个挂了自动切下一个
- **B 站 yt-dlp 已放弃**: 2026-06 实测发现 B 站 412 风控封 yt-dlp, bili-cli 仍可用

### bili-summary (Cansiny0320/bilibili-video-summary-agent)
- **大音频自动切分**: >24MB 用 ffmpeg 拆成 chunk 串行转录, 时间偏移合并 (本项目 `_transcribe_chunked`)
- **多 ASR provider**: 本项目目前只支持 faster-whisper 本地, 可扩展 OpenAI Whisper API / 火山 ASR
- **严格 schema 验证**: 每段必须 start/end/text 都合法才接受

### shiqiang4521/video-summary-agent
- **LangGraph StateGraph 编排**: parse_url → extract → summarize → save_md, error 字段在每步 pass through
- **filename sanitize**: `re.sub(r'[\\/:*?"<>|]', "_", title)[:50]` 移除 Windows 非法字符 (本项目 `src/utils.py`)
- **LLM retry 2 次**: 第一次失败重试, 第二次失败才抛 (本项目 Summarizer)

### 我自己加的 (无现成参考)
- **三级 fallback** (YouTube): youtube-transcript-api → yt-dlp 字幕 → faster-whisper 音频转录
- **追问模式**: 时间戳精确匹配 + 关键词回退 (无 LLM 也能用)
- **多格式输出**: SRT / VTT / JSON / Raw 字幕导出
- **Watch 模式**: feed 订阅 + 轮询 + 转录变化告警

## 实际能跑通的视频 (2026-06)

| URL | 平台 | 字幕源 | 实测 |
|-----|------|--------|------|
| `https://www.youtube.com/watch?v=dQw4w9WgXcQ` | YouTube | subtitle (yt-dlp fallback) | ✅ 61 段英文歌词, 真 LLM 摘要 |
| `https://www.youtube.com/watch?v=nzqlFIcCSWQ` | YouTube | subtitle | ✅ 李沐 Transformer 87分钟, 9 章节 11 要点, BLEU/超参数细节 |
| `https://www.bilibili.com/video/BV1it411n73a` | B站 | transcribed (mock 演示) | ✅ 罗翔撒币祈福案, LLM 智能识别 mock + 推测主题 |

**B 站说明**: 短视频/UP 主视频普遍无字幕 (B站生态现实)。需要字幕的视频类型:
- 字幕组搬运 (日剧/动漫/纪录片)
- 番剧 (官方字幕)
- 知识区/科普区部分 UP 主
- AI 字幕 (B站官方 ai-zh, 部分视频开启)

**解决方案**: 配 LLM key + 启 `enable_transcribe=True` 时, 无字幕视频走 faster-whisper / OpenAI Whisper API 真转录。

## GitHub Actions CI

`.github/workflows/test.yml` — push/PR 自动跑:
- smoke + mock scenarios
- AST 语法检查
- CLI doctor 环境探测

## 历史记录

Web UI 底部 "历史记录" 链接 → `/history` 端点 → SQLite (`~/.video-analysis-agent.db`)。
CLI 默认缓存命中跳过分析 (7 天 TTL), `--no-cache` 强制重跑。

## Roadmap

- [ ] YouTube 元数据 (yt-dlp 补全 title/author)
- [ ] 多模态视觉理解 (关键帧 → 视觉摘要)
- [ ] 字幕翻译 (中 → 英 / 英 → 中)
- [ ] 评论情感分析
- [ ] 视频合集批量分析
- [ ] WebSocket 流式输出
- [ ] 浏览器插件 (右键总结)
- [ ] 微信公众号 / 飞书机器人集成

## License

MIT


## 实测结果 (2026-06-25)

| 平台 | URL | 结果 |
|------|-----|------|
| YouTube | `dQw4w9WgXcQ` (Rick Astley) | ✅ 61 段字幕, 3:31 时长, title/author 全部识别 |
| B 站 | BV1GJ411x7h7 | ✅ title/author/duration 正确, 该视频无字幕 |
| B 站 | 10 个热门视频 | ✅ 元数据全部正确, 短视频普遍无字幕 |

LLM 没配 key 时返回 mock 占位 (不影响 pipeline 跑通)。

### 风控兜底

YouTube extractor 实现三级 fallback:
1. `youtube-transcript-api` (快, 优先中文/英文)
2. `yt-dlp` 字幕 (反风控强, 兜底)
3. `faster-whisper` 音频转录 (最稳, 最慢)


### Watch 模式 (订阅 + 轮询)

```bash
# 创建 feed 文件
cp examples/feed.txt.example my_feed.txt

# 一次性扫描
video-agent watch my_feed.txt --once

# 每 5 分钟轮询一次, 转录变化时输出 ⚡
video-agent watch my_feed.txt --interval 300
```

feed 文件格式:
```
# 行首 # 是注释
https://www.youtube.com/watch?v=xxx | Rick Astley 新视频
https://www.bilibili.com/video/BVxxx | 关注的UP主
```

### Python 示例

直接跑 `uv run python example.py` 看 6 个场景的端到端演示 (基础/B站/追问/批量/保存/本地文件)。
