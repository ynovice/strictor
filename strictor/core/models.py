"""Core state model and defaults."""

from __future__ import annotations

import copy
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any


def now_iso(ts: float | None = None) -> str:
    return datetime.fromtimestamp(time.time() if ts is None else ts).astimezone().isoformat(timespec="seconds")


def default_protected_hours() -> list[dict[str, Any]]:
    return [{"days": [0, 1, 2, 3, 4], "start": "09:00", "end": "18:00"}]


def default_policy(protected_hours: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    from .categories import default_allowances, default_categories

    return {
        "version": 1,
        "updated_at": "",
        "protected_hours": copy.deepcopy(protected_hours if protected_hours is not None else default_protected_hours()),
        "categories": default_categories(),
        "allowances": default_allowances(),
        "deny_rules": [],
        "history": [],
    }


def default_runtime() -> dict[str, Any]:
    return {"mode": "demo", "enabled": True, "created_at": ""}


@dataclass
class State:
    config: dict[str, Any]
    policy: dict[str, Any]
    runtime: dict[str, Any]
    pending: dict[str, Any] | None = None

    def copy(self) -> "State":
        return State(
            config=copy.deepcopy(self.config),
            policy=copy.deepcopy(self.policy),
            runtime=copy.deepcopy(self.runtime),
            pending=copy.deepcopy(self.pending),
        )
