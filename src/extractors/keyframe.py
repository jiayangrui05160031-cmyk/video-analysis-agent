"""关键帧提取: 在指定时间点抽帧 (返回 base64 data URI 用于 markdown 嵌入)"""
from __future__ import annotations
import base64
import subprocess
import tempfile
from pathlib import Path
from typing import Iterable


def extract_keyframes(url: str, timestamps: list[float], output_dir: str | None = None) -> list[dict]:
    """在 URL 视频的指定时间点抽帧, 返回 [{timestamp, path, data_uri, size}]

    走 yt-dlp 流式 + ffmpeg seek, 不下载完整视频.
    """
    if not timestamps:
        return []
    output_dir = Path(output_dir or tempfile.mkdtemp(prefix="keyframes_"))
    output_dir.mkdir(parents=True, exist_ok=True)
    results = []
    seen_stamps = set()
    for ts in sorted(set(round(t, 1) for t in timestamps)):
        try:
            out_path = output_dir / f"frame_{int(ts*10):08d}.jpg"
            # yt-dlp 流到 ffmpeg, ffmpeg seek 到时间点抽 1 帧
            r = subprocess.run(
                ["ffmpeg", "-y", "-ss", str(ts),
                 "-i", url, "-frames:v", "1", "-q:v", "2", str(out_path)],
                capture_output=True, text=True, timeout=60,
            )
            if r.returncode != 0 or not out_path.exists() or out_path.stat().st_size < 100:
                continue
            data = out_path.read_bytes()
            data_uri = "data:image/jpeg;base64," + base64.b64encode(data).decode()
            results.append({
                "timestamp": ts,
                "path": str(out_path),
                "data_uri": data_uri,
                "size": len(data),
            })
            seen_stamps.add(ts)
        except Exception:
            continue
    return results


def extract_keyframes_uniform(url: str, count: int = 4, output_dir: str | None = None) -> list[dict]:
    """在视频中均匀抽 count 帧 (用 ffprobe 拿时长后切分)"""
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", url],
            capture_output=True, text=True, timeout=30,
        )
        # 注意: 这里 url 必须是直链, 没法对 B 站/抖音直接用
        # 先 yt-dlp 拿直链再 ffprobe
        import json
        info = subprocess.run(
            ["yt-dlp", "-f", "worst[ext=mp4]", "-g", "--no-warnings", url],
            capture_output=True, text=True, timeout=60,
        )
        if info.returncode != 0 or not info.stdout.strip():
            return []
        direct_url = info.stdout.strip().split("\n")[0]
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", direct_url],
            capture_output=True, text=True, timeout=30,
        )
        duration = float(probe.stdout.strip())
        step = duration / (count + 1)
        timestamps = [step * (i + 1) for i in range(count)]
        return extract_keyframes(direct_url, timestamps, output_dir)
    except Exception:
        return []
