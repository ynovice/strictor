"""Rules, quotas, unified change plans (rules + config + cooldowns + mode + off) and pending changes.

The module is deliberately free of user-facing prose: change plans and policy
decisions are returned as structured effects / issues / reason codes that the
presentation layer renders for the chosen interface and language.
"""

from __future__ import annotations

import copy
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from .config import (
    CONFIG_SCHEMA,
    ConfigError,
    get_cfg,
    normalize_config_value,
    set_cfg,
)
from .categories import (
    CATEGORY_ID_RE,
    CATEGORY_KINDS,
    MAX_CATEGORIES,
    MAX_CATEGORY_NAME,
    category_ids,
    category_label,
    is_fixed_category,
    is_leisure,
    leisure_category_ids,
    next_custom_category_id,
    resolve_category,
)
from .constants import (
    PHYSICAL_DAILY_MAX,
    PHYSICAL_SESSION_MAX,
    PHYSICAL_WEEKLY_MAX,
)
from .errors import PolicyError
from .models import State, now_iso
from .timeutil import day_start_ts, local_dt, week_start_ts  # noqa: F401  (re-exported for callers)
from .validators import (
    FieldError,
    _is_int,
    _valid_days,
    fmt_hhmm,
    minute_in_window,
    parse_hhmm,
    schedule_mask,
    validate_schedule,
    validate_window,
)


@dataclass
class Issue:
    code: str
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "params": dict(self.params)}


@dataclass
class Effect:
    index: int
    op: str
    kind: str  # tighten | relax | neutral | noop
    code: str
    params: dict[str, Any] = field(default_factory=dict)
    cooldown_hours: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "op": self.op,
            "kind": self.kind,
            "code": self.code,
            "params": copy.deepcopy(self.params),
            "cooldown_hours": self.cooldown_hours,
        }


@dataclass
class ChangePlan:
    valid: bool
    issues: list[Issue] = field(default_factory=list)
    effects: list[Effect] = field(default_factory=list)
    cleaned_ops: list[dict[str, Any]] = field(default_factory=list)
    new_config: dict[str, Any] | None = None
    new_policy: dict[str, Any] | None = None
    new_runtime: dict[str, Any] | None = None
    requires_cooling: bool = False
    cooldown_hours: float = 0.0

    @property
    def has_changes(self) -> bool:
        return any(e.kind != "noop" for e in self.effects)

    @property
    def has_relaxation(self) -> bool:
        return any(e.kind == "relax" for e in self.effects)

    @property
    def has_tightening(self) -> bool:
        return any(e.kind in ("tighten", "neutral") for e in self.effects)

    def kinds(self) -> list[str]:
        return sorted({e.kind for e in self.effects})


# ---------------------------------------------------------------------------
# Change classification
# ---------------------------------------------------------------------------


def mask_subset(a: list[bool], b: list[bool]) -> bool:
    return all((not x) or y for x, y in zip(a, b))


def allowance_mask(a: dict[str, Any]) -> list[bool]:
    days = a.get("allowed_days")
    allowed_days = set(days) if days is not None else set(range(7))
    win = a.get("window")
    mask = [False] * (7 * 1440)
    for d in range(7):
        if d not in allowed_days:
            continue
        base = d * 1440
        if not win:
            for m in range(1440):
                mask[base + m] = True
        else:
            for m in range(1440):
                if minute_in_window(m, win):
                    mask[base + m] = True
    return mask


def _next_deny_id(policy: dict[str, Any]) -> str:
    mx = 0
    for r in policy.get("deny_rules", []):
        m = re.fullmatch(r"d(\d+)", str(r.get("id", "")))
        if m:
            mx = max(mx, int(m.group(1)))
    return f"d{mx + 1}"


def _eff_rest(a: dict[str, Any]) -> int:
    v = a.get("rest_days_between")
    return int(v) if v is not None else 0


def _eff_max_days(a: dict[str, Any]) -> int:
    v = a.get("max_days_per_week")
    return int(v) if v is not None else 7


def classify_allowance_diff(old: dict[str, Any], new: dict[str, Any]) -> tuple[str, list[str], list[str]]:
    """Compare two allowances. Returns (kind, tightened_codes, loosened_codes)."""
    stricter: list[str] = []
    looser: list[str] = []

    def cmp_num(code: str, ov: int, nv: int, stricter_is_lower: bool = True) -> None:
        if ov == nv:
            return
        if stricter_is_lower:
            (looser if nv > ov else stricter).append(code)
        else:
            (looser if nv < ov else stricter).append(code)

    cmp_num("daily_limit", int(old["daily_minutes"]), int(new["daily_minutes"]))
    cmp_num("rest_days", _eff_rest(old), _eff_rest(new), stricter_is_lower=False)
    cmp_num("max_days", _eff_max_days(old), _eff_max_days(new))

    for code, key in (("weekly_limit", "weekly_minutes"), ("session_limit", "session_minutes")):
        ov, nv = old.get(key), new.get(key)
        if ov is None and nv is None:
            continue
        if ov is None and nv is not None:
            stricter.append(code)  # unlimited -> limited
        elif ov is not None and nv is None:
            looser.append(code)  # limited -> unlimited
        elif int(nv) != int(ov):
            (looser if int(nv) > int(ov) else stricter).append(code)

    om = allowance_mask(old)
    nm = allowance_mask(new)
    if nm != om:
        if mask_subset(nm, om):
            stricter.append("available_time")
        elif mask_subset(om, nm):
            looser.append("available_time")
        else:
            looser.append("available_time_mixed")

    if looser:
        return "relax", stricter, looser
    if stricter:
        return "tighten", stricter, looser
    return "noop", stricter, looser


def _classify_config_effect(work_config: dict[str, Any], key: str, old: Any, new: Any) -> tuple[str, float, str, dict[str, Any]]:
    spec = CONFIG_SCHEMA[key]
    direction = spec["direction"]
    cfg_relax = float(work_config["cooldowns"]["hours"])
    params: dict[str, Any] = {"key": key, "old": copy.deepcopy(old), "new": copy.deepcopy(new)}
    if old == new:
        return "noop", 0.0, "config_unchanged", params
    if direction == "cooldown":
        if new > old:
            return "tighten", 0.0, "config_tightened", params
        params["old_cooldown_hours"] = float(old)
        return "relax", float(old), "config_relaxed_cooldown", params
    if direction == "up_tight":
        if new > old:
            return "tighten", 0.0, "config_tightened", params
        return "relax", cfg_relax, "config_relaxed", params
    if direction == "down_tight":
        if new < old:
            return "tighten", 0.0, "config_tightened", params
        return "relax", cfg_relax, "config_relaxed", params
    if direction == "bool_true_tight":
        if new:
            return "tighten", 0.0, "config_tightened", params
        return "relax", cfg_relax, "config_relaxed", params
    if direction == "trusted":
        old_set, new_set = set(old), set(new)
        added = sorted(new_set - old_set)
        removed = sorted(old_set - new_set)
        params["added"] = added
        params["removed"] = removed
        if added:
            return "relax", cfg_relax, "config_relaxed", params
        if removed:
            return "tighten", 0.0, "config_tightened", params
        return "noop", 0.0, "config_unchanged", params
    if direction == "neutral":
        return "neutral", 0.0, "config_neutral", params
    return "noop", 0.0, "config_unchanged", params


class _OpAbort(Exception):
    def __init__(self, code: str, **params: Any):
        self.code = code
        self.params = params
        super().__init__(code)


def _field_reason(exc: FieldError) -> dict[str, Any]:
    return {"code": exc.code, "params": exc.params}


def validate_ops(
    config: dict[str, Any],
    policy: dict[str, Any],
    runtime: dict[str, Any],
    ops: Any,
    now_ts: float | None = None,
) -> ChangePlan:
    now_ts = time.time() if now_ts is None else now_ts
    if not isinstance(ops, list):
        return ChangePlan(False, issues=[Issue("ops_not_list")])
    if len(ops) > 20:
        return ChangePlan(False, issues=[Issue("too_many_ops", {"max": 20})])

    issues: list[Issue] = []
    effects: list[Effect] = []
    cleaned: list[dict[str, Any]] = []
    wc = copy.deepcopy(config)
    wp = copy.deepcopy(policy)
    wr = copy.deepcopy(runtime)

    def cooldown_hours() -> float:
        return float(wc["cooldowns"]["hours"])

    def cat_params(cat: str, **extra: Any) -> dict[str, Any]:
        params: dict[str, Any] = {"category": cat, "category_name": category_label(wp, cat)}
        params.update(extra)
        return params

    for idx, op in enumerate(ops):
        if not isinstance(op, dict):
            issues.append(Issue("op_not_object", {"index": idx, "op": None}))
            continue
        kind_op = op.get("op")
        try:
            if kind_op == "set_allowance":
                cat = op.get("category")
                if cat not in leisure_category_ids(wp):
                    raise _OpAbort("invalid_allowance_category")
                daily = op.get("daily_minutes")
                if not _is_int(daily) or not 0 <= daily <= PHYSICAL_DAILY_MAX:
                    raise _OpAbort("invalid_daily_minutes", min=0, max=PHYSICAL_DAILY_MAX)
                note = op.get("note", "")
                if note is None:
                    note = ""
                if not isinstance(note, str):
                    raise _OpAbort("invalid_note")
                note = note.strip()[:200]
                old = wp["allowances"].get(cat)
                if daily == 0:
                    cleaned.append({"op": "set_allowance", "category": cat, "daily_minutes": 0, "note": note})
                    if old is None:
                        effects.append(Effect(idx, kind_op, "noop", "allowance_absent_noop", cat_params(cat)))
                    else:
                        wp["allowances"][cat] = None
                        effects.append(Effect(idx, kind_op, "tighten", "allowance_revoked", cat_params(cat)))
                    continue

                weekly = op.get("weekly_minutes")
                if weekly is not None and (not _is_int(weekly) or not 1 <= weekly <= PHYSICAL_WEEKLY_MAX):
                    raise _OpAbort("invalid_weekly_minutes", max=PHYSICAL_WEEKLY_MAX)
                session = op.get("session_minutes")
                if session is not None and (not _is_int(session) or not 1 <= session <= PHYSICAL_SESSION_MAX):
                    raise _OpAbort("invalid_session_minutes", max=PHYSICAL_SESSION_MAX)
                max_days = op.get("max_days_per_week")
                if max_days is not None and (not _is_int(max_days) or not 1 <= max_days <= 7):
                    raise _OpAbort("invalid_max_days_per_week", min=1, max=7)
                rest = op.get("rest_days_between")
                if rest is not None and (not _is_int(rest) or not 0 <= rest <= 14):
                    raise _OpAbort("invalid_rest_days_between", min=0, max=14)
                days = op.get("allowed_days")
                if days is not None:
                    try:
                        days = _valid_days(days)
                    except FieldError as exc:
                        raise _OpAbort("invalid_allowed_days", reason=_field_reason(exc)) from exc
                win = op.get("window")
                if win is not None:
                    try:
                        win = validate_window(win)
                    except FieldError as exc:
                        raise _OpAbort("invalid_window", reason=_field_reason(exc)) from exc

                new_a = {
                    "daily_minutes": daily,
                    "weekly_minutes": weekly,
                    "session_minutes": session,
                    "max_days_per_week": max_days,
                    "rest_days_between": rest,
                    "allowed_days": days,
                    "window": win,
                    "note": note,
                    "created_at": (old or {}).get("created_at") or now_iso(now_ts),
                    "updated_at": now_iso(now_ts),
                }
                cleaned.append(
                    {
                        "op": "set_allowance",
                        "category": cat,
                        **{
                            k: new_a[k]
                            for k in (
                                "daily_minutes", "weekly_minutes", "session_minutes", "max_days_per_week",
                                "rest_days_between", "allowed_days", "window", "note",
                            )
                        },
                    }
                )
                wp["allowances"][cat] = new_a
                if old is None:
                    effects.append(
                        Effect(idx, kind_op, "relax", "allowance_granted", cat_params(cat, allowance=new_a), cooldown_hours())
                    )
                else:
                    kind, _stricter, looser = classify_allowance_diff(old, new_a)
                    if kind == "noop":
                        effects.append(Effect(idx, kind_op, "noop", "allowance_unchanged", cat_params(cat)))
                    elif kind == "tighten":
                        effects.append(Effect(idx, kind_op, "tighten", "allowance_tightened", cat_params(cat, allowance=new_a)))
                    else:
                        effects.append(
                            Effect(
                                idx, kind_op, "relax", "allowance_relaxed",
                                cat_params(cat, allowance=new_a, looser=looser), cooldown_hours(),
                            )
                        )

            elif kind_op == "remove_allowance":
                cat = op.get("category")
                if cat not in leisure_category_ids(wp):
                    raise _OpAbort("invalid_allowance_category")
                cleaned.append({"op": "remove_allowance", "category": cat})
                if wp["allowances"].get(cat) is None:
                    effects.append(Effect(idx, kind_op, "noop", "allowance_absent_noop", cat_params(cat)))
                else:
                    wp["allowances"][cat] = None
                    effects.append(Effect(idx, kind_op, "tighten", "allowance_revoked", cat_params(cat)))

            elif kind_op == "add_deny":
                cat = op.get("category")
                if cat not in set(leisure_category_ids(wp)) | {"any_leisure"}:
                    raise _OpAbort("invalid_deny_category")
                days = op.get("days")
                if days is not None:
                    try:
                        days = _valid_days(days)
                    except FieldError as exc:
                        raise _OpAbort("invalid_deny_days", reason=_field_reason(exc)) from exc
                win = op.get("window")
                if win is not None:
                    try:
                        win = validate_window(win)
                    except FieldError as exc:
                        raise _OpAbort("invalid_deny_window", reason=_field_reason(exc)) from exc
                hint = op.get("content_hint", "")
                if hint is None:
                    hint = ""
                if not isinstance(hint, str) or len(hint) > 300:
                    raise _OpAbort("invalid_content_hint")
                text = op.get("text", "")
                if not isinstance(text, str):
                    raise _OpAbort("invalid_deny_text")
                text = text.strip()[:300]
                if not text:
                    raise _OpAbort("empty_deny_text")
                existing_ids = {r["id"] for r in wp["deny_rules"]}
                rid = op.get("id")
                if not (isinstance(rid, str) and rid and rid not in existing_ids):
                    rid = _next_deny_id(wp)
                rule = {
                    "id": rid, "category": cat, "days": days, "window": win,
                    "content_hint": hint.strip(), "text": text, "created_at": now_iso(now_ts),
                }
                wp["deny_rules"].append(rule)
                cleaned.append({"op": "add_deny", **{k: rule[k] for k in ("id", "category", "days", "window", "content_hint", "text")}})
                effects.append(Effect(idx, kind_op, "tighten", "deny_added", {"id": rid, "text": text}))

            elif kind_op == "remove_deny":
                rid = op.get("id")
                match = next((r for r in wp["deny_rules"] if r["id"] == rid), None)
                if match is None:
                    raise _OpAbort("deny_rule_not_found", id=rid)
                wp["deny_rules"] = [r for r in wp["deny_rules"] if r["id"] != rid]
                cleaned.append({"op": "remove_deny", "id": rid})
                effects.append(Effect(idx, kind_op, "relax", "deny_removed", {"id": rid, "text": match["text"]}, cooldown_hours()))

            elif kind_op == "add_category":
                raw_name = op.get("name")
                if not isinstance(raw_name, str):
                    raise _OpAbort("invalid_category_name")
                name = re.sub(r"\s+", " ", raw_name).strip()
                if not name or len(name) > MAX_CATEGORY_NAME or any(ord(ch) < 32 for ch in name):
                    raise _OpAbort("invalid_category_name", max=MAX_CATEGORY_NAME)
                kind = op.get("kind", "leisure")
                if kind not in CATEGORY_KINDS:
                    raise _OpAbort("invalid_category_kind")
                if len(wp["categories"]) >= MAX_CATEGORIES:
                    raise _OpAbort("too_many_categories", max=MAX_CATEGORIES)
                if any(str(c.get("name", "")).casefold() == name.casefold() for c in wp["categories"]):
                    raise _OpAbort("category_exists", name=name)
                cid = op.get("id")
                if cid is not None:
                    if not isinstance(cid, str) or not CATEGORY_ID_RE.fullmatch(cid):
                        raise _OpAbort("invalid_category_id", id=cid)
                    if any(c.get("id") == cid for c in wp["categories"]):
                        raise _OpAbort("category_exists", id=cid)
                else:
                    cid = next_custom_category_id(wp["categories"])
                new_cat = {"id": cid, "name": name, "kind": kind}
                wp["categories"].append(new_cat)
                if kind == "leisure":
                    wp["allowances"].setdefault(cid, None)
                cleaned.append({"op": "add_category", "id": cid, "name": name, "kind": kind})
                params = {"id": cid, "name": name, "kind": kind}
                if kind == "allowed":
                    effects.append(
                        Effect(idx, kind_op, "relax", "category_added_allowed", params, cooldown_hours())
                    )
                else:
                    effects.append(Effect(idx, kind_op, "tighten", "category_added_leisure", params))

            elif kind_op == "remove_category":
                raw = op.get("id")
                if raw is None:
                    raw = op.get("category")
                if raw is None:
                    raw = op.get("name")
                match = resolve_category(wp, raw)
                if match is None:
                    raise _OpAbort("category_not_found", id=raw)
                cid = str(match["id"])
                name = str(match.get("name") or cid)
                kind = str(match.get("kind") or "allowed")
                if is_fixed_category(match):
                    raise _OpAbort("category_protected", id=cid)
                wp["categories"] = [c for c in wp["categories"] if c.get("id") != cid]
                wp["allowances"].pop(cid, None)
                removed_rules = [r["id"] for r in wp["deny_rules"] if r.get("category") == cid]
                if removed_rules:
                    wp["deny_rules"] = [r for r in wp["deny_rules"] if r.get("category") != cid]
                cleaned.append({"op": "remove_category", "id": cid})
                params = {"id": cid, "name": name, "kind": kind, "removed_deny_rules": removed_rules}
                if kind == "leisure":
                    effects.append(
                        Effect(idx, kind_op, "relax", "category_removed_leisure", params, cooldown_hours())
                    )
                else:
                    effects.append(Effect(idx, kind_op, "tighten", "category_removed_allowed", params))

            elif kind_op == "set_protected_hours":
                try:
                    new_sched = validate_schedule(op.get("schedule"))
                except FieldError as exc:
                    raise _OpAbort("invalid_protected_schedule", reason=_field_reason(exc)) from exc
                old_mask = schedule_mask(wp["protected_hours"])
                new_mask = schedule_mask(new_sched)
                cleaned.append({"op": "set_protected_hours", "schedule": new_sched})
                if new_mask == old_mask:
                    effects.append(Effect(idx, kind_op, "noop", "protected_hours_unchanged"))
                elif mask_subset(old_mask, new_mask):
                    wp["protected_hours"] = new_sched
                    effects.append(Effect(idx, kind_op, "tighten", "protected_hours_extended"))
                else:
                    wp["protected_hours"] = new_sched
                    effects.append(
                        Effect(idx, kind_op, "relax", "protected_hours_relaxed", {}, cooldown_hours())
                    )

            elif kind_op == "set_config":
                key = op.get("key")
                if not isinstance(key, str) or key not in CONFIG_SCHEMA:
                    raise _OpAbort("unknown_config_key", key=key)
                spec = CONFIG_SCHEMA[key]
                if not spec.get("editable"):
                    raise _OpAbort("fixed_config_key", key=key)
                try:
                    new_val = normalize_config_value(key, op.get("value"))
                except ConfigError as exc:
                    raise _OpAbort("invalid_config_value", key=key, issues=[i.to_dict() for i in exc.issues]) from exc
                if key == "monitor.trusted_processes":
                    new_val = sorted(new_val)
                old_val = copy.deepcopy(get_cfg(wc, key))
                cleaned.append({"op": "set_config", "key": key, "value": new_val})
                kind, cd, code, params = _classify_config_effect(wc, key, old_val, new_val)
                set_cfg(wc, key, new_val)
                effects.append(Effect(idx, kind_op, kind, code, params, cd))

            elif kind_op == "set_mode":
                target = op.get("mode")
                if target not in ("strict", "demo"):
                    raise _OpAbort("invalid_mode")
                cur = wr["mode"]
                cleaned.append({"op": "set_mode", "mode": target})
                if target == "strict":
                    if cur == "strict":
                        effects.append(Effect(idx, kind_op, "noop", "mode_unchanged", {"mode": "strict"}))
                    else:
                        wr["mode"] = "strict"
                        wr["enabled"] = True
                        effects.append(Effect(idx, kind_op, "tighten", "mode_tightened", {"mode": "strict"}))
                else:  # demo
                    if cur == "demo":
                        effects.append(Effect(idx, kind_op, "noop", "mode_unchanged", {"mode": "demo"}))
                    else:
                        cd = cooldown_hours()
                        wr["mode"] = "demo"
                        effects.append(Effect(idx, kind_op, "relax", "mode_relaxed", {"mode": "demo"}, cd))

            elif kind_op == "control_off":
                cleaned.append({"op": "control_off"})
                if not wr.get("enabled", True):
                    effects.append(Effect(idx, kind_op, "noop", "control_off_noop"))
                else:
                    cd = cooldown_hours()
                    was_mode = wr["mode"]
                    wr["mode"] = "demo"
                    wr["enabled"] = False
                    effects.append(Effect(idx, kind_op, "relax", "control_off_relaxed", {"was_mode": was_mode}, cd))

            else:
                raise _OpAbort("unknown_op", op=kind_op)
        except _OpAbort as exc:
            issues.append(Issue(exc.code, {"index": idx, "op": kind_op, **exc.params}))

    valid = not issues
    requires_cd = False
    cd_hours = 0.0
    if valid:
        for e in effects:
            if e.kind == "relax":
                requires_cd = True
                cd_hours = max(cd_hours, float(e.cooldown_hours))
    return ChangePlan(
        valid=valid,
        issues=issues,
        effects=effects,
        cleaned_ops=cleaned if valid else [],
        new_config=wc if valid else None,
        new_policy=wp if valid else None,
        new_runtime=wr if valid else None,
        requires_cooling=requires_cd,
        cooldown_hours=cd_hours,
    )


def _append_history(policy: dict[str, Any], kind: str, summary: str, ops: list[dict[str, Any]] | None, now_ts: float, source: str) -> None:
    policy.setdefault("history", []).append(
        {"ts": now_iso(now_ts), "ts_unix": now_ts, "kind": kind, "summary": summary, "ops": ops or [], "source": source}
    )
    policy["history"] = policy["history"][-50:]


def apply_plan(state: State, plan: ChangePlan, now_ts: float, *, history_kind: str, summary: str, source: str) -> State:
    """Return new State with the plan applied and history appended."""
    assert plan.valid and plan.new_config is not None and plan.new_policy is not None and plan.new_runtime is not None
    new = State(
        config=copy.deepcopy(plan.new_config),
        policy=copy.deepcopy(plan.new_policy),
        runtime=copy.deepcopy(plan.new_runtime),
        pending=copy.deepcopy(state.pending),
    )
    new.policy["version"] = int(new.policy.get("version", 0)) + 1
    new.policy["updated_at"] = now_iso(now_ts)
    _append_history(new.policy, history_kind, summary, plan.cleaned_ops, now_ts, source)
    return new


def make_pending(
    plan: ChangePlan,
    now_ts: float,
    *,
    user_request: str = "",
    source: str = "chat",
    guardian_note: str = "",
    summary: str | None = None,
) -> dict[str, Any]:
    cooldown_hours = float(plan.cooldown_hours)
    not_before_ts = now_ts + cooldown_hours * 3600.0
    return {
        "id": "p-" + uuid.uuid4().hex[:10],
        "created_at": now_iso(now_ts),
        "created_ts": now_ts,
        "not_before_ts": not_before_ts,
        "not_before": now_iso(not_before_ts),
        "cooldown_hours": cooldown_hours,
        "ops": copy.deepcopy(plan.cleaned_ops),
        "summary": (summary or "")[:500],
        "effects": [e.to_dict() for e in plan.effects],
        "user_request": (user_request or "")[:1500],
        "source": source,
        "guardian_note": (guardian_note or "")[:500],
    }


def attach_pending(state: State, pending: dict[str, Any], now_ts: float, summary: str, source: str) -> State:
    new = state.copy()
    new.pending = copy.deepcopy(pending)
    _append_history(new.policy, "pending", summary, pending.get("ops", []), now_ts, source)
    new.policy["version"] = int(new.policy.get("version", 0)) + 1
    new.policy["updated_at"] = now_iso(now_ts)
    return new


def confirm_pending_data(state: State, now_ts: float) -> tuple[State, dict[str, Any], ChangePlan | None]:
    pending = state.pending
    if not pending:
        raise PolicyError("no_pending")
    not_before = float(pending["not_before_ts"])
    if now_ts < not_before:
        raise PolicyError(
            "cooldown_active",
            not_before_ts=not_before,
            remaining_seconds=max(0.0, not_before - now_ts),
        )
    plan = validate_ops(state.config, state.policy, state.runtime, pending["ops"], now_ts)
    if not plan.valid:
        raise PolicyError("pending_invalid", issues=[i.to_dict() for i in plan.issues])
    summary = pending.get("summary") or ""
    new_state = state.copy()
    new_state.pending = None
    if plan.has_changes:
        new_state = apply_plan(new_state, plan, now_ts, history_kind="confirmed", summary=summary, source=str(pending.get("source", "chat")))
    else:
        new_state.policy["updated_at"] = now_iso(now_ts)
        _append_history(new_state.policy, "confirmed_noop", summary, plan.cleaned_ops, now_ts, str(pending.get("source", "chat")))
    new_state.pending = None
    return new_state, pending, plan


def cancel_pending_data(state: State, now_ts: float) -> State | None:
    pending = state.pending
    if not pending:
        return None
    new = state.copy()
    new.pending = None
    _append_history(new.policy, "cancelled", pending.get("summary", ""), pending.get("ops", []), now_ts, str(pending.get("source", "chat")))
    new.policy["version"] = int(new.policy.get("version", 0)) + 1
    new.policy["updated_at"] = now_iso(now_ts)
    return new


# ---------------------------------------------------------------------------
# Policy engine
# ---------------------------------------------------------------------------


@dataclass
class Decision:
    allow: bool
    reason_code: str
    category: str
    remaining_seconds: float | None = None
    limit_seconds: float | None = None
    used_seconds: float | None = None
    rule_id: str | None = None
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "allow": self.allow, "reason_code": self.reason_code, "params": copy.deepcopy(self.params),
            "category": self.category, "remaining_seconds": self.remaining_seconds,
            "limit_seconds": self.limit_seconds, "used_seconds": self.used_seconds, "rule_id": self.rule_id,
        }


def is_protected_now(policy: dict[str, Any], now_ts: float) -> bool:
    d = local_dt(now_ts)
    mask = schedule_mask(policy["protected_hours"])
    return mask[d.weekday() * 1440 + d.hour * 60 + d.minute]


def deny_rule_active(rule: dict[str, Any], now_ts: float) -> bool:
    d = local_dt(now_ts)
    days = rule.get("days")
    if days is not None and d.weekday() not in days:
        return False
    if not minute_in_window(d.hour * 60 + d.minute, rule.get("window")):
        return False
    return True


def _deny_params(rule: dict[str, Any]) -> dict[str, Any]:
    return {"rule_id": rule["id"], "rule_text": rule.get("text") or rule.get("content_hint") or rule["id"]}


def evaluate_decision(
    config: dict[str, Any],
    policy: dict[str, Any],
    verdict: Any,
    now_ts: float,
    usage: Any,
    session_elapsed: float = 0.0,
    session_category: str | None = None,
) -> Decision:
    """Decide whether the current activity is allowed right now.  No hard ceilings."""
    if isinstance(verdict, dict):
        cat = verdict.get("category")
        deny_id = verdict.get("deny_rule_id")
        confidence = verdict.get("confidence", 1.0)
    else:
        cat = getattr(verdict, "category", "neutral")
        deny_id = getattr(verdict, "deny_rule_id", None)
        confidence = getattr(verdict, "confidence", 1.0)
    if cat not in set(category_ids(policy)):
        cat = "neutral"

    # 1. Explicit content-matched deny rule.
    if deny_id:
        rule = next((r for r in policy.get("deny_rules", []) if r.get("id") == deny_id), None)
        if rule and deny_rule_active(rule, now_ts):
            return Decision(False, "deny_rule", cat, rule_id=rule["id"], params=_deny_params(rule))

    if not is_leisure(policy, cat):
        return Decision(True, "allowed_non_leisure", cat)

    if confidence is not None and float(confidence) < 0.6:
        return Decision(True, "low_confidence", cat)

    d = local_dt(now_ts)
    minute = d.hour * 60 + d.minute
    weekday = d.weekday()

    # 2. Category / schedule deny rules.
    for rule in policy.get("deny_rules", []):
        if not deny_rule_active(rule, now_ts):
            continue
        rcat = rule.get("category")
        if rcat == cat or rcat == "any_leisure":
            return Decision(False, "deny_rule", cat, rule_id=rule["id"], params=_deny_params(rule))

    # 3. Protected hours.
    mask = schedule_mask(policy["protected_hours"])
    if mask[weekday * 1440 + minute]:
        return Decision(False, "protected_hours", cat)

    # 4. Allowance must exist and apply at this day/time.
    a = policy.get("allowances", {}).get(cat)
    if not a or int(a.get("daily_minutes", 0)) <= 0:
        return Decision(False, "no_allowance", cat)
    days = a.get("allowed_days")
    if days is not None and weekday not in days:
        return Decision(False, "day_not_allowed", cat)
    win = a.get("window")
    if not minute_in_window(minute, win):
        return Decision(False, "outside_window", cat, params={"start": win["start"], "end": win["end"]})

    today_start = day_start_ts(now_ts)
    week_start = week_start_ts(now_ts)
    tomorrow_start = (local_dt(today_start) + timedelta(days=1)).timestamp()

    # 5. Day-count rules.
    used_today = usage.seconds_between((cat,), today_start, tomorrow_start)
    days_used: set[date] = usage.dates_with_category(cat, week_start, tomorrow_start)
    today = d.date()
    is_day_today = used_today >= 1.0 or today in days_used
    rest = int(a.get("rest_days_between") or 0)
    if rest > 0 and not is_day_today:
        last = usage.last_date_before(cat, today)
        if last is not None:
            gap = (today - last).days
            if gap <= rest:
                next_date = last + timedelta(days=rest + 1)
                return Decision(
                    False, "rest_day", cat,
                    params={"last_date": last.isoformat(), "next_date": next_date.isoformat()},
                )
    max_days = a.get("max_days_per_week")
    if max_days is not None and not is_day_today and len(days_used) >= int(max_days):
        return Decision(False, "max_days_per_week", cat, params={"max_days": int(max_days)})

    # 6. Numeric limits of the allowance itself.
    daily_limit_min = int(a["daily_minutes"])
    weekly_limit_min = int(a["weekly_minutes"]) if a.get("weekly_minutes") is not None else None
    session_limit_min = int(a["session_minutes"]) if a.get("session_minutes") is not None else None

    used_cat_day = usage.seconds_between((cat,), today_start, tomorrow_start)
    used_cat_week = usage.seconds_between((cat,), week_start, tomorrow_start)
    sess = session_elapsed if session_category == cat else 0.0

    if used_cat_day >= daily_limit_min * 60:
        return Decision(False, "daily_limit", cat, params={"limit_minutes": daily_limit_min},
                        remaining_seconds=0.0, limit_seconds=daily_limit_min * 60, used_seconds=used_cat_day)
    if weekly_limit_min is not None and used_cat_week >= weekly_limit_min * 60:
        return Decision(False, "weekly_limit", cat, params={"limit_minutes": weekly_limit_min},
                        remaining_seconds=0.0, limit_seconds=weekly_limit_min * 60, used_seconds=used_cat_week)
    if session_limit_min is not None and sess >= session_limit_min * 60:
        return Decision(False, "session_limit", cat, params={"limit_minutes": session_limit_min},
                        remaining_seconds=0.0, limit_seconds=session_limit_min * 60, used_seconds=sess)

    rems = [daily_limit_min * 60 - used_cat_day]
    if weekly_limit_min is not None:
        rems.append(weekly_limit_min * 60 - used_cat_week)
    if session_limit_min is not None:
        rems.append(session_limit_min * 60 - sess)
    return Decision(True, "allowed_allowance", cat,
                    remaining_seconds=max(0.0, min(rems)), limit_seconds=daily_limit_min * 60, used_seconds=used_cat_day)


def quota_snapshot(config: dict[str, Any], policy: dict[str, Any], usage: Any, now_ts: float,
                   session_elapsed: float = 0.0, session_category: str | None = None) -> dict[str, Any]:
    today_start = day_start_ts(now_ts)
    tomorrow_start = (local_dt(today_start) + timedelta(days=1)).timestamp()
    week_start = week_start_ts(now_ts)
    out: dict[str, Any] = {"categories": {}, "protected_now": is_protected_now(policy, now_ts)}
    for cat in leisure_category_ids(policy):
        a = policy.get("allowances", {}).get(cat)
        last_date = usage.last_date_before(cat, local_dt(now_ts).date())
        out["categories"][cat] = {
            "allowance": a,
            "daily_used_sec": usage.seconds_between((cat,), today_start, tomorrow_start),
            "daily_limit_sec": (int(a["daily_minutes"]) * 60) if a else 0,
            "weekly_used_sec": usage.seconds_between((cat,), week_start, tomorrow_start),
            "weekly_limit_sec": (int(a["weekly_minutes"]) * 60) if (a and a.get("weekly_minutes") is not None) else None,
            "session_limit_sec": (int(a["session_minutes"]) * 60) if (a and a.get("session_minutes") is not None) else None,
            "days_used_7d": len(usage.dates_with_category(cat, week_start, tomorrow_start)),
            # ISO string keeps the DTO JSON-serialisable across the typed IPC boundary.
            "last_date": last_date.isoformat() if last_date is not None else None,
            "session_elapsed_sec": session_elapsed if session_category == cat else 0.0,
        }
    out["session_category"] = session_category
    return out
