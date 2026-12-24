"""Figma palette for the CLI output templates (TrueColor ANSI in a console)."""

from __future__ import annotations

import re

from strictor import cli
from strictor.contract import (
    ChatResultView,
    KeyCheckResult,
    MonitorStatus,
    RulesView,
    StatsView,
    StatusView,
)
from strictor.presentation import (
    FIGMA_AMBER,
    FIGMA_BG,
    FIGMA_GREEN,
    FIGMA_RED,
    FIGMA_TEXT,
    FIGMA_TEXT_MUTED,
    ansi_bg,
    ansi_fg,
    api_key_check_text,
    api_key_saved_text,
    balance_is_zero,
    chat_reply_and_status,
    compact_status_text,
    doctor_line,
    effect_kind_line,
    last_decision_text,
    mode_text,
    render_pending,
    rules_text,
    stats_text,
)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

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

EXAMPLE_LAST = {
    "process": "firefox.exe",
    "title": "Yandex Music: Selecting music and podcasts just for you — Mozilla Firefox",
    "category": "entertainment",
    "confidence": 0.55,
    "source": "cache",
    "decision": "allow",
    "updated_ts": 1_800_000_000.0,
}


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


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


def test_figma_palette_hex_values():
    assert FIGMA_BG == "#000000"
    assert FIGMA_TEXT == "#ffffff"
    assert FIGMA_TEXT_MUTED == "#cccccc"
    assert FIGMA_RED == "#ff314e"
    assert FIGMA_AMBER == "#ffc107"
    assert FIGMA_GREEN == "#03bb00"


def test_ansi_helpers_emit_truecolor_sequences():
    assert ansi_fg("#ff314e") == "\x1b[38;2;255;49;78m"
    assert ansi_bg("#000000") == "\x1b[48;2;0;0;0m"


def test_status_colors_match_figma():
    bal = {"balances": [{"currency": "CNY", "total_balance": "30.60"}]}
    out = compact_status_text(make_status_view(enabled=False, mode="demo"), bal, color=True)
    assert strip_ansi(out) == STATUS_TEMPLATE
    # Frame background is black and the body text is white (#ffffff).
    assert "\x1b[48;2;0;0;0m" in out
    assert "\x1b[38;2;255;255;255mState: " in out
    assert "\x1b[38;2;255;255;255mAPI balance: 30.60 CNY.\x1b[0m" in out
    # State off -> red, mode demo -> amber.
    assert "\x1b[38;2;255;49;78moff\x1b[0m" in out
    assert "\x1b[38;2;255;193;7mdemo\x1b[0m" in out
    # Exhausted daily limit -> red, remaining budget -> green.
    assert "\x1b[38;2;255;49;78m120/120 min\x1b[0m" in out
    assert "\x1b[38;2;3;187;0m15/60 min\x1b[0m" in out
    # The trailing periods keep the body text color.
    assert "\x1b[38;2;255;255;255m.\x1b[0m" in out


def test_status_colors_on_and_strict_are_green():
    out = compact_status_text(make_status_view(enabled=True, mode="strict"), None, color=True)
    assert strip_ansi(out) == (
        "State: on.\nMode: strict.\nAPI balance: unavailable.\n\nLimits:\n"
        "    | Games:\n        | Today: 120/120 min.\n"
        "    | Entertainment:\n        | Today: 15/60 min."
    )
    assert "\x1b[38;2;3;187;0mon\x1b[0m" in out
    assert "\x1b[38;2;3;187;0mstrict\x1b[0m" in out


def test_decision_colors_match_figma():
    out = last_decision_text(make_status_view(last=dict(EXAMPLE_LAST)), color=True)
    assert strip_ansi(out) == DECISION_TEMPLATE
    # Decision frame uses #cccccc body text on black, not pure white.
    assert "\x1b[48;2;0;0;0m" in out
    assert "\x1b[38;2;204;204;204mLast decision:\x1b[0m" in out
    assert "\x1b[38;2;204;204;204m    | Process: firefox.exe\x1b[0m" in out
    assert "\x1b[38;2;255;255;255m" not in out
    # Verdict permitted -> green.
    assert "\x1b[38;2;204;204;204m    | Verdict: \x1b[0m" in out
    assert "\x1b[38;2;3;187;0mpermitted\x1b[0m" in out


def test_decision_verdict_colors_prohibited_and_skipped():
    prohibited = last_decision_text(make_status_view(last=dict(EXAMPLE_LAST, decision="block")), color=True)
    assert strip_ansi(prohibited).endswith("    | Verdict: prohibited")
    assert "\x1b[38;2;255;49;78mprohibited\x1b[0m" in prohibited
    skipped = last_decision_text(make_status_view(last=dict(EXAMPLE_LAST, decision="skipped")), color=True)
    assert "\x1b[38;2;255;193;7mskipped\x1b[0m" in skipped


def test_plain_output_is_default():
    bal = {"balances": [{"currency": "CNY", "total_balance": "30.60"}]}
    assert compact_status_text(make_status_view(enabled=False, mode="demo"), bal) == STATUS_TEMPLATE
    assert last_decision_text(make_status_view(last=dict(EXAMPLE_LAST))) == DECISION_TEMPLATE


class _FakeTTY:
    def __init__(self, tty: bool):
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty

    def fileno(self) -> int:
        raise OSError("no OS handle")


def test_colors_enabled_respects_tty_and_env(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("TERM", raising=False)
    assert cli._colors_enabled(_FakeTTY(True)) is True
    assert cli._colors_enabled(_FakeTTY(False)) is False
    assert cli._colors_enabled(object()) is False

    monkeypatch.setenv("NO_COLOR", "1")
    assert cli._colors_enabled(_FakeTTY(True)) is False

    monkeypatch.delenv("NO_COLOR")
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert cli._colors_enabled(_FakeTTY(False)) is True

    monkeypatch.delenv("FORCE_COLOR")
    monkeypatch.setenv("TERM", "dumb")
    assert cli._colors_enabled(_FakeTTY(True)) is False


def test_cli_status_prints_colors_for_tty(tmp_path, monkeypatch, capsys):
    view = make_status_view(enabled=False, mode="demo")
    balance = {"balances": [{"currency": "CNY", "total_balance": "30.60"}]}

    class FakeClient:
        def status(self):
            return view

        def check_api_key(self):
            return KeyCheckResult(balance=balance, available=True)

    monkeypatch.setattr(cli, "_make_client", lambda _d: FakeClient())
    monkeypatch.setattr(cli, "_colors_enabled", lambda *_a: True)
    assert cli.main(["--data-dir", str(tmp_path), "status"]) == 0
    out = capsys.readouterr().out
    assert strip_ansi(out) == STATUS_TEMPLATE + "\n"
    assert "\x1b[38;2;255;49;78moff\x1b[0m" in out


def test_cli_decision_prints_colors_for_tty(tmp_path, monkeypatch, capsys):
    view = make_status_view(last=dict(EXAMPLE_LAST))

    class FakeClient:
        def status(self):
            return view

    monkeypatch.setattr(cli, "_make_client", lambda _d: FakeClient())
    monkeypatch.setattr(cli, "_colors_enabled", lambda *_a: True)
    assert cli.main(["--data-dir", str(tmp_path), "decision"]) == 0
    out = capsys.readouterr().out
    assert strip_ansi(out) == DECISION_TEMPLATE + "\n"
    assert "\x1b[38;2;3;187;0mpermitted\x1b[0m" in out


# --------------------------------------------------------------------------- balance


def _balance(amount: str, currency: str = "CNY") -> dict:
    return {"balances": [{"currency": currency, "total_balance": amount}]}


def test_balance_is_zero_helper():
    assert balance_is_zero(_balance("0.00")) is True
    assert balance_is_zero(_balance("-1.00")) is True
    assert balance_is_zero(_balance("0.01")) is False
    assert balance_is_zero({
        "balances": [
            {"currency": "CNY", "total_balance": "0.00"},
            {"currency": "USD", "total_balance": "2.00"},
        ],
    }) is False
    assert balance_is_zero({"balance": "0.00", "currency": "USD"}) is True
    assert balance_is_zero({"balance": "—", "currency": ""}) is False
    assert balance_is_zero(None) is False
    assert balance_is_zero({}) is False


def test_status_zero_balance_is_red():
    both_zero = {
        "balances": [
            {"currency": "CNY", "total_balance": "0.00"},
            {"currency": "USD", "total_balance": "0.00"},
        ],
    }
    for bal, text in (
        (_balance("0.00"), "0.00 CNY"),
        (both_zero, "0.00 CNY, 0.00 USD"),
        ({"balance": "0.00", "currency": "USD"}, "0.00 USD"),
    ):
        out = compact_status_text(make_status_view(enabled=False, mode="demo"), bal, color=True)
        assert strip_ansi(out) == STATUS_TEMPLATE.replace("30.60 CNY", text)
        assert "\x1b[48;2;0;0;0m\x1b[38;2;255;255;255mAPI balance: \x1b[0m" in out
        assert f"\x1b[48;2;0;0;0m\x1b[38;2;255;49;78m{text}\x1b[0m" in out


def test_status_positive_balance_stays_white():
    out = compact_status_text(make_status_view(enabled=True, mode="strict"), _balance("30.60"), color=True)
    balance_line = out.split("\n")[2]
    assert balance_line == "\x1b[48;2;0;0;0m\x1b[38;2;255;255;255mAPI balance: 30.60 CNY.\x1b[0m"
    assert "\x1b[38;2;255;49;78m" not in balance_line


def test_status_unavailable_balance_is_amber():
    out = compact_status_text(make_status_view(), None, color=True)
    assert "\x1b[48;2;0;0;0m\x1b[38;2;255;193;7munavailable\x1b[0m" in out


def test_cli_status_zero_balance_is_red_for_tty(tmp_path, monkeypatch, capsys):
    view = make_status_view(enabled=True, mode="strict")
    balance = _balance("0.00")

    class FakeClient:
        def status(self):
            return view

        def check_api_key(self):
            return KeyCheckResult(balance=balance, available=True)

    monkeypatch.setattr(cli, "_make_client", lambda _d: FakeClient())
    monkeypatch.setattr(cli, "_colors_enabled", lambda *_a: True)
    assert cli.main(["--data-dir", str(tmp_path), "status"]) == 0
    out = capsys.readouterr().out
    assert "\x1b[38;2;255;49;78m0.00 CNY\x1b[0m" in out


# --------------------------------------------------------------------------- rules / pending / mode


def make_rules_view(*, mode="demo", enabled=True, allowances=None, deny_rules=None, pending=None, now_ts=1_800_000_000.0):
    return RulesView(
        mode=mode,
        enabled=enabled,
        policy={
            "protected_hours": [],
            "allowances": {"gaming": None, "entertainment": None, **(allowances or {})},
            "deny_rules": list(deny_rules or []),
        },
        cooldowns={"relax_hours": 24, "schedule_hours": 48, "config_relax_hours": 24, "strict_exit_hours": 48},
        pending=pending,
        now_ts=now_ts,
    )


def make_pending(*, not_before: float, now_ts: float) -> dict:
    return {
        "id": "p1",
        "summary": "Игры 60 мин",
        "effects": [],
        "created_ts": now_ts - 60,
        "not_before_ts": not_before,
        "cooldown_hours": 24.0,
        "source": "chat",
    }


def test_rules_colors_allowed_green_and_prohibited_red():
    view = make_rules_view(
        allowances={"entertainment": {"daily_minutes": 60}},
        deny_rules=[{"id": "r1", "text": "Без шортсов", "category": "entertainment"}],
    )
    plain = rules_text(view)
    out = rules_text(view, color=True)
    assert strip_ansi(out) == plain
    assert "Режим: демо" in plain
    assert "  - Игры: не разрешены (полный запрет)" in plain
    assert "\x1b[38;2;255;193;7mдемо\x1b[0m" in out
    assert "\x1b[38;2;255;49;78mне разрешены (полный запрет)\x1b[0m" in out
    assert "\x1b[38;2;3;187;0m60 мин/день\x1b[0m" in out
    assert "\x1b[38;2;255;49;78mr1: «Без шортсов»\x1b[0m" in out
    assert "\x1b[38;2;204;204;204mОтложенных изменений нет.\x1b[0m" in out


def test_rules_strict_mode_is_green():
    out = rules_text(make_rules_view(mode="strict"), color=True)
    assert "\x1b[38;2;3;187;0mстрогий\x1b[0m" in out


def test_pending_colors_waiting_amber_and_ready_green():
    now = 1_800_000_000.0
    waiting = make_pending(not_before=now + 3600, now_ts=now)
    plain = render_pending(waiting, now)
    out = render_pending(waiting, now, color=True)
    assert strip_ansi(out) == plain
    assert "\x1b[38;2;255;193;7mИгры 60 мин\x1b[0m" in out
    assert "\x1b[38;2;255;193;7m24 ч\x1b[0m" in out
    assert "\x1b[38;2;255;193;7mПодтвердить можно после " in out
    assert "\x1b[38;2;3;187;0mПауза истекла." not in out

    ready = make_pending(not_before=now - 1, now_ts=now)
    out_ready = render_pending(ready, now, color=True)
    assert strip_ansi(out_ready) == render_pending(ready, now)
    assert "\x1b[38;2;3;187;0mПауза истекла. Подтвердите изменение цитатой: strictor confirm · Отменить: strictor cancel\x1b[0m" in out_ready


def test_pending_absent_is_muted():
    assert render_pending(None) == "Отложенных изменений нет."
    assert render_pending(None, 0.0, color=True) == "\x1b[48;2;0;0;0m\x1b[38;2;204;204;204mОтложенных изменений нет.\x1b[0m"


def test_rules_includes_colored_pending():
    now = 1_800_000_000.0
    pending = make_pending(not_before=now + 3600, now_ts=now)
    out = rules_text(make_rules_view(pending=pending, now_ts=now), color=True)
    assert "\x1b[48;2;0;0;0m\x1b[38;2;255;255;255mОтложенное изменение: \x1b[0m" in out
    assert "\x1b[38;2;255;193;7mИгры 60 мин\x1b[0m" in out
    assert "Отложенных изменений нет." not in strip_ansi(out)


def test_mode_text_colors():
    out = mode_text(make_status_view(enabled=False, mode="demo"), color=True)
    assert strip_ansi(out) == "Режим: демо; контроль: выключен\nОтложенных изменений нет."
    assert "\x1b[38;2;255;193;7mдемо\x1b[0m" in out
    assert "\x1b[38;2;255;49;78mвыключен\x1b[0m" in out
    out_strict = mode_text(make_status_view(enabled=True, mode="strict"), color=True)
    assert "\x1b[38;2;3;187;0mстрогий\x1b[0m" in out_strict
    assert "\x1b[38;2;3;187;0mвключён\x1b[0m" in out_strict


def test_cli_rules_and_mode_print_colors_for_tty(tmp_path, monkeypatch, capsys):
    rules_view = make_rules_view()
    status_view = make_status_view(enabled=True, mode="strict")

    class FakeClient:
        def rules(self):
            return rules_view

        def status(self):
            return status_view

    monkeypatch.setattr(cli, "_make_client", lambda _d: FakeClient())
    monkeypatch.setattr(cli, "_colors_enabled", lambda *_a: True)
    assert cli.main(["--data-dir", str(tmp_path), "rules"]) == 0
    out = capsys.readouterr().out
    assert out == rules_text(rules_view, color=True) + "\n"
    assert "\x1b[38;2;255;49;78mне разрешены (полный запрет)\x1b[0m" in out
    assert cli.main(["--data-dir", str(tmp_path), "mode"]) == 0
    out = capsys.readouterr().out
    assert out == mode_text(status_view, color=True) + "\n"
    assert "\x1b[38;2;3;187;0mстрогий\x1b[0m" in out


# --------------------------------------------------------------------------- key / doctor / stats


def test_api_key_check_colors_balance_and_availability():
    zero = KeyCheckResult(balance=_balance("0.00"), available=True)
    assert api_key_check_text(zero) == "API-ключ действителен. Баланс: 0.00 CNY. API доступен."
    out = api_key_check_text(zero, color=True)
    assert strip_ansi(out) == "API-ключ действителен. Баланс: 0.00 CNY. API доступен."
    assert "\x1b[38;2;3;187;0mAPI-ключ действителен\x1b[0m" in out
    assert "\x1b[38;2;255;49;78m0.00 CNY\x1b[0m" in out
    assert "\x1b[38;2;3;187;0mдоступен\x1b[0m" in out

    unavailable = KeyCheckResult(balance=_balance("12.50"), available=False)
    out_unavailable = api_key_check_text(unavailable, color=True)
    assert "\x1b[38;2;255;49;78mНЕДОСТУПЕН (проверьте баланс)\x1b[0m" in out_unavailable
    assert "\x1b[38;2;255;49;78m12.50 CNY\x1b[0m" not in out_unavailable


def test_api_key_saved_colors_zero_balance_red():
    zero = KeyCheckResult(balance=_balance("0.00"), available=True)
    assert api_key_saved_text(zero) == "API-ключ сохранён и проверен. Баланс: 0.00 CNY."
    out = api_key_saved_text(zero, color=True)
    assert strip_ansi(out) == "API-ключ сохранён и проверен. Баланс: 0.00 CNY."
    assert "\x1b[38;2;255;49;78m0.00 CNY\x1b[0m" in out
    positive = KeyCheckResult(balance=_balance("5.00"), available=True)
    assert "\x1b[38;2;255;49;78m" not in api_key_saved_text(positive, color=True)
    no_balance = KeyCheckResult(balance={}, available=True)
    assert api_key_saved_text(no_balance) == "API-ключ сохранён и проверен."
    out_no_balance = api_key_saved_text(no_balance, color=True)
    assert strip_ansi(out_no_balance) == "API-ключ сохранён и проверен."
    assert out_no_balance.startswith("\x1b[48;2;0;0;0m\x1b[38;2;3;187;0mAPI-ключ сохранён и проверен\x1b[0m")


def test_doctor_line_colors_tags():
    assert doctor_line("OK", "Всё хорошо") == "[OK]   Всё хорошо"
    assert doctor_line("WARN", "Осторожно") == "[WARN] Осторожно"
    assert doctor_line("FAIL", "Плохо") == "[FAIL] Плохо"
    assert doctor_line("INFO", "Заметка") == "[INFO] Заметка"
    assert doctor_line("OK", "Всё хорошо", color=True) == (
        "\x1b[48;2;0;0;0m\x1b[38;2;3;187;0m[OK]   \x1b[0mВсё хорошо"
    )
    assert "\x1b[38;2;255;193;7m[WARN] \x1b[0m" in doctor_line("WARN", "x", color=True)
    assert "\x1b[38;2;255;49;78m[FAIL] \x1b[0m" in doctor_line("FAIL", "x", color=True)
    assert "\x1b[38;2;204;204;204m[INFO] \x1b[0m" in doctor_line("INFO", "x", color=True)


def test_doctor_line_body_always_neutral():
    for tag in ("OK", "WARN", "FAIL", "INFO"):
        out = doctor_line(tag, "Body text.", color=True)
        assert out.endswith("\x1b[0mBody text.")
        # Only the tag is styled: the body has no foreground/background color codes.
        body = out.split("\x1b[0m", 1)[1]
        assert body == "Body text."
        assert "\x1b[" not in body
        assert FIGMA_TEXT not in out


DOCTOR_TEMPLATE = """STRICTOR · v{version}
[OK]   Configuration and signatures are valid.
[OK]   Background agent is responding.
[OK]   Scheduled task "Strictor Agent" is registered.
[OK]   Scheduled task "Strictor Watchdog" is registered.
[OK]   AI API key is valid."""


def _doctor_fakes(monkeypatch, *, alive=True, tasks_registered=True, available=True):
    from types import SimpleNamespace

    class FakeClient:
        def ping(self, timeout=1.0):
            return alive

        def check_api_key(self, timeout=30):
            return KeyCheckResult(balance=_balance("12.50"), available=available)

    monkeypatch.setattr(cli, "load_state_snapshot", lambda _d: SimpleNamespace(runtime={"mode": "demo", "enabled": True}))
    monkeypatch.setattr(cli, "_make_client", lambda _d: FakeClient())
    monkeypatch.setattr(cli, "_task_registered", lambda _t: tasks_registered)
    monkeypatch.setattr(cli.sys, "frozen", True, raising=False)


def test_cli_doctor_matches_figma_design(tmp_path, monkeypatch, capsys):
    from strictor import __version__

    _doctor_fakes(monkeypatch)
    monkeypatch.setattr(cli, "_colors_enabled", lambda *_a: False)
    assert cli.main(["--data-dir", str(tmp_path), "doctor"]) == 0
    expected = DOCTOR_TEMPLATE.format(version=__version__)
    assert capsys.readouterr().out == expected + "\n"

    monkeypatch.setattr(cli, "_colors_enabled", lambda *_a: True)
    assert cli.main(["--data-dir", str(tmp_path), "doctor"]) == 0
    out = capsys.readouterr().out
    assert strip_ansi(out) == expected + "\n"
    # Only the [OK] tags are highlighted (green #03bb00 on black); header and body text are neutral.
    assert out.startswith(expected.split("\n")[0] + "\n")
    ok_line = "\x1b[48;2;0;0;0m\x1b[38;2;3;187;0m[OK]   \x1b[0mConfiguration and signatures are valid."
    assert "\n" + ok_line + "\n" in out
    assert out.count("\x1b[38;2;3;187;0m[OK]   \x1b[0m") == 5
    assert out.count("\x1b[") == 5 * 3  # each line styles only its 7-char tag
    assert "\x1b[38;2;204;204;204m" not in out
    assert "\x1b[38;2;255;255;255m" not in out


def test_cli_doctor_colors_failures_and_warnings(tmp_path, monkeypatch, capsys):
    from strictor.contract import APIError
    from strictor.ipc import IPCFailure

    def not_configured(_d):
        raise APIError("not_configured")

    class FakeClient:
        def ping(self, timeout=1.0):
            return False

        def version(self, timeout=1.0):
            raise IPCFailure("pipe busy")

    monkeypatch.setattr(cli.sys, "frozen", True, raising=False)
    monkeypatch.setattr(cli, "load_state_snapshot", not_configured)
    monkeypatch.setattr(cli, "_make_client", lambda _d: FakeClient())
    monkeypatch.setattr(cli, "_task_registered", lambda _t: False)
    monkeypatch.setattr(cli, "_colors_enabled", lambda *_a: True)
    assert cli.main(["--data-dir", str(tmp_path), "doctor"]) == 1
    out = capsys.readouterr().out
    plain = strip_ansi(out)
    assert "[FAIL] Configuration not found — run strictor setup / install." in plain
    assert "[FAIL] Background agent is not responding (strictor on / reboot / strictor doctor)." in plain
    assert "       Reason: pipe busy" in plain
    assert '[WARN] Scheduled task "Strictor Agent" is not found (normal when running from source).' in plain
    assert "\x1b[38;2;255;49;78m[FAIL] \x1b[0m" in out
    assert "\x1b[38;2;255;193;7m[WARN] \x1b[0m" in out
    assert "\x1b[48;2;0;0;0m\x1b[38;2;255;49;78m[FAIL] \x1b[0mConfiguration not found — run strictor setup / install.\n" in out
    assert "\n       Reason: pipe busy\n" in out
    assert "\x1b[38;2;204;204;204m" not in out
    assert "\x1b[38;2;255;255;255m" not in out


def test_cli_doctor_api_key_unavailable_is_fail(tmp_path, monkeypatch, capsys):
    _doctor_fakes(monkeypatch, available=False)
    monkeypatch.setattr(cli, "_colors_enabled", lambda *_a: True)
    assert cli.main(["--data-dir", str(tmp_path), "doctor"]) == 0
    out = capsys.readouterr().out
    plain = strip_ansi(out)
    assert "[FAIL] AI API key is valid, but the API is unavailable (check the balance)." in plain
    assert "\x1b[38;2;255;49;78m[FAIL] \x1b[0m" in out


def test_effect_kind_line_colors_by_kind():
    assert effect_kind_line("  Игры: разрешено", "relax") == "  Игры: разрешено   [послабление]"
    assert "\x1b[38;2;255;193;7mпослабление\x1b[0m" in effect_kind_line("  Игры: разрешено", "relax", color=True)
    assert "\x1b[38;2;3;187;0mужесточение\x1b[0m" in effect_kind_line("x", "tighten", color=True)
    assert "\x1b[38;2;204;204;204mбез изменений\x1b[0m" in effect_kind_line("x", "noop", color=True)


def _stats_view(*, blocks=3, offline_blocks=1):
    return StatsView(
        period="today", start_ts=0.0, now_ts=0.0,
        categories={"gaming": 600.0, "entertainment": 0.0},
        blocks=blocks, offline_blocks=offline_blocks,
        api={"calls": 2, "total_tokens": 10, "prompt_tokens": 6, "completion_tokens": 4, "cache_hit_tokens": 0, "cost_usd": 0.001},
        events=[],
    )


def test_stats_colors_blocks():
    view = _stats_view(blocks=3, offline_blocks=1)
    out = stats_text(view, color=True)
    assert strip_ansi(out) == stats_text(view)
    assert "\x1b[38;2;255;49;78m3\x1b[0m" in out
    assert "\x1b[38;2;255;193;7m1\x1b[0m" in out
    clean = stats_text(_stats_view(blocks=0, offline_blocks=0), color=True)
    assert "\x1b[38;2;255;49;78m" not in clean
    assert "\x1b[38;2;255;193;7m" not in clean


# --------------------------------------------------------------------------- chat status


def test_chat_status_colors_applied_pending_rejected():
    applied = ChatResultView(reply="Ок.", status_code="applied", status_params={"summary": "Игры 60 мин"})
    reply, status = chat_reply_and_status(applied, color=True)
    assert reply == "Ок."
    assert status == "\x1b[48;2;0;0;0m\x1b[38;2;3;187;0m✅ Применено сразу: Игры 60 мин\x1b[0m"

    now = 1_800_000_000.0
    pending = ChatResultView(
        reply="Ок.", status_code="pending_created",
        status_params={"pending": make_pending(not_before=now + 3600, now_ts=now)},
    )
    _, status = chat_reply_and_status(pending, color=True)
    assert "\x1b[38;2;255;193;7m⏳ Послабление контроля отложено до " in status
    assert strip_ansi(status) == pending_created_plain(pending.status_params["pending"])

    rejected = ChatResultView(
        reply="Ответ.", status_code="validation_rejected",
        issues=[{"code": "unknown_op", "params": {"op": "x"}}],
    )
    reply, status = chat_reply_and_status(rejected, color=True)
    assert reply.startswith("Ответ.\n\n\x1b[48;2;0;0;0m\x1b[38;2;255;49;78m⚠️ Система контроля отклонила изменение:")
    assert status is None

    demo = ChatResultView(
        reply="Ок.", status_code="applied_demo",
        status_params={
            "summary": "Игры 60 мин", "cooldown_hours": 24.0, "has_relaxation": True,
            "runtime": {"mode": "demo", "enabled": True},
        },
    )
    _, status = chat_reply_and_status(demo, color=True)
    lines = status.split("\n")
    assert lines[0].startswith("\x1b[48;2;0;0;0m\x1b[38;2;3;187;0m✅ Применено сразу (демо-режим): Игры 60 мин")
    assert lines[1].startswith("\x1b[48;2;0;0;0m\x1b[38;2;204;204;204mℹ В строгом режиме")


def pending_created_plain(pending: dict) -> str:
    from strictor.presentation import pending_created_message

    return pending_created_message(pending)
