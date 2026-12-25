"""User-editable activity categories.

Categories live in the signed policy document (`policy["categories"]`) so the
classifier can only choose from the currently presented list and every policy
operation validates against the same data.  The `neutral` category is fixed:
it always exists, is always allowed and cannot be removed.
"""

from __future__ import annotations

import copy
import re
from typing import Any

CATEGORY_KINDS = ("leisure", "allowed")
FIXED_CATEGORY_ID = "neutral"
OLD_NEUTRAL_NAMES = ("\u041d\u0435\u0439\u0442\u0440\u0430\u043b\u044c\u043d\u043e\u0435", "\u041d\u0435\u0439\u0442\u0440\u0430\u043b\u044c\u043d\u0430\u044f")
MAX_CATEGORIES = 30
MAX_CATEGORY_NAME = 40

DEFAULT_CATEGORIES: list[dict[str, str]] = [
    {"id": "gaming", "name": "\u0418\u0433\u0440\u044b", "kind": "leisure"},
    {"id": "entertainment", "name": "\u0420\u0430\u0437\u0432\u043b\u0435\u0447\u0435\u043d\u0438\u044f", "kind": "leisure"},
    {"id": "music", "name": "\u041c\u0443\u0437\u044b\u043a\u0430", "kind": "leisure"},
    {"id": "education", "name": "\u041e\u0431\u0440\u0430\u0437\u043e\u0432\u0430\u043d\u0438\u0435", "kind": "allowed"},
    {"id": "work", "name": "\u0420\u0430\u0431\u043e\u0442\u0430", "kind": "allowed"},
    {"id": "communication", "name": "\u041e\u0431\u0449\u0435\u043d\u0438\u0435", "kind": "allowed"},
    {"id": "neutral", "name": "\u0412\u043d\u0435 \u043a\u0430\u0442\u0435\u0433\u043e\u0440\u0438\u0439", "kind": "allowed"},
]

# Shipped default set before "communication" was added; untouched policies with
# exactly this list are upgraded once on load.
LEGACY_DEFAULT_CATEGORY_IDS: tuple[str, ...] = (
    "gaming", "entertainment", "music", "education", "work", "neutral",
)

DEFAULT_CATEGORY_IDS: tuple[str, ...] = tuple(c["id"] for c in DEFAULT_CATEGORIES)
DEFAULT_LEISURE_IDS: tuple[str, ...] = tuple(c["id"] for c in DEFAULT_CATEGORIES if c["kind"] == "leisure")
CUSTOM_ID_RE = re.compile(r"^custom_(\d+)$")
CATEGORY_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")

_DEFAULT_DESCRIPTIONS = {
    "work": (
        "job or study obligations: documents, spreadsheets, slides, work email, work chat/meetings, "
        "coding, design, engineering tools, dashboards, admin/banking, job-related research, writing."
    ),
    "education": (
        "consuming learning content: lectures, tutorials, full courses, how-to guides and repair/DIY/"
        "home-improvement instructions, programming/IT courses and lessons, language lessons, science or "
        "history documentaries and explainers, educational articles/textbooks. Educational videos on "
        "YouTube, VK Video, Rutube or any other platform belong here when the substance is learning."
    ),
    "gaming": (
        "playing a video game or sitting in a game client/gameplay (in-game menus, active gameplay, game "
        "launcher while launching/playing). Browsing a game store/shop is entertainment unless actively "
        "in a game."
    ),
    "entertainment": (
        "passive leisure: non-educational videos (vlogs, shorts/reels, memes, reactions, pranks, gaming "
        "streams, movies, series, anime, sports highlights, political talk/gossip), social media feeds "
        "(TikTok, Instagram, Reddit, X/Twitter, Facebook and similar), endless news/clickbait browsing, "
        "online window-shopping, gossip, forums, endless scrolling."
    ),
    "music": (
        "listening to music as the primary activity: music streaming apps/players (Yandex Music, "
        "Spotify, VK Music, Apple Music, SoundCloud and similar), playlists, albums, songs, music "
        "videos, concert/live performance streams. Background music while doing something else does not "
        "make a work/education screen music."
    ),
    "communication": (
        "real person-to-person messaging/calls: chatting with friends/family in a messenger, a video call, SMS."
    ),
    "neutral": (
        "OS settings, file manager, utilities, maps/navigation, minor benign screens, lock/boot screens, "
        "loading/empty/error screens, or anything clearly not leisure that fits nowhere else."
    ),
}


def default_categories() -> list[dict[str, str]]:
    return [dict(c) for c in DEFAULT_CATEGORIES]


def default_allowances(categories: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    cats = DEFAULT_CATEGORIES if categories is None else categories
    return {c["id"]: None for c in cats if c.get("kind") == "leisure"}


def policy_categories(policy: Any) -> list[dict[str, Any]]:
    """Categories from a policy dict, falling back to the shipped defaults."""
    raw = policy.get("categories") if isinstance(policy, dict) else None
    if not isinstance(raw, list):
        return default_categories()
    out: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            out.append(item)
    return out or default_categories()


def category_by_id(policy: Any, category: str) -> dict[str, Any] | None:
    for item in policy_categories(policy):
        if item.get("id") == category:
            return item
    return None


def category_ids(policy: Any) -> list[str]:
    return [str(c.get("id")) for c in policy_categories(policy)]


def leisure_categories(policy: Any) -> list[dict[str, Any]]:
    return [c for c in policy_categories(policy) if c.get("kind") == "leisure"]


def leisure_category_ids(policy: Any) -> list[str]:
    return [str(c.get("id")) for c in leisure_categories(policy)]


def allowed_category_ids(policy: Any) -> list[str]:
    return [str(c.get("id")) for c in policy_categories(policy) if c.get("kind") != "leisure"]


def is_leisure(policy: Any, category: str) -> bool:
    item = category_by_id(policy, category)
    return bool(item and item.get("kind") == "leisure")


def category_label(policy: Any, category: str, fallback: str | None = None) -> str:
    item = category_by_id(policy, category)
    if item and isinstance(item.get("name"), str) and item["name"].strip():
        return item["name"].strip()
    if fallback is not None:
        return fallback
    for c in DEFAULT_CATEGORIES:
        if c["id"] == category:
            return c["name"]
    return category


def category_descriptions(policy: Any) -> list[tuple[str, str, str]]:
    """(id, display name, English classifier description) for every active category."""
    out: list[tuple[str, str, str]] = []
    for item in policy_categories(policy):
        cid = str(item.get("id"))
        name = str(item.get("name") or cid)
        desc = _DEFAULT_DESCRIPTIONS.get(cid)
        if not desc:
            desc = (
                f"content that clearly belongs to the user-defined category «{name}» "
                f"(id {cid}). Use it only when the visible activity unmistakably matches this category."
            )
        out.append((cid, name, desc))
    return out


def resolve_category(policy: Any, raw: Any) -> dict[str, Any] | None:
    """Find a category by id or case-insensitive display name."""
    if not isinstance(raw, str):
        return None
    needle = raw.strip()
    if not needle:
        return None
    low = needle.casefold()
    cats = policy_categories(policy)
    for item in cats:
        if item.get("id") == needle:
            return item
    for item in cats:
        if str(item.get("name", "")).strip().casefold() == low:
            return item
    return None


def next_custom_category_id(categories: list[dict[str, Any]]) -> str:
    used = {str(c.get("id")) for c in categories}
    n = 1
    while f"custom_{n}" in used:
        n += 1
    return f"custom_{n}"


def is_fixed_category(category: dict[str, Any] | None) -> bool:
    return bool(category and category.get("id") == FIXED_CATEGORY_ID)


def ensure_policy_categories(policy: dict[str, Any]) -> bool:
    """Migrate an old policy without `categories` to the current defaults.

    Adds missing allowance slots for every controlled category, drops stale
    allowance keys that no longer belong to a controlled category, and makes
    sure the fixed `neutral` category exists. Returns True when changed.
    """
    if not isinstance(policy, dict):
        return False
    changed = False
    cats = policy.get("categories")
    if not isinstance(cats, list) or not cats:
        policy["categories"] = default_categories()
        cats = policy["categories"]
        changed = True
    if isinstance(cats, list) and all(isinstance(c, dict) and isinstance(c.get("id"), str) for c in cats):
        if tuple(c["id"] for c in cats) == LEGACY_DEFAULT_CATEGORY_IDS:
            comm = next(c for c in DEFAULT_CATEGORIES if c["id"] == "communication")
            neutral_idx = next(i for i, c in enumerate(cats) if c["id"] == FIXED_CATEGORY_ID)
            cats.insert(neutral_idx, dict(comm))
            changed = True
        ids = {c["id"] for c in cats}
        if FIXED_CATEGORY_ID not in ids:
            fixed = next(c for c in DEFAULT_CATEGORIES if c["id"] == FIXED_CATEGORY_ID)
            cats.append(dict(fixed))
            changed = True
        neutral = next((c for c in cats if c.get("id") == FIXED_CATEGORY_ID), None)
        if isinstance(neutral, dict) and str(neutral.get("name") or "").strip() in OLD_NEUTRAL_NAMES:
            neutral["name"] = "\u0412\u043d\u0435 \u043a\u0430\u0442\u0435\u0433\u043e\u0440\u0438\u0439"
            changed = True
        leisure_ids = [c["id"] for c in cats if c.get("kind") == "leisure"]
        al = policy.get("allowances")
        if not isinstance(al, dict):
            policy["allowances"] = {}
            al = policy["allowances"]
            changed = True
        for cid in leisure_ids:
            if cid not in al:
                al[cid] = None
                changed = True
        for key in list(al.keys()):
            if key not in leisure_ids:
                del al[key]
                changed = True
    return changed
