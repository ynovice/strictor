"""Output templates for `overseer status` and `overseer decision` (Figma: Overseer CLI)."""

from __future__ import annotations

from stoic_overseer import cli
from stoic_overseer.contract import APIError, KeyCheckResult, MonitorStatus, StatusView
from stoic_overseer.presentation import compact_status_text, last_decision_text

STATUS_TEMPLATE = """State: off.
Mode: demo.
API balance: 30.60 CNY.

Limits:
    | Games:
        | Today: 120/120 min.
    | Entertainment:
        | Today: 15/60 min."""

DECISION_TEMPLATE = """Last decision:
    | Process: firefox.exe
    | Content: «Yandex Music: Selecting music and podcasts just for you — Mozilla Firefox»
    | Category: entertainment
    | Confidence: 0.55
    | Source: cache
    | Verdict: permitted"""


def make_status_view(*, enabled=False, mode="demo", last=None, monitor=True):
    quotas = {
        "protected_now": False,
        "categories": {
            "gaming": {
                "allowance": {"daily_minutes": 120}, "daily_used_sec": 7200.0, "daily_limit_sec": 7200.0,
                "weekly_used_sec": 7200.0, "weekly_limit_sec": None, "session_limit_sec": None,
                "days_used_7d": 1, "last_date": None, "session_elapsed_sec": 0.0,
            },
            "entertainment": {
                "allowance": {"daily_minutes": 60}, "daily_used_sec": 900.0, "daily_limit_sec": 3600.0,
                "weekly_used_sec": 900.0, "weekly_limit_sec": None, "session_limit_sec": None,
                "days_used_7d": 1, "last_date": None, "session_elapsed_sec": 0.0,
            },
        },
    }
    mon = MonitorStatus(last_non_terminal=last) if monitor else None
    return StatusView(
        version="1.0.0", mode=mode, enabled=enabled, pending=None,
        policy={"protected_hours": []},
        cooldowns={}, quotas=quotas, monitor=mon, now_ts=0.0,
    )


EXAMPLE_LAST = {
    "process": "firefox.exe",
    "title": "Yandex Music: Selecting music and podcasts just for you — Mozilla Firefox",
    "category": "entertainment",
    "confidence": 0.55,
    "source": "cache",
    "decision": "allow",
    "updated_ts": 1_800_000_000.0,
}


def test_status_template_matches_figma():
    bal = {"balances": [{"currency": "CNY", "total_balance": "30.60"}]}
    assert compact_status_text(make_status_view(enabled=False, mode="demo"), bal) == STATUS_TEMPLATE


def test_decision_template_matches_figma():
    view = make_status_view(last=dict(EXAMPLE_LAST))
    assert last_decision_text(view) == DECISION_TEMPLATE


def test_decision_template_prohibited_verdict():
    last = dict(EXAMPLE_LAST, decision="block", source="api", category="gaming", confidence=0.9)
    out = last_decision_text(make_status_view(last=last))
    assert "    | Category: gaming\n" in out
    assert "    | Confidence: 0.90\n" in out
    assert "    | Source: api\n" in out
    assert out.endswith("    | Verdict: prohibited")


def test_decision_absent_returns_none():
    assert last_decision_text(make_status_view(last=None)) is None
    assert last_decision_text(make_status_view(monitor=False)) is None


def test_cli_status_command_uses_template(tmp_path, monkeypatch, capsys):
    view = make_status_view(enabled=False, mode="demo")
    balance = {"balances": [{"currency": "CNY", "total_balance": "30.60"}]}

    class FakeClient:
        def status(self):
            return view

        def check_api_key(self):
            return KeyCheckResult(balance=balance, available=True)

    monkeypatch.setattr(cli, "_make_client", lambda _d: FakeClient())
    assert cli.main(["--data-dir", str(tmp_path), "status"]) == 0
    assert capsys.readouterr().out == STATUS_TEMPLATE + "\n"


def test_cli_status_balance_unavailable_keeps_template(tmp_path, monkeypatch, capsys):
    view = make_status_view(enabled=True, mode="strict")

    class FakeClient:
        def status(self):
            return view

        def check_api_key(self):
            raise APIError("key_check_failed", details={"error": {"status": 401}})

    monkeypatch.setattr(cli, "_make_client", lambda _d: FakeClient())
    assert cli.main(["--data-dir", str(tmp_path), "status"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("State: on.\nMode: strict.\nAPI balance: unavailable.\n\nLimits:\n")


def test_cli_decision_command_uses_template(tmp_path, monkeypatch, capsys):
    view = make_status_view(last=dict(EXAMPLE_LAST))

    class FakeClient:
        def status(self):
            return view

    monkeypatch.setattr(cli, "_make_client", lambda _d: FakeClient())
    assert cli.main(["--data-dir", str(tmp_path), "decision"]) == 0
    assert capsys.readouterr().out == DECISION_TEMPLATE + "\n"


def test_cli_decision_no_data(tmp_path, monkeypatch, capsys):
    view = make_status_view(last=None)

    class FakeClient:
        def status(self):
            return view

    monkeypatch.setattr(cli, "_make_client", lambda _d: FakeClient())
    assert cli.main(["--data-dir", str(tmp_path), "decision"]) == 0
    assert capsys.readouterr().out.strip() == "No decisions yet."
