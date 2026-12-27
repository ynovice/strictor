"""Background monitoring loop: foreground window → gate → cache/AI verdict → policy → block.

The monitor produces structured status snapshots (codes + parameters, no
user-facing prose).  Presentation layers render the human-readable text.
"""

from __future__ import annotations

import copy
import logging
import os
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable

from .categories import category_label, is_leisure, policy_categories
from .classifier import Verdict, classify_media, classify_screen, trusted_verdict
from .deepseek import DeepSeekError
from ..media_win import MediaPlaybackInfo, app_id_matches_process, close_media_detector, get_playing_media, pause_media
from .policy import Decision, evaluate_decision
from .trusted import process_key, trusted_keys
from ..runtime_win import (
    BROWSER_PROCESSES,
    WindowInfo,
    capture_for_window,
    get_foreground_window,
    get_idle_seconds,
    is_session_locked,
    minimize_window,
    normalize_title,
)

log = logging.getLogger("strictor.monitor")

VOLATILE_PROCESSES = BROWSER_PROCESSES
CACHE_LIMIT = 500
SESSION_GAP_DEFAULT = 300.0
LEISURE_BORDERLINE_CONFIDENCE = 0.75
# Windows that are almost always the console the user just opened to run `strictor status`;
# they are not a meaningful "last decision" for the status report.
TERMINAL_PROCESSES = {
    "windowsterminal.exe", "wt.exe", "openconsole.exe", "conhost.exe", "cmd.exe",
    "powershell.exe", "pwsh.exe", "mintty.exe", "bash.exe", "alacritty.exe",
    "wezterm-gui.exe", "wezterm.exe", "kitty.exe", "hyper.exe", "tabby.exe",
    "fluentterminal.exe", "terminus.exe", "cmder.exe",
}


def _is_terminal_process(process: str) -> bool:
    return (process or "").strip().lower() in TERMINAL_PROCESSES


# Title prefix of the Strictor Desktop window (strictor/gui).  The GUI runs in
# its own process, so it cannot be recognised by pid like the agent's own Tk
# overlay.  Only python/Strictor processes with this prefix are treated as own UI.
DESKTOP_UI_TITLE_PREFIX = "Strictor \u2014 "

# Transient Windows shell surfaces (Alt+Tab task switcher, Quick Settings and
# other shell flyouts) are not user activity.  They are recognised by localized
# window title, process and window class, and are ignored by the monitor so they
# never overwrite the last real check result or appear in UI lists.
TASK_SWITCH_TITLES = frozenset({
    "task switching", "task view", "\u043f\u0435\u0440\u0435\u043a\u043b\u044e\u0447\u0435\u043d\u0438\u0435 \u0437\u0430\u0434\u0430\u0447", "\u043f\u0440\u0435\u0434\u0441\u0442\u0430\u0432\u043b\u0435\u043d\u0438\u0435 \u0437\u0430\u0434\u0430\u0447",
})
QUICK_SETTINGS_TITLES = frozenset({
    "quick settings", "\u0431\u044b\u0441\u0442\u0440\u044b\u0435 \u043d\u0430\u0441\u0442\u0440\u043e\u0439\u043a\u0438",
})
TASK_SWITCH_CLASSES = frozenset({
    "xamlexplorerhostislandwindow", "taskswitcherwnd", "multitaskingviewframe",
    "tasklistthumbnailwnd",
})
SHELL_FLYOUT_PROCESSES = frozenset({"shellhost", "shellexperiencehost"})
SHELL_FLYOUT_CLASSES = frozenset({
    "windows.ui.core.corewindow", "windows.ui.composition.desktopwindowcontentbridge",
})


def _is_own_desktop_window(win: Any) -> bool:
    proc = process_key(str(getattr(win, "process", "") or ""))
    if proc == "strictor":
        return True
    if proc in ("python", "pythonw"):
        title = normalize_title(str(getattr(win, "title", "") or "")).lower()
        return title.startswith(DESKTOP_UI_TITLE_PREFIX.lower())
    return False


def _is_windows_shell_overlay(win: Any) -> bool:
    """True for the Alt+Tab/Task View switcher and Quick Settings shell flyouts."""
    proc = process_key(str(getattr(win, "process", "") or ""))
    title = normalize_title(str(getattr(win, "title", "") or "")).lower()
    cls = str(getattr(win, "class_name", "") or "").strip().lower()
    if title in TASK_SWITCH_TITLES or title in QUICK_SETTINGS_TITLES:
        return True
    if proc == "explorer" and cls in TASK_SWITCH_CLASSES:
        return True
    # ShellHost hosts Windows 11 Quick Settings / notification flyouts; those
    # windows may carry a localized or empty title, so match the host as well.
    if proc == "shellhost":
        return True
    if proc in SHELL_FLYOUT_PROCESSES and cls in SHELL_FLYOUT_CLASSES:
        return True
    return False


def _is_ignored_window(win: Any) -> bool:
    return _is_own_desktop_window(win) or _is_windows_shell_overlay(win)


def _is_meaningful_status(snap: dict[str, Any]) -> bool:
    """A real allow/block verdict about a non-terminal foreground window."""
    if snap.get("state") not in ("monitoring", "blocked"):
        return False
    if snap.get("decision") not in ("allow", "block"):
        return False
    if not snap.get("category"):
        return False
    proc = (snap.get("process") or "").strip().lower()
    return bool(proc) and proc not in TERMINAL_PROCESSES


@dataclass
class CacheEntry:
    verdict: Verdict
    expires_at: float
    ttl: float


@dataclass
class _GracePeriod:
    """Post-minimize grace for the violation that was just dismissed."""

    key: tuple[str, str]
    foreground_key: tuple[str, str] | None
    media_process: str
    window_hwnd: int
    until: float


def compute_ttl(verdict: Verdict, process: str, cfg: dict[str, Any], policy: dict[str, Any] | None = None) -> float:
    mon = cfg["monitor"]
    cat = verdict.category
    proc = (process or "").lower()
    leisure = is_leisure(policy or {"categories": None}, cat)
    if leisure and verdict.confidence < LEISURE_BORDERLINE_CONFIDENCE:
        # A barely-confident blocking verdict (often a loading page or generic title)
        # must be re-checked soon instead of sticking in the cache for the full leisure TTL.
        return float(mon["cache_ttl_browser_seconds"])
    if cat == "gaming":
        return float(mon["cache_ttl_gaming_seconds"])
    if leisure:
        # entertainment, music and user-created controlled categories share the leisure TTL
        return float(mon["cache_ttl_entertainment_seconds"])
    if proc in VOLATILE_PROCESSES:
        return float(mon["cache_ttl_browser_seconds"])
    if cat in ("work", "education"):
        return float(mon["cache_ttl_work_seconds"])
    return float(mon["cache_ttl_neutral_seconds"])


def _is_blocking_verdict(v: Verdict, policy: dict[str, Any] | None = None) -> bool:
    return is_leisure(policy or {"categories": None}, v.category) and v.confidence >= 0.6


class Monitor(threading.Thread):
    def __init__(
        self,
        store: Any,
        usage: Any,
        client: Any,
        on_block: Callable[[dict[str, Any]], None],
        *,
        on_event: Callable[[str, Any], None] | None = None,
        on_status: Callable[[dict[str, Any]], None] | None = None,
        process_metrics: Callable[[int, str], tuple[float, float]] | None = None,
        screenshot_fn: Callable[[int], Any] | None = None,
        foreground_fn: Callable[[], Any] | None = None,
        idle_fn: Callable[[], float] | None = None,
        locked_fn: Callable[[], bool] | None = None,
        media_fn: Callable[[], list[Any]] | None = None,
        classify_media_fn: Callable[[Any, dict[str, Any], float], Verdict] | None = None,
        pause_media_fn: Callable[[Any], Any] | None = None,
        clock: Callable[[], float] = time.time,
        overlay_active: threading.Event | None = None,
    ):
        super().__init__(name="strictor-monitor", daemon=True)
        self.store = store
        self.usage = usage
        self.client = client
        self.on_block = on_block
        self.on_event = on_event
        self.on_status = on_status
        self._metrics_fn = process_metrics or self._default_metrics
        self._screenshot_fn = screenshot_fn or capture_for_window
        self._foreground_fn = foreground_fn or get_foreground_window
        self._idle_fn = idle_fn or get_idle_seconds
        self._locked_fn = locked_fn or is_session_locked
        self._owns_media_fn = media_fn is None
        self._media_fn = media_fn or get_playing_media
        self._classify_media_fn = classify_media_fn
        self._pause_media_fn = pause_media_fn or pause_media
        self._clock = clock
        self.overlay_active = overlay_active or threading.Event()
        self.stop_event = threading.Event()
        self._poll_interval = 0.7

        self._status_lock = threading.Lock()
        self._status: dict[str, Any] = {
            "state": "starting", "process": "", "title": "", "activity": "", "category": "",
            "confidence": 0.0, "verdict_reason": "", "source": "",
            "decision": "", "reason_code": "", "reason_params": {},
            "remaining_seconds": None, "api_ok": True, "api_error": None, "updated_ts": time.time(),
            "metrics": None, "detail_code": None, "idle_seconds": None, "recheck_seconds": None,
        }
        self._last_non_terminal_status: dict[str, Any] | None = None
        self._cache: OrderedDict[tuple[str, str], CacheEntry] = OrderedDict()
        self._categories_sig: str | None = None
        self._load_cache()
        self._last_key: tuple[str, str] | None = None
        self._last_tick: float | None = None
        self._last_block_key: tuple[str, str] | None = None
        self._last_block_foreground_key: tuple[str, str] | None = None
        self._last_block_process: str = ""
        self._last_block_hwnd: int = 0
        self._grace: _GracePeriod | None = None
        self._session_starts: dict[str, float] = {}
        self._last_leisure_ts: dict[str, float] = {}
        self._foreground_accrued_cat: str | None = None
        self._media_last_tick: dict[tuple[str, str], float] = {}
        self._blocked_media: list[Any] = []
        self._last_pause_at: dict[str, float] = {}
        self._proc_cache: dict[int, Any] = {}

        self._outage_started: float | None = None
        self._api_backoff_until = 0.0
        self._api_fail_count = 0
        self._api_ok = True
        self._last_error: str | None = None

    # ------------------------------------------------------------- utilities
    def _default_metrics(self, pid: int, process: str) -> tuple[float, float]:
        import psutil

        proc = self._proc_cache.get(pid)
        if proc is None or not proc.is_running():
            if len(self._proc_cache) > 128:
                self._proc_cache.clear()
            proc = psutil.Process(pid)
            proc.cpu_percent(interval=None)
            cpu = proc.cpu_percent(interval=0.05)
            self._proc_cache[pid] = proc
        else:
            cpu = proc.cpu_percent(interval=None)
        rss_mb = proc.memory_info().rss / (1024.0 * 1024.0)
        return float(cpu), float(rss_mb)

    def _load_cache(self) -> None:
        try:
            for e in self.store.load_cache():
                key = e.get("key")
                if not isinstance(key, list) or len(key) != 2:
                    continue
                v = Verdict.from_dict(e.get("verdict") or {})
                self._cache[(str(key[0]), str(key[1]))] = CacheEntry(v, float(e.get("expires_at", 0)), float(e.get("ttl", 0)))
        except Exception:  # noqa: BLE001
            self._cache.clear()

    def _persist_cache(self) -> None:
        try:
            data = [
                {"key": [k[0], k[1]], "verdict": c.verdict.to_dict(), "expires_at": c.expires_at, "ttl": c.ttl}
                for k, c in self._cache.items()
            ]
            self.store.save_cache(data)
        except Exception:  # noqa: BLE001
            pass

    def _cache_put(self, key: tuple[str, str], verdict: Verdict, ttl: float, now: float) -> None:
        self._cache[key] = CacheEntry(verdict=verdict, expires_at=now + ttl, ttl=ttl)
        self._cache.move_to_end(key)
        while len(self._cache) > CACHE_LIMIT:
            self._cache.popitem(last=False)
        self._persist_cache()

    def _set_status(self, **kwargs: Any) -> None:
        with self._status_lock:
            if "reason_code" in kwargs and "reason_params" not in kwargs:
                kwargs["reason_params"] = {}
            self._status.update(kwargs)
            self._status["api_ok"] = self._api_ok
            self._status["api_error"] = None if self._api_ok else self._last_error
            self._status["updated_ts"] = self._clock()
            snap = dict(self._status)
            if _is_meaningful_status(snap):
                self._last_non_terminal_status = snap
        if self.on_status:
            try:
                self.on_status(snap)
            except Exception:  # noqa: BLE001
                pass

    def get_status(self) -> dict[str, Any]:
        with self._status_lock:
            snap = dict(self._status)
            snap["reason_params"] = copy.deepcopy(snap.get("reason_params") or {})
            snap["metrics"] = copy.deepcopy(snap.get("metrics"))
            snap["last_non_terminal"] = dict(self._last_non_terminal_status) if self._last_non_terminal_status is not None else None
        snap["api_ok"] = self._api_ok
        snap["api_error"] = None if self._api_ok else self._last_error
        snap["outage_seconds"] = max(0.0, self._clock() - self._outage_started) if self._outage_started else 0.0
        return snap

    def _reset_session(self) -> None:
        self._last_key = None
        self._last_tick = None
        self._foreground_accrued_cat = None
        self._session_starts.clear()
        self._last_leisure_ts.clear()
        self._media_last_tick.clear()

    def _session_elapsed(self, cat: str, now: float) -> float:
        started = self._session_starts.get(cat)
        return max(0.0, now - started) if started is not None else 0.0

    # ------------------------------------------------------------ public API
    def overlay_closed(self, action: str = "dismiss") -> None:
        """Called by the UI/agent after an overlay was dismissed. action: kill | minimize | dismiss."""
        self._reset_session()
        self._blocked_media.clear()
        self._last_pause_at.clear()
        self.overlay_active.clear()
        now = self._clock()
        if action == "minimize" and self._last_block_key is not None:
            delay = 10.0
            try:
                delay = float(self.store.get_state().config["overlay"]["recheck_delay_seconds"])
            except Exception:  # noqa: BLE001
                pass
            self._grace = _GracePeriod(
                key=self._last_block_key,
                foreground_key=self._last_block_foreground_key,
                media_process=self._last_block_process,
                window_hwnd=self._last_block_hwnd,
                until=now + delay,
            )
            self._set_status(
                state="grace", detail_code="recheck", decision="", reason_code="grace", reason_params={},
                recheck_seconds=int(delay),
            )
        else:
            if action == "kill" and self._grace is not None and self._grace.key == self._last_block_key:
                self._grace = None
            self._set_status(
                state="monitoring", detail_code=None, decision="", reason_code="", reason_params={},
                remaining_seconds=None, recheck_seconds=None,
            )

    def _active_grace(self, now: float) -> _GracePeriod | None:
        grace = self._grace
        if grace is not None and now >= grace.until:
            self._grace = None
            return None
        return grace

    def _grace_covers_media(self, grace: _GracePeriod, media: Any) -> bool:
        if grace.window_hwnd:
            try:
                hwnd = int(self._media_get(media, "hwnd", 0) or 0)
            except (TypeError, ValueError):
                hwnd = 0
            if hwnd and hwnd == grace.window_hwnd:
                return True
        if grace.media_process:
            proc = process_key(self._media_process(media))
            if proc and proc == grace.media_process:
                return True
        return self._media_cache_key(media) == grace.key

    def stop(self) -> None:
        self.stop_event.set()

    # ------------------------------------------------------------ API health
    def _api_failure(self, cfg: dict[str, Any], msg: str, now: float) -> None:
        fc = cfg["fail_closed"]
        first = self._outage_started is None
        if first:
            self._outage_started = now
        self._api_fail_count += 1
        delay = min(float(fc["backoff_max_seconds"]), float(fc["backoff_initial_seconds"]) * (2 ** min(self._api_fail_count - 1, 8)))
        self._api_backoff_until = now + delay
        self._api_ok = False
        new_msg = msg != self._last_error
        self._last_error = msg
        if first or new_msg:
            log.warning("DeepSeek API failure: %s", msg)
            if self.on_event:
                try:
                    self.on_event("api_error", msg)
                except Exception:  # noqa: BLE001
                    pass

    def _api_success(self) -> None:
        was_bad = not self._api_ok or self._outage_started is not None
        self._outage_started = None
        self._api_backoff_until = 0.0
        self._api_fail_count = 0
        self._api_ok = True
        self._last_error = None
        if was_bad and self.on_event:
            try:
                self.on_event("api_restored", None)
            except Exception:  # noqa: BLE001
                pass

    # ---------------------------------------------------------------- tick
    def _resolve_ai(self, cfg: dict[str, Any], policy: dict[str, Any], win: Any, key: tuple[str, str], entry: CacheEntry | None, now: float) -> tuple[Verdict | None, str, bool]:
        """Return (verdict, source, offline_lock). verdict None means offline lock."""
        grace = self._outage_started is not None and (now - self._outage_started) < float(cfg["fail_closed"]["grace_seconds"])

        def from_entry(source: str) -> tuple[Verdict, str, bool]:
            assert entry is not None
            v = copy.deepcopy(entry.verdict)
            v.source = source
            return v, source, False

        if now < self._api_backoff_until:
            if grace and entry is not None:
                return from_entry("stale")
            if grace:
                return (
                    Verdict("neutral", "", 0.0, "", source="unverified", ts=now),
                    "unverified", False,
                )
            return None, "offline", True

        try:
            image = self._screenshot_fn(win.hwnd)
            verdict = classify_screen(
                self.client, image, win, policy, now,
                max_tokens=int(cfg["api"]["classifier_max_tokens"]),
                max_width=int(cfg["vision"]["screenshot_max_width"]),
                quality=int(cfg["vision"]["screenshot_jpeg_quality"]),
            )
            ttl = compute_ttl(verdict, win.process, cfg, policy)
            self._cache_put(key, verdict, ttl, now)
            self._api_success()
            return verdict, "api", False
        except Exception as exc:  # noqa: BLE001
            msg = exc.message if isinstance(exc, DeepSeekError) else f"classification error: {exc}"
            self._api_failure(cfg, msg, now)
            grace = (now - (self._outage_started if self._outage_started is not None else now)) < float(cfg["fail_closed"]["grace_seconds"])
            if grace and entry is not None:
                return from_entry("stale")
            if grace:
                return (
                    Verdict("neutral", "", 0.0, "", source="unverified", ts=now),
                    "unverified", False,
                )
            return None, "offline", True

    # -------------------------------------------------------------- media helpers
    @staticmethod
    def _media_get(media: Any, name: str, default: Any = "") -> Any:
        if isinstance(media, dict):
            return media.get(name, default)
        return getattr(media, name, default)

    def _media_process(self, media: Any) -> str:
        return str(self._media_get(media, "process", "") or self._media_get(media, "display_name", "") or "")

    def _media_title(self, media: Any) -> str:
        if isinstance(media, dict):
            return str(media.get("display_title") or "").strip()
        getter = getattr(media, "display_title", None)
        if getter is not None:
            return str(getter)
        title = str(self._media_get(media, "title", "") or "").strip()
        artist = str(self._media_get(media, "artist", "") or "").strip()
        if title and artist:
            return f"{artist} — {title}"
        return title or artist or str(self._media_get(media, "app_id", "") or "")

    def _media_cache_key(self, media: Any) -> tuple[str, str]:
        proc = self._media_process(media).strip().lower()
        title = normalize_title(str(self._media_get(media, "title", "") or ""))
        artist = normalize_title(str(self._media_get(media, "artist", "") or ""))
        app_id = str(self._media_get(media, "app_id", "") or "")
        suffix = normalize_title(title + "\x1f" + artist) or normalize_title(app_id) or "playing"
        return ("@media:" + (proc or app_id.lower()), suffix)

    def _media_as_window(self, media: Any) -> WindowInfo:
        return WindowInfo(
            hwnd=int(self._media_get(media, "hwnd", 0) or 0),
            pid=int(self._media_get(media, "pid", 0) or 0),
            process=self._media_process(media),
            title=self._media_title(media),
            class_name="media",
        )

    @staticmethod
    def _media_matches_process(media: Any, process: str) -> bool:
        proc = str(getattr(media, "process", media.get("process", "") if isinstance(media, dict) else "") or "")
        app_id = str(getattr(media, "app_id", media.get("app_id", "") if isinstance(media, dict) else "") or "")
        if proc and process_key(proc) == process_key(process):
            return True
        if app_id and process and app_id_matches_process(app_id, process):
            return True
        return False

    def _media_matches_blocked(self, media: Any, blocked: Any) -> bool:
        aid_a = str(getattr(media, "app_id", media.get("app_id", "") if isinstance(media, dict) else "") or "")
        aid_b = str(getattr(blocked, "app_id", blocked.get("app_id", "") if isinstance(blocked, dict) else "") or "")
        if aid_a and aid_b and aid_a == aid_b:
            return True
        proc_a = self._media_process(media)
        proc_b = self._media_process(blocked)
        return bool(proc_a and proc_b and process_key(proc_a) == process_key(proc_b))

    def _active_media(self) -> list[Any]:
        try:
            return list(self._media_fn() or [])
        except Exception:  # noqa: BLE001
            log.debug("media provider failed", exc_info=True)
            return []

    def _pause_media(self, media: Any) -> bool:
        try:
            result = self._pause_media_fn(media)
            return True if result is None else bool(result)
        except Exception:  # noqa: BLE001
            log.debug("pause media failed", exc_info=True)
            return False

    def _enforce_media_during_overlay(self, now: float) -> None:
        """Keep blocked playback paused even if it is resumed while the overlay is visible."""
        if not self._blocked_media:
            return
        for info in self._active_media():
            if not any(self._media_matches_blocked(info, b) for b in self._blocked_media):
                continue
            key = str(self._media_cache_key(info))
            if now - self._last_pause_at.get(key, -1e9) < 1.0:
                continue
            self._last_pause_at[key] = now
            self._pause_media(info)

    def _resolve_media_ai(self, cfg: dict[str, Any], policy: dict[str, Any], media: Any, key: tuple[str, str],
                          entry: CacheEntry | None, now: float) -> tuple[Verdict | None, str, bool]:
        grace = self._outage_started is not None and (now - self._outage_started) < float(cfg["fail_closed"]["grace_seconds"])

        def from_entry(source: str) -> tuple[Verdict, str, bool]:
            assert entry is not None
            v = copy.deepcopy(entry.verdict)
            v.source = source
            return v, source, False

        if now < self._api_backoff_until:
            if grace and entry is not None:
                return from_entry("stale")
            if grace:
                return Verdict("neutral", "", 0.0, "", source="unverified", ts=now), "unverified", False
            return None, "offline", True

        try:
            if self._classify_media_fn is not None:
                verdict = self._classify_media_fn(media, policy, now)
            else:
                verdict = classify_media(
                    self.client, media, policy, now,
                    max_tokens=int(cfg["api"]["classifier_max_tokens"]),
                )
            proc = self._media_process(media)
            ttl = compute_ttl(verdict, proc, cfg, policy)
            self._cache_put(key, verdict, ttl, now)
            self._api_success()
            return verdict, "api", False
        except Exception as exc:  # noqa: BLE001
            msg = exc.message if isinstance(exc, DeepSeekError) else f"classification error: {exc}"
            self._api_failure(cfg, msg, now)
            grace = (now - (self._outage_started if self._outage_started is not None else now)) < float(cfg["fail_closed"]["grace_seconds"])
            if grace and entry is not None:
                return from_entry("stale")
            if grace:
                return Verdict("neutral", "", 0.0, "", source="unverified", ts=now), "unverified", False
            return None, "offline", True

    def _tick(self) -> None:
        now = self._clock()
        if self.overlay_active.is_set():
            self._enforce_media_during_overlay(now)
            self._last_tick = None
            return
        try:
            st = self.store.refresh_if_changed()
        except Exception as exc:  # noqa: BLE001
            self._set_status(
                state="error", detail_code="config_error", activity="", category="", decision="",
                reason_code="config_error", reason_params={"error": str(exc)}, remaining_seconds=None,
            )
            return
        cfg, policy = st.config, st.policy
        self._poll_interval = float(cfg["monitor"]["poll_interval_seconds"])
        cats_sig = repr([(c.get("id"), c.get("name"), c.get("kind")) for c in policy_categories(policy)])
        if self._categories_sig is not None and cats_sig != self._categories_sig:
            # Categories changed: cached verdicts may use removed/renamed categories,
            # so re-classify fresh against the new list.
            self._cache.clear()
            self._last_tick = None
            self._reset_session()
            self._persist_cache()
        self._categories_sig = cats_sig

        self._foreground_accrued_cat = None
        if self._tick_foreground(now, cfg, policy):
            return
        # Playing media is classified and accounted independently of the foreground
        # window: even when the foreground app is trusted, Strictor itself, idle or
        # locked, background music/video keeps counting and is blocked by the same policy.
        self._tick_media(now, cfg, policy)

    def _tick_foreground(self, now: float, cfg: dict[str, Any], policy: dict[str, Any]) -> bool:
        win = self._foreground_fn()
        if win is None:
            self._last_tick = None
            self._set_status(
                state="idle", detail_code="no_window", process="", title="", activity="", category="",
                decision="", reason_code="", reason_params={}, remaining_seconds=None, metrics=None,
                idle_seconds=None,
            )
            return False
        if win.pid == os.getpid() or _is_ignored_window(win):
            # Strictor's own windows, the Windows task switcher and Quick Settings
            # are transparent to the monitor: keep the previous real check result
            # instead of showing these windows as the last check.
            self._last_key = None
            self._last_tick = None
            return False
        if self._locked_fn() or (win.process or "").lower() in ("lockapp.exe", "logonui.exe"):
            self._last_tick = None
            self._set_status(
                state="idle", detail_code="locked", process=win.process, title=win.title, activity="",
                category="", decision="", reason_code="", reason_params={}, remaining_seconds=None,
                metrics=None, idle_seconds=None,
            )
            return False
        idle = self._idle_fn()
        if idle >= float(cfg["monitor"]["idle_threshold_seconds"]):
            self._last_tick = None
            self._set_status(
                state="idle", detail_code="inactive", process=win.process, title=win.title, activity="",
                category="", decision="", reason_code="", reason_params={}, remaining_seconds=None,
                metrics=None, idle_seconds=int(idle),
            )
            return False

        proc_l = (win.process or "").lower()
        norm_title = normalize_title(win.title)
        key = (proc_l, norm_title)

        # Grace period after minimize: re-check this window after recheck_delay_seconds.
        grace = self._active_grace(now)
        if grace is not None and grace.foreground_key == key:
            self._last_tick = None
            left = max(0, int(round(grace.until - now)))
            self._set_status(
                state="grace", detail_code="recheck", process=win.process, title=win.title, activity="",
                category="", decision="", reason_code="grace", reason_params={}, remaining_seconds=None,
                source="", metrics=None, idle_seconds=None, recheck_seconds=left,
            )
            return False

        # Process activity gate: CPU > threshold OR RAM > threshold.
        try:
            cpu, rss = self._metrics_fn(win.pid, win.process)
        except Exception:  # noqa: BLE001
            cpu, rss = 0.0, 0.0
        min_cpu = float(cfg["monitor"]["min_cpu_percent"])
        min_rss = float(cfg["monitor"]["min_rss_mb"])
        if not (cpu > min_cpu or rss > min_rss):
            self._last_key = None
            self._last_tick = None
            self._set_status(
                state="skipped_threshold", detail_code="below_threshold", process=win.process, title=win.title,
                activity="", category="", decision="skipped", reason_code="below_threshold", reason_params={},
                source="local", confidence=0.0, remaining_seconds=None, metrics={
                    "cpu": float(cpu), "rss_mb": float(rss), "min_cpu": min_cpu, "min_rss_mb": min_rss,
                }, idle_seconds=None, recheck_seconds=None,
            )
            return False

        # Trusted local work/Windows apps never hit the API.  Names match
        # case-insensitively and ignore the optional ".exe" suffix.
        trusted = trusted_keys(cfg["monitor"].get("trusted_processes", []))
        if process_key(proc_l) in trusted:
            verdict = trusted_verdict(win.process, now)
            source = "trusted"
        else:
            entry = self._cache.get(key)
            if entry is not None:
                self._cache.move_to_end(key)
            if entry is not None and entry.expires_at > now:
                verdict = copy.deepcopy(entry.verdict)
                verdict.source = "cache"
                source = "cache"
            else:
                verdict, source, offline = self._resolve_ai(cfg, policy, win, key, entry, now)
                if offline or verdict is None:
                    self._reset_session()
                    outage_min = int(max(0.0, now - (self._outage_started or now)) // 60)
                    decision = Decision(
                        False, "offline_lock", "offline",
                        params={"outage_minutes": outage_min, "error": self._last_error or ""},
                    )
                    v = Verdict("offline", "", 0.0, self._last_error or "", source="offline", ts=now)
                    self._set_status(
                        state="blocked", detail_code=None, process=win.process, title=win.title,
                        activity=v.activity, category="offline", confidence=0.0, verdict_reason=v.reason,
                        source="offline", decision="block", reason_code="offline_lock",
                        reason_params=decision.params, remaining_seconds=None, metrics=None,
                        idle_seconds=None, recheck_seconds=None,
                    )
                    self._trigger_block(decision, win, v, key, now, offline=True, policy=policy)
                    return True

        assert verdict is not None
        cat = verdict.category
        session_elapsed = self._session_elapsed(cat, now)
        decision = evaluate_decision(cfg, policy, verdict, now, self.usage, session_elapsed, cat)
        accruing = False

        if is_leisure(policy, cat) and decision.reason_code != "low_confidence":
            gap = float(cfg["monitor"].get("session_gap_seconds", SESSION_GAP_DEFAULT))
            if decision.allow:
                dt = 0.0
                if self._last_key == key and self._last_tick is not None:
                    dt = min(max(0.0, now - self._last_tick), 2.5)
                if dt > 0:
                    self.usage.add_usage(cat, dt, now)
                    self._foreground_accrued_cat = cat
                    last = self._last_leisure_ts.get(cat)
                    if last is None or (now - last) > gap:
                        self._session_starts[cat] = now
                    self._last_leisure_ts[cat] = now
                    session_elapsed = self._session_elapsed(cat, now)
                    decision = evaluate_decision(cfg, policy, verdict, now, self.usage, session_elapsed, cat)
                else:
                    last = self._last_leisure_ts.get(cat)
                    if last is None or (now - last) > gap:
                        self._session_starts[cat] = now
                        self._last_leisure_ts[cat] = now
                        decision = evaluate_decision(cfg, policy, verdict, now, self.usage, 0.0, cat)
                accruing = decision.allow
            if not decision.allow:
                self._reset_session()
                self._set_status(
                    state="blocked", detail_code=None, process=win.process, title=win.title,
                    activity=verdict.activity, category=cat, confidence=verdict.confidence,
                    verdict_reason=verdict.reason, source=source, decision="block",
                    reason_code=decision.reason_code, reason_params=decision.params,
                    remaining_seconds=decision.remaining_seconds, metrics=None, idle_seconds=None,
                    recheck_seconds=None,
                )
                self._trigger_block(decision, win, verdict, key, now, offline=False, policy=policy)
                return True

        if not accruing:
            self._last_tick = None
        self._last_key = key
        if accruing:
            self._last_tick = now
        self._set_status(
            state="monitoring", detail_code=None, process=win.process, title=win.title,
            activity=verdict.activity, category=cat, confidence=verdict.confidence,
            verdict_reason=verdict.reason, source=source, decision="allow" if decision.allow else "block",
            reason_code=decision.reason_code, reason_params=decision.params,
            remaining_seconds=decision.remaining_seconds, metrics=None, idle_seconds=None, recheck_seconds=None,
        )
        return False

    def _tick_media(self, now: float, cfg: dict[str, Any], policy: dict[str, Any]) -> bool:
        active = self._active_media()
        valid: list[Any] = []
        for media in active:
            proc = self._media_process(media)
            try:
                pid = int(self._media_get(media, "pid", 0) or 0)
            except (TypeError, ValueError):
                pid = 0
            if pid == os.getpid() or process_key(proc) == "strictor":
                continue
            valid.append(media)
        grace = self._active_grace(now)
        if grace is not None:
            valid = [media for media in valid if not self._grace_covers_media(grace, media)]
        if not valid:
            self._media_last_tick.clear()
            return False
        active_pairs = [(media, self._media_cache_key(media)) for media in valid]
        active_keys = {mkey for _media, mkey in active_pairs}
        for old_key in list(self._media_last_tick):
            if old_key not in active_keys:
                self._media_last_tick.pop(old_key, None)
        handled: set[str] = set()
        if self._foreground_accrued_cat:
            handled.add(self._foreground_accrued_cat)
        seen_keys: set[tuple[str, str]] = set()
        for media, mkey in active_pairs:
            if mkey in seen_keys:
                continue
            seen_keys.add(mkey)
            entry = self._cache.get(mkey)
            if entry is not None:
                self._cache.move_to_end(mkey)
            if entry is not None and entry.expires_at > now:
                verdict = copy.deepcopy(entry.verdict)
                verdict.source = "cache"
                source = "cache"
            else:
                verdict, source, offline = self._resolve_media_ai(cfg, policy, media, mkey, entry, now)
                if offline or verdict is None:
                    self._reset_session()
                    outage_min = int(max(0.0, now - (self._outage_started or now)) // 60)
                    decision = Decision(
                        False, "offline_lock", "offline",
                        params={"outage_minutes": outage_min, "error": self._last_error or ""},
                    )
                    v = Verdict("offline", "", 0.0, self._last_error or "", source="offline", ts=now)
                    win = self._media_as_window(media)
                    self._set_status(
                        state="blocked", detail_code=None, process=win.process, title=win.title,
                        activity=v.activity, category="offline", confidence=0.0, verdict_reason=v.reason,
                        source="offline", decision="block", reason_code="offline_lock",
                        reason_params=decision.params, remaining_seconds=None, metrics=None,
                        idle_seconds=None, recheck_seconds=None,
                    )
                    self._trigger_block(decision, win, v, mkey, now, offline=True, policy=policy, media=media)
                    return True

            assert verdict is not None
            cat = verdict.category
            win = self._media_as_window(media)
            session_elapsed = self._session_elapsed(cat, now)
            decision = evaluate_decision(cfg, policy, verdict, now, self.usage, session_elapsed, cat)
            gap = float(cfg["monitor"].get("session_gap_seconds", SESSION_GAP_DEFAULT))
            if is_leisure(policy, cat) and decision.reason_code != "low_confidence":
                if decision.allow:
                    if cat not in handled:
                        last_seen = self._media_last_tick.get(mkey)
                        dt = min(max(0.0, now - last_seen), 2.5) if last_seen is not None else 0.0
                        if dt > 0:
                            self.usage.add_usage(cat, dt, now)
                            handled.add(cat)
                            prev = self._last_leisure_ts.get(cat)
                            if prev is None or (now - prev) > gap:
                                self._session_starts[cat] = now
                            self._last_leisure_ts[cat] = now
                            se = self._session_elapsed(cat, now)
                            decision = evaluate_decision(cfg, policy, verdict, now, self.usage, se, cat)
                        else:
                            prev = self._last_leisure_ts.get(cat)
                            if prev is None or (now - prev) > gap:
                                self._session_starts[cat] = now
                                self._last_leisure_ts[cat] = now
                                decision = evaluate_decision(cfg, policy, verdict, now, self.usage, 0.0, cat)
                    # Remember the tick even when the foreground already accrued this category,
                    # so leaving the foreground continues accumulating playback seamlessly.
                    self._media_last_tick[mkey] = now
                if not decision.allow:
                    self._reset_session()
                    self._set_status(
                        state="blocked", detail_code=None, process=win.process, title=win.title,
                        activity=verdict.activity, category=cat, confidence=verdict.confidence,
                        verdict_reason=verdict.reason, source=source, decision="block",
                        reason_code=decision.reason_code, reason_params=decision.params,
                        remaining_seconds=decision.remaining_seconds, metrics=None, idle_seconds=None,
                        recheck_seconds=None,
                    )
                    self._trigger_block(decision, win, verdict, mkey, now, offline=False, policy=policy, media=media)
                    return True
            self._set_status(
                state="monitoring", detail_code=None, process=win.process, title=win.title,
                activity=verdict.activity, category=cat, confidence=verdict.confidence,
                verdict_reason=verdict.reason, source=source, decision="allow" if decision.allow else "block",
                reason_code=decision.reason_code, reason_params=decision.params,
                remaining_seconds=decision.remaining_seconds, metrics=None, idle_seconds=None, recheck_seconds=None,
            )
        return False

    def _trigger_block(self, decision: Decision, win: Any, verdict: Verdict, key: tuple[str, str], now: float, *, offline: bool,
                       policy: dict[str, Any] | None = None, media: Any = None) -> None:
        if self.stop_event.is_set():
            return
        self._last_block_key = key
        is_media = media is not None
        if is_media:
            media_proc = self._media_process(media)
            self._last_block_process = process_key(media_proc)
            try:
                self._last_block_hwnd = int(self._media_get(media, "hwnd", 0) or 0)
            except (TypeError, ValueError):
                self._last_block_hwnd = 0
            window_title = normalize_title(str(self._media_get(media, "window_title", "") or ""))
            self._last_block_foreground_key = (
                ((media_proc or "").strip().lower(), window_title) if media_proc and window_title else None
            )
        else:
            self._last_block_process = process_key(win.process)
            self._last_block_hwnd = int(getattr(win, "hwnd", 0) or 0)
            self._last_block_foreground_key = key
        self._blocked_media = []
        if is_media:
            # Stop playback immediately; do not minimize the foreground app for a
            # background-media violation.  The app keeps running, only its playback pauses.
            self._pause_media(media)
            self._blocked_media.append(media)
            self._last_pause_at[str(self._media_cache_key(media))] = now
        else:
            minimize_window(win.hwnd)
            # If the blocked app itself is playing music/video in the background, pause that too.
            for info in self._active_media():
                if not self._media_matches_process(info, win.process):
                    continue
                if any(self._media_matches_blocked(info, b) for b in self._blocked_media):
                    continue
                self._pause_media(info)
                self._blocked_media.append(info)
                self._last_pause_at[str(self._media_cache_key(info))] = now
        self.overlay_active.set()
        try:
            self.usage.log_event(
                "offline_block" if offline else "blocked", category=verdict.category, activity=verdict.activity,
                reason=decision.reason_code, app=win.process, title=win.title, details=verdict.reason, ts=now,
            )
        except Exception:  # noqa: BLE001
            pass
        req = {
            "decision": decision.to_dict(),
            "window": {"hwnd": win.hwnd, "pid": win.pid, "process": win.process, "title": win.title},
            "verdict": verdict.to_dict(),
            "category_label": category_label(policy or {"categories": None}, verdict.category, ""),
            "ts": now,
            "offline": bool(offline),
        }
        if is_media:
            req["background_media"] = True
            if hasattr(media, "to_dict"):
                req["media"] = media.to_dict()
            elif isinstance(media, dict):
                req["media"] = dict(media)
        try:
            self.on_block(req)
        except Exception:  # noqa: BLE001
            log.exception("on_block callback failed")
            self.overlay_active.clear()

    def run(self) -> None:
        log.info("Monitor started")
        while not self.stop_event.is_set():
            started = self._clock()
            try:
                self._tick()
            except Exception:  # noqa: BLE001
                log.exception("Monitor tick failed")
                time.sleep(0.5)
            elapsed = self._clock() - started
            self.stop_event.wait(max(0.05, self._poll_interval - elapsed))
        self._persist_cache()
        if self._owns_media_fn:
            close_media_detector()
        log.info("Monitor stopped")
