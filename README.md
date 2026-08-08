# video-analysis-agent

<p align="right"><strong>中文</strong> | <a href="README_EN.md">English</a></p>

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![GitHub Actions](.github/workflows/test.yml/badge.svg)](.github/workflows/test.yml)

> 🎬 自动多平台视频内容分析 agent — 给一个 URL, 自动告诉你视频讲了什么。
> 支持 YouTube / B 站 / 抖音 / 本地文件。

**功能**: 字幕提取 → LLM 结构化摘要 → 跨视频聚合 → 字幕翻译 → 弹幕分析

---

## 🚀 第一次使用 (3 步)

### Step 1: 克隆 + 装依赖

```bash
git clone https://github.com/jiayangrui05160031-cmyk/video-analysis-agent
cd video-analysis-agent
uv sync                                  # 推荐; 或 pip install -e .
```

### Step 2: 配置你的 LLM API key (必填)

```bash
cp .env.example .env
# 编辑 .env, 填入你用的 LLM 服务:
```

`.env` 里 5 种常见配置 (选一个填, 其他注释掉):

```bash
# OpenAI 官方
OPENAI_API_KEY=*** OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o-mini

# DeepSeek (便宜, 中文好)
OPENAI_API_KEY=*** OPENAI_BASE_URL=https://api.deepseek.com/v1
OPENAI_MODEL=deepseek-chat

# 通义千问
OPENAI_API_KEY=*** OPENAI_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
OPENAI_MODEL=qwen-plus

# 自部署 vLLM / Ollama
OPENAI_API_KEY=*** OPENAI_BASE_URL=http://localhost:8000/v1
OPENAI_MODEL=your-model

# MiniMax-M3 (项目测试用)
OPENAI_API_KEY=*** OPENAI_BASE_URL=https://api.minimaxi.com/v1
OPENAI_MODEL=MiniMax-M3
```

> 💡 本项目用 OpenAI Python SDK,**任何兼容 OpenAI Chat Completions API 的服务都能用** (OpenAI / DeepSeek / 通义 / MiniMax / 自部署 vLLM / 等)。
>
> 💡 没填 key 也能跑通 mock 链路，适合验证安装、路由与输出格式；mock 摘要不代表真实视频内容，正式分析请配置有效 API key。

### Step 3: 跑起来

```bash
# 验证环境 + LLM 连通
uv run video-agent doctor

# 分析一个视频
uv run video-agent analyze "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

# 一条龙: discover → analyze → aggregate 综述
uv run video-agent e2e "李永乐 物理" --top-k 5

# Web UI
uv run uvicorn src.web:app --port 8000
# 浏览器 http://localhost:8000
```

> 🔒 **安全**: `.env` 已在 `.gitignore`, 不会泄漏到 git. 详见 [SECURITY.md](SECURITY.md).

---

## 11 个 CLI 命令

```bash
analyze        URL --format srt|md|vtt|json|raw --translate-to zh --bilingual
batch          urls.txt --concurrency 3
aggregate      URLs/.md → 综述 markdown
discover       "李永乐 物理" --top-k 5
e2e            discover→batch→aggregate 一条龙
bili-series    BV号 → 合集+弹幕+综述
bili-user      mid/space URL → UP 主主页批量分析 (需登录 cookies)
bili-hot       --limit 10 → B 站全站热门批量分析
watch          feed.txt -n 300
platforms      URL
doctor         # 环境 + LLM + 网络探测
```

## Web API 与异步任务

耗时分析推荐走异步任务 API：创建任务立即返回 `202 Accepted`，前端轮询状态，
不会让单个 HTTP 请求长时间占用连接。原有 `POST /analyze` 同步接口继续保留，
便于脚本兼容。

```
POST /jobs        {url, raw_only?}  → 202 + task id + status URL
GET  /jobs/{id}                    → queued/running/succeeded/failed/cancelled
GET  /jobs?status=succeeded        → 最近任务（支持状态过滤）
DELETE /jobs/{id}                  → 取消尚未开始的任务
POST /analyze     {url}            → 同步 analysis + markdown（兼容接口）
POST /aggregate   {urls: [...]}   → 综述 markdown
POST /ask         {url, question} → 追问回答
POST /platforms   {url}            → 检测平台 (youtube/bilibili/douyin/未识别)
POST /translate   {url, target_lang} → 翻译后字幕下载
GET  /transcript/{id}.{srt|vtt|json}  → 下载字幕
GET  /history                       → SQLite 历史
GET  /docs / /                      → Swagger UI / HTML UI
```

异步调用示例：

```bash
curl -i -X POST http://localhost:8000/jobs \
  -H "Content-Type: application/json" \
  -d '{"url":"https://www.youtube.com/watch?v=dQw4w9WgXcQ"}'

curl http://localhost:8000/jobs/<task-id>
```

任务由有界线程池执行，结果与错误采用统一快照结构；队列达到容量上限时返回
`429`，运行中的任务为避免破坏底层提取器不会强制中断。当前实现定位为单进程
作品集/轻量部署；多实例生产部署可保持 API 契约不变，将 `JobManager` 替换为
Redis + Celery/RQ。

### 离线测试

默认测试不访问视频平台、也不需要 API key：

```bash
uv sync
uv run pytest -q
```

真实平台集成测试必须显式选择：

```bash
uv run pytest -q --run-integration
```

GitHub Actions 执行完整离线测试套件，因此不会因外部平台限流或网络波动产生
随机失败。

---

## 支持的平台

| 平台 | 字幕 | 元数据 | 转录 fallback | 限制 |
|------|------|--------|---------------|------|
| **YouTube** | ✅ (3 层 fallback) | ✅ (yt-dlp) | ✅ faster-whisper | 公开视频 |
| **B 站** | ✅ (API + yt-dlp) | ✅ (API) | ✅ faster-whisper | UP 主主页需登录 |
| **抖音** | ⚠️ (需 cookie) | ✅ (yt-dlp) | ✅ faster-whisper | 需登录 |
| 本地文件 | ❌ | ❌ | ✅ (直接转录) | mp4/mp3/wav/m4a |

## ASR provider (自动转录)

| provider | 命令 | 速度 | 成本 |
|----------|------|------|------|
| **字幕优先** | 默认 | 最快 | 免费 |
| **OpenAI Whisper API** | `--asr openai-api` | 快 (无需下模型) | $0.006/min |
| **本地 faster-whisper** | `--asr local` (默认) | 慢 (首跑要下 75MB+) | 免费离线 |
| **Mock** | `--asr mock` | 即时 | 测试/demo |

## 输出格式

`md` / `srt` / `vtt` / `json` / `raw` — 任选, 加上 `--bilingual` 出双语字幕。

---

## 项目结构

```
src/
├── agent/
│   └── orchestrator.py       # 核心调度
├── extractors/                # 平台策略
│   ├── base.py + dispatcher.py
│   ├── youtube.py / bilibili.py / douyin.py
│   ├── bilibili_danmu.py       # B 站弹幕分析
│   ├── chapter_detector.py     # 规则 chapter 检测
│   ├── discover.py             # 关键词自动发现
│   └── keyframe.py             # 关键帧提取
├── transcriber/
│   ├── local_whisper.py        # faster-whisper 本地 + 大文件切分
│   └── openai_whisper.py       # OpenAI Whisper API
├── llm/
│   ├── client.py               # OpenAI 兼容 (MiniMax / OpenAI / DeepSeek / 等)
│   ├── summarizer.py           # 结构化输出
│   └── translator.py           # 字幕翻译 + 双语合并
├── aggregator.py               # 跨视频聚合
├── storage.py                  # SQLite 缓存 + 历史
├── jobs.py                     # 有界异步任务队列 + 生命周期管理
├── models/
│   └── video.py                # Pydantic 数据模型
├── cli.py                      # click CLI (11 命令)
└── web.py                      # FastAPI 同步/异步 API + static/index.html

tests/    smoke + mock + 异步 API + 可选 integration
examples/ batch + feed 示例
data/     演示输出
```

---

## 借鉴的开源项目 (在 CHANGELOG 标注)

- [Agent-Reach](https://github.com/Panniantong/Agent-Reach) (40k⭐) — probe_command + multi-backend priority
- [bili-summary](https://github.com/Cansiny0320/bilibili-video-summary-agent) — 音频切分 + Whisper API strict schema
- [shiqiang4521/video-summary-agent](https://github.com/shiqiang4521/video-summary-agent) — filename sanitize + LLM retry

## 关键创新

- **B 站官方 `playurl` API 绕 yt-dlp 412 风控** (Agent-Reach 都放弃的)
- **B 站弹幕分析** (B 站特色: 高频词 + 时间分布)
- **跨视频聚合综述** (LLM 抽共同主题 + 论点对比 + 时间线)
- **e2e 一条龙**: discover → batch → aggregate

## 关键 bug 修复 (commit message 标注)

1. `LLMClient._strip_thinking` 中英文 thinking 块剥离
2. `Summarizer._parse_json` 智能 brace-matching 修 LLM 输出截断
3. `bilibili.py` + `douyin.py` can_handle regex escape (潜伏 bug)
4. `web.py` Response 没 import + 后台 uvicorn 不继承 env
5. CLI 装饰器错位修复

---

## 实际能跑通的视频 (实测)

| URL | 平台 | 字幕源 | 实测 |
|-----|------|--------|------|
| `dQw4w9WgXcQ` | YouTube | subtitle | ✅ 61 段, 真 LLM 摘要 |
| `nzqlFIcCSWQ` | YouTube | subtitle | ✅ 李沐 Transformer 87min, 9 章节 11 要点 |
| `BV1it411n73a` | B 站 | 真转录 | ✅ 罗翔撒币案 145 段 + 真摘要 |

## Roadmap

- [ ] B 站 UP 主主页批量 (需要登录 cookies)
- [x] Web 异步任务生命周期与结果查询
- [ ] WebSocket 流式进度
- [ ] 浏览器扩展 (右键总结)
- [ ] 视频字幕下载代理

## License

MIT — see [LICENSE](LICENSE)

## Contributing

PR 欢迎! 详见 [SECURITY.md](SECURITY.md) (key 管理规范)。
