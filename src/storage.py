"""SQLite 缓存: 分析历史持久化"""
from __future__ import annotations
import sqlite3
import json
import time
from pathlib import Path
from typing import Optional
from contextlib import contextmanager

DB_PATH = Path.home() / ".video-analysis-agent.db"


class Storage:
    """SQLite 存储: cache + history

    表:
    - cache: (url_hash, platform, payload, created_at) — 7 天 TTL
    - history: (id, url, platform, title, analysis_md, created_at) — 永久
    """

    def __init__(self, db_path: Path | str | None = None):
        self.db_path = Path(db_path) if db_path else DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    @contextmanager
    def _conn(self):
        c = sqlite3.connect(self.db_path)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()

    def _init(self):
        with self._conn() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS cache (
                url_hash TEXT PRIMARY KEY,
                platform TEXT,
                payload TEXT,
                created_at REAL
            )""")
            c.execute("""CREATE TABLE IF NOT EXISTS history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT UNIQUE,
                platform TEXT,
                title TEXT,
                analysis_md TEXT,
                summary TEXT,
                created_at REAL
            )""")

    @staticmethod
    def _hash(url: str) -> str:
        import hashlib
        return hashlib.md5(url.encode()).hexdigest()

    def get_cached(self, url: str, ttl_days: int = 7) -> Optional[dict]:
        h = self._hash(url)
        with self._conn() as c:
            row = c.execute("SELECT payload, created_at FROM cache WHERE url_hash = ?", (h,)).fetchone()
            if not row:
                return None
            if time.time() - row["created_at"] > ttl_days * 86400:
                return None
            return json.loads(row["payload"])

    def set_cached(self, url: str, payload: dict):
        h = self._hash(url)
        with self._conn() as c:
            c.execute("""INSERT OR REPLACE INTO cache (url_hash, platform, payload, created_at)
                         VALUES (?, ?, ?, ?)""",
                      (h, payload.get("meta", {}).get("platform", "?"),
                       json.dumps(payload, ensure_ascii=False), time.time()))

    def save_history(self, url: str, analysis_md: str, summary: str = ""):
        with self._conn() as c:
            c.execute("""INSERT OR REPLACE INTO history (url, platform, title, analysis_md, summary, created_at)
                         VALUES (?, ?, ?, ?, ?, ?)
                      """,
                      (url, "", "", analysis_md, summary, time.time()))

    def list_history(self, limit: int = 20) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("""SELECT id, url, title, summary, created_at FROM history
                                ORDER BY created_at DESC LIMIT ?""", (limit,)).fetchall()
            return [dict(r) for r in rows]

    def get_history(self, url: str) -> Optional[dict]:
        with self._conn() as c:
            row = c.execute("SELECT * FROM history WHERE url = ?", (url,)).fetchone()
            return dict(row) if row else None
