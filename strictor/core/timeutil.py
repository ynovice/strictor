"""Local-time helpers used by the domain logic, monitor and usage accounting."""

from __future__ import annotations

from datetime import datetime, timedelta


def local_dt(ts: float) -> datetime:
    return datetime.fromtimestamp(ts).astimezone()


def day_start_ts(ts: float) -> float:
    d = local_dt(ts)
    return d.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def week_start_ts(ts: float) -> float:
    """Start of the rolling 7-day window ending with today (inclusive)."""
    d = local_dt(ts)
    start = (d - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
    return start.timestamp()
