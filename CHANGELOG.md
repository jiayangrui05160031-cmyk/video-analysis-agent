# Changelog

## v0.1.0 (2026-06-26) — Initial Release

### Features
- **Multi-platform video analysis**: YouTube / B站 / 抖音
- **YouTube**: 3-tier fallback (youtube-transcript-api → yt-dlp subtitle → faster-whisper)
- **B站**: 9 大能力 — 元数据/字幕/官方API绕风控(1080p)/系列探测/UP主批量/全站热门/弹幕分析/真转录/LLM真摘要
- **抖音**: 完整代码 (需登录 cookie 实际测试)
- **LLM 集成**: OpenAI 兼容协议 (支持 OpenAI / MiniMax-M3 / 自部署)
- **字幕翻译**: 中↔英/日/韩/法/德/西/俄 + 双语 SRT 合并
- **跨视频聚合**: N 视频 → LLM 综述 markdown (共同主题/论点对比/时间线/共识/分歧)
- **Web UI**: FastAPI + 暗色 HTML + Swagger
- **CLI**: 11 个命令 (analyze / batch / aggregate / discover / e2e / bili-series / bili-user / bili-hot / watch / platforms / doctor)
- **批量并发**: ThreadPoolExecutor + rich.progress + semaphore
- **自动发现**: 关键词 → top K 视频 (按 view_count + 字幕评分)
- **e2e 一条龙**: discover → batch → aggregate
- **弹幕分析** (B 站特色): XML 解析 + 高频词 + 时间分布
- **章节检测**: LLM 真摘要 + 规则检测 (静音/TF-IDF)
- **关键帧提取**: ffmpeg seek + base64 内嵌
- **SQLite 缓存**: 7 天 TTL + 历史
- **字幕多格式导出**: md / srt / vtt / json / raw
- **Docker**: docker-compose 一键部署
- **GitHub Actions CI**: smoke + mock + integration 测试自动跑

### Tech Stack
- Python 3.11+ / uv
- yt-dlp 2026.06 / faster-whisper / ffmpeg
- OpenAI Python SDK (MiniMax-M3 / OpenAI 兼容)
- FastAPI / uvicorn / click / rich
- SQLite / Docker / GitHub Actions

### Inspiration (在 README 标注)
- [Agent-Reach](https://github.com/Panniantong/Agent-Reach) — probe_command + multi-backend priority
- [bili-summary](https://github.com/Cansiny0320/bilibili-video-summary-agent) — 音频切分 + Whisper API strict schema
- [shiqiang4521/video-summary-agent](https://github.com/shiqiang4521/video-summary-agent) — filename sanitize + LLM retry

### Bugs Fixed (in CHANGELOG)
1. `_strip_thinking` 中英文 thinking 块剥离
2. `_parse_json` 智能 brace-matching 修 LLM 输出截断
3. `bilibili.py` + `douyin.py` can_handle regex escape 错误 (潜伏 bug, dispatcher 一直认不出 B 站)
4. `web.py` Response 没 import + 后台 uvicorn 不继承 env
5. CLI 装饰器错位 (bili_series 被 patch 错位装饰 bili_user)

### Known Limitations
- B 站 UP 主主页批量分析需要登录 cookies (space API 412 风控)
- B 站热门批量分析匿名可用, 但 UP 主批量需登录

### Tested On
- Windows 11 / Python 3.11.15 / uv 0.11.19
- Chrome 9223 (helper instance, separate user-data-dir)
- MiniMax-M3 (`api.minimaxi.com/v1`)
- faster-whisper tiny (75MB, CPU int8)
