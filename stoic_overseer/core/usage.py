"""SQLite persistence for leisure time accounting, events and API spend."""

from __future__ import annotations

import sqlite3
import threading
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable

from .timeutil import day_start_ts, local_dt

_SCHEMA = """
CREATE TABLE IF NOT EXISTS usage_buckets (
    bucket_ts INTEGER NOT NULL,
    category TEXT NOT NULL,
    seconds REAL NOT NULL,
    PRIMARY KEY (bucket_ts, category)
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    kind TEXT NOT NULL,
    category TEXT,
    activity TEXT,
    reason TEXT,
    app TEXT,
    title TEXT,
    details TEXT
);
CREATE TABLE IF NOT EXISTS api_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    kind TEXT,
    model TEXT,
    prompt_tokens INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    cache_hit_tokens INTEGER DEFAULT 0,
    cache_miss_tokens INTEGER DEFAULT 0,
    cost_usd REAL DEFAULT 0,
    ok INTEGER DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_usage_bucket ON usage_buckets(bucket_ts);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS idx_api_ts ON api_usage(ts);
"""

BUCKET_SIZE = 10


class UsageStore:
    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.db_path, check_same_thread=False, timeout=10.0)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=NORMAL")
            self._db.executescript(_SCHEMA)
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            try:
                self._db.commit()
                self._db.close()
            except Exception:
                pass

    # ------------------------------------------------------------- leisure
    def add_usage(self, category: str, seconds: float, ts: float | None = None) -> None:
        if seconds <= 0:
            return
        ts = time.time() if ts is None else ts
        bucket = int(ts // BUCKET_SIZE) * BUCKET_SIZE
        with self._lock:
            self._db.execute(
                "INSERT INTO usage_buckets(bucket_ts, category, seconds) VALUES (?, ?, ?) "
                "ON CONFLICT(bucket_ts, category) DO UPDATE SET seconds = seconds + excluded.seconds",
                (bucket, category, float(seconds)),
            )
            self._db.commit()

    def seconds_between(self, categories: Iterable[str], start_ts: float, end_ts: float) -> float:
        cats = tuple(categories)
        if not cats:
            return 0.0
        qmarks = ",".join("?" for _ in cats)
        with self._lock:
            cur = self._db.execute(
                f"SELECT COALESCE(SUM(seconds), 0) FROM usage_buckets "
                f"WHERE category IN ({qmarks}) AND bucket_ts >= ? AND bucket_ts < ?",
                (*cats, float(start_ts), float(end_ts)),
            )
            return float(cur.fetchone()[0] or 0.0)

    def dates_with_category(self, category: str, start_ts: float, end_ts: float) -> set[date]:
        with self._lock:
            cur = self._db.execute(
                "SELECT bucket_ts, seconds FROM usage_buckets "
                "WHERE category = ? AND bucket_ts >= ? AND bucket_ts < ? AND seconds > 0.5",
                (category, float(start_ts), float(end_ts)),
            )
            rows = cur.fetchall()
        return {local_dt(float(r[0])).date() for r in rows}

    def last_date_before(self, category: str, day: date) -> date | None:
        day_start = datetime(day.year, day.month, day.day).astimezone().timestamp()
        with self._lock:
            cur = self._db.execute(
                "SELECT bucket_ts FROM usage_buckets "
                "WHERE category = ? AND seconds > 0.5 AND bucket_ts < ? "
                "ORDER BY bucket_ts DESC LIMIT 1",
                (category, float(day_start)),
            )
            row = cur.fetchone()
        if not row:
            return None
        return local_dt(float(row[0])).date()

    # -------------------------------------------------------------- events
    def log_event(
        self,
        kind: str,
        *,
        category: str | None = None,
        activity: str | None = None,
        reason: str | None = None,
        app: str | None = None,
        title: str | None = None,
        details: str | None = None,
        ts: float | None = None,
    ) -> None:
        ts = time.time() if ts is None else ts
        with self._lock:
            self._db.execute(
                "INSERT INTO events(ts, kind, category, activity, reason, app, title, details) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (ts, kind, category, activity, reason, app, title, details),
            )
            self._db.commit()

    def recent_events(self, limit: int = 15, kinds: Iterable[str] | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if kinds:
                ks = tuple(kinds)
                qmarks = ",".join("?" for _ in ks)
                cur = self._db.execute(
                    f"SELECT * FROM events WHERE kind IN ({qmarks}) ORDER BY ts DESC LIMIT ?", (*ks, int(limit))
                )
            else:
                cur = self._db.execute("SELECT * FROM events ORDER BY ts DESC LIMIT ?", (int(limit),))
            return [dict(r) for r in cur.fetchall()]

    def count_events(self, kind: str, since_ts: float = 0.0) -> int:
        with self._lock:
            cur = self._db.execute(
                "SELECT COUNT(*) FROM events WHERE kind = ? AND ts >= ?", (kind, float(since_ts))
            )
            return int(cur.fetchone()[0] or 0)

    # ----------------------------------------------------------- API spend
    def log_api(
        self, kind: str, model: str, prompt_tokens: int, completion_tokens: int,
        cache_hit_tokens: int, cache_miss_tokens: int, cost_usd: float, ok: bool = True, ts: float | None = None,
    ) -> None:
        ts = time.time() if ts is None else ts
        with self._lock:
            self._db.execute(
                "INSERT INTO api_usage(ts, kind, model, prompt_tokens, completion_tokens, cache_hit_tokens, "
                "cache_miss_tokens, cost_usd, ok) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    ts, kind, model, int(prompt_tokens), int(completion_tokens),
                    int(cache_hit_tokens), int(cache_miss_tokens), float(cost_usd), 1 if ok else 0,
                ),
            )
            self._db.commit()

    def api_summary(self, start_ts: float) -> dict[str, Any]:
        with self._lock:
            cur = self._db.execute(
                "SELECT COUNT(*) AS calls, COALESCE(SUM(prompt_tokens),0) AS prompt_tokens, "
                "COALESCE(SUM(completion_tokens),0) AS completion_tokens, "
                "COALESCE(SUM(cache_hit_tokens),0) AS cache_hit_tokens, "
                "COALESCE(SUM(cost_usd),0) AS cost_usd FROM api_usage WHERE ts >= ?",
                (float(start_ts),),
            )
            row = cur.fetchone()
        return {
            "calls": int(row["calls"] or 0),
            "prompt_tokens": int(row["prompt_tokens"] or 0),
            "completion_tokens": int(row["completion_tokens"] or 0),
            "total_tokens": int(row["prompt_tokens"] or 0) + int(row["completion_tokens"] or 0),
            "cache_hit_tokens": int(row["cache_hit_tokens"] or 0),
            "cost_usd": float(row["cost_usd"] or 0.0),
        }

    def api_summary_today(self, now_ts: float | None = None) -> dict[str, Any]:
        now_ts = time.time() if now_ts is None else now_ts
        return self.api_summary(day_start_ts(now_ts))

    def api_summary_totals(self) -> dict[str, Any]:
        return self.api_summary(0.0)

    def reset_all_usage(self) -> None:
        with self._lock:
            self._db.execute("DELETE FROM usage_buckets")
            self._db.commit()
