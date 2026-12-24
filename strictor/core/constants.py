"""Domain constants shared by the core modules (no user-facing text)."""

from __future__ import annotations

CATEGORIES = ("work", "education", "gaming", "entertainment", "communication", "neutral")
LEISURE_CATEGORIES = ("gaming", "entertainment")
ALLOWANCE_CATEGORIES = ("gaming", "entertainment")
DENY_CATEGORIES = ("gaming", "entertainment", "any_leisure")

COOLDOWN_KEYS = (
    "cooldowns.relax_hours",
    "cooldowns.schedule_hours",
    "cooldowns.config_relax_hours",
    "cooldowns.strict_exit_hours",
)

PHYSICAL_DAILY_MAX = 1440
PHYSICAL_WEEKLY_MAX = 10080
PHYSICAL_SESSION_MAX = 1440
