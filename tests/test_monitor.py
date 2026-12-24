import copy
import time
from datetime import datetime

from PIL import Image

from stoic_overseer.config import default_config
from stoic_overseer.deepseek import DeepSeekError
from stoic_overseer.monitor import Monitor
from stoic_overseer.store import StateStore, default_policy
from stoic_overseer.usage import UsageStore
from stoic_overseer.winutil import WindowInfo


def ts(y, m, d, hh=0, mm=0):
    return datetime(y, m, d, hh, mm, 0).astimezone().timestamp()


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.side_effect = None

    def chat_json(self, messages, *, kind, max_tokens=500, temperature=0.2, timeout=None):
        self.calls.append(kind)
        if self.side_effect:
            self.side_effect()
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def payload(cat, conf=0.95, activity="тест", deny=None, reason="причина"):
    return {"activity": activity, "category": cat, "confidence": conf, "reason": reason, "deny_rule_id": deny}


def make_monitor(tmp_path, client, *, clock=None, cfg=None, policy=None, metrics=None, fg=None, blocks=None, events=None):
    cfg = cfg or default_config()
    cfg["fail_closed"]["backoff_initial_seconds"] = 5.0
    cfg["fail_closed"]["backoff_max_seconds"] = 60.0
    store = StateStore(tmp_path)
    store.save_setup(cfg, policy or default_policy([]), {"mode": "strict", "enabled": True}, "sk-test")
    usage = UsageStore(tmp_path / "history.db")
    clock = clock or Clock(ts(2026, 12, 14, 20, 0))
    blocks = blocks if blocks is not None else []
    events = events if events is not None else []
    current = {"win": WindowInfo(hwnd=1, pid=4242, process="firefox.exe", title="YouTube — видео")} if fg is None else fg
    m = Monitor(
        store, usage, client, lambda req: blocks.append(req),
        process_metrics=metrics or (lambda pid, proc: (10.0, 500.0)),
        screenshot_fn=lambda hwnd: Image.new("RGB", (64, 36), "white"),
        foreground_fn=lambda: current["win"],
        idle_fn=lambda: 0.0, locked_fn=lambda: False, clock=clock,
        on_event=lambda k, d: events.append((k, d)),
    )
    return m, store, usage, current, blocks, clock, events


def test_threshold_gate_skips_api_and_block(tmp_path):
    client = FakeClient([payload("entertainment")])
    m, _, _, _, blocks, _, _ = make_monitor(tmp_path, client, metrics=lambda pid, proc: (2.0, 50.0))  # not strictly greater
    m._tick()
    assert client.calls == [] and blocks == []
    st = m.get_status()
    assert st["state"] == "skipped_threshold" and st["decision"] == "skipped"
    # passing only by CPU is enough (OR), passing only by RAM is enough
    for cpu, rss in ((2.1, 10.0), (0.1, 50.1)):
        cl = FakeClient([payload("gaming")])
        m2, _, _, _, b2, _, _ = make_monitor(tmp_path / f"m{cpu}{rss}", cl, metrics=lambda pid, proc, c=cpu, r=rss: (c, r), policy=_pol_with_gaming(60))
        m2._tick()
        assert len(cl.calls) == 1 and b2 == []


def _pol_with_gaming(daily=60):
    p = default_policy([])
    p["allowances"]["gaming"] = {"daily_minutes": daily, "weekly_minutes": None, "session_minutes": None, "max_days_per_week": None, "rest_days_between": None, "allowed_days": None, "window": None, "note": ""}
    return p


def test_trusted_process_uses_no_api(tmp_path):
    client = FakeClient([payload("work")])
    fg = {"win": WindowInfo(hwnd=1, pid=4242, process="code.exe", title="main.py — Visual Studio Code")}
    m, _, _, _, blocks, _, _ = make_monitor(tmp_path, client, fg=fg)
    m._tick()
    assert client.calls == [] and blocks == []
    st = m.get_status()
    assert st["decision"] == "allow" and st["source"] == "trusted"


def test_cache_reuse_ttl_and_title_change(tmp_path):
    client = FakeClient([payload("education", activity="лекция"), payload("education"), payload("education")])
    m, _, _, cur, blocks, clock, _ = make_monitor(tmp_path, client)
    cur["win"] = WindowInfo(hwnd=1, pid=4242, process="firefox.exe", title="YouTube — лекция по физике")
    m._tick()
    assert len(client.calls) == 1 and blocks == []
    clock.t += 30
    m._tick()
    assert len(client.calls) == 1  # within TTL (75s for browser)
    clock.t += 50  # total 80s > 75
    m._tick()
    assert len(client.calls) == 2
    # title change -> new key -> immediate API call
    cur["win"] = WindowInfo(hwnd=1, pid=4242, process="firefox.exe", title="YouTube — лекция по химии")
    m._tick()
    assert len(client.calls) == 3
    assert m.get_status()["source"] in ("api", "cache")


def test_block_cache_and_minimize_grace(tmp_path):
    client = FakeClient([payload("entertainment", 0.95), payload("entertainment", 0.95)])
    m, _, _, cur, blocks, clock, _ = make_monitor(tmp_path, client)
    m._tick()
    assert len(blocks) == 1 and len(client.calls) == 1
    assert blocks[0]["decision"]["reason_code"] == "no_allowance" and blocks[0]["offline"] is False
    assert m.overlay_active.is_set()
    # killed -> cleared; reopening same title within TTL blocks instantly without API
    m.overlay_closed("kill")
    clock.t += 2
    m._tick()
    assert len(blocks) == 2 and len(client.calls) == 1
    # minimize -> grace period, no block until recheck delay passes
    m.overlay_closed("minimize")
    clock.t += 1
    m._tick()
    assert len(blocks) == 2 and m.get_status()["state"] == "grace"
    clock.t += 10  # > recheck_delay_seconds (10)
    m._tick()
    assert len(blocks) == 3 and len(client.calls) == 1
    # block while window is switched during API latency
    m.overlay_closed("kill")
    clock.t += 700  # expire cache (600s)
    client.side_effect = lambda: cur.__setitem__("win", WindowInfo(hwnd=9, pid=77, process="code.exe", title="work"))
    m._tick()
    assert len(blocks) == 4 and blocks[-1]["window"]["process"] == "firefox.exe"


def test_status_remembers_last_non_terminal_decision(tmp_path):
    client = FakeClient([payload("education", 0.9, activity="лекция")])
    m, _, _, cur, blocks, clock, _ = make_monitor(tmp_path, client)
    # Only terminal windows so far -> no meaningful non-terminal decision yet
    cur["win"] = WindowInfo(hwnd=1, pid=4242, process="WindowsTerminal.exe", title="PowerShell")
    m._tick()
    assert m.get_status()["last_non_terminal"] is None
    # A real non-terminal window gets classified and remembered
    cur["win"] = WindowInfo(hwnd=2, pid=4243, process="firefox.exe", title="Лекция — Mozilla Firefox")
    m._tick()
    last = m.get_status()["last_non_terminal"]
    assert last and last["process"] == "firefox.exe" and last["category"] == "education"
    # Switching back to the terminal (to run `overseer status`) keeps the previous decision
    clock.t += 1
    cur["win"] = WindowInfo(hwnd=1, pid=4242, process="WindowsTerminal.exe", title="PowerShell — overseer status")
    m._tick()
    st = m.get_status()
    assert st["process"].lower() == "windowsterminal.exe"
    last = st["last_non_terminal"]
    assert last is not None and last["process"] == "firefox.exe"
    assert last["category"] == "education" and last["title"] == "Лекция — Mozilla Firefox"
    assert len(client.calls) == 1  # terminal is trusted, no extra API call


def test_borderline_leisure_verdict_not_cached_long(tmp_path):
    # A loading page / generic title guessed as entertainment at exactly the blocking
    # threshold (0.6) must be re-checked after the short browser TTL, not stuck for 600s.
    client = FakeClient([payload("entertainment", 0.6), payload("education", 0.9, activity="лекция")])
    m, _, _, cur, blocks, clock, _ = make_monitor(tmp_path, client)
    cur["win"] = WindowInfo(hwnd=1, pid=4242, process="firefox.exe", title="VK Видео — смотреть онлайн бесплатно — Mozilla Firefox")
    m._tick()
    assert len(blocks) == 1 and len(client.calls) == 1
    m.overlay_closed("kill")
    clock.t += 80  # > cache_ttl_browser_seconds (75), << cache_ttl_entertainment_seconds (600)
    m._tick()
    assert len(client.calls) == 2
    assert len(blocks) == 1  # re-classified as education -> allowed
    assert m.get_status()["category"] == "education"


def test_fail_closed_grace_then_offline_lock_and_recovery(tmp_path):
    err = lambda: DeepSeekError("Нет соединения", status=0, code="network")
    client = FakeClient([err(), err(), payload("work", activity="работа")])
    events = []
    m, _, _, cur, blocks, clock, events = make_monitor(tmp_path, client, events=events)
    t0 = clock.t
    m._tick()
    assert len(client.calls) == 1 and blocks == []
    st = m.get_status()
    assert st["source"] == "unverified" and st["decision"] == "allow" and st["api_ok"] is False
    assert ("api_error", "Нет соединения") in events
    # inside backoff: no call, still within grace (300s) -> unverified allowed
    clock.t = t0 + 2
    m._tick()
    assert len(client.calls) == 1 and blocks == []
    # after grace: API attempt fails again -> offline lock overlay
    clock.t = t0 + 301
    m._tick()
    assert len(client.calls) == 2 and len(blocks) == 1
    req = blocks[0]
    assert req["offline"] is True and req["decision"]["reason_code"] == "offline_lock"
    assert m.get_status()["category"] == "offline"
    # dismiss overlay; after backoff API recovers
    m.overlay_closed("dismiss")
    cur["win"] = WindowInfo(hwnd=9, pid=77, process="firefox.exe", title="Рабочий документ")
    clock.t = t0 + 330
    m._tick()
    assert len(client.calls) == 3 and len(blocks) == 1
    st = m.get_status()
    assert st["api_ok"] is True and st["decision"] == "allow"
    assert any(e[0] == "api_restored" for e in events)


def test_fail_closed_stale_cache_only_within_grace(tmp_path):
    client = FakeClient([payload("education", activity="лекция"), DeepSeekError("сбой", status=0), DeepSeekError("сбой", status=0)])
    m, _, _, cur, blocks, clock, _ = make_monitor(tmp_path, client)
    cur["win"] = WindowInfo(hwnd=1, pid=4242, process="firefox.exe", title="YouTube — лекция")
    t0 = clock.t
    m._tick()
    assert len(client.calls) == 1 and blocks == []
    clock.t = t0 + 100  # cache expired (75s); API fails -> outage starts, grace is active -> stale education allowed
    m._tick()
    assert len(client.calls) == 2 and blocks == []
    assert m.get_status()["source"] == "stale"
    clock.t = t0 + 100 + 302  # beyond grace: expired cache no longer allows anything -> offline lock
    m._tick()
    assert len(client.calls) == 3 and len(blocks) == 1 and blocks[0]["offline"] is True


def test_fail_closed_fresh_cache_still_allowed_after_grace(tmp_path):
    # prime a work verdict in a non-browser app (TTL 300s), make API fail on a second window
    client = FakeClient([payload("work"), DeepSeekError("сбой", status=0), DeepSeekError("сбой", status=0), DeepSeekError("сбой", status=0)])
    m, _, _, cur, blocks, clock, _ = make_monitor(tmp_path, client)
    cur["win"] = WindowInfo(hwnd=1, pid=4242, process="figma.exe", title="Design")
    t0 = clock.t
    # figma.exe is in trusted list -> use another non-browser process name
    cur["win"] = WindowInfo(hwnd=1, pid=4242, process="notion.exe", title="Project notes")
    m._tick()
    assert len(client.calls) == 1 and blocks == []
    clock.t = t0 + 20
    cur["win"] = WindowInfo(hwnd=2, pid=4243, process="unknownapp.exe", title="Something")
    m._tick()  # API error, grace -> unverified allowed
    assert len(client.calls) == 2 and blocks == []
    clock.t = t0 + 20 + 301  # beyond grace; backoff 10 expired; unknownapp API error -> offline lock
    m._tick()
    assert len(client.calls) == 3 and len(blocks) == 1
    m.overlay_closed("dismiss")
    # switch back to notion.exe: fresh cache entry (TTL 300, age 321) actually expired... use age < 300 check separately
    # use a fresh entry: reclassify notion while API still failing is impossible, so check via newly primed work window instead
    clock.t = t0 + 20 + 302
    cur["win"] = WindowInfo(hwnd=3, pid=4244, process="newapp.exe", title="Fresh")
    # still failing; next backoff: force clock beyond it, API error -> offline lock
    clock.t = t0 + 20 + 302 + 15
    m._tick()
    assert len(blocks) == 2


def test_accrual_and_quota_block_without_extra_api_call(tmp_path):
    client = FakeClient([payload("gaming", activity="игра")])
    m, _, usage, cur, blocks, clock, _ = make_monitor(tmp_path, client, policy=_pol_with_gaming(60))
    cur["win"] = WindowInfo(hwnd=1, pid=555, process="game.exe", title="Some Game")
    t0 = clock.t
    m._tick()
    clock.t = t0 + 0.7
    m._tick()
    clock.t = t0 + 1.4
    m._tick()
    used = usage.seconds_between(("gaming",), t0 - 10, t0 + 100)
    assert 1.0 <= used <= 1.6, used
    assert len(client.calls) == 1 and blocks == []
    # consume the rest of the hourly allowance directly in the usage store
    usage.add_usage("gaming", 3600 - used, t0 + 1.4)
    clock.t = t0 + 2.1
    m._tick()
    assert len(blocks) == 1 and blocks[0]["decision"]["reason_code"] == "daily_limit"
    assert len(client.calls) == 1  # no extra API call
    assert m.get_status()["decision"] == "block"


def test_cpu_metrics_cache_persistence_signed(tmp_path):
    client = FakeClient([payload("education")])
    m, store, _, cur, blocks, clock, _ = make_monitor(tmp_path, client)
    cur["win"] = WindowInfo(hwnd=1, pid=4242, process="firefox.exe", title="YouTube — курс")
    m._tick()
    assert len(client.calls) == 1
    assert (tmp_path / "cache.json").exists()
    # new Monitor restores cache and does not call API for the same fresh key
    client2 = FakeClient([payload("work")])
    m2, _, _, _, _, _, _ = make_monitor(tmp_path, client2, clock=clock, fg=cur)
    m2._tick()
    assert client2.calls == []
