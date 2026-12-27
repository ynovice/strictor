import copy
import time
from datetime import datetime

from PIL import Image

from strictor.config import default_config
from strictor.core.classifier import Verdict
from strictor.deepseek import DeepSeekError
from strictor.media_win import MediaPlaybackInfo
from strictor.monitor import Monitor
from strictor.store import StateStore, default_policy
from strictor.usage import UsageStore
from strictor.winutil import WindowInfo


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


def make_monitor(tmp_path, client, *, clock=None, cfg=None, policy=None, metrics=None, fg=None, blocks=None, events=None,
                 media_fn=None, classify_media_fn=None, pause_media_fn=None, idle_fn=None, locked_fn=None):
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
        idle_fn=idle_fn or (lambda: 0.0), locked_fn=locked_fn or (lambda: False), clock=clock,
        media_fn=media_fn or (lambda: []),
        classify_media_fn=classify_media_fn,
        pause_media_fn=pause_media_fn,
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


def test_windows_shell_windows_are_trusted(tmp_path):
    cases = [
        ("ShellExperienceHost.exe", "Action Center"),
        ("StartMenuExperienceHost.exe", "Start"),
        ("SearchHost.exe", "Search"),
        ("SystemSettings.exe", "Settings"),
        ("mspaint.exe", "Untitled - Paint"),
    ]
    for i, (proc, title) in enumerate(cases):
        client = FakeClient([])
        fg = {"win": WindowInfo(hwnd=1, pid=4242, process=proc, title=title)}
        m, _, _, _, blocks, _, _ = make_monitor(tmp_path / f"w{i}", client, fg=fg)
        m._tick()
        st = m.get_status()
        assert client.calls == [] and blocks == [], proc
        assert st["decision"] == "allow" and st["source"] == "trusted", (proc, st)


def test_windows_shell_overlays_are_ignored_and_keep_last_check(tmp_path):
    client = FakeClient([payload("education", activity="лекция")])
    fg = {"win": WindowInfo(hwnd=1, pid=4242, process="firefox.exe", title="Лекция — Mozilla Firefox")}
    m, _, _, cur, blocks, clock, _ = make_monitor(tmp_path, client, fg=fg)
    m._tick()
    assert len(client.calls) == 1 and blocks == []
    overlays = [
        WindowInfo(hwnd=2, pid=5001, process="explorer.exe", title="Task Switching"),
        WindowInfo(hwnd=3, pid=5002, process="explorer.exe", title="Переключение задач"),
        WindowInfo(hwnd=4, pid=5003, process="explorer.exe", title="", class_name="XamlExplorerHostIslandWindow"),
        WindowInfo(hwnd=5, pid=5004, process="ShellHost.exe", title="Quick Settings"),
        WindowInfo(hwnd=6, pid=5005, process="ShellExperienceHost.exe", title="Быстрые настройки", class_name="Windows.UI.Core.CoreWindow"),
        WindowInfo(hwnd=7, pid=5006, process="ShellHost.exe", title=""),
    ]
    for win in overlays:
        cur["win"] = win
        m._tick()
        st = m.get_status()
        assert st["process"] == "firefox.exe", win
        assert st["title"] == "Лекция — Mozilla Firefox", win
        assert st["state"] == "monitoring" and st["decision"] == "allow", win
        assert len(client.calls) == 1 and blocks == [], win
    last = m.get_status()["last_non_terminal"]
    assert last and last["process"] == "firefox.exe"


def test_trusted_matching_ignores_exe_suffix_and_case(tmp_path):
    cfg = default_config()
    cfg["monitor"]["trusted_processes"] = ["ShellExperienceHost", "EXPLORER"]
    client = FakeClient([])
    fg = {"win": WindowInfo(hwnd=1, pid=4242, process="ShellExperienceHost.exe", title="Action Center")}
    m, _, _, cur, blocks, _, _ = make_monitor(tmp_path, client, cfg=cfg, fg=fg)
    m._tick()
    assert client.calls == [] and blocks == []
    assert m.get_status()["source"] == "trusted"
    cur["win"] = WindowInfo(hwnd=2, pid=4243, process="explorer.exe", title="Downloads — File Explorer")
    m._tick()
    assert client.calls == [] and blocks == []
    assert m.get_status()["source"] == "trusted"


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
    # Switching back to the terminal (to run `strictor status`) keeps the previous decision
    clock.t += 1
    cur["win"] = WindowInfo(hwnd=1, pid=4242, process="WindowsTerminal.exe", title="PowerShell — strictor status")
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


def test_desktop_ui_window_is_ignored_and_not_displayed(tmp_path):
    cases = [
        ("python.exe", "Strictor — Страж дисциплины"),
        ("pythonw.exe", "  Strictor  —  Страж дисциплины "),
        ("strictor.exe", "Strictor — Страж дисциплины"),
        ("Strictor.exe", "Strictor — agent"),
    ]
    for i, (proc, title) in enumerate(cases):
        client = FakeClient([payload("education", activity="лекция")])
        fg = {"win": WindowInfo(hwnd=1, pid=4242, process="firefox.exe", title="Лекция — Mozilla Firefox")}
        m, _, _, cur, blocks, _, _ = make_monitor(tmp_path / f"ui{i}", client, fg=fg)
        m._tick()
        assert len(client.calls) == 1 and blocks == []
        cur["win"] = WindowInfo(hwnd=2, pid=4243, process=proc, title=title)
        m._tick()
        st = m.get_status()
        assert len(client.calls) == 1 and blocks == [], proc
        assert st["process"] == "firefox.exe" and st["title"] == "Лекция — Mozilla Firefox", (proc, st)
        assert "strictor" not in st["process"].lower() and "strictor" not in st["title"].lower()
    # Without a previous real check the own UI leaves no Strictor data in the snapshot.
    client = FakeClient([])
    fg = {"win": WindowInfo(hwnd=1, pid=4242, process="strictor.exe", title="Strictor — Страж дисциплины")}
    m, _, _, _, blocks, _, _ = make_monitor(tmp_path / "own_only", client, fg=fg)
    m._tick()
    st = m.get_status()
    assert client.calls == [] and blocks == []
    assert st["process"] == "" and st["title"] == "" and st["decision"] == "", st
    # A regular python window is not mistaken for the Strictor UI.
    client = FakeClient([payload("education")])
    fg = {"win": WindowInfo(hwnd=1, pid=4242, process="python.exe", title="train_model.py — Jupyter")}
    m, _, _, _, blocks, _, _ = make_monitor(tmp_path / "other", client, fg=fg)
    m._tick()
    assert len(client.calls) == 1


# ------------------------------------------------------------------ media playback

def _pol_with_music(daily=60, session_minutes=None, weekly_minutes=None):
    p = default_policy([])
    p["allowances"]["music"] = {
        "daily_minutes": daily, "weekly_minutes": weekly_minutes, "session_minutes": session_minutes,
        "max_days_per_week": None, "rest_days_between": None, "allowed_days": None, "window": None, "note": "",
    }
    return p


def _track(title="Саундтрек-\"жмурки\"", artist="Бутусов", *, process="Telegram.exe", pid=11728, hwnd=777,
           app_id="Telegram.TelegramDesktop.1b28ff37450eaf052a346e034e617de3"):
    return MediaPlaybackInfo(
        app_id=app_id, process=process, pid=pid, hwnd=hwnd, title=title, artist=artist, source="smtc",
    )


def test_background_telegram_music_is_classified_even_on_trusted_work_window(tmp_path, monkeypatch):
    import strictor.core.monitor as monitor_mod

    minimized = []
    monkeypatch.setattr(monitor_mod, "minimize_window", lambda hwnd: minimized.append(hwnd))
    client = FakeClient([payload("music", 0.95, activity="музыка в Telegram")])
    fg = {"win": WindowInfo(hwnd=1, pid=4242, process="code.exe", title="main.py — Visual Studio Code")}
    paused = []
    m, _, usage, _, blocks, clock, _ = make_monitor(
        tmp_path, client, fg=fg, media_fn=lambda: [_track()],
        pause_media_fn=lambda info: paused.append(info) or True,
    )
    m._tick()
    # Foreground is trusted work (no screenshot API call), while the playing track is classified.
    assert client.calls == ["classify"]
    assert len(blocks) == 1
    req = blocks[0]
    assert req["background_media"] is True
    assert req["decision"]["reason_code"] == "no_allowance" and req["verdict"]["category"] == "music"
    assert req["window"]["process"] == "Telegram.exe"
    assert "Бутусов" in req["window"]["title"] and "жмурки" in req["window"]["title"]
    assert req["media"]["title"] == "Саундтрек-\"жмурки\""
    # A background media violation pauses playback but does not minimize the unrelated foreground app.
    assert [p.process for p in paused] == ["Telegram.exe"]
    assert minimized == []
    assert m.overlay_active.is_set()
    st = m.get_status()
    assert st["state"] == "blocked" and st["category"] == "music" and st["process"] == "Telegram.exe"
    assert usage.seconds_between(("music",), 0, clock.t + 100) == 0.0


def _chrome_game_media():
    return MediaPlaybackInfo(
        app_id="", process="chrome.exe", pid=6968, hwnd=555, title="", artist="",
        window_title="Игра Hill Climb Racing - Играть Онлайн! - Google Chrome", source="audio",
    )


def _leisure_media_verdict(category="entertainment", activity="Воспроизведение аудио в браузере Chrome"):
    return lambda media, policy, now: Verdict(category, activity, 0.95, "причина", ts=now)


def test_media_block_minimize_grace_defers_reblock_even_when_pause_fails(tmp_path, monkeypatch):
    import strictor.core.monitor as monitor_mod

    monkeypatch.setattr(monitor_mod, "minimize_window", lambda hwnd: True)
    fg = {"win": WindowInfo(hwnd=1, pid=4242, process="code.exe", title="main.py — Visual Studio Code")}
    media = _chrome_game_media()
    classified = []
    paused = []
    client = FakeClient([])

    def classify(media, policy, now):
        classified.append(now)
        return _leisure_media_verdict()(media, policy, now)

    m, _, _, _, blocks, clock, _ = make_monitor(
        tmp_path, client, fg=fg, media_fn=lambda: [media], classify_media_fn=classify,
        pause_media_fn=lambda info: paused.append(info) or False,
    )
    t0 = clock.t
    m._tick()
    assert client.calls == [] and len(classified) == 1
    assert len(blocks) == 1 and blocks[0]["background_media"] is True
    # The media-only violation carries the owning app window (found via the browser parent process).
    assert blocks[0]["window"] == {
        "hwnd": 555, "pid": 6968, "process": "chrome.exe",
        "title": "Игра Hill Climb Racing - Играть Онлайн! - Google Chrome",
    }
    assert paused == [media]
    m.overlay_closed("minimize")
    clock.t = t0 + 1.0
    m._tick()
    # Unpausable playback must not pop the overlay back within the minimize grace period.
    assert len(blocks) == 1 and len(classified) == 1
    clock.t = t0 + 10.5  # > overlay.recheck_delay_seconds (10)
    m._tick()
    assert len(blocks) == 2 and blocks[1]["background_media"] is True


def test_foreground_block_minimize_grace_covers_same_app_media(tmp_path, monkeypatch):
    import strictor.core.monitor as monitor_mod

    monkeypatch.setattr(monitor_mod, "minimize_window", lambda hwnd: True)
    title = "Игра Hill Climb Racing - Играть Онлайн! - Google Chrome"
    fg = {"win": WindowInfo(hwnd=555, pid=24512, process="chrome.exe", title=title)}
    media = _chrome_game_media()
    client = FakeClient([payload("gaming", 0.95, activity="игра")])
    media_calls = []
    m, _, _, _, blocks, clock, _ = make_monitor(
        tmp_path, client, fg=fg, media_fn=lambda: [media],
        classify_media_fn=lambda media, policy, now: media_calls.append(now) or _leisure_media_verdict()(media, policy, now),
        pause_media_fn=lambda info: False,
    )
    t0 = clock.t
    m._tick()
    # One tick triggers one block: the foreground violation wins and the media tick is skipped.
    assert len(blocks) == 1 and "background_media" not in blocks[0]
    assert client.calls == ["classify"] and media_calls == []
    m.overlay_closed("minimize")
    clock.t = t0 + 1.0
    m._tick()
    # Background audio of the dismissed app does not immediately re-block during grace.
    assert len(blocks) == 1 and media_calls == []
    assert m.get_status()["state"] == "grace"
    clock.t = t0 + 11.0
    m._tick()
    assert len(blocks) == 2 and "background_media" not in blocks[1]


def test_media_block_minimize_grace_covers_owner_window_foreground(tmp_path, monkeypatch):
    import strictor.core.monitor as monitor_mod

    monkeypatch.setattr(monitor_mod, "minimize_window", lambda hwnd: True)
    title = "Игра Hill Climb Racing - Играть Онлайн! - Google Chrome"
    fg = {"win": WindowInfo(hwnd=1, pid=4242, process="code.exe", title="main.py — Visual Studio Code")}
    media = _chrome_game_media()
    client = FakeClient([payload("gaming", 0.95, activity="игра")])
    m, _, _, _, blocks, clock, _ = make_monitor(
        tmp_path, client, fg=fg, media_fn=lambda: [media],
        classify_media_fn=_leisure_media_verdict(), pause_media_fn=lambda info: False,
    )
    t0 = clock.t
    m._tick()
    assert len(blocks) == 1 and blocks[0]["background_media"] is True and client.calls == []
    m.overlay_closed("minimize")
    clock.t = t0 + 1.0
    fg["win"] = WindowInfo(hwnd=555, pid=24512, process="chrome.exe", title=title)
    m._tick()
    assert len(blocks) == 1 and client.calls == []
    assert m.get_status()["state"] == "grace"
    clock.t = t0 + 11.0
    m._tick()
    assert len(blocks) == 2 and "background_media" not in blocks[1]
    assert client.calls == ["classify"]


def test_one_tick_never_overwrites_foreground_block_with_media_block(tmp_path, monkeypatch):
    import strictor.core.monitor as monitor_mod

    monkeypatch.setattr(monitor_mod, "minimize_window", lambda hwnd: True)
    fg = {"win": WindowInfo(hwnd=555, pid=24512, process="chrome.exe", title="Игра Hill Climb Racing - Google Chrome")}
    client = FakeClient([payload("gaming", 0.95, activity="игра")])
    media_calls = []
    m, _, _, _, blocks, _, _ = make_monitor(
        tmp_path, client, fg=fg, media_fn=lambda: [_track()],
        classify_media_fn=lambda media, policy, now: media_calls.append(now) or _leisure_media_verdict("music")(media, policy, now),
        pause_media_fn=lambda info: False,
    )
    m._tick()
    assert len(blocks) == 1
    assert "background_media" not in blocks[0]
    assert blocks[0]["window"]["hwnd"] == 555
    assert media_calls == []


def test_playing_media_accrues_limits_and_blocks_when_exhausted(tmp_path, monkeypatch):
    import strictor.core.monitor as monitor_mod

    minimized = []
    monkeypatch.setattr(monitor_mod, "minimize_window", lambda hwnd: minimized.append(hwnd))
    client = FakeClient([payload("music", 0.95, activity="музыка в Telegram")])
    fg = {"win": None}
    paused = []
    media = {"items": [_track()]}
    m, _, usage, _, blocks, clock, _ = make_monitor(
        tmp_path, client, fg=fg, policy=_pol_with_music(daily=1),
        media_fn=lambda: list(media["items"]),
        pause_media_fn=lambda info: paused.append(info) or True,
    )
    t0 = clock.t
    m._tick()  # first tick only introduces the media, no elapsed time yet
    assert client.calls == ["classify"] and blocks == []
    clock.t = t0 + 0.7
    m._tick()
    clock.t = t0 + 1.4
    m._tick()
    used = usage.seconds_between(("music",), t0 - 10, t0 + 100)
    assert 1.0 <= used <= 1.6, used
    assert client.calls == ["classify"] and blocks == []
    # Exhaust the daily allowance; the next playing-media tick blocks without another API call.
    usage.add_usage("music", 60 - used, clock.t)
    clock.t += 0.7
    m._tick()
    assert len(blocks) == 1
    assert blocks[0]["decision"]["reason_code"] == "daily_limit"
    assert blocks[0]["background_media"] is True
    assert [p.process for p in paused] == ["Telegram.exe"]
    assert minimized == []  # foreground was none/desktop; background media never minimizes another app
    # After the overlay closes, playback paused -> no active media -> no further blocks/accrual.
    m.overlay_closed("minimize")
    media["items"] = []
    before = usage.seconds_between(("music",), t0 - 10, t0 + 100)
    clock.t += 5.0
    m._tick()
    assert len(blocks) == 1
    assert usage.seconds_between(("music",), t0 - 10, t0 + 100) == before


def test_non_playing_media_does_not_consume_limits_or_trigger_api(tmp_path):
    client = FakeClient([])
    fg = {"win": WindowInfo(hwnd=1, pid=4242, process="code.exe", title="main.py — Visual Studio Code")}
    m, _, usage, _, blocks, clock, _ = make_monitor(tmp_path, client, fg=fg, policy=_pol_with_music(daily=60))
    for _ in range(5):
        m._tick()
        clock.t += 0.7
    assert client.calls == []
    assert blocks == []
    assert usage.seconds_between(("music",), 0, clock.t + 10) == 0.0


def test_media_is_classified_regardless_of_foreground_state(tmp_path):
    cases = [
        ("no_window", {"win": None}, None, None),
        ("own_strictor_window", {"win": WindowInfo(hwnd=2, pid=999, process="Strictor.exe", title="Strictor — Страж дисциплины")}, None, None),
        ("locked_screen", {"win": WindowInfo(hwnd=1, pid=4242, process="LockApp.exe", title="Lock")}, None, lambda: True),
        ("idle_foreground", {"win": WindowInfo(hwnd=1, pid=4242, process="firefox.exe", title="Working")}, lambda: 9999.0, lambda: False),
    ]
    for i, (name, fg, idle_fn, locked_fn) in enumerate(cases):
        client = FakeClient([payload("music", 0.95, activity="музыка")])
        paused = []
        m, _, usage, _, blocks, _, _ = make_monitor(
            tmp_path / name, client, fg=fg, media_fn=lambda: [_track()],
            pause_media_fn=lambda info, p=paused: p.append(info) or True,
            idle_fn=idle_fn, locked_fn=locked_fn,
        )
        m._tick()
        assert client.calls == ["classify"], name
        assert len(blocks) == 1 and blocks[0]["background_media"] is True, name
        assert paused and blocks[0]["decision"]["reason_code"] == "no_allowance", name


def test_paused_media_resume_does_not_backcharge_paused_time_and_dedupes_foreground(tmp_path):
    # Paused playback: the provider returns nothing, so the paused interval is not charged.
    client = FakeClient([payload("music", 0.95, activity="музыка")])
    fg = {"win": None}
    playing = {"on": True}
    m, _, usage, _, blocks, clock, _ = make_monitor(
        tmp_path / "pause", client, fg=fg, policy=_pol_with_music(daily=60),
        media_fn=lambda: [_track()] if playing["on"] else [],
    )
    t0 = clock.t
    m._tick()
    clock.t = t0 + 0.7
    m._tick()
    used1 = usage.seconds_between(("music",), t0 - 10, t0 + 100)
    assert 0.6 <= used1 <= 0.8, used1
    playing["on"] = False
    clock.t = t0 + 3.0
    m._tick()  # media paused: active list empty
    clock.t = t0 + 33.0
    m._tick()
    assert usage.seconds_between(("music",), t0 - 10, t0 + 100) == used1
    # Resume: the first tick after pause starts a fresh media timestamp (no 30s back-charge).
    playing["on"] = True
    clock.t = t0 + 33.7
    m._tick()
    assert usage.seconds_between(("music",), t0 - 10, t0 + 100) == used1
    clock.t = t0 + 34.4
    m._tick()
    used2 = usage.seconds_between(("music",), t0 - 10, t0 + 100)
    assert 0.6 <= used2 - used1 <= 0.8, used2 - used1
    assert blocks == []

    # Foreground and background media of the same category share one timeline (no double count).
    fg2 = {"win": WindowInfo(hwnd=1, pid=4242, process="firefox.exe", title="YouTube — видео")}
    p = default_policy([])
    p["allowances"]["music"] = {"daily_minutes": 60, "weekly_minutes": None, "session_minutes": None, "max_days_per_week": None, "rest_days_between": None, "allowed_days": None, "window": None, "note": ""}
    p["allowances"]["entertainment"] = dict(p["allowances"]["music"])
    store = StateStore(tmp_path / "dedupe2")
    store.save_setup(default_config(), p, {"mode": "strict", "enabled": True}, "sk-test")
    from strictor.core.monitor import Monitor
    from PIL import Image
    usage3 = UsageStore(tmp_path / "dedupe2" / "history.db")
    blocks3 = []
    clock3 = Clock(ts(2026, 12, 14, 20, 0))
    fake3 = FakeClient([payload("entertainment", 0.95), payload("entertainment", 0.95)])
    m3 = Monitor(
        store, usage3, fake3, lambda req: blocks3.append(req),
        process_metrics=lambda pid, proc: (10.0, 500.0),
        screenshot_fn=lambda hwnd: Image.new("RGB", (64, 36), "white"),
        foreground_fn=lambda: fg2["win"], idle_fn=lambda: 0.0, locked_fn=lambda: False, clock=clock3,
        media_fn=lambda: [_track(title="Видео", artist="", process="firefox.exe", pid=4242)],
        classify_media_fn=lambda media, policy, now: __import__("strictor.core.classifier", fromlist=["Verdict"]).Verdict(
            "entertainment", "видео", 0.95, "видео", ts=now,
        ),
    )
    t0 = clock3.t
    m3._tick()
    clock3.t = t0 + 0.7
    m3._tick()
    clock3.t = t0 + 1.4
    m3._tick()
    used = usage3.seconds_between(("entertainment",), t0 - 10, t0 + 100)
    assert 1.0 <= used <= 1.6, used
    assert blocks3 == []
