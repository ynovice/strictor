"""Client-side quote confirmation flow."""

from __future__ import annotations

import time

from stoic_overseer import cli, confirm as confirm_mod
from stoic_overseer.contract import ChangeResult, PendingView


class FakeConfirmClient:
    def __init__(self, *, can_confirm=True, max_attempts=2):
        self.can_confirm = can_confirm
        self.max_attempts = max_attempts
        self.calls: list[str | None] = []
        self.pending_data = {
            "id": "p-test", "summary": "Игры 60 мин", "effects": [],
            "created_ts": time.time() - 10, "not_before_ts": time.time() - (1 if can_confirm else 3600),
            "cooldown_hours": 1.0,
        }

    def pending(self):
        return PendingView(
            pending=self.pending_data,
            now_ts=time.time(),
            can_confirm=self.can_confirm,
            remaining_seconds=0.0 if self.can_confirm else 3600.0,
            confirmation={
                "max_attempts": self.max_attempts, "quote_min_chars": 30, "quote_max_chars": 180,
            },
        )

    def confirm_pending(self, pending_id=None):
        self.calls.append(pending_id)
        return ChangeResult(action="confirm", outcome="applied", summary="Игры 60 мин", runtime={"mode": "demo", "enabled": True})


QUOTE = {"text": "Не потому мы не решаемся, что трудно; трудно потому, что мы не решаемся.", "author": "Сенека"}


def test_quote_is_verified_on_client_and_sent_only_after_match(monkeypatch):
    client = FakeConfirmClient(max_attempts=3)
    monkeypatch.setattr(confirm_mod, "quote_from_config", lambda _cfg, exclude=None: dict(QUOTE))
    answers = iter(["не та цитата", "  не потому мы не решаемся что трудно трудно потому что мы не решаемся!!! "])
    prompts: list[str] = []
    logs: list[str] = []
    ok = cli.run_agent_confirm(
        None,  # data_dir is unused when a client is injected
        input_fn=lambda p: (prompts.append(p) or next(answers)),
        print_fn=logs.append,
        client=client,
    )
    assert ok is True
    assert len(prompts) == 2
    assert client.calls == ["p-test"]  # core was called once, after the quote matched
    assert any("Цитата не совпала" in line for line in logs)
    assert any("Цитата совпала. Изменение применено" in line for line in logs)


def test_exhausted_quote_attempts_never_call_core(monkeypatch):
    client = FakeConfirmClient(max_attempts=2)
    monkeypatch.setattr(confirm_mod, "quote_from_config", lambda _cfg, exclude=None: dict(QUOTE))
    answers = iter(["a", "b"])
    logs: list[str] = []
    ok = cli.run_agent_confirm(
        None, input_fn=lambda _p: next(answers), print_fn=logs.append, client=client,
    )
    assert ok is False
    assert client.calls == []
    assert any("Попытки исчерпаны" in line for line in logs)


def test_no_quote_prompt_before_cooldown_expires(monkeypatch):
    client = FakeConfirmClient(can_confirm=False, max_attempts=3)
    asked: list[str] = []
    monkeypatch.setattr(confirm_mod, "quote_from_config", lambda *_a, **kw: asked.append("quote") or dict(QUOTE))
    logs: list[str] = []
    ok = cli.run_agent_confirm(
        None, input_fn=lambda _p: "", print_fn=logs.append, client=client,
    )
    assert ok is False
    assert asked == [] and client.calls == []
    assert any("Пауза ещё не закончилась" in line for line in logs)


def test_real_agent_confirm_flow_without_server_side_challenge(tmp_path, monkeypatch):
    """End-to-end: CLI verifies the quote locally, core only checks cooldown and applies."""
    import threading
    import time as _time

    from stoic_overseer.agent import Agent
    from stoic_overseer.client import CoreClient
    from stoic_overseer.config import default_config
    from stoic_overseer.store import StateStore, default_policy, default_runtime
    from test_agent import DummyMonitor, FakeClient

    store = StateStore(tmp_path)
    store.save_setup(
        default_config(), default_policy([]),
        {"mode": "strict", "enabled": True, "created_at": ""}, "sk-test",
    )
    fake = FakeClient()
    agent = Agent(
        tmp_path, use_tk=False, enable_overlay=False,
        client_factory=lambda *_a: fake, monitor_factory=DummyMonitor,
    )
    thread = threading.Thread(target=agent.run_headless, daemon=True)
    thread.start()
    client = CoreClient(tmp_path)
    try:
        for _ in range(60):
            if client.ping():
                break
            _time.sleep(0.05)
        assert client.ping()
        fake.chat_replies.append({
            "reply": "Отложено.",
            "ops": [{"op": "control_off"}],
            "summary": "выключение",
        })
        res = client.chat("выключи", [])
        assert res.status_code == "pending_created"
        st = agent.store.refresh_if_changed()
        st.pending["not_before_ts"] = _time.time() - 1
        agent.store.set_state(st)
        # client-side quote flow against the real daemon
        monkeypatch.setattr(confirm_mod, "quote_from_config", lambda _cfg, exclude=None: dict(QUOTE))
        logs: list[str] = []
        answers = iter(["неверно", QUOTE["text"]])
        ok = cli.run_agent_confirm(
            tmp_path, input_fn=lambda _p: next(answers), print_fn=logs.append, client=client,
        )
        assert ok is True
        st = agent.store.refresh_if_changed()
        assert st.pending is None
        assert st.runtime["mode"] == "demo" and st.runtime["enabled"] is False
    finally:
        try:
            client.shutdown(timeout=3.0)
        except Exception:
            pass
        thread.join(timeout=4.0)
