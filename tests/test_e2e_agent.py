"""End-to-end test: real agent process (Tk mainloop + IPC + monitor) against a mock DeepSeek server."""

import os
import subprocess
import sys
import time
from pathlib import Path

from stoic_overseer import cli
from stoic_overseer.config import default_config
from stoic_overseer.client import CoreClient, ping
from stoic_overseer.store import StateStore, default_policy, default_runtime

from mock_deepseek import MockDeepSeek

ROOT = Path(__file__).resolve().parent.parent


def _free_port_pipe_ready(tmp_path, timeout=20.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if ping(tmp_path, timeout=0.5):
            return True
        time.sleep(0.2)
    return False


def test_real_agent_process_with_mock_api(tmp_path, capsys, monkeypatch):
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
            [sys.executable, "-m", "stoic_overseer", "--data-dir", str(tmp_path), "_agent"],
            cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=0x08000000 | 0x00000008,  # CREATE_NO_WINDOW | DETACHED_PROCESS
        )
        assert _free_port_pipe_ready(tmp_path), "agent did not start"
        # Let the monitor run at least one tick against the mock server.
        time.sleep(2.5)
        assert len(server.requests) >= 1
        # CLI status via the real process
        rc = cli.main(["--data-dir", str(tmp_path), "status"])
        out = capsys.readouterr().out
        assert rc == 0 and "State: on." in out and "Mode: demo." in out and "API balance:" in out and "Limits:" in out
        assert "    | Games:\n        | Today: 0/0 min." in out
        # CLI chat in demo mode: change applied immediately through HTTP mock + Guardian skipped
        server.chat_payload = {"reply": "Разрешаю игры.", "ops": [{"op": "set_allowance", "category": "gaming", "daily_minutes": 120, "rest_days_between": 1, "max_days_per_week": 4}], "summary": "Игры 2ч раз в два дня"}
        n_before = len(server.requests)
        rc = cli.main(["--data-dir", str(tmp_path), "chat", "Разреши игры 2 часа раз в два дня"])
        out = capsys.readouterr().out
        assert rc == 0 and "Разрешаю игры." in out and "демо-режим" in out and "охлаждения 24 ч" in out
        new_reqs = [r for r in server.requests[n_before:] if not any(isinstance(m.get("content"), list) for m in r.get("messages", []))]
        assert len(new_reqs) == 1  # only chat AI; no Guardian in demo
        # rules reflect the change
        rc = cli.main(["--data-dir", str(tmp_path), "rules"])
        out = capsys.readouterr().out
        assert rc == 0 and "Игры: 120 мин/день" in out and "дней отдыха между днями: 1" in out
        # stats show token accounting from the mock
        rc = cli.main(["--data-dir", str(tmp_path), "stats", "--today"])
        out = capsys.readouterr().out
        assert rc == 0 and "API: вызовов" in out and "≈ $" in out
        # off (demo) -> immediate, agent remains alive, monitor stopped; on -> demo rules preserved
        rc = cli.main(["--data-dir", str(tmp_path), "off"])
        out = capsys.readouterr().out
        assert rc == 0 and "Контроль выключен" in out
        time.sleep(0.8)
        st = store.load() and store.get_state()
        assert st.runtime["enabled"] is False
        rc = cli.main(["--data-dir", str(tmp_path), "on"])
        out = capsys.readouterr().out
        assert rc == 0 and "демо-режиме" in out
        # switch to strict via CLI (needs a chat-style op? CLI has no direct strict for tests via mode)
        server.chat_payload = {"reply": "Строгий режим включён.", "ops": [{"op": "set_mode", "mode": "strict"}], "summary": "строгий"}
        rc = cli.main(["--data-dir", str(tmp_path), "chat", "включи строгий режим"])
        out = capsys.readouterr().out
        assert rc == 0 and "Применено сразу" in out
        # strict relaxation via chat -> Guardian called -> pending with 24h
        server.chat_payload = {"reply": "Предлагаю 1 час развлечений.", "ops": [{"op": "set_allowance", "category": "entertainment", "daily_minutes": 60}], "summary": "Развлечения 60 мин"}
        server.guardian_payload = {"approve": True, "reason": "умеренно"}
        n_before = len(server.requests)
        rc = cli.main(["--data-dir", str(tmp_path), "chat", "разреши час развлечений"])
        out = capsys.readouterr().out
        assert rc == 0 and "отложено" in out and "охлаждение 24 ч" in out
        new_reqs = [r for r in server.requests[n_before:] if not any(isinstance(m.get("content"), list) for m in r.get("messages", []))]
        assert len(new_reqs) == 2  # policy AI + Guardian (background screen classifications are image requests)
        rc = cli.main(["--data-dir", str(tmp_path), "pending"])
        out = capsys.readouterr().out
        assert rc == 0 and "Отложенное изменение" in out and "Развлечения 60 мин" in out
        rc = cli.main(["--data-dir", str(tmp_path), "confirm"])
        out = capsys.readouterr().out
        assert rc == 1 and "Пауза ещё не закончилась" in out
        rc = cli.main(["--data-dir", str(tmp_path), "cancel"])
        out = capsys.readouterr().out
        assert rc == 0 and "отменено" in out
        # strict off -> pending 48h; control still strict
        rc = cli.main(["--data-dir", str(tmp_path), "off"])
        out = capsys.readouterr().out
        assert rc == 0 and "Выключение в строгом режиме требует охлаждения" in out and "48 ч" in out
        assert store.load() and store.get_state().runtime["mode"] == "strict"
        # config show / doctor should not crash
        rc = cli.main(["--data-dir", str(tmp_path), "config", "show"])
        out = capsys.readouterr().out
        assert rc == 0 and "[cooldowns]" in out and "[monitor]" in out
        rc = cli.main(["--data-dir", str(tmp_path), "doctor"])
        out = capsys.readouterr().out
        assert "STOIC OVERSEER doctor" in out and "отвечает" in out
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
