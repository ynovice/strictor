import threading
import time

import pytest

from strictor.agent import Agent
from strictor.client import CoreClient
from strictor.config import default_config
from strictor.contract import APIError
from strictor.deepseek import DeepSeekError
from strictor.presentation import (
    chat_reply_and_status,
    compact_status_text,
    last_decision_text,
    pending_message,
    render_api_error,
    render_pending,
)
from strictor.store import StateStore, default_policy, default_runtime


class FakeClient:
    def __init__(self):
        self.chat_replies = []
        self.guardian_approve = True
        self.guardian_calls = []
        self.chat_calls = 0
        self.configured = None
        self.key_check_error = None

    def configure(self, **kw):
        self.configured = kw

    def check_key(self, timeout=15):
        if self.key_check_error:
            raise self.key_check_error
        return {"ok": True, "is_available": True, "balance": "12.50", "currency": "USD"}

    def chat_json(self, messages, *, kind, max_tokens=500, temperature=0.2, timeout=None):
        if kind == "chat":
            self.chat_calls += 1
            r = self.chat_replies.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        if kind == "guardian":
            self.guardian_calls.append(messages)
            return {"approve": self.guardian_approve, "reason": "оценка Стража"}
        return {"activity": "тест", "category": "neutral", "confidence": 0.9, "reason": "тест", "deny_rule_id": None}


class DummyMonitor:
    instances = []

    def __init__(self, *a, **kw):
        self.running = False
        self.overlay_active = threading.Event()
        self.closed = []
        DummyMonitor.instances.append(self)

    def start(self):
        self.running = True

    def is_alive(self):
        return self.running

    def stop(self):
        self.running = False

    def join(self, timeout=None):
        pass

    def overlay_closed(self, action="dismiss"):
        self.closed.append(action)
        self.overlay_active.clear()

    def get_status(self):
        return {
            "state": "monitoring", "process": "firefox.exe", "title": "тест", "activity": "тест",
            "category": "neutral", "confidence": 0.9, "verdict_reason": "", "source": "api",
            "decision": "allow", "reason_code": "allowed_non_leisure", "reason_params": {},
            "remaining_seconds": None, "api_ok": True, "api_error": None, "outage_seconds": 0.0,
            "updated_ts": time.time(), "last_non_terminal": None,
        }


class Harness:
    def __init__(self, tmp_path, *, runtime=None, cfg=None, policy=None, client=None):
        self.tmp = tmp_path
        self.fake = client or FakeClient()
        store = StateStore(tmp_path)
        store.save_setup(cfg or default_config(), policy or default_policy([]), runtime or default_runtime(), "sk-test")
        DummyMonitor.instances.clear()
        self.agent = Agent(
            tmp_path, use_tk=False, enable_overlay=False,
            client_factory=lambda *_a: self.fake, monitor_factory=DummyMonitor,
        )
        self.thread = threading.Thread(target=self.agent.run_headless, daemon=True)
        self.thread.start()
        self.client = CoreClient(tmp_path)
        for _ in range(60):
            if self.client.ping():
                break
            time.sleep(0.05)
        assert self.client.ping()

    def status(self):
        return self.client.status()

    def state(self):
        return self.agent.store.refresh_if_changed()

    def chat(self, text, reply, **guardian):
        if "approve" in guardian:
            self.fake.guardian_approve = guardian["approve"]
        self.fake.chat_replies.append(reply)
        return self.client.chat(text, [])

    def close(self):
        try:
            self.client.shutdown(timeout=3.0)
        except Exception:
            pass
        self.thread.join(timeout=4.0)


@pytest.fixture
def demo(tmp_path):
    h = Harness(tmp_path)
    yield h
    h.close()


@pytest.fixture
def strict(tmp_path):
    h = Harness(tmp_path, runtime={"mode": "strict", "enabled": True, "created_at": ""})
    yield h
    h.close()


def expire_pending(h):
    st = h.state()
    st.pending["not_before_ts"] = time.time() - 1
    h.agent.store.set_state(st)


def test_status_shows_last_non_terminal_decision_not_the_terminal(demo):
    class StatusMon:
        def is_alive(self):
            return True

        def get_status(self):
            return {
                "state": "monitoring", "process": "WindowsTerminal.exe", "title": "PowerShell",
                "activity": "", "category": "work",
                "confidence": 1.0, "source": "trusted",
                "decision": "allow", "reason_code": "allowed_non_leisure", "reason_params": {},
                "api_ok": True, "api_error": None, "outage_seconds": 0,
                "last_non_terminal": {
                    "state": "monitoring", "process": "firefox.exe", "title": "Лекция — Mozilla Firefox",
                    "activity": "VK Видео: лекция", "category": "education",
                    "confidence": 0.78, "source": "api", "decision": "allow",
                    "reason_code": "allowed_non_leisure", "reason_params": {}, "updated_ts": time.time(),
                },
            }

    demo.agent.monitor = StatusMon()
    out = last_decision_text(demo.status())
    assert out == (
        "Last decision:\n"
        "    | Process: firefox.exe\n"
        "    | Content: «Лекция — Mozilla Firefox»\n"
        "    | Category: education\n"
        "    | Confidence: 0.78\n"
        "    | Source: api\n"
        "    | Verdict: permitted"
    )
    assert "WindowsTerminal.exe" not in out
    # The compact status command is a different view and does not include the last decision.
    status = compact_status_text(demo.status())
    assert status.startswith("State: on.\nMode: demo.\nAPI balance: ")
    assert "Last decision" not in status


def test_browser_kill_closes_tab_only_and_falls_back_to_minimize(demo, monkeypatch):
    import strictor.agent as agent_mod

    calls = []
    agent = demo.agent

    def fake_close_tab(hwnd, *, timeout=0.8, after_focus=None):
        calls.append(("close_tab", hwnd))
        if after_focus is not None:
            after_focus()  # must clear _overlay_req but not break the handler
        return True, "tab_closed"

    monkeypatch.setattr(agent_mod, "close_browser_tab", fake_close_tab)
    monkeypatch.setattr(agent_mod, "terminate_process_tree", lambda *a, **k: calls.append(("terminate", a)) or (True, "killed"))
    monkeypatch.setattr(agent_mod, "minimize_window", lambda hwnd: calls.append(("minimize", hwnd)) or True)

    # Browser: "kill" closes only the active tab, never the whole browser process tree
    agent._overlay_req = {"window": {"hwnd": 11, "pid": 22, "process": "firefox.exe", "title": "Развлечение — Mozilla Firefox"}}
    agent._on_overlay_action("kill")
    assert ("close_tab", 11) in calls
    assert not any(c[0] == "terminate" for c in calls)
    assert agent.monitor.closed[-1] == "kill"

    # Non-browser: process tree termination as before
    calls.clear()
    agent._overlay_req = {"window": {"hwnd": 33, "pid": 44, "process": "game.exe", "title": "Some Game"}}
    agent._on_overlay_action("kill")
    assert any(c[0] == "terminate" for c in calls)
    assert not any(c[0] == "close_tab" for c in calls)
    assert agent.monitor.closed[-1] == "kill"

    # Browser tab close failure: fall back to minimizing the window (grace period)
    calls.clear()
    monkeypatch.setattr(agent_mod, "close_browser_tab", lambda hwnd, **k: (False, "tab_close_failed"))
    agent._overlay_req = {"window": {"hwnd": 55, "pid": 66, "process": "chrome.exe", "title": "YouTube"}}
    agent._on_overlay_action("kill")
    assert ("minimize", 55) in calls
    assert not any(c[0] == "terminate" for c in calls)
    assert agent.monitor.closed[-1] == "minimize"

    # Explicit "minimize" also minimizes the offending app window (e.g. a background-media owner).
    calls.clear()
    agent._overlay_req = {"window": {"hwnd": 77, "pid": 88, "process": "chrome.exe", "title": "Игра"}, "background_media": True}
    agent._on_overlay_action("minimize")
    assert ("minimize", 77) in calls
    assert agent.monitor.closed[-1] == "minimize"


def test_demo_chat_applies_immediately_with_strict_warning(demo):
    r = demo.chat(
        "Разреши игры 2 часа раз в два дня",
        {"reply": "Разрешаю.", "ops": [{"op": "set_allowance", "category": "gaming", "daily_minutes": 120, "rest_days_between": 1, "max_days_per_week": 4, "weekly_minutes": 480, "session_minutes": 120}], "summary": "Игры 2ч раз в два дня"},
    )
    reply, status = chat_reply_and_status(r)
    assert r.status_code == "applied_demo" and reply == "Разрешаю."
    assert "Применено сразу (мягкий режим)" in status
    assert "охлаждения 24 ч" in status and "подтверждения" in status
    assert demo.fake.guardian_calls == []
    st = demo.state()
    assert st.policy["allowances"]["gaming"]["daily_minutes"] == 120
    assert st.pending is None and st.runtime["mode"] == "demo"
    assert st.policy["history"][-1]["kind"] == "demo_applied"
    assert demo.agent.monitor is not None and demo.agent.monitor.is_alive()


def test_demo_chat_config_and_cooldown_changes_immediate(demo):
    r = demo.chat("Ужесточь", {"reply": "Готово.", "ops": [{"op": "set_config", "key": "monitor.poll_interval_seconds", "value": 0.5}], "summary": "poll 0.5"})
    _, status = chat_reply_and_status(r)
    assert "Применено сразу (мягкий режим)" in status and ("ужесточение" in status.lower() or "без паузы" in status)
    assert demo.state().config["monitor"]["poll_interval_seconds"] == 0.5
    r = demo.chat("Ослабь охлаждение", {"reply": "Ок.", "ops": [{"op": "set_config", "key": "cooldowns.hours", "value": 2}], "summary": "охлаждение 2 ч"})
    _, status = chat_reply_and_status(r)
    assert "Применено сразу (мягкий режим)" in status
    assert "охлаждения 24 ч" in status  # warned about the OLD cooldown value
    assert demo.state().config["cooldowns"]["hours"] == 2
    # invalid / fixed parameter rejected deterministically, no Guardian
    r = demo.chat("Смени API", {"reply": "Сейчас.", "ops": [{"op": "set_config", "key": "api.base_url", "value": "https://evil.example"}], "summary": "api"})
    reply, _ = chat_reply_and_status(r)
    assert r.status_code == "validation_rejected"
    assert "отклонила изменение" in reply and "зафиксирован" in reply
    assert demo.state().config["api"]["base_url"] == "https://api.deepseek.com"


def test_demo_chat_off_and_on_preserve_rules(demo):
    demo.chat("игры", {"reply": "Ок.", "ops": [{"op": "set_allowance", "category": "gaming", "daily_minutes": 90}], "summary": "игры 90"})
    r = demo.chat("выключи", {"reply": "Выключаю.", "ops": [{"op": "control_off"}], "summary": "выключение"})
    _, status = chat_reply_and_status(r)
    assert "Применено сразу" in status and "выключен" in status.lower()
    st = demo.state()
    assert st.runtime == {"mode": "demo", "enabled": False, "created_at": ""}
    assert demo.agent.monitor is None
    # second off is rejected by the core with a typed error
    with pytest.raises(APIError) as exc_info:
        demo.client.control_off()
    assert exc_info.value.code == "already_off"
    # on -> demo with the same rules
    res = demo.client.control_on()
    assert res.outcome == "applied" and res.runtime["mode"] == "demo"
    st = demo.state()
    assert st.runtime["mode"] == "demo" and st.runtime["enabled"] is True
    assert st.policy["allowances"]["gaming"]["daily_minutes"] == 90
    assert demo.agent.monitor is not None and demo.agent.monitor.is_alive()


def test_demo_to_strict_via_chat_immediate(demo):
    r = demo.chat("строгий", {"reply": "Включаю.", "ops": [{"op": "set_mode", "mode": "strict"}], "summary": "строгий режим"})
    _, status = chat_reply_and_status(r)
    assert "Применено сразу" in status and "строгий" in status.lower()
    st = demo.state()
    assert st.runtime["mode"] == "strict" and st.runtime["enabled"] is True
    assert demo.fake.guardian_calls == []


def test_strict_tightening_immediate_after_guardian(strict):
    r = strict.chat("запрети утром", {"reply": "Добавляю запрет.", "ops": [{"op": "add_deny", "category": "entertainment", "window": {"start": "09:00", "end": "12:00"}, "text": "Без развлечений утром"}], "summary": "запрет утром"})
    _, status = chat_reply_and_status(r)
    assert "Применено сразу" in status and "отложено" not in status
    assert len(strict.fake.guardian_calls) == 1
    st = strict.state()
    assert len(st.policy["deny_rules"]) == 1 and st.pending is None


def test_strict_relaxation_pending_guardian_and_cancel(strict):
    r = strict.chat("разреши игры", {"reply": "Предлагаю игры.", "ops": [{"op": "set_allowance", "category": "gaming", "daily_minutes": 120, "rest_days_between": 1}], "summary": "Игры 2ч раз в два дня"}, approve=True)
    _, status = chat_reply_and_status(r)
    assert r.status_code == "pending_created"
    assert "отложено" in status and "охлаждение 24 ч" in status
    assert len(strict.fake.guardian_calls) == 1
    st = strict.state()
    assert st.pending is not None and st.policy["allowances"]["gaming"] is None
    nb = st.pending["not_before_ts"]
    assert abs((nb - time.time()) - 24 * 3600) < 15
    # second relaxation is rejected while pending
    r = strict.chat("ещё", {"reply": "Ещё.", "ops": [{"op": "set_config", "key": "monitor.poll_interval_seconds", "value": 2.0}], "summary": "poll 2"})
    reply, _ = chat_reply_and_status(r)
    assert r.status_code == "pending_exists"
    assert "Уже есть отложенное изменение" in reply
    assert strict.state().config["monitor"]["poll_interval_seconds"] == 0.7
    # confirmation before cooldown expires is rejected by the core (no quote server-side)
    view = strict.client.pending()
    assert view.can_confirm is False
    with pytest.raises(APIError) as exc_info:
        strict.client.confirm_pending(st.pending["id"])
    assert exc_info.value.code == "cooldown_active"
    assert "Пауза" in render_api_error(exc_info.value)
    # cancel
    assert strict.client.cancel_pending().outcome == "cancelled"
    assert strict.state().pending is None


def test_strict_guardian_can_reject(strict):
    r = strict.chat("разреши 23 часа", {"reply": "Ладно.", "ops": [{"op": "set_allowance", "category": "entertainment", "daily_minutes": 1380}], "summary": "23 часа"}, approve=False)
    reply, _ = chat_reply_and_status(r)
    assert r.status_code == "guardian_rejected" and "Страж контроля отклонил" in reply
    assert strict.state().pending is None and strict.state().policy["allowances"]["entertainment"] is None


def test_strict_invalid_ops_never_reach_guardian(strict):
    r = strict.chat("сломай", {"reply": "Пробую.", "ops": [{"op": "set_config", "key": "api.model", "value": "other"}], "summary": "x"})
    reply, _ = chat_reply_and_status(r)
    assert r.status_code == "validation_rejected" and "отклонила изменение" in reply
    assert strict.fake.guardian_calls == []
    r = strict.chat("шум", {"reply": "Пробую.", "ops": [{"op": "set_allowance", "category": "gaming", "daily_minutes": 5000}], "summary": "x"})
    reply, _ = chat_reply_and_status(r)
    assert r.status_code == "validation_rejected" and "отклонила изменение" in reply and strict.fake.guardian_calls == []


def test_chat_ai_error_leaves_state_untouched(strict):
    r = strict.chat("привет", DeepSeekError("нет сети", status=0))
    reply, status = chat_reply_and_status(r)
    assert r.status_code == "ai_error"
    assert "Не удалось получить ответ" in reply and "не применены" in status
    assert strict.state().runtime["mode"] == "strict"


def test_strict_off_requires_cooldown_confirm_and_on_restores_demo(strict):
    # prepare a rule that must survive the off/on cycle
    r = strict.chat("игры", {"reply": "ок", "ops": [{"op": "set_allowance", "category": "gaming", "daily_minutes": 95}], "summary": "игры 95"}, approve=True)
    assert r.status_code == "pending_created"
    expire_pending(strict)
    view = strict.client.pending()
    assert view.can_confirm is True
    res = strict.client.confirm_pending(view.pending["id"])
    assert res.outcome == "applied"
    assert strict.state().policy["allowances"]["gaming"]["daily_minutes"] == 95
    # strict off -> pending 24h (unified cooldown), control stays strict and enabled
    res = strict.client.control_off("Выключение контроля")
    assert res.outcome == "pending" and res.pending["cooldown_hours"] == 24.0
    msg = pending_message(res.pending, "Выключение в строгом режиме требует охлаждения. Пока контроль продолжает работать.")
    assert "охлаждения" in msg and "24 ч" in msg
    st = strict.state()
    assert st.runtime["mode"] == "strict" and st.runtime["enabled"] is True
    assert st.pending is not None and st.pending["cooldown_hours"] == 24.0
    assert strict.agent.monitor is not None and strict.agent.monitor.is_alive()
    # cancel -> still strict
    strict.client.cancel_pending()
    # request again, then simulate expiry and confirm (quote ceremony is client-side)
    strict.client.control_off("Выключение контроля")
    expire_pending(strict)
    view = strict.client.pending()
    assert view.can_confirm
    good = strict.client.confirm_pending(view.pending["id"])
    assert good.outcome == "applied"
    st = strict.state()
    assert st.runtime["mode"] == "demo" and st.runtime["enabled"] is False
    assert st.pending is None
    assert strict.agent.monitor is None
    # on -> demo with the same rules/settings
    res = strict.client.control_on()
    assert res.outcome == "applied"
    st = strict.state()
    assert st.runtime["mode"] == "demo" and st.runtime["enabled"] is True
    assert st.policy["allowances"]["gaming"]["daily_minutes"] == 95
    assert strict.agent.monitor is not None and strict.agent.monitor.is_alive()


def test_confirm_pending_requires_cooldown_and_matching_id(strict):
    strict.client.set_mode("demo")  # creates pending 24h
    view = strict.client.pending()
    assert view.pending is not None and not view.can_confirm and view.remaining_seconds > 0
    with pytest.raises(APIError) as exc_info:
        strict.client.confirm_pending("wrong-id")
    assert exc_info.value.code == "pending_mismatch"
    expire_pending(strict)
    with pytest.raises(APIError) as exc_info:
        strict.client.confirm_pending("wrong-id")
    assert exc_info.value.code == "pending_mismatch"
    # pending still exists and can be confirmed with the right id
    view = strict.client.pending()
    assert view.pending is not None
    assert strict.client.confirm_pending(view.pending["id"]).outcome == "applied"
    assert strict.state().pending is None


def test_mode_demo_and_strict_commands(strict):
    res = strict.client.set_mode("demo", "Возврат в мягкий режим")
    assert res.outcome == "pending" and res.pending["cooldown_hours"] == 24.0
    with pytest.raises(APIError) as exc_info:
        strict.client.control_off()
    assert exc_info.value.code == "pending_exists"
    assert "Уже есть отложенное" in render_api_error(exc_info.value)
    strict.client.cancel_pending()
    assert strict.state().pending is None
    # switch to demo via expiry + confirm
    strict.client.set_mode("demo")
    expire_pending(strict)
    view = strict.client.pending()
    assert strict.client.confirm_pending(view.pending["id"]).outcome == "applied"
    st = strict.state()
    assert st.runtime == {"mode": "demo", "enabled": True, "created_at": ""}
    # demo off immediate, on, strict immediate
    assert strict.client.control_off().outcome == "applied" and strict.state().runtime["enabled"] is False
    assert strict.client.control_on().outcome == "applied" and strict.state().runtime["mode"] == "demo"
    assert strict.client.set_mode("strict").outcome == "applied"
    assert strict.state().runtime["mode"] == "strict" and strict.state().runtime["enabled"] is True
    with pytest.raises(APIError) as exc_info:
        strict.client.set_mode("strict")
    assert exc_info.value.code == "already_strict"


def test_strict_chat_control_off_pending_and_key_check(strict):
    r = strict.chat("выключи", {"reply": "Отложено.", "ops": [{"op": "control_off"}], "summary": "выключение"}, approve=True)
    _, status = chat_reply_and_status(r)
    assert "отложено" in status and "24 ч" in status
    st = strict.state()
    assert st.runtime["mode"] == "strict" and st.runtime["enabled"] is True
    assert st.pending is not None
    key = strict.client.check_api_key()
    assert key.available and key.balance["balance"] == "12.50"
    out = compact_status_text(strict.client.status(), {"balances": [{"currency": "CNY", "total_balance": "12.50"}]})
    assert out.startswith("State: on.\nMode: strict.\nAPI balance: 12.50 CNY.")
    # pending list works
    assert "Отложенное изменение" in render_pending(strict.client.pending().pending, time.time())


def test_demo_strict_mode_switch_and_pending_warning(strict):
    r = strict.chat("хочу мягкий режим", {"reply": "Отложено.", "ops": [{"op": "set_mode", "mode": "demo"}], "summary": "мягкий режим"}, approve=True)
    _, status = chat_reply_and_status(r)
    assert "отложено" in status and "24 ч" in status


def test_status_over_ipc_with_usage_history_is_json_serialisable(demo):
    """Regression: real usage history used to break `strictor status` with 'ipc request failed'."""
    old_ts = time.time() - 86400
    demo.agent.usage.add_usage("gaming", 600, old_ts)
    view = demo.client.status()
    last_date = view.quotas["categories"]["gaming"]["last_date"]
    assert isinstance(last_date, str) and len(last_date) == 10
    out = compact_status_text(view, None)
    assert out.startswith("State: on.\nMode: demo.\nAPI balance: unavailable.")
