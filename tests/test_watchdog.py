"""Watchdog (RuntimeHost) supervision logic, maintenance protocol and binary extraction."""

from __future__ import annotations

import os
import sys
import threading
import time

import pytest

from strictor import guardian, watchdog
from strictor.watchdog import Watchdog


class Clock:
    def __init__(self, start: float = 100.0):
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, dt: float) -> None:
        self.now += dt


def build_watchdog(tmp_path, *, clock, alive=False, configured=True, maintenance=False, gui=True, launch_result=True):
    exe = tmp_path / "Strictor.exe"
    exe.write_bytes(b"MZ")
    state = {
        "alive": alive,
        "configured": configured,
        "maintenance": maintenance,
        "gui": gui,
        "launch_result": launch_result,
        "calls": [],
    }

    def launch_agent(data):
        state["calls"].append(("agent", data))
        return state["launch_result"]

    def launch_app(data):
        state["calls"].append(("app", data))
        return state["launch_result"]

    wd = Watchdog(
        tmp_path,
        agent_alive=lambda d: state["alive"],
        configured=lambda d: state["configured"],
        maintenance=lambda d: state["maintenance"],
        gui_running=lambda: state["gui"],
        launch_agent=launch_agent,
        launch_app=launch_app,
        exe_path=lambda: exe,
        clock=clock,
        startup_grace=2.0,
        retry_delay=3.0,
        max_retry_delay=10.0,
    )
    return wd, state, exe


def test_watchdog_waits_startup_grace_then_restarts_agent_or_app(tmp_path):
    clock = Clock()
    wd, state, _ = build_watchdog(tmp_path, clock=clock)

    assert wd.tick() is None and state["calls"] == []
    clock.advance(1.9)
    assert wd.tick() is None and state["calls"] == []
    clock.advance(0.2)
    assert wd.tick() == "agent"
    assert state["calls"] == [("agent", tmp_path)]
    # Immediate next tick is throttled.
    assert wd.tick() is None
    assert len(state["calls"]) == 1
    # GUI also gone: after the retry delay the full app is launched.
    state["gui"] = False
    clock.advance(3.0)
    assert wd.tick() == "app"
    assert state["calls"][-1] == ("app", tmp_path)


def test_watchdog_idle_when_agent_alive_or_maintenance_active(tmp_path):
    clock = Clock()
    wd, state, _ = build_watchdog(tmp_path, clock=clock, alive=True)
    clock.advance(2.0)
    assert wd.tick() is None
    assert state["calls"] == []

    state["alive"] = False
    state["maintenance"] = True
    assert wd.tick() is None and state["calls"] == []

    state["maintenance"] = False
    assert wd.tick() == "agent"
    assert len(state["calls"]) == 1


def test_watchdog_does_nothing_when_not_configured_or_not_installed(tmp_path):
    clock = Clock()
    wd, state, exe = build_watchdog(tmp_path, clock=clock, configured=False)
    clock.advance(5.0)
    assert wd.tick() is None and state["calls"] == []

    state["configured"] = True
    exe.unlink()
    assert wd.tick() is None and state["calls"] == []

    exe.write_bytes(b"MZ")
    assert wd.tick() == "agent"
    assert len(state["calls"]) == 1


def test_watchdog_backs_off_after_failed_launches(tmp_path):
    clock = Clock()
    wd, state, _ = build_watchdog(tmp_path, clock=clock, launch_result=False)
    clock.advance(2.0)
    assert wd.tick() is None
    assert len(state["calls"]) == 1
    clock.advance(3.0)
    assert wd.tick() is None
    assert len(state["calls"]) == 2
    clock.advance(3.0)
    assert wd.tick() is None
    assert len(state["calls"]) == 2
    clock.advance(3.0)
    assert wd.tick() is None
    assert len(state["calls"]) == 3


def test_watchdog_resets_backoff_after_recovery(tmp_path):
    clock = Clock()
    wd, state, _ = build_watchdog(tmp_path, clock=clock)
    clock.advance(2.0)
    assert wd.tick() == "agent"
    assert len(state["calls"]) == 1
    state["alive"] = True
    clock.advance(3.0)
    assert wd.tick() is None
    state["alive"] = False
    clock.advance(0.5)
    assert wd.tick() == "agent"
    assert len(state["calls"]) == 2


def test_maintenance_marker_roundtrip_and_ttl(tmp_path):
    data = tmp_path / "data"
    assert guardian.maintenance_active(data, now=1000.0) is False
    assert guardian.write_maintenance(data, "update", ttl=300.0, now=1000.0) is True
    assert guardian.maintenance_active(data, now=1100.0) is True
    assert guardian.maintenance_active(data, now=1000.0 + 301.0) is False
    assert not guardian.maintenance_path(data).exists()

    assert guardian.write_maintenance(data, "uninstall", now=0.0) is True
    guardian.clear_maintenance(data)
    assert guardian.maintenance_active(data, now=1.0) is False

    data.mkdir(exist_ok=True)
    guardian.maintenance_path(data).write_text("not json", encoding="utf-8")
    assert guardian.maintenance_active(data, now=1.0) is False
    assert not guardian.maintenance_path(data).exists()


def test_install_watchdog_binary_copies_and_replaces(tmp_path):
    src = tmp_path / "embedded" / "RuntimeHost.exe"
    src.parent.mkdir()
    src.write_bytes(b"MZ" + b"1" * 128)
    inst = tmp_path / "Programs" / "Strictor"

    assert guardian.install_watchdog_binary(inst, source=src) is True
    target = inst / "RuntimeHost.exe"
    assert target.read_bytes() == src.read_bytes()
    mtime = target.stat().st_mtime_ns

    assert guardian.install_watchdog_binary(inst, source=src) is True
    assert target.stat().st_mtime_ns == mtime  # unchanged binary is not rewritten

    src.write_bytes(b"MZ" + b"2" * 128)
    assert guardian.install_watchdog_binary(inst, source=src) is True
    assert target.read_bytes() == src.read_bytes()

    assert guardian.install_watchdog_binary(inst, source=tmp_path / "missing.exe") is False


def test_gui_running_and_watchdog_running_classify_processes(tmp_path, monkeypatch):
    inst = tmp_path / "Programs" / "Strictor"
    inst.mkdir(parents=True)
    exe = inst / "Strictor.exe"
    exe.write_bytes(b"MZ")
    wh = inst / "RuntimeHost.exe"
    wh.write_bytes(b"MZ")
    procs = [
        {"exe": str(exe), "cmdline": [str(exe), "--agent", "--data-dir", str(tmp_path)]},
        {"exe": str(wh), "cmdline": [str(wh), "--data-dir", str(tmp_path)]},
    ]

    class FakePsutil:
        @staticmethod
        def process_iter(attrs=None):
            return [type("P", (), {"info": dict(p)})() for p in procs]

    monkeypatch.setitem(sys.modules, "psutil", FakePsutil)
    assert guardian.gui_running(exe) is False
    assert guardian.watchdog_running(inst) is True

    procs.append({"exe": str(exe), "cmdline": [str(exe), "--autostart"]})
    assert guardian.gui_running(exe) is True
    assert guardian.watchdog_running(tmp_path / "other") is False


def test_launch_detached_uses_short_lived_cmd_start(tmp_path, monkeypatch):
    exe = tmp_path / "Strictor.exe"
    exe.write_bytes(b"MZ")
    captured = {}

    class FakeProc:
        pass

    def fake_popen(cmd, **kw):
        captured["cmd"] = cmd
        captured["kw"] = kw
        return FakeProc()

    monkeypatch.setattr(guardian.subprocess, "Popen", fake_popen)
    assert guardian.launch_detached(exe, ["--autostart", "--data-dir", str(tmp_path / "d")]) is True
    cmd = captured["cmd"]
    assert cmd[:5] == ["cmd.exe", "/d", "/c", "start", ""]
    assert cmd[5] == str(exe)
    assert "--autostart" in cmd
    assert captured["kw"]["cwd"] == str(exe.parent)


def test_launch_agent_and_app_commands(tmp_path, monkeypatch):
    exe = tmp_path / "Strictor.exe"
    exe.write_bytes(b"MZ")
    seen = []
    monkeypatch.setattr(guardian, "installed_exe", lambda: exe)
    monkeypatch.setattr(guardian, "launch_detached", lambda e, args, cwd=None: seen.append((e, list(args))) or True)

    assert guardian.launch_agent(tmp_path) is True
    assert guardian.launch_app(tmp_path) is True
    assert seen == [
        (exe, ["--agent", "--data-dir", str(tmp_path)]),
        (exe, ["--autostart", "--data-dir", str(tmp_path)]),
    ]


def test_ensure_watchdog_only_arms_installed_configured_frozen_app(tmp_path, monkeypatch):
    monkeypatch.setattr(guardian.sys, "frozen", True, raising=False)
    monkeypatch.setattr(guardian, "is_running_from_install_dir", lambda: True)
    monkeypatch.setattr(guardian, "is_configured", lambda d: True)
    monkeypatch.setattr(guardian, "maintenance_active", lambda d: False)
    running = {"value": False}
    calls = []

    def fake_spawn(data, **kw):
        calls.append((data, kw))
        return True

    monkeypatch.setattr(guardian, "watchdog_running", lambda install=None: running["value"])
    monkeypatch.setattr(guardian, "spawn_watchdog", fake_spawn)

    assert guardian.ensure_watchdog(tmp_path) is True
    assert calls == [(tmp_path, {})]

    running["value"] = True
    assert guardian.ensure_watchdog(tmp_path) is True
    assert len(calls) == 1

    running["value"] = False
    monkeypatch.setattr(guardian, "maintenance_active", lambda d: True)
    assert guardian.ensure_watchdog(tmp_path) is False
    assert len(calls) == 1
    monkeypatch.setattr(guardian, "maintenance_active", lambda d: False)

    monkeypatch.setattr(guardian, "is_configured", lambda d: False)
    assert guardian.ensure_watchdog(tmp_path) is False
    monkeypatch.setattr(guardian, "is_configured", lambda d: True)

    monkeypatch.setattr(guardian, "is_running_from_install_dir", lambda: False)
    assert guardian.ensure_watchdog(tmp_path) is False
    assert len(calls) == 1


@pytest.mark.skipif(os.name != "nt", reason="Windows only")
def test_session_end_watcher_stops_on_query_end_session():
    import ctypes
    from ctypes import wintypes

    stop = threading.Event()
    hwnd = watchdog.install_session_end_watcher(stop)
    assert hwnd
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.PostMessageW.argtypes = [ctypes.c_void_p, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    assert user32.PostMessageW(hwnd, 0x0011, 0, 0)
    assert stop.wait(2.0)
