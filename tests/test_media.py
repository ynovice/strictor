import time

from strictor.core.classifier import (
    build_media_classifier_messages,
    build_media_classifier_system_prompt,
    classify_media,
)
from strictor.media_win import (
    MediaPlaybackInfo,
    WindowsMediaDetector,
    app_id_matches_process,
    merge_media_sources,
    pause_media,
)
from strictor.runtime_win import WindowInfo
from strictor.store import default_policy


def _payload(cat, conf=0.95, activity="музыка", reason="причина"):
    return {"activity": activity, "category": cat, "confidence": conf, "reason": reason, "deny_rule_id": None}


def test_app_id_process_matching():
    assert app_id_matches_process("Telegram.TelegramDesktop.1b28ff37450eaf052a346e034e617de3", "Telegram.exe")
    assert app_id_matches_process("MSEdge", "msedge.exe")
    assert app_id_matches_process("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify", "Spotify.exe")
    assert not app_id_matches_process("Telegram.TelegramDesktop.abc", "chrome.exe")


def test_merge_media_ignores_paused_smtc_and_attaches_audio_process():
    smtc = [
        {"app_id": "Telegram.TelegramDesktop.abc", "status": 5, "title": "Paused", "artist": ""},
        {"app_id": "Telegram.TelegramDesktop.abc", "status": 4, "title": "Song", "artist": "Artist", "album": "Album"},
    ]
    audio = [{"pid": 77, "process": "Telegram.exe", "peak": 0.5}]
    class Win:
        hwnd = 1234
        title = "Telegram"
    items = merge_media_sources(smtc, audio, window_lookup=lambda pid: Win())
    assert len(items) == 1
    it = items[0]
    assert it.source == "smtc" and it.process == "Telegram.exe" and it.pid == 77 and it.hwnd == 1234
    assert it.title == "Song" and it.artist == "Artist" and it.album == "Album"
    assert it.display_title == "Artist — Song"
    assert "Telegram" in it.display_title or "Artist" in it.display_title


def test_merge_audio_only_and_no_playing_media():
    # Paused SMTC and silent audio -> no playing media.
    assert merge_media_sources(
        [{"app_id": "SpotifyAB.SpotifyMusic", "status": 5, "title": "Song", "artist": "A"}], [],
    ) == []
    # An audible process without SMTC is still media.
    class Win:
        hwnd = 9
        title = "Some Player"
    items = merge_media_sources([], [{"pid": 8, "process": "player.exe", "peak": 0.4}], window_lookup=lambda pid: Win())
    assert len(items) == 1
    assert items[0].source == "audio" and items[0].process == "player.exe" and items[0].title == "Some Player"
    assert items[0].display_title == "Some Player"


def test_find_app_window_for_pid_walks_same_family_ancestors(monkeypatch):
    import strictor.runtime_win as rw

    class FakeProc:
        def __init__(self, pid, name, parent=None):
            self.pid = pid
            self._name = name
            self._parent = parent

        def name(self):
            return self._name

        def parent(self):
            return self._parent

    explorer = FakeProc(100, "explorer.exe")
    browser = FakeProc(200, "chrome.exe", explorer)
    audio_helper = FakeProc(300, "chrome.exe", browser)
    foreign_child = FakeProc(400, "helper.exe", browser)
    procs = {300: audio_helper, 400: foreign_child, 200: browser, 100: explorer}
    owner = WindowInfo(hwnd=555, pid=200, process="chrome.exe", title="Игра — Google Chrome")
    monkeypatch.setattr(rw, "find_window_for_pid", lambda pid: owner if pid == 200 else None)
    monkeypatch.setattr(rw.psutil, "Process", lambda pid: procs[pid])

    # Audio helper has no window of its own: the window belongs to its browser parent.
    assert rw.find_app_window_for_pid(300) == owner
    # Ancestors of a different executable are never adopted as the owning window.
    assert rw.find_app_window_for_pid(400) is None


def test_detector_attaches_owner_window_to_helper_process_audio(monkeypatch):
    import strictor.media_win as mw
    import strictor.runtime_win as rw

    clock = {"t": 100.0}
    monkeypatch.setattr(mw.time, "monotonic", lambda: clock["t"])
    owner = WindowInfo(hwnd=555, pid=200, process="chrome.exe", title="Игра Hill Climb Racing - Google Chrome")
    monkeypatch.setattr(rw, "find_app_window_for_pid", lambda pid: owner if pid == 300 else None)
    audio = {"items": [{"pid": 300, "process": "chrome.exe", "peak": 0.5}]}
    d = WindowsMediaDetector(
        audio_source=lambda: list(audio["items"]),
        smtc_source=lambda: [],
        audio_sustain_seconds=0.45,
    )
    assert d.active_media() == []
    clock["t"] = 100.6
    items = d.active_media()
    assert len(items) == 1
    it = items[0]
    assert it.pid == 300 and it.process == "chrome.exe"
    assert it.hwnd == owner.hwnd and it.window_title == owner.title
    assert it.title == owner.title and it.display_title == owner.title


def test_detector_only_reports_sustained_playing_audio_and_drops_it_when_silent(monkeypatch):
    import strictor.media_win as mw

    clock = {"t": 100.0}
    monkeypatch.setattr(mw.time, "monotonic", lambda: clock["t"])
    audio = {"items": [{"pid": 55, "process": "Telegram.exe", "peak": 0.4}]}
    smtc = {"items": []}
    d = WindowsMediaDetector(
        audio_source=lambda: list(audio["items"]),
        smtc_source=lambda: list(smtc["items"]),
        window_lookup=lambda pid: None,
        audio_sustain_seconds=0.45,
        audio_hold_seconds=1.0,
    )
    assert d.active_media() == []  # one brief peak is not enough (e.g. a notification beep)
    clock["t"] = 100.6
    items = d.active_media()
    assert len(items) == 1 and items[0].process == "Telegram.exe" and items[0].source == "audio"
    # Playback stopped/paused: audio peak becomes 0 -> media stops being playing after the short hold.
    audio["items"] = [{"pid": 55, "process": "Telegram.exe", "peak": 0.0}]
    clock["t"] = 101.3
    assert len(d.active_media()) == 1  # bridges a single silent poll briefly
    clock["t"] = 102.5
    assert d.active_media() == []
    # SMTC Playing is authoritative and immediate; Paused is ignored.
    smtc["items"] = [{"app_id": "SpotifyAB.SpotifyMusic_x!Spotify", "status": 5, "title": "Song", "artist": "Artist"}]
    clock["t"] = 103.2
    assert d.active_media() == []
    smtc["items"] = [{"app_id": "SpotifyAB.SpotifyMusic_x!Spotify", "status": 4, "title": "Song", "artist": "Artist"}]
    items = d.active_media()
    assert len(items) == 1 and items[0].title == "Song" and items[0].artist == "Artist"


def test_pause_media_pauses_only_the_matching_smtc_session(monkeypatch):
    import strictor.media_win as mw

    calls = []
    monkeypatch.setattr(
        mw, "_run_powershell",
        lambda script, *, env=None, timeout=3.0: calls.append((script, env)) or (0, "1"),
    )
    info = MediaPlaybackInfo(app_id="Telegram.TelegramDesktop.abc", process="Telegram.exe", pid=1, hwnd=2)
    assert pause_media(info) is True
    assert calls == [(mw._SMTC_PAUSE_SCRIPT, {"STRICTOR_PAUSE_APP_ID": "Telegram.TelegramDesktop.abc"})]


def test_pause_media_without_smtc_never_sends_global_play_pause_toggle(monkeypatch):
    import strictor.media_win as mw

    calls = []
    monkeypatch.setattr(
        mw, "_run_powershell",
        lambda script, *, env=None, timeout=3.0: calls.append(script) or (0, "1"),
    )
    # A browser WebGL game produces audio without an SMTC session. Sending
    # WM_APPCOMMAND play/pause would globally toggle another paused player
    # (e.g. Telegram), so unpausable media must be left alone.
    assert not hasattr(mw, "_send_media_appcommand")
    info = MediaPlaybackInfo(process="chrome.exe", pid=6968, hwnd=555, source="audio")
    assert pause_media(info) is False
    assert calls == []


def test_pause_media_does_not_fall_back_to_toggle_when_smtc_not_paused(monkeypatch):
    import strictor.media_win as mw

    calls = []
    monkeypatch.setattr(
        mw, "_run_powershell",
        lambda script, *, env=None, timeout=3.0: calls.append(script) or (0, "0"),
    )
    info = MediaPlaybackInfo(app_id="Telegram.TelegramDesktop.abc", process="Telegram.exe", hwnd=2)
    assert pause_media(info) is False
    assert len(calls) == 1


def test_media_classifier_uses_metadata_and_active_categories_only():
    policy = default_policy([])
    policy["deny_rules"] = [{"id": "r1", "text": "без музыки", "content_hint": "смешные видео"}]
    media = MediaPlaybackInfo(
        app_id="Telegram.TelegramDesktop.abc", process="Telegram.exe", title="Саундтрек",
        artist="Бутусов", album="", window_title="Telegram",
    )
    msgs = build_media_classifier_messages(media, policy, 1_700_000_000.0)
    assert len(msgs) == 2
    assert "Telegram.TelegramDesktop.abc" in msgs[1]["content"]
    assert "Саундтрек" in msgs[1]["content"] and "Бутусов" in msgs[1]["content"]
    assert "id=r1: смешные видео" in msgs[1]["content"]
    assert isinstance(msgs[1]["content"], str)  # text-only media classification, no screenshot
    system = build_media_classifier_system_prompt(policy)
    assert "media playback classifier" in system.lower()
    assert "music" in system and "neutral" in system

    class FakeClient:
        def __init__(self):
            self.calls = []

        def chat_json(self, messages, *, kind, max_tokens=500, temperature=0.2, timeout=None):
            self.calls.append((kind, messages))
            return _payload("music", 0.5)

    client = FakeClient()
    v = classify_media(client, media, policy, 1_700_000_000.0)
    assert client.calls[0][0] == "classify"
    assert v.category == "music" and v.confidence == 0.6  # active playing leisure verdict is actionable
