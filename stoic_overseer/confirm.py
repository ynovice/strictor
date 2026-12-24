"""Stoic-quote confirmation helpers.

Every protected confirmation asks the user to retype a randomly chosen stoic
quote.  Comparison ignores case, е/ё, punctuation and extra whitespace.
"""

from __future__ import annotations

import re
import secrets
from typing import Any, Callable

from .content import pick_quote
from .presentation import FIGMA_AMBER, FIGMA_GREEN, FIGMA_RED, colors_enabled, styled_text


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


def format_quote_prompt(title: str, quote: dict[str, str]) -> str:
    lines = [""]
    if title:
        lines.append(title)
        lines.append("")
    lines.append("    «" + quote["text"] + "»")
    lines.append("    — " + quote["author"])
    lines.append("")
    return "\n".join(lines)


def quote_confirm_local(
    title: str,
    config: dict[str, Any],
    *,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
    max_attempts: int | None = None,
) -> bool:
    """Show a quote and require retyping it.  Returns True only on a match."""
    quote = quote_from_config(config)
    max_tries = int(max_attempts if max_attempts is not None else config.get("confirmation", {}).get("max_attempts", 5))
    color = colors_enabled()
    print_fn(format_quote_prompt(title, quote))
    for attempt in range(1, max_tries + 1):
        try:
            typed = input_fn("Введите цитату: ")
        except (EOFError, KeyboardInterrupt):
            print_fn(styled_text("\nПодтверждение отменено.", FIGMA_AMBER, color=color))
            return False
        if quote_matches(quote["text"], typed):
            print_fn(styled_text("Цитата совпала.", FIGMA_GREEN, color=color))
            return True
        left = max_tries - attempt
        if left > 0:
            print_fn(styled_text(
                f"Цитата не совпала. Попробуйте ещё раз (попытка {attempt + 1} из {max_tries}): ",
                FIGMA_RED, color=color,
            ))
        else:
            print_fn(styled_text("Попытки исчерпаны. Действие отменено.", FIGMA_RED, color=color))
    return False
