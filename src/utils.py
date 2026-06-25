"""通用工具"""
import re


def sanitize_filename(name: str, max_length: int = 80, default: str = "untitled") -> str:
    """移除非法字符 / 截断到 max_length (从 shiqiang4521/video-summary-agent 学)"""
    if not name or not name.strip():
        return default
    safe = re.sub(r'[\/:*?"<>|\r\n\t]', "_", name.strip())
    safe = re.sub(r"_+", "_", safe).strip("._")
    if not safe:
        return default
    if len(safe) > max_length:
        safe = safe[:max_length].rstrip("._")
    return safe or default


def format_duration(seconds: int | float) -> str:
    """秒 → HH:MM:SS 或 MM:SS"""
    s = int(seconds)
    if s >= 3600:
        return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"
    return f"{s // 60:02d}:{s % 60:02d}"
