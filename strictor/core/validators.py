"""Structural validation of persisted policy/runtime/pending objects and time fields.

Errors are machine-readable (`FieldError` / `PolicyError` codes); presentation
layers own the wording.
"""

from __future__ import annotations

import re
from typing import Any

from .categories import (
    CATEGORY_ID_RE,
    CATEGORY_KINDS,
    FIXED_CATEGORY_ID,
    MAX_CATEGORIES,
    MAX_CATEGORY_NAME,
    default_categories,
    leisure_category_ids,
)
from .constants import (
    PHYSICAL_DAILY_MAX,
    PHYSICAL_SESSION_MAX,
    PHYSICAL_WEEKLY_MAX,
)
from .errors import PolicyError


class FieldError(ValueError):
    def __init__(self, code: str, **params: Any):
        self.code = code
        self.params = dict(params)
        super().__init__(code)

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "params": self.params}


def fmt_hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def parse_hhmm(value: Any) -> int:
    if not isinstance(value, str):
        raise FieldError("time_not_string")
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", value.strip())
    if not m:
        raise FieldError("time_bad_format", value=value)
    hh, mm = int(m.group(1)), int(m.group(2))
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise FieldError("time_out_of_range", value=value)
    return hh * 60 + mm


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _valid_days(days: Any, *, allow_empty: bool = False) -> list[int]:
    if not isinstance(days, list) or (not days and not allow_empty):
        raise FieldError("days_not_list")
    out: list[int] = []
    for d in days:
        if not _is_int(d) or not 0 <= d <= 6:
            raise FieldError("day_not_int", value=d)
        if d not in out:
            out.append(d)
    return sorted(out)


def validate_window(win: Any) -> dict[str, str]:
    if not isinstance(win, dict):
        raise FieldError("window_not_object")
    s = parse_hhmm(win.get("start"))
    e = parse_hhmm(win.get("end"))
    if s == e:
        raise FieldError("window_equal_bounds")
    return {"start": fmt_hhmm(s), "end": fmt_hhmm(e)}


def validate_schedule(schedule: Any) -> list[dict[str, Any]]:
    if not isinstance(schedule, list):
        raise FieldError("schedule_not_list")
    if len(schedule) > 21:
        raise FieldError("too_many_intervals", max=21)
    out: list[dict[str, Any]] = []
    for iv in schedule:
        if not isinstance(iv, dict):
            raise FieldError("interval_not_object")
        days = _valid_days(iv.get("days"))
        s = parse_hhmm(iv.get("start"))
        e = parse_hhmm(iv.get("end"))
        if s == e:
            raise FieldError("interval_equal_bounds")
        out.append({"days": days, "start": fmt_hhmm(s), "end": fmt_hhmm(e)})
    return out


def minute_in_window(minute: int, win: dict[str, str] | None) -> bool:
    if not win:
        return True
    s = parse_hhmm(win["start"])
    e = parse_hhmm(win["end"])
    if s < e:
        return s <= minute < e
    return minute >= s or minute < e


def schedule_mask(schedule: list[dict[str, Any]]) -> list[bool]:
    mask = [False] * (7 * 1440)
    for iv in schedule:
        s = parse_hhmm(iv["start"])
        e = parse_hhmm(iv["end"])
        total = (e - s) % 1440
        if total == 0:
            continue
        for d in iv["days"]:
            cur = d
            for i in range(total):
                minute = (s + i) % 1440
                if i > 0 and minute == 0:
                    cur = (cur + 1) % 7
                mask[cur * 1440 + minute] = True
    return mask


def validate_allowance_structure(a: Any) -> None:
    if not isinstance(a, dict):
        raise PolicyError("allowance_not_object")
    d = a.get("daily_minutes")
    if not _is_int(d) or not 1 <= d <= PHYSICAL_DAILY_MAX:
        raise PolicyError("invalid_daily_minutes", max=PHYSICAL_DAILY_MAX)
    w = a.get("weekly_minutes")
    if w is not None and (not _is_int(w) or not 1 <= w <= PHYSICAL_WEEKLY_MAX):
        raise PolicyError("invalid_weekly_minutes", max=PHYSICAL_WEEKLY_MAX)
    s = a.get("session_minutes")
    if s is not None and (not _is_int(s) or not 1 <= s <= PHYSICAL_SESSION_MAX):
        raise PolicyError("invalid_session_minutes", max=PHYSICAL_SESSION_MAX)
    v = a.get("max_days_per_week")
    if v is not None and (not _is_int(v) or not 1 <= v <= 7):
        raise PolicyError("invalid_max_days_per_week")
    v = a.get("rest_days_between")
    if v is not None and (not _is_int(v) or not 0 <= v <= 14):
        raise PolicyError("invalid_rest_days_between")
    days = a.get("allowed_days")
    if days is not None:
        try:
            _valid_days(days)
        except FieldError as exc:
            raise PolicyError("invalid_allowed_days", reason=exc.to_dict()) from exc
    win = a.get("window")
    if win is not None:
        try:
            validate_window(win)
        except FieldError as exc:
            raise PolicyError("invalid_window", reason=exc.to_dict()) from exc
    if not isinstance(a.get("note", ""), str):
        raise PolicyError("invalid_allowance_note")


def validate_category_definition(cat: Any) -> dict[str, str]:
    if not isinstance(cat, dict):
        raise PolicyError("category_not_object")
    cid = cat.get("id")
    if not isinstance(cid, str) or not CATEGORY_ID_RE.fullmatch(cid):
        raise PolicyError("invalid_category_id", category=cid)
    name = cat.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > MAX_CATEGORY_NAME:
        raise PolicyError("invalid_category_name", category=cid)
    kind = cat.get("kind")
    if kind not in CATEGORY_KINDS:
        raise PolicyError("invalid_category_kind", category=cid)
    return {"id": cid, "name": name.strip(), "kind": str(kind)}


def validate_categories(categories: Any) -> list[dict[str, str]]:
    if not isinstance(categories, list) or not categories:
        raise PolicyError("categories_not_list")
    if len(categories) > MAX_CATEGORIES:
        raise PolicyError("too_many_categories", max=MAX_CATEGORIES)
    out: list[dict[str, str]] = []
    ids: set[str] = set()
    names: set[str] = set()
    for item in categories:
        norm = validate_category_definition(item)
        if norm["id"] in ids:
            raise PolicyError("duplicate_category_id", category=norm["id"])
        if norm["name"].casefold() in names:
            raise PolicyError("duplicate_category_name", category=norm["name"])
        ids.add(norm["id"])
        names.add(norm["name"].casefold())
        out.append(norm)
    neutral = next((c for c in out if c["id"] == FIXED_CATEGORY_ID), None)
    if neutral is None:
        raise PolicyError("missing_neutral_category")
    if neutral["kind"] != "allowed":
        raise PolicyError("neutral_category_kind")
    return out


def validate_deny_rule_structure(rule: Any, categories: list[dict[str, Any]] | None = None) -> None:
    if not isinstance(rule, dict):
        raise PolicyError("deny_rule_not_object")
    if not isinstance(rule.get("id"), str) or not rule["id"]:
        raise PolicyError("deny_rule_missing_id")
    allowed_targets = set(leisure_category_ids({"categories": categories or default_categories()})) | {"any_leisure"}
    if rule.get("category") not in allowed_targets:
        raise PolicyError("invalid_deny_category")
    days = rule.get("days")
    if days is not None:
        try:
            _valid_days(days)
        except FieldError as exc:
            raise PolicyError("invalid_deny_days", reason=exc.to_dict()) from exc
    if rule.get("window") is not None:
        try:
            validate_window(rule["window"])
        except FieldError as exc:
            raise PolicyError("invalid_deny_window", reason=exc.to_dict()) from exc
    if not isinstance(rule.get("text", ""), str):
        raise PolicyError("invalid_deny_text")


def validate_policy_structure(p: Any) -> None:
    if not isinstance(p, dict):
        raise PolicyError("policy_not_object")
    for key in ("version", "updated_at", "protected_hours", "categories", "allowances", "deny_rules", "history"):
        if key not in p:
            raise PolicyError("policy_missing_field", field=key)
    try:
        validate_schedule(p["protected_hours"])
    except FieldError as exc:
        raise PolicyError("invalid_protected_hours", reason=exc.to_dict()) from exc
    cats = validate_categories(p["categories"])
    leisure = {c["id"] for c in cats if c["kind"] == "leisure"}
    al = p["allowances"]
    if not isinstance(al, dict):
        raise PolicyError("allowances_not_object")
    for cat in sorted(leisure):
        if cat not in al:
            raise PolicyError("allowance_category_missing", category=cat)
        if al[cat] is not None:
            validate_allowance_structure(al[cat])
    for cat in al:
        if cat not in leisure:
            raise PolicyError("allowance_category_unexpected", category=cat)
    if not isinstance(p["deny_rules"], list):
        raise PolicyError("deny_rules_not_list")
    for rule in p["deny_rules"]:
        validate_deny_rule_structure(rule, cats)
    if not isinstance(p["history"], list):
        raise PolicyError("history_not_list")


def validate_runtime_structure(r: Any) -> None:
    if not isinstance(r, dict):
        raise PolicyError("runtime_not_object")
    if r.get("mode") not in ("demo", "strict"):
        raise PolicyError("invalid_runtime_mode")
    if not isinstance(r.get("enabled"), bool):
        raise PolicyError("invalid_runtime_enabled")


def validate_pending_structure(p: Any) -> None:
    if p is None:
        return
    if not isinstance(p, dict):
        raise PolicyError("pending_not_object")
    for key in ("id", "created_ts", "not_before_ts", "cooldown_hours", "ops", "summary"):
        if key not in p:
            raise PolicyError("pending_missing_field", field=key)
    if not isinstance(p["ops"], list) or not p["ops"]:
        raise PolicyError("pending_ops_empty")
