"""Domain constants shared by the core modules (no user-facing text)."""

from __future__ import annotations

from .categories import DEFAULT_CATEGORY_IDS, DEFAULT_LEISURE_IDS

# Shipped default identifiers; runtime policy uses the user-editable list in
# `policy["categories"]` (see categories.py). These tuples describe defaults.
CATEGORIES = DEFAULT_CATEGORY_IDS
LEISURE_CATEGORIES = DEFAULT_LEISURE_IDS
ALLOWANCE_CATEGORIES = DEFAULT_LEISURE_IDS
DENY_CATEGORIES = DEFAULT_LEISURE_IDS + ("any_leisure",)

COOLDOWN_KEYS = ("cooldowns.hours",)

PHYSICAL_DAILY_MAX = 1440
PHYSICAL_WEEKLY_MAX = 10080
PHYSICAL_SESSION_MAX = 1440
