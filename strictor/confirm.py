"""Stoic-quote confirmation helpers.

Every protected confirmation asks the user to retype a randomly chosen stoic
quote.  Comparison ignores case, е/ё, punctuation and extra whitespace.
"""
from __future__ import annotations

import re
from typing import Any

from .content import pick_quote


def normalize_quote(text: str) -> str:
    t = (text or "").strip().lower().replace("ё", "е")
    t = re.sub(r"[^\w\s]", " ", t, flags=re.UNICODE)
    return re.sub(r"\s+", " ", t).strip()


def quote_matches(expected: str, typed: str) -> bool:
    n = normalize_quote(typed)
    return bool(n) and n == normalize_quote(expected)


def quote_from_config(config: dict[str, Any], exclude: str | None = None) -> dict[str, str]:
    c = config.get("confirmation", {})
    return pick_quote(int(c.get("quote_min_chars", 30)), int(c.get("quote_max_chars", 180)), exclude=exclude)
