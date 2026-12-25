"""Unit tests for the desktop UI bridge that do not require a WebView window."""
from __future__ import annotations

import sys
import time

from strictor.core.config import default_config
from strictor.core.models import State, default_policy, default_runtime
from strictor.core.policy import apply_plan, validate_ops
from strictor.core.store import StateStore
from strictor.gui.bridge import GuiBridge


def _allowance(minutes: int) -> dict:
    return {
        "op": "set_allowance", "category": "gaming", "daily_minutes": minutes,
        "weekly_minutes": None, "session_minutes": None, "max_days_per_week": None,
        "rest_days_between": 0, "allowed_days": None, "window": None, "note": "",
    }


def make_bridge(tmp_path, *, mode: str = "demo", cooldown: int = 24, allowance: int | None = 60) -> GuiBridge:
    cfg = default_config()
    cfg["api"]["base_url"] = "http://127.0.0.1:1"  # fail fast, never touch the network
    cfg["api"]["timeout_seconds"] = 10.0
    cfg["api"]["max_retries"] = 0
    cfg["cooldowns"]["hours"] = cooldown
    runtime = default_runtime()
    runtime["mode"] = mode
    state = State(cfg, default_policy([]), runtime, None)
    if allowance is not None:
        ops = [_allowance(allowance)]
        plan = validate_ops(state.config, state.policy, state.runtime, ops, time.time())
        assert plan.valid and plan.has_changes
        state = apply_plan(state, plan, time.time(), history_kind="setup", summary="Старт", source="setup")
    store = StateStore(tmp_path)
    store.save_setup(state.config, state.policy, state.runtime, "sk-test-key-1234567890")
    return GuiBridge(tmp_path, allow_agent=False, log_path=tmp_path / "gui.log")


def test_fresh_bootstrap_state(tmp_path):
    bridge = GuiBridge(tmp_path, allow_agent=False, log_path=tmp_path / "gui.log")
    try:
        boot = bridge.get_bootstrap()
        assert boot["ok"] is True and boot["state"] == "fresh"
        snap = bridge.get_snapshot()
        assert snap["ok"] is True and snap["configured"] is False and snap["state"] == "fresh"
    finally:
        bridge.close()


def test_offline_pending_alias_and_snapshot_shape(tmp_path):
    bridge = make_bridge(tmp_path)
    try:
        pv = bridge.backend.call("pending")
        assert pv.pending is None
        snap = bridge.get_snapshot()
        assert snap["ok"] is True and snap["configured"] is True
        assert set(snap["status"]["policy"]["allowances"]) == {"gaming", "entertainment", "music"}
        assert {"today", "7d", "all"} <= set(snap["stats"])
        assert "week" in snap["insights"]
        assert snap["platform"]["data_dir"] == str(tmp_path)
    finally:
        bridge.close()


def test_local_chat_commands_offline(tmp_path):
    bridge = make_bridge(tmp_path)
    try:
        res = bridge.chat_send("/mode", [])
        assert res["ok"] is True and res["local"] is True
        assert "мягкий" in res["reply"]
        assert "включён" in res["reply"]
        res2 = bridge.chat_send("/pending", [])
        assert res2["ok"] is True and "нет отложенных" in res2["reply"]
    finally:
        bridge.close()


def test_pending_source_label_and_confirm_challenge(tmp_path):
    bridge = make_bridge(tmp_path, mode="strict", cooldown=0)
    try:
        res = bridge.apply_ops([_allowance(90)], "Правило «Игры»: 90 мин/день")
        assert res["ok"] is True and res["needs_quote"] is False
        assert res["result"]["outcome"] == "pending"
        snap = bridge.get_snapshot()
        p = snap["status"]["pending"]
        assert p is not None
        assert p["source_label"] == "Интерфейс Strictor"
        assert p["request_text"] == ""
        assert p["effect_lines"] and "90" in p["effect_lines"][0]
        assert p["can_confirm"] is True

        ch = bridge.confirm_pending_request(p["id"])
        assert ch["ok"] is True and ch["needs_quote"] is True
        challenge = ch["challenge"]
        assert challenge["kind"] == "pending_confirm" and challenge["attempt"] == 1

        wrong = bridge.quote_submit(challenge["id"], "совсем не та цитата")
        assert wrong["ok"] is True and wrong["matched"] is False and wrong["attempts_left"] == 4

        right = bridge.quote_submit(challenge["id"], challenge["quote"]["text"])
        assert right["ok"] is True and right["matched"] is True
        assert right["result"]["outcome"] == "applied"
        snap2 = bridge.get_snapshot()
        assert snap2["status"]["pending"] is None
        assert snap2["status"]["policy"]["allowances"]["gaming"]["daily_minutes"] == 90
    finally:
        bridge.close()


def test_client_log_accepts_column(tmp_path):
    bridge = make_bridge(tmp_path)
    try:
        assert bridge.client_log("error", "boom", "app.js", 12, 5) == {"ok": True}
        text = (tmp_path / "gui.log").read_text(encoding="utf-8")
        assert "app.js:12:5 boom" in text
    finally:
        bridge.close()


# ------------------------------------------------------------------ updates

def test_check_updates_reports_newer_release(monkeypatch, tmp_path):
    from strictor.gui import bridge as bridge_mod

    bridge = make_bridge(tmp_path)
    try:
        monkeypatch.setattr(
            bridge_mod, "__version__", "1.0.0",
        )
        import strictor.updater as updater_mod

        monkeypatch.setattr(
            updater_mod, "fetch_latest_release",
            lambda repo, timeout=25: {"tag_name": "v9.9.9", "html_url": "https://github.com/ynovice/strictor/releases/tag/v9.9.9", "body": "changes", "assets": []},
        )
        res = bridge.check_updates()
        assert res["ok"] is True and res["latest"] == "9.9.9" and res["newer"] is True
        assert res["repo"] == "ynovice/strictor"
        assert res["can_install"] is False  # pytest runs from source, not a frozen exe
    finally:
        bridge.close()


def test_install_update_requires_frozen_build(tmp_path):
    bridge = make_bridge(tmp_path)
    try:
        res = bridge.install_update()
        assert res["ok"] is False and res["error"]["code"] == "update_unavailable"
    finally:
        bridge.close()


def test_install_update_downloads_spawns_worker_and_quits(monkeypatch, tmp_path):
    import os
    import threading

    import strictor.gui.installer as installer_mod
    import strictor.gui.bridge as bridge_mod
    import strictor.updater as updater_mod

    bridge = make_bridge(tmp_path)
    try:
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(
            updater_mod, "fetch_latest_release",
            lambda repo, timeout=25: {"tag_name": "v9.9.9", "html_url": "https://github.com/ynovice/strictor/releases/tag/v9.9.9", "body": "", "assets": []},
        )
        staged = tmp_path / "strictor-update-test" / "Strictor.exe"
        staged.parent.mkdir()
        staged.write_bytes(b"MZ")
        monkeypatch.setattr(
            updater_mod, "download_release_exe",
            lambda repo, rel, timeout=120: {"ok": True, "exe_path": str(staged), "version": "9.9.9", "size": 2, "sha256": "abc", "signature_verified": False},
        )
        spawned = []
        monkeypatch.setattr(
            installer_mod, "spawn_update_worker",
            lambda path, data, wait_pid=None, install=None: spawned.append((path, data, wait_pid)) or 777,
        )
        timers = []

        class FakeTimer:
            def __init__(self, delay, fn):
                timers.append((delay, fn))

            def start(self):
                pass

        monkeypatch.setattr(threading, "Timer", FakeTimer)
        res = bridge.install_update()
        assert res["ok"] is True and res["installed"] is True and res["restarting"] is True and res["version"] == "9.9.9"
        assert spawned and spawned[0][0] == staged and spawned[0][1] == bridge.data_dir and spawned[0][2] == os.getpid()
        assert res["worker_pid"] == 777
        assert timers and timers[0][0] > 0
    finally:
        bridge.close()


def test_install_update_up_to_date_skips_download(monkeypatch, tmp_path):
    import strictor.gui.bridge as bridge_mod
    import strictor.updater as updater_mod

    bridge = make_bridge(tmp_path)
    try:
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(bridge_mod, "__version__", "1.0.0")
        monkeypatch.setattr(
            updater_mod, "fetch_latest_release",
            lambda repo, timeout=25: {"tag_name": "v1.0.0", "assets": [], "body": ""},
        )
        called = []
        monkeypatch.setattr(updater_mod, "download_release_exe", lambda *a, **k: called.append(1))
        res = bridge.install_update()
        assert res["ok"] is True and res["up_to_date"] is True and res["latest"] == "1.0.0"
        assert called == []
    finally:
        bridge.close()


def test_install_update_reports_download_error_and_keeps_app(monkeypatch, tmp_path):
    import strictor.updater as updater_mod

    bridge = make_bridge(tmp_path)
    try:
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(
            updater_mod, "fetch_latest_release",
            lambda repo, timeout=25: {"tag_name": "v9.9.9", "assets": [], "body": ""},
        )

        def fail(*a, **k):
            raise updater_mod.UpdateError("Контрольная сумма обновления не совпала.")

        monkeypatch.setattr(updater_mod, "download_release_exe", fail)
        res = bridge.install_update()
        assert res["ok"] is False and res["error"]["code"] == "update_failed"
        assert "Контрольная сумма" in res["error"]["user"]
    finally:
        bridge.close()
