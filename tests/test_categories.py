"""Editable activity categories: defaults, custom add/remove, protected neutral, classifier restriction."""

from __future__ import annotations

import copy
import json
import time

from PIL import Image

from strictor.classifier import Verdict, build_classifier_messages
from strictor.config import default_config
from strictor.core.categories import ensure_policy_categories, policy_categories
from strictor.core.classifier import build_classifier_system_prompt
from strictor.core.models import State
from strictor.core.policy import apply_plan, evaluate_decision, quota_snapshot, validate_ops
from strictor.core.store import IntegrityError
from strictor.store import StateStore, default_policy, default_runtime


def _apply(cfg, pol, ops, now=None, rt=None):
    now = time.time() if now is None else now
    rt = {"mode": "strict", "enabled": True} if rt is None else rt
    plan = validate_ops(cfg, pol, rt, ops, now)
    assert plan.valid, plan.issues
    state = apply_plan(State(cfg, pol, rt, None), plan, now, history_kind="test", summary="", source="test")
    return plan, state


def test_default_categories_include_communication_as_allowed():
    pol = default_policy([])
    cats = pol["categories"]
    assert [(c["id"], c["name"], c["kind"]) for c in cats] == [
        ("gaming", "Игры", "leisure"),
        ("entertainment", "Развлечения", "leisure"),
        ("music", "Музыка", "leisure"),
        ("education", "Образование", "allowed"),
        ("work", "Работа", "allowed"),
        ("communication", "Общение", "allowed"),
        ("neutral", "Вне категорий", "allowed"),
    ]
    assert pol["allowances"] == {"gaming": None, "entertainment": None, "music": None}


def test_old_neutral_name_is_renamed_to_out_of_categories():
    pol = default_policy([])
    neutral = next(c for c in pol["categories"] if c["id"] == "neutral")
    neutral["name"] = "Нейтральное"
    assert ensure_policy_categories(pol) is True
    assert neutral["name"] == "Вне категорий"
    assert ensure_policy_categories(pol) is False


def test_music_is_a_controlled_category_with_allowance_and_protected_hours(tmp_path):
    from strictor.usage import UsageStore

    cfg = default_config()
    pol = default_policy([{"days": [0, 1, 2, 3, 4], "start": "09:00", "end": "18:00"}])
    usage = UsageStore(tmp_path / "u.db")
    music = Verdict("music", "плейлист", 0.95, "")
    monday_noon = time.mktime((2026, 12, 14, 12, 0, 0, 0, 0, -1))
    monday_evening = time.mktime((2026, 12, 14, 20, 0, 0, 0, 0, -1))
    assert evaluate_decision(cfg, pol, music, monday_noon, usage).reason_code == "protected_hours"
    assert evaluate_decision(cfg, pol, music, monday_evening, usage).reason_code == "no_allowance"
    plan = validate_ops(cfg, pol, {"mode": "strict", "enabled": True}, [
        {"op": "set_allowance", "category": "music", "daily_minutes": 60},
    ], monday_evening)
    assert plan.valid and plan.has_relaxation and plan.cooldown_hours == 24.0
    assert plan.effects[0].params["category"] == "music"
    assert plan.effects[0].params["category_name"] == "Музыка"
    new_pol = copy.deepcopy(pol)
    new_pol["allowances"]["music"] = {"daily_minutes": 60, "weekly_minutes": None, "session_minutes": None,
                                      "max_days_per_week": None, "rest_days_between": None, "allowed_days": None,
                                      "window": None, "note": "", "created_at": "", "updated_at": ""}
    assert evaluate_decision(cfg, new_pol, music, monday_evening, usage).reason_code == "allowed_allowance"
    snap = quota_snapshot(cfg, new_pol, usage, monday_evening)
    assert "music" in snap["categories"] and snap["categories"]["music"]["daily_limit_sec"] == 3600
    usage.close()


def test_add_category_ops_assign_ids_and_classify_tighten_vs_relax():
    cfg = default_config()
    pol = default_policy([])
    now = 1_800_000_000.0
    # controlled custom category: tightening, immediate
    p_leisure, st_leisure = _apply(cfg, pol, [{"op": "add_category", "name": "  Спорт  ", "kind": "leisure"}], now)
    eff = p_leisure.effects[0]
    assert eff.kind == "tighten" and eff.code == "category_added_leisure" and not p_leisure.requires_cooling
    assert eff.params["id"] == "custom_1" and eff.params["name"] == "Спорт"
    assert p_leisure.cleaned_ops[0] == {"op": "add_category", "id": "custom_1", "name": "Спорт", "kind": "leisure"}
    assert any(c["id"] == "custom_1" and c["kind"] == "leisure" for c in st_leisure.policy["categories"])
    assert st_leisure.policy["allowances"]["custom_1"] is None
    # always-allowed custom category: relaxation with the unified cooldown
    p_allowed, st_allowed = _apply(cfg, st_leisure.policy, [{"op": "add_category", "name": "Новости", "kind": "allowed"}], now)
    eff2 = p_allowed.effects[0]
    assert eff2.kind == "relax" and eff2.code == "category_added_allowed" and p_allowed.cooldown_hours == 24.0
    assert eff2.params["id"] == "custom_2"
    assert "custom_2" not in st_allowed.policy["allowances"]


def test_category_validation_duplicates_limit_and_protected_neutral():
    cfg = default_config()
    pol = default_policy([])
    rt = {"mode": "strict", "enabled": True}
    now = 1_800_000_000.0
    for bad in (
        [{"op": "add_category", "name": "игры", "kind": "leisure"}],
        [{"op": "add_category", "name": "Вне категорий", "kind": "allowed"}],
        [{"op": "add_category", "name": "   ", "kind": "leisure"}],
        [{"op": "add_category", "name": "x" * 41, "kind": "leisure"}],
        [{"op": "add_category", "name": "Спорт", "kind": "other"}],
    ):
        p = validate_ops(cfg, pol, rt, bad, now)
        assert not p.valid, bad
    assert validate_ops(cfg, pol, rt, [{"op": "add_category", "name": "игры", "kind": "leisure"}], now).issues[0].code == "category_exists"
    assert validate_ops(cfg, pol, rt, [{"op": "add_category", "name": "Спорт", "kind": "other"}], now).issues[0].code == "invalid_category_kind"
    # neutral cannot be removed by id or by display name
    for op in (
        {"op": "remove_category", "id": "neutral"},
        {"op": "remove_category", "id": "Вне категорий"},
    ):
        p = validate_ops(cfg, pol, rt, [op], now)
        assert not p.valid and p.issues[0].code == "category_protected"
    # unknown category
    p = validate_ops(cfg, pol, rt, [{"op": "remove_category", "id": "missing"}], now)
    assert not p.valid and p.issues[0].code == "category_not_found"
    # limit
    many = copy.deepcopy(pol)
    many["categories"] = list(pol["categories"])
    for i in range(24):
        many["categories"].append({"id": f"custom_{i + 1}", "name": f"Кат {i + 1}", "kind": "allowed"})
    many["allowances"] = {"gaming": None, "entertainment": None, "music": None}
    p = validate_ops(cfg, many, rt, [{"op": "add_category", "name": "Лишняя", "kind": "leisure"}], now)
    assert not p.valid and p.issues[0].code == "too_many_categories"


def test_remove_category_effects_cleanup_and_name_resolution():
    cfg = default_config()
    pol = default_policy([])
    pol["allowances"]["music"] = {"daily_minutes": 60, "weekly_minutes": None, "session_minutes": None,
                                  "max_days_per_week": None, "rest_days_between": None, "allowed_days": None,
                                  "window": None, "note": "", "created_at": "", "updated_at": ""}
    pol["deny_rules"] = [{"id": "d1", "category": "music", "days": None, "window": None, "content_hint": "", "text": "Без музыки"}]
    rt = {"mode": "strict", "enabled": True}
    now = 1_800_000_000.0
    # removing a controlled category is a relaxation and drops its allowance and deny rules
    p = validate_ops(cfg, pol, rt, [{"op": "remove_category", "id": "Музыка"}], now)
    assert p.valid and p.requires_cooling and p.cooldown_hours == 24.0
    assert p.effects[0].kind == "relax" and p.effects[0].code == "category_removed_leisure"
    assert p.effects[0].params["removed_deny_rules"] == ["d1"]
    newp = p.new_policy
    assert "music" not in {c["id"] for c in newp["categories"]}
    assert "music" not in newp["allowances"]
    assert newp["deny_rules"] == []
    # removing an always-allowed category is a tightening
    p2 = validate_ops(cfg, pol, rt, [{"op": "remove_category", "id": "education"}], now)
    assert p2.valid and not p2.requires_cooling and p2.effects[0].kind == "tighten"
    assert p2.effects[0].code == "category_removed_allowed"
    assert "education" not in {c["id"] for c in p2.new_policy["categories"]}


def test_custom_category_allowances_deny_rules_and_decisions(tmp_path):
    from strictor.usage import UsageStore

    cfg = default_config()
    pol = default_policy([])
    now = time.mktime((2026, 12, 14, 20, 0, 0, 0, 0, -1))
    rt = {"mode": "strict", "enabled": True}
    _, st = _apply(cfg, pol, [{"op": "add_category", "name": "Спорт", "kind": "leisure"}], now, rt)
    p2 = st.policy
    # allowance for the custom leisure category
    plan = validate_ops(cfg, p2, rt, [
        {"op": "set_allowance", "category": "custom_1", "daily_minutes": 45},
        {"op": "add_deny", "category": "custom_1", "window": {"start": "09:00", "end": "12:00"}, "text": "Без спорта утром"},
    ], now)
    assert plan.valid, plan.issues
    p3 = plan.new_policy
    usage = UsageStore(tmp_path / "u.db")
    verdict = Verdict("custom_1", "матч", 0.95, "")
    # evening: allowed by allowance
    assert evaluate_decision(cfg, p3, verdict, now, usage).reason_code == "allowed_allowance"
    # morning: explicit deny rule
    morning = time.mktime((2026, 12, 15, 10, 0, 0, 0, 0, -1))
    assert evaluate_decision(cfg, p3, verdict, morning, usage).reason_code == "deny_rule"
    # any_leisure also covers custom controlled categories
    p_any = validate_ops(cfg, p3, rt, [{"op": "add_deny", "category": "any_leisure", "text": "Без досуга"}], now).new_policy
    assert evaluate_decision(cfg, p_any, verdict, now, usage).reason_code == "deny_rule"
    # not a valid allowance/deny target for neutral/education
    assert not validate_ops(cfg, p3, rt, [{"op": "set_allowance", "category": "neutral", "daily_minutes": 10}], now).valid
    assert not validate_ops(cfg, p3, rt, [{"op": "set_allowance", "category": "nope", "daily_minutes": 10}], now).valid
    assert not validate_ops(cfg, p3, rt, [{"op": "add_deny", "category": "education", "text": "x"}], now).valid
    # quota snapshot includes custom leisure categories
    snap = quota_snapshot(cfg, p3, usage, now)
    assert "custom_1" in snap["categories"]
    usage.close()


def test_classifier_prompt_only_offers_active_categories_and_parser_rejects_others():
    cfg = default_config()
    pol = default_policy([])
    rt = {"mode": "strict", "enabled": True}
    now = 1_800_000_000.0
    _, st = _apply(cfg, pol, [
        {"op": "add_category", "name": "Спорт", "kind": "leisure"},
        {"op": "remove_category", "id": "music"},
        {"op": "remove_category", "id": "communication"},
    ], now, rt)
    p2 = st.policy
    prompt = build_classifier_system_prompt(p2)
    assert '"custom_1" (Спорт)' in prompt
    assert '- "music"' not in prompt and "|music" not in prompt
    assert '- "communication"' not in prompt and "|communication" not in prompt
    assert "|custom_1" in prompt
    msg = build_classifier_messages(Image.new("RGB", (16, 16), "white"), {"process": "app.exe", "title": "t"}, p2, now)
    assert msg[0]["content"] == prompt
    user_text = msg[1]["content"][1]["text"]
    assert "Available category ids:" in user_text and "custom_1" in user_text and "music" not in user_text
    # parser accepts only the active ids
    assert Verdict.from_api({"category": "custom_1", "confidence": 0.9}, valid_categories=category_ids_for_test(p2)).category == "custom_1"
    rejected = Verdict.from_api({"category": "music", "confidence": 0.95}, valid_categories=category_ids_for_test(p2))
    assert rejected.category == "neutral" and rejected.confidence <= 0.3
    rejected2 = Verdict.from_api({"category": "communication", "confidence": 0.9}, valid_categories=category_ids_for_test(p2))
    assert rejected2.category == "neutral" and rejected2.confidence <= 0.3
    # removed category verdict is allowed as neutral
    from strictor.usage import UsageStore

    usage = UsageStore(__import__("tempfile").mkdtemp() + "/u.db")
    assert evaluate_decision(cfg, p2, Verdict("music", "трек", 0.99, ""), time.mktime((2026, 12, 14, 20, 0, 0, 0, 0, -1)), usage).allow
    usage.close()


def category_ids_for_test(policy):
    from strictor.core.categories import category_ids

    return category_ids(policy)


def test_service_apply_ops_categories(tmp_path):
    from strictor.contract import APIError
    from strictor.core.service import CoreService

    store = StateStore(tmp_path)
    store.save_setup(default_config(), default_policy([]), default_runtime(), "sk-test")
    svc = CoreService(tmp_path, client_factory=lambda *args, **kwargs: object())
    try:
        res = svc.apply_ops([{"op": "add_category", "name": "Спорт", "kind": "leisure"}], summary="add sport")
        assert res.outcome == "applied"
        assert any(c["id"] == "custom_1" and c["name"] == "Спорт" for c in svc.store.get_state().policy["categories"])
        # strict mode: tightening requires quote confirmation, relaxation becomes pending
        svc.set_mode("strict")
        try:
            svc.apply_ops([{"op": "remove_category", "id": "education"}], summary="rm edu")
            raise AssertionError("expected quote_required")
        except APIError as exc:
            assert exc.code == "quote_required"
        res2 = svc.apply_ops([{"op": "remove_category", "id": "education"}], summary="rm edu", confirmed=True)
        assert res2.outcome == "applied"
        assert not any(c["id"] == "education" for c in svc.store.get_state().policy["categories"])
        res3 = svc.apply_ops([{"op": "remove_category", "id": "custom_1"}], summary="rm sport")
        assert res3.outcome == "pending" and res3.pending is not None
    finally:
        svc.close()


def test_legacy_signed_policy_migrates_categories_and_resigns(tmp_path):
    store = StateStore(tmp_path)
    store.save_setup(default_config(), default_policy([]), default_runtime(), "sk-test")
    pol_path = tmp_path / store.POLICY_FILE
    env = json.loads(pol_path.read_text(encoding="utf-8"))
    legacy = env["data"]
    legacy.pop("categories", None)
    legacy["allowances"] = {"gaming": None, "entertainment": None}
    key = store._hmac_key(create=False)
    pol_path.write_text(json.dumps({"data": legacy, "sig": store._sign(legacy, key)}, ensure_ascii=False), encoding="utf-8")

    loaded = StateStore(tmp_path)
    assert loaded.load() is True
    p = loaded.get_state().policy
    assert [c["id"] for c in policy_categories(p)] == [
        "gaming", "entertainment", "music", "education", "work", "communication", "neutral",
    ]
    assert p["allowances"] == {"gaming": None, "entertainment": None, "music": None}
    # re-signed on disk so a fresh store loads cleanly
    raw = json.loads(pol_path.read_text(encoding="utf-8"))
    assert "categories" in raw["data"] and "music" in raw["data"]["allowances"]
    assert StateStore(tmp_path).load() is True

    # tampering with a legacy policy still fails signature verification
    raw["data"]["allowances"]["music"] = {"daily_minutes": 60}
    pol_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    try:
        StateStore(tmp_path).load()
        raise AssertionError("expected IntegrityError")
    except IntegrityError:
        pass


def test_untouched_old_default_categories_gain_communication_but_custom_list_stays(tmp_path):
    from strictor.core.categories import DEFAULT_CATEGORIES

    old_defaults = [dict(c) for c in DEFAULT_CATEGORIES if c["id"] != "communication"]
    store = StateStore(tmp_path)
    store.save_setup(default_config(), default_policy([]), default_runtime(), "sk-test")
    pol_path = tmp_path / store.POLICY_FILE
    key = store._hmac_key(create=False)

    def write_policy(categories):
        env = json.loads(pol_path.read_text(encoding="utf-8"))
        data = env["data"]
        data["categories"] = categories
        data["allowances"] = {"gaming": None, "entertainment": None, "music": None}
        pol_path.write_text(json.dumps({"data": data, "sig": store._sign(data, key)}, ensure_ascii=False), encoding="utf-8")

    write_policy([dict(c) for c in old_defaults])
    loaded = StateStore(tmp_path)
    assert loaded.load() is True
    p = loaded.get_state().policy
    assert [c["id"] for c in policy_categories(p)] == [
        "gaming", "entertainment", "music", "education", "work", "communication", "neutral",
    ]
    assert p["allowances"] == {"gaming": None, "entertainment": None, "music": None}

    # A customized policy from the old release is left alone.
    custom = [dict(c) for c in old_defaults if c["id"] != "music"] + [
        {"id": "custom_1", "name": "Спорт", "kind": "allowed"},
    ]
    write_policy(custom)
    loaded2 = StateStore(tmp_path)
    assert loaded2.load() is True
    assert [c["id"] for c in policy_categories(loaded2.get_state().policy)] == [
        "gaming", "entertainment", "education", "work", "neutral", "custom_1",
    ]
