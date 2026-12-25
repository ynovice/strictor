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
)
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
