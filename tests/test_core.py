import copy
import json
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from stoic_overseer import confirm as confirm_mod
from stoic_overseer.classifier import Verdict
from stoic_overseer.config import ConfigError, default_config, dump_toml, parse_toml, validate_config
from stoic_overseer.policy import (
    PolicyError,
    apply_plan,
    attach_pending,
    cancel_pending_data,
    confirm_pending_data,
    evaluate_decision,
    make_pending,
    quota_snapshot,
    validate_ops,
    validate_policy_structure,
)
from stoic_overseer.store import IntegrityError, State, StateStore, default_policy, default_runtime
from stoic_overseer.usage import UsageStore


def ts(y, m, d, hh=0, mm=0):
    return datetime(y, m, d, hh, mm, 0).astimezone().timestamp()


def make_store(tmp_path, *, schedule=None, cfg=None, policy=None, runtime=None):
    store = StateStore(tmp_path)
    store.save_setup(cfg or default_config(), policy or default_policy(schedule), runtime or default_runtime(), "sk-test")
    return store


def strict_state(tmp_path, *, schedule=None, cfg=None):
    store = make_store(tmp_path, schedule=[] if schedule is None else schedule, cfg=cfg)
    st = store.get_state()
    st.runtime["mode"] = "strict"
    store.set_state(st)
    return store, store.get_state()


def game_allowance(**over):
    a = {
        "daily_minutes": 120, "weekly_minutes": 480, "session_minutes": 120,
        "max_days_per_week": None, "rest_days_between": 0, "allowed_days": None, "window": None,
        "note": "", "created_at": "", "updated_at": "",
    }
    a.update(over)
    return a


# --------------------------------------------------------------------------- store / integrity


def test_setup_signed_load_and_tamper(tmp_path):
    store = make_store(tmp_path)
    s2 = StateStore(tmp_path)
    assert s2.load() is True
    st = s2.get_state()
    assert st.runtime["mode"] == "demo" and st.runtime["enabled"] is True
    assert st.policy["allowances"] == {"gaming": None, "entertainment": None}
    assert st.pending is None

    raw = json.loads((tmp_path / "policy.json").read_text(encoding="utf-8"))
    raw["data"]["protected_hours"] = []
    (tmp_path / "policy.json").write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(IntegrityError):
        StateStore(tmp_path).load()


def test_toml_tamper_detected(tmp_path):
    make_store(tmp_path)
    text = (tmp_path / "overseer.toml").read_text(encoding="utf-8")
    text = text.replace("idle_threshold_seconds = 90", "idle_threshold_seconds = 600")
    (tmp_path / "overseer.toml").write_text(text, encoding="utf-8")
    with pytest.raises(IntegrityError):
        StateStore(tmp_path).load()


def test_config_toml_roundtrip_and_validation():
    cfg = default_config()
    parsed = parse_toml(dump_toml(cfg))
    assert validate_config(parsed) == cfg
    bad = copy.deepcopy(parsed)
    bad["monitor"]["min_cpu_percent"] = 999
    with pytest.raises(ConfigError):
        validate_config(bad)
    bad2 = copy.deepcopy(parsed)
    bad2["api"]["model"] = "gpt-x"
    with pytest.raises(ConfigError):
        validate_config(bad2)
    bad3 = copy.deepcopy(parsed)
    bad3["monitor"]["unknown_thing"] = 1
    with pytest.raises(ConfigError):
        validate_config(bad3)


# --------------------------------------------------------------------------- change classification


def test_no_hard_caps_physical_limits_and_grant():
    cfg = default_config()
    pol = default_policy([])
    rt = {"mode": "strict", "enabled": True}
    now = time.time()
    p = validate_ops(cfg, pol, rt, [{"op": "set_allowance", "category": "entertainment", "daily_minutes": 1380}], now)
    assert p.valid and p.has_relaxation and p.requires_cooling and p.cooldown_hours == 24.0
    p = validate_ops(cfg, pol, rt, [{"op": "set_allowance", "category": "entertainment", "daily_minutes": 1440, "weekly_minutes": 10080, "session_minutes": 1440}], now)
    assert p.valid
    p = validate_ops(cfg, pol, rt, [{"op": "set_allowance", "category": "entertainment", "daily_minutes": 1441}], now)
    assert not p.valid and p.issues[0].code == "invalid_daily_minutes" and p.issues[0].params.get("max") == 1440
    p = validate_ops(cfg, pol, rt, [{"op": "set_allowance", "category": "gaming", "daily_minutes": 60, "weekly_minutes": 10081}], now)
    assert not p.valid
    p = validate_ops(cfg, pol, rt, [{"op": "set_allowance", "category": "gaming", "daily_minutes": 0}], now)
    assert p.valid and not p.has_changes  # nothing to remove


def test_allowance_tighten_vs_relax():
    cfg = default_config()
    pol = default_policy([])
    pol["allowances"]["gaming"] = game_allowance()
    rt = {"mode": "strict", "enabled": True}
    now = time.time()
    # tighten: lower daily, add weekly (same), add session, add rest days, limit days
    p = validate_ops(cfg, pol, rt, [{"op": "set_allowance", "category": "gaming", "daily_minutes": 60, "weekly_minutes": 480, "session_minutes": 120, "rest_days_between": 1, "max_days_per_week": 4}], now)
    assert p.valid and not p.requires_cooling and p.effects[0].kind == "tighten"
    # relax: raise daily
    p = validate_ops(cfg, pol, rt, [{"op": "set_allowance", "category": "gaming", "daily_minutes": 180, "weekly_minutes": 480, "session_minutes": 120}], now)
    assert p.requires_cooling and p.effects[0].kind == "relax"
    # relax: weekly limit removed (None = unlimited)
    p = validate_ops(cfg, pol, rt, [{"op": "set_allowance", "category": "gaming", "daily_minutes": 120, "weekly_minutes": None, "session_minutes": 120}], now)
    assert p.requires_cooling
    # tighten: weekly limit added where none existed
    pol2 = copy.deepcopy(pol)
    pol2["allowances"]["gaming"] = game_allowance(weekly_minutes=None, session_minutes=None)
    p = validate_ops(cfg, pol2, rt, [{"op": "set_allowance", "category": "gaming", "daily_minutes": 120, "weekly_minutes": 300, "session_minutes": None}], now)
    assert p.valid and p.effects[0].kind == "tighten" and not p.requires_cooling
    # mixed: lower daily but add allowed window and more days -> relaxation
    p = validate_ops(cfg, pol, rt, [{"op": "set_allowance", "category": "gaming", "daily_minutes": 60, "weekly_minutes": 480, "session_minutes": 120, "allowed_days": [0, 1, 2, 3, 4, 5, 6], "window": None}], now)
    assert p.effects[0].kind == "tighten"  # adding nothing new except lower daily
    # session=None is relaxing
    p = validate_ops(cfg, pol, rt, [{"op": "set_allowance", "category": "gaming", "daily_minutes": 120, "weekly_minutes": 480, "session_minutes": None}], now)
    assert p.requires_cooling


def test_remove_and_deny_rules_and_protected_hours():
    cfg = default_config()
    pol = default_policy([{"days": [0, 1, 2, 3, 4], "start": "09:00", "end": "18:00"}])
    rt = {"mode": "strict", "enabled": True}
    now = time.time()
    p = validate_ops(cfg, pol, rt, [{"op": "add_deny", "category": "entertainment", "window": {"start": "09:00", "end": "12:00"}, "text": "Без развлечений утром"}], now)
    assert p.valid and p.effects[0].kind == "tighten" and not p.requires_cooling and p.cleaned_ops[0]["id"] == "d1"
    pol["deny_rules"] = p.new_policy["deny_rules"]
    p = validate_ops(cfg, pol, rt, [{"op": "remove_deny", "id": "d1"}], now)
    assert p.effects[0].kind == "relax" and p.cooldown_hours == 24.0
    p = validate_ops(cfg, pol, rt, [{"op": "remove_deny", "id": "d9"}], now)
    assert not p.valid
    # protected hours: expand -> tighten
    p = validate_ops(cfg, pol, rt, [{"op": "set_protected_hours", "schedule": [{"days": [0, 1, 2, 3, 4, 5], "start": "09:00", "end": "18:00"}]}], now)
    assert p.effects[0].kind == "tighten" and not p.requires_cooling
    # shrink -> relax 48h
    p = validate_ops(cfg, pol, rt, [{"op": "set_protected_hours", "schedule": [{"days": [0, 1, 2, 3, 4], "start": "09:00", "end": "16:00"}]}], now)
    assert p.effects[0].kind == "relax" and p.cooldown_hours == 48.0
    # shift (mixed) -> relax 48h
    p = validate_ops(cfg, pol, rt, [{"op": "set_protected_hours", "schedule": [{"days": [0, 1, 2, 3, 4], "start": "10:00", "end": "19:00"}]}], now)
    assert p.effects[0].kind == "relax" and p.cooldown_hours == 48.0
    # remove all -> relax 48h
    p = validate_ops(cfg, pol, rt, [{"op": "set_protected_hours", "schedule": []}], now)
    assert p.effects[0].kind == "relax" and p.cooldown_hours == 48.0
    # equal -> noop
    p = validate_ops(cfg, pol, rt, [{"op": "set_protected_hours", "schedule": pol["protected_hours"]}], now)
    assert not p.has_changes


def test_cooldown_parameters_are_editable_and_self_protecting():
    cfg = default_config()
    pol = default_policy([])
    rt = {"mode": "strict", "enabled": True}
    now = time.time()
    # increase -> tightening, immediate
    p = validate_ops(cfg, pol, rt, [{"op": "set_config", "key": "cooldowns.relax_hours", "value": 48}], now)
    assert p.valid and p.effects[0].kind == "tighten" and not p.requires_cooling
    # decrease -> relaxation with pause equal to the OLD value
    p = validate_ops(cfg, pol, rt, [{"op": "set_config", "key": "cooldowns.relax_hours", "value": 6}], now)
    assert p.valid and p.effects[0].kind == "relax" and p.requires_cooling and p.cooldown_hours == 24.0
    # schedule cooldown 48 -> 1 uses 48h
    p = validate_ops(cfg, pol, rt, [{"op": "set_config", "key": "cooldowns.schedule_hours", "value": 1}], now)
    assert p.cooldown_hours == 48.0
    # multiple: two decreases -> max of old values
    p = validate_ops(cfg, pol, rt, [
        {"op": "set_config", "key": "cooldowns.relax_hours", "value": 12},
        {"op": "set_config", "key": "cooldowns.schedule_hours", "value": 24},
    ], now)
    assert p.requires_cooling and p.cooldown_hours == 48.0
    # mixed: one increase, one decrease -> relaxation, max old value of decreased ones
    p = validate_ops(cfg, pol, rt, [
        {"op": "set_config", "key": "cooldowns.relax_hours", "value": 72},
        {"op": "set_config", "key": "cooldowns.config_relax_hours", "value": 1},
    ], now)
    assert p.requires_cooling and p.cooldown_hours == 24.0
    # zero allowed physically and reducing to zero still pauses by old value
    p = validate_ops(cfg, pol, rt, [{"op": "set_config", "key": "cooldowns.strict_exit_hours", "value": 0}], now)
    assert p.valid and p.requires_cooling and p.cooldown_hours == 48.0
    # out of range
    p = validate_ops(cfg, pol, rt, [{"op": "set_config", "key": "cooldowns.relax_hours", "value": 721}], now)
    assert not p.valid


def test_config_directions_and_fixed_keys():
    cfg = default_config()
    pol = default_policy([])
    rt = {"mode": "strict", "enabled": True}
    now = time.time()
    cases = [
        ("monitor.poll_interval_seconds", 0.5, "tighten", False),
        ("monitor.poll_interval_seconds", 1.0, "relax", True),
        ("monitor.min_cpu_percent", 1.0, "tighten", False),
        ("monitor.min_cpu_percent", 5.0, "relax", True),
        ("monitor.min_rss_mb", 30.0, "tighten", False),
        ("monitor.min_rss_mb", 100.0, "relax", True),
        ("monitor.cache_ttl_browser_seconds", 30, "tighten", False),
        ("monitor.cache_ttl_browser_seconds", 120, "relax", True),
        ("vision.screenshot_max_width", 1024, "tighten", False),
        ("vision.screenshot_max_width", 640, "relax", True),
        ("overlay.lock_seconds", 8, "tighten", False),
        ("overlay.lock_seconds", 3, "relax", True),
        ("overlay.terminate_by_default", False, "relax", True),
        ("overlay.recheck_delay_seconds", 5, "tighten", False),
        ("fail_closed.grace_seconds", 120, "tighten", False),
        ("fail_closed.grace_seconds", 600, "relax", True),
        ("api.timeout_seconds", 60.0, "neutral", False),
        ("monitor.trusted_processes", ["code.exe", "firefox.exe"], "relax", True),
        ("api.base_url", "https://evil.example", None, None),
    ]
    for key, value, kind, cooling in cases:
        p = validate_ops(cfg, pol, rt, [{"op": "set_config", "key": key, "value": value}], now)
        if kind is None:
            assert not p.valid, key
        else:
            assert p.valid, (key, p.errors)
            assert p.effects[0].kind == kind, (key, p.effects[0])
            assert p.requires_cooling == cooling, (key, p.cooldown_hours)
    # trusted removal -> tightening
    cfg2 = copy.deepcopy(cfg)
    cfg2["monitor"]["trusted_processes"] = ["code.exe", "firefox.exe"]
    p = validate_ops(cfg2, pol, rt, [{"op": "set_config", "key": "monitor.trusted_processes", "value": ["code.exe"]}], now)
    assert p.valid and p.effects[0].kind == "tighten" and not p.requires_cooling
    # terminate_by_default true -> false relax, false -> true tighten
    cfg3 = copy.deepcopy(cfg)
    cfg3["overlay"]["terminate_by_default"] = False
    p = validate_ops(cfg3, pol, rt, [{"op": "set_config", "key": "overlay.terminate_by_default", "value": True}], now)
    assert p.effects[0].kind == "tighten" and not p.requires_cooling


def test_mode_and_control_ops():
    cfg = default_config()
    pol = default_policy([])
    rt = {"mode": "demo", "enabled": True}
    now = time.time()
    p = validate_ops(cfg, pol, rt, [{"op": "set_mode", "mode": "strict"}], now)
    assert p.valid and p.effects[0].kind == "tighten" and not p.requires_cooling and p.new_runtime["mode"] == "strict"
    # strict -> demo cooling 48h
    p = validate_ops(cfg, pol, {"mode": "strict", "enabled": True}, [{"op": "set_mode", "mode": "demo"}], now)
    assert p.requires_cooling and p.cooldown_hours == 48.0 and p.new_runtime["mode"] == "demo"
    # off in strict
    p = validate_ops(cfg, pol, {"mode": "strict", "enabled": True}, [{"op": "control_off"}], now)
    assert p.requires_cooling and p.cooldown_hours == 48.0 and p.new_runtime == {"mode": "demo", "enabled": False}
    # off in demo: validator still tags the strict-would-wait 48h, runtime disabled
    p = validate_ops(cfg, pol, {"mode": "demo", "enabled": True}, [{"op": "control_off"}], now)
    assert p.cooldown_hours == 48.0 and p.new_runtime == {"mode": "demo", "enabled": False}
    # already off -> noop
    p = validate_ops(cfg, pol, {"mode": "demo", "enabled": False}, [{"op": "control_off"}], now)
    assert not p.has_changes


def test_pending_lifecycle_and_cooldown():
    cfg = default_config()
    pol = default_policy([])
    rt = {"mode": "strict", "enabled": True}
    now = 1_800_000_000.0
    plan = validate_ops(cfg, pol, rt, [{"op": "set_allowance", "category": "gaming", "daily_minutes": 60}], now)
    state = State(cfg, pol, rt, None)
    pending = make_pending(plan, now, summary="Игры 60 мин")
    state = attach_pending(state, pending, now, pending["summary"], "test")
    assert state.pending["not_before_ts"] == now + 24 * 3600
    with pytest.raises(PolicyError) as exc_info:
        confirm_pending_data(state, now + 3600)
    assert exc_info.value.code == "cooldown_active"
    assert exc_info.value.params["remaining_seconds"] == pytest.approx(23 * 3600)
    before_pending = cancel_pending_data(state, now + 10)
    assert before_pending.pending is None and before_pending.policy["allowances"]["gaming"] is None
    new_state, info, plan2 = confirm_pending_data(state, now + 24 * 3600 + 1)
    assert new_state.pending is None
    assert new_state.policy["allowances"]["gaming"]["daily_minutes"] == 60
    assert info["summary"] == "Игры 60 мин"
    assert new_state.policy["history"][-1]["kind"] == "confirmed"
    # confirm when nothing pending
    with pytest.raises(PolicyError):
        confirm_pending_data(new_state, now + 999999)


def test_confirm_off_pending_resets_to_demo():
    cfg = default_config()
    pol = default_policy([])
    pol["allowances"]["gaming"] = game_allowance(daily_minutes=77)
    rt = {"mode": "strict", "enabled": True}
    now = 1_800_000_000.0
    state = State(cfg, pol, rt, None)
    plan = validate_ops(cfg, pol, rt, [{"op": "control_off"}], now)
    pending = make_pending(plan, now)
    state = attach_pending(state, pending, now, pending["summary"], "cli")
    new_state, _, _ = confirm_pending_data(state, now + 48 * 3600 + 1)
    assert new_state.runtime["mode"] == "demo" and new_state.runtime["enabled"] is False
    assert new_state.policy["allowances"]["gaming"]["daily_minutes"] == 77
    assert new_state.config == cfg


# --------------------------------------------------------------------------- engine


def base_usage(tmp_path):
    return UsageStore(tmp_path / "history.db")


def test_engine_protected_hours_and_education():
    cfg = default_config()
    pol = default_policy([{"days": [0, 1, 2, 3, 4], "start": "09:00", "end": "18:00"}])
    usage = base_usage(Path(str(tmp_path := __import__("tempfile").mkdtemp())))
    ent = Verdict("entertainment", "мемы", 0.95, "")
    edu = Verdict("education", "лекция", 0.95, "")
    work_dt = ts(2026, 12, 14, 12, 0)  # Monday
    assert evaluate_decision(cfg, pol, ent, work_dt, usage).reason_code == "protected_hours"
    assert evaluate_decision(cfg, pol, edu, work_dt, usage).allow is True
    # protected hours don't block work / neutral / communication
    for cat in ("work", "communication", "neutral"):
        assert evaluate_decision(cfg, pol, Verdict(cat, "x", 0.9, ""), work_dt, usage).allow
    # outside protected -> no allowance
    free = ts(2026, 12, 14, 20, 0)
    assert evaluate_decision(cfg, pol, ent, free, usage).reason_code == "no_allowance"
    usage.close()


def test_engine_limits_session_week_and_days(tmp_path):
    cfg = default_config()
    pol = default_policy([])
    pol["allowances"]["gaming"] = game_allowance(daily_minutes=120, weekly_minutes=300, session_minutes=60, max_days_per_week=None, rest_days_between=None)
    usage = base_usage(tmp_path)
    game = Verdict("gaming", "игра", 0.99, "")
    t = ts(2026, 12, 14, 20, 0)
    d = evaluate_decision(cfg, pol, game, t, usage)
    assert d.allow and d.reason_code == "allowed_allowance"
    # session limit
    d = evaluate_decision(cfg, pol, game, t, usage, session_elapsed=3600, session_category="gaming")
    assert d.reason_code == "session_limit"
    # daily limit
    usage.add_usage("gaming", 7200, t)
    d = evaluate_decision(cfg, pol, game, t + 5, usage, 10, "gaming")
    assert d.reason_code == "daily_limit"
    # weekly limit on another day (daily usage reset)
    t2 = ts(2026, 12, 15, 20, 0)
    usage.add_usage("gaming", 7200, t2)  # total 14400 > 18000? 300 min = 18000 s, add 7200 more on Dec 16
    t3 = ts(2026, 12, 16, 10, 0)
    usage.add_usage("gaming", 3600, t3)  # total 18000 => weekly limit reached
    d = evaluate_decision(cfg, pol, game, ts(2026, 12, 16, 20, 0), usage)
    assert d.reason_code == "weekly_limit"
    # after 7-day window rolls past Dec 14, allowed again
    d = evaluate_decision(cfg, pol, game, ts(2026, 12, 21, 20, 0), usage)
    assert d.allow
    usage.close()


def test_engine_rest_days_and_max_days(tmp_path):
    cfg = default_config()
    pol = default_policy([])
    pol["allowances"]["gaming"] = game_allowance(daily_minutes=120, weekly_minutes=None, session_minutes=None, rest_days_between=1, max_days_per_week=4)
    usage = base_usage(tmp_path)
    game = Verdict("gaming", "игра", 0.99, "")
    # Day 1 Mon Dec 14
    d1 = ts(2026, 12, 14, 20, 0)
    assert evaluate_decision(cfg, pol, game, d1, usage).allow
    usage.add_usage("gaming", 600, d1)
    # Day 2 Tue -> rest day
    assert evaluate_decision(cfg, pol, game, ts(2026, 12, 15, 20, 0), usage).reason_code == "rest_day"
    # Day 3 Wed -> allowed
    d3 = ts(2026, 12, 16, 20, 0)
    assert evaluate_decision(cfg, pol, game, d3, usage).allow
    # max_days/week: separate policy without rest, add usage on 4 days then 5th blocked
    pol2 = default_policy([])
    pol2["allowances"]["gaming"] = game_allowance(daily_minutes=120, weekly_minutes=None, session_minutes=None, rest_days_between=0, max_days_per_week=4)
    u2 = UsageStore(tmp_path / "u2.db")
    for day in (14, 15, 16, 17):
        tt = ts(2026, 12, day, 20, 0)
        assert evaluate_decision(cfg, pol2, game, tt, u2).allow, day
        u2.add_usage("gaming", 600, tt)
    assert evaluate_decision(cfg, pol2, game, ts(2026, 12, 18, 20, 0), u2).reason_code == "max_days_per_week"
    # once the oldest day rolls out of the 7-day window (Dec 21 excludes Dec 14) it is allowed again
    assert evaluate_decision(cfg, pol2, game, ts(2026, 12, 21, 20, 0), u2).allow
    usage.close(); u2.close()


def test_engine_days_window_deny_low_confidence(tmp_path):
    cfg = default_config()
    usage = base_usage(tmp_path)
    pol = default_policy([])
    pol["allowances"]["entertainment"] = game_allowance(daily_minutes=30, allowed_days=[0, 1, 2, 3, 4], window={"start": "19:00", "end": "23:00"}, weekly_minutes=None, session_minutes=None)
    ent = Verdict("entertainment", "видео", 0.9, "")
    monday = ts(2026, 12, 14, 20, 0)
    assert evaluate_decision(cfg, pol, ent, monday, usage).allow
    assert evaluate_decision(cfg, pol, ent, ts(2026, 12, 14, 18, 59), usage).reason_code == "outside_window"
    assert evaluate_decision(cfg, pol, ent, ts(2026, 12, 19, 20, 0), usage).reason_code == "day_not_allowed"  # Saturday
    # deny rule overrides allowance
    pol["deny_rules"] = [{"id": "d1", "category": "entertainment", "days": None, "window": None, "content_hint": "", "text": "Без развлечений"}]
    assert evaluate_decision(cfg, pol, ent, monday, usage).reason_code == "deny_rule"
    pol["deny_rules"] = []
    low = Verdict("entertainment", "непонятно", 0.4, "")
    assert evaluate_decision(cfg, pol, low, monday, usage).reason_code == "low_confidence"
    usage.close()


def test_quota_snapshot(tmp_path):
    cfg = default_config()
    usage = base_usage(tmp_path)
    pol = default_policy([])
    pol["allowances"]["gaming"] = game_allowance(daily_minutes=90, weekly_minutes=None, session_minutes=45)
    t = ts(2026, 12, 14, 20, 0)
    usage.add_usage("gaming", 1200, t)
    snap = quota_snapshot(cfg, pol, usage, t, 30, "gaming")
    c = snap["categories"]["gaming"]
    assert c["daily_limit_sec"] == 5400 and c["weekly_limit_sec"] is None and c["session_limit_sec"] == 2700
    assert abs(c["daily_used_sec"] - 1200) < 20
    assert snap["categories"]["entertainment"]["allowance"] is None
    usage.close()


# --------------------------------------------------------------------------- quote confirmation


def test_quote_normalization_and_confirm_flow(monkeypatch):
    text = "Не потому мы не решаемся, что трудно; трудно потому, что мы не решаемся."
    assert confirm_mod.quote_matches(text, "не потому мы не решаемся что трудно, трудно потому что мы не решаемся")
    assert confirm_mod.quote_matches("Всё пройдёт — ёжик!", "все пройдет ежик")
    assert not confirm_mod.quote_matches(text, "совсем другое")
    assert not confirm_mod.quote_matches(text, "   ")
    cfg = default_config()
    monkeypatch.setattr(confirm_mod, "quote_from_config", lambda _cfg, exclude=None: {"text": text, "author": "Сенека"})
    prompts: list[str] = []
    answers = iter(["неверно", text])
    ok = confirm_mod.quote_confirm_local(
        "Подтвердите:", cfg, input_fn=lambda _p: (prompts.append(_p) or next(answers)), print_fn=lambda _s: None, max_attempts=3
    )
    assert ok is True and len(prompts) == 2  # two attempts (first wrong, second right)
    answers = iter(["a", "b"])
    assert confirm_mod.quote_confirm_local("x", cfg, input_fn=lambda _p: next(answers), print_fn=lambda _s: None, max_attempts=2) is False
    # all quotes in bank are usable with default length bounds
    from stoic_overseer.content import QUOTES, pick_quote

    q = pick_quote(cfg["confirmation"]["quote_min_chars"], cfg["confirmation"]["quote_max_chars"])
    assert any(q["text"] == x["text"] for x in QUOTES)


def test_setup_wizard_paths(tmp_path):
    from stoic_overseer.setup_wizard import parse_days_spec, run_setup

    assert parse_days_spec("1-5", []) == [0, 1, 2, 3, 4]
    assert parse_days_spec("6-7", []) == [5, 6]
    assert parse_days_spec("0", [0]) == []
    assert parse_days_spec("пн, ср, пт", []) == [0, 2, 4]
    # Basic wizard: default schedule, default cooldowns, no allowances.
    answers = iter(["", "", "", "", "", "", "", "", "n", "n"])
    logs: list[str] = []
    ok = run_setup(tmp_path, input_fn=lambda _p: next(answers), print_fn=logs.append, prompt_api_key=False)
    assert ok is True
    store = StateStore(tmp_path)
    assert store.load() is True
    st = store.get_state()
    assert st.config["cooldowns"]["relax_hours"] == 24
    assert st.policy["allowances"]["gaming"] is None
    assert st.runtime["mode"] == "demo"
    assert len(st.policy["protected_hours"]) == 1


def test_quota_snapshot_last_date_is_json_serialisable_with_history(tmp_path):
    """Regression: status quotas with historical usage must cross the JSON IPC boundary."""
    cfg = default_config()
    usage = base_usage(tmp_path)
    pol = default_policy([])
    pol["allowances"]["gaming"] = game_allowance(daily_minutes=90)
    t = ts(2026, 12, 14, 20, 0)
    usage.add_usage("gaming", 1200, t - 86400)  # usage on the previous day
    snap = quota_snapshot(cfg, pol, usage, t)
    c = snap["categories"]["gaming"]
    assert isinstance(c["last_date"], str) and c["last_date"].startswith("2026-12-13")
    json.dumps(snap)  # no TypeError
    usage.close()
