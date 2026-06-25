FROM python:3.11-slim

# 系统依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Python 依赖
COPY pyproject.toml uv.lock* ./
RUN pip install --no-cache-dir uv && \
    uv pip install --system --no-cache \
        "youtube-transcript-api>=0.6.2" \
        "yt-dlp>=2024.10.7" \
        "httpx>=0.27" \
        "pydantic>=2.6" \
        "openai>=1.40" \
        "python-dotenv>=1.0" \
        "rich>=13.7" \
        "click>=8.1" \
        "fastapi>=0.110" \
        "uvicorn>=0.27" \
        "faster-whisper>=1.0.0"

# 源码
COPY src/ ./src/

# data/ 目录 (输出)
RUN mkdir -p /app/data
VOLUME ["/app/data"]

# 默认启动 Web UI
EXPOSE 8000
ENV PYTHONUNBUFFERED=1
CMD ["uvicorn", "src.web:app", "--host", "0.0.0.0", "--port", "8000"]
