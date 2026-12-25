"""End-to-end test: real agent process (Tk mainloop + IPC + monitor) against a mock DeepSeek server."""

import os
import subprocess
import sys
import time
from pathlib import Path

from strictor.config import default_config
from strictor.contract import APIError
from strictor.client import CoreClient, ping
from strictor.store import StateStore, default_policy, default_runtime

from mock_deepseek import MockDeepSeek

ROOT = Path(__file__).resolve().parent.parent


def _pipe_ready(tmp_path, timeout=20.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if ping(tmp_path, timeout=0.5):
            return True
        time.sleep(0.2)
    return False


def test_real_agent_process_with_mock_api(tmp_path):
    server = MockDeepSeek().start()
    env = dict(os.environ)
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"
    proc = None
    try:
        cfg = default_config()
        cfg["api"]["base_url"] = server.url
        cfg["monitor"]["trusted_processes"] = []  # make foreground windows go through the mock classifier
        cfg["monitor"]["idle_threshold_seconds"] = 600  # the test machine may be idle while the suite runs
        store = StateStore(tmp_path)
        store.save_setup(cfg, default_policy([]), default_runtime(), "sk-mock-key")
        proc = subprocess.Popen(
            [sys.executable, "-m", "strictor", "--agent", "--data-dir", str(tmp_path)],
            cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=0x08000000 | 0x00000008,  # CREATE_NO_WINDOW | DETACHED_PROCESS
        )
        assert _pipe_ready(tmp_path), "agent did not start"
        # Let the monitor run at least one tick against the mock server (slow CI runners may need longer).
        deadline = time.time() + 10.0
        while time.time() < deadline and not server.requests:
            time.sleep(0.2)
        assert len(server.requests) >= 1
        client = CoreClient(tmp_path)
        st = client.status()
        assert st.version and st.mode == "demo" and st.enabled is True
        assert st.quotas["categories"]["gaming"]["daily_used_sec"] == 0
        # Chat in demo mode: change applied immediately through HTTP mock + Guardian skipped
        server.chat_payload = {"reply": "Разрешаю игры.", "ops": [{"op": "set_allowance", "category": "gaming", "daily_minutes": 120, "rest_days_between": 1, "max_days_per_week": 4}], "summary": "Игры 2ч раз в два дня"}
        n_before = len(server.requests)
        res = client.chat("Разреши игры 2 часа раз в два дня")
        assert "Разрешаю игры." in res.reply and res.status_code == "applied_demo"
        new_reqs = [r for r in server.requests[n_before:] if not any(isinstance(m.get("content"), list) for m in r.get("messages", []))]
        assert len(new_reqs) == 1  # only chat AI; no Guardian in demo
        # rules reflect the change
        rules = client.rules()
        gaming = rules.policy["allowances"]["gaming"]
        assert gaming["daily_minutes"] == 120 and gaming["rest_days_between"] == 1 and gaming["max_days_per_week"] == 4
        # stats show token accounting from the mock
        stats = client.stats("today")
        assert stats.period == "today" and int((stats.api or {}).get("calls") or 0) >= 1
        # off (demo) -> immediate, agent remains alive, monitor stopped; on -> rules preserved
        r = client.control_off()
        assert r.outcome == "applied"
        time.sleep(0.8)
        assert store.load() and store.get_state().runtime["enabled"] is False
        r = client.control_on()
        assert r.outcome == "applied"
        assert store.load() and store.get_state().runtime["enabled"] is True
        # switch to strict via chat
        server.chat_payload = {"reply": "Строгий режим включён.", "ops": [{"op": "set_mode", "mode": "strict"}], "summary": "строгий"}
        res = client.chat("включи строгий режим")
        assert res.status_code in ("applied", "applied_demo") and client.status().mode == "strict"
        # strict relaxation via chat -> Guardian called -> pending with 24h
        server.chat_payload = {"reply": "Предлагаю 1 час развлечений.", "ops": [{"op": "set_allowance", "category": "entertainment", "daily_minutes": 60}], "summary": "Развлечения 60 мин"}
        server.guardian_payload = {"approve": True, "reason": "умеренно"}
        n_before = len(server.requests)
        res = client.chat("разреши час развлечений")
        assert res.status_code == "pending_created" and res.status_kind == "pending"
        new_reqs = [r for r in server.requests[n_before:] if not any(isinstance(m.get("content"), list) for m in r.get("messages", []))]
        assert len(new_reqs) == 2  # policy AI + Guardian (background screen classifications are image requests)
        pv = client.pending()
        assert pv.pending is not None and pv.pending["summary"] == "Развлечения 60 мин"
        assert pv.can_confirm is False and pv.remaining_seconds > 0
        try:
            client.confirm_pending()
            raise AssertionError("expected cooldown_active")
        except APIError as exc:
            assert exc.code in ("cooldown_active", "pending_cooldown", "no_pending")
        r = client.cancel_pending()
        assert r.outcome == "cancelled" and client.pending().pending is None
        # strict off -> pending 24h (unified cooldown); control still strict
        r = client.control_off()
        assert r.outcome == "pending" and r.pending is not None
        st2 = client.status()
        assert st2.mode == "strict" and st2.enabled is True and st2.pending is not None
        r = client.cancel_pending()
        assert r.outcome == "cancelled"
        # config text is served by the agent
        txt = client.get_config_text().text
        assert "[cooldowns]" in txt and "[monitor]" in txt
    finally:
        try:
            CoreClient(tmp_path).shutdown(timeout=3.0)
        except Exception:
            pass
        if proc is not None:
            try:
                proc.wait(timeout=6.0)
            except Exception:
                proc.kill()
        server.stop()
