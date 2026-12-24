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

from .classifier import Verdict, classify_screen, trusted_verdict
from .config import LEISURE_CATEGORIES
from .deepseek import DeepSeekError
from .policy import Decision, evaluate_decision
from ..runtime_win import (
    BROWSER_PROCESSES,
    capture_for_window,
    get_foreground_window,
    get_idle_seconds,
    is_session_locked,
    minimize_window,
    normalize_title,
)

log = logging.getLogger("stoic_overseer.monitor")

VOLATILE_PROCESSES = BROWSER_PROCESSES
CACHE_LIMIT = 500
SESSION_GAP_DEFAULT = 300.0
LEISURE_BORDERLINE_CONFIDENCE = 0.75
# Windows that are almost always the console the user just opened to run `overseer status`;
# they are not a meaningful "last decision" for the status report.
TERMINAL_PROCESSES = {
    "windowsterminal.exe", "wt.exe", "openconsole.exe", "conhost.exe", "cmd.exe",
    "powershell.exe", "pwsh.exe", "mintty.exe", "bash.exe", "alacritty.exe",
    "wezterm-gui.exe", "wezterm.exe", "kitty.exe", "hyper.exe", "tabby.exe",
    "fluentterminal.exe", "terminus.exe", "cmder.exe",
}


def _is_terminal_process(process: str) -> bool:
    return (process or "").strip().lower() in TERMINAL_PROCESSES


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


def compute_ttl(verdict: Verdict, process: str, cfg: dict[str, Any]) -> float:
    mon = cfg["monitor"]
    cat = verdict.category
    proc = (process or "").lower()
    if cat in LEISURE_CATEGORIES and verdict.confidence < LEISURE_BORDERLINE_CONFIDENCE:
        # A barely-confident blocking verdict (often a loading page or generic title)
        # must be re-checked soon instead of sticking in the cache for the full leisure TTL.
        return float(mon["cache_ttl_browser_seconds"])
    if cat == "gaming":
        return float(mon["cache_ttl_gaming_seconds"])
    if cat == "entertainment":
        return float(mon["cache_ttl_entertainment_seconds"])
    if proc in VOLATILE_PROCESSES:
        return float(mon["cache_ttl_browser_seconds"])
    if cat in ("work", "education"):
        return float(mon["cache_ttl_work_seconds"])
    return float(mon["cache_ttl_neutral_seconds"])


def _is_blocking_verdict(v: Verdict) -> bool:
    return v.category in LEISURE_CATEGORIES and v.confidence >= 0.6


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
        clock: Callable[[], float] = time.time,
        overlay_active: threading.Event | None = None,
    ):
        super().__init__(name="stoic-overseer-monitor", daemon=True)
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
        self._load_cache()
        self._last_key: tuple[str, str] | None = None
        self._last_tick: float | None = None
        self._last_block_key: tuple[str, str] | None = None
        self._grace_key: tuple[str, str] | None = None
        self._grace_until: float = 0.0
        self._session_cat: str | None = None
        self._session_start: float | None = None
        self._last_leisure_ts: float | None = None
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
        self._session_cat = None
        self._session_start = None

    # ------------------------------------------------------------ public API
    def overlay_closed(self, action: str = "dismiss") -> None:
        """Called by the UI/agent after an overlay was dismissed. action: kill | minimize | dismiss."""
        self._reset_session()
        self.overlay_active.clear()
        now = self._clock()
        if action == "minimize" and self._last_block_key is not None:
            self._grace_key = self._last_block_key
            delay = 10.0
            try:
                delay = float(self.store.get_state().config["overlay"]["recheck_delay_seconds"])
            except Exception:  # noqa: BLE001
                pass
            self._grace_until = now + delay
            self._set_status(
                state="grace", detail_code="recheck", decision="", reason_code="grace", reason_params={},
                recheck_seconds=int(delay),
            )
        else:
            if action == "kill" and self._grace_key == self._last_block_key:
                self._grace_key = None
            self._set_status(
                state="monitoring", detail_code=None, decision="", reason_code="", reason_params={},
                remaining_seconds=None, recheck_seconds=None,
            )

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
            ttl = compute_ttl(verdict, win.process, cfg)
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

    def _tick(self) -> None:
        if self.overlay_active.is_set():
            self._last_tick = None
            return
        now = self._clock()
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

        win = self._foreground_fn()
        if win is None:
            self._last_tick = None
            self._set_status(
                state="idle", detail_code="no_window", process="", title="", activity="", category="",
                decision="", reason_code="", reason_params={}, remaining_seconds=None, metrics=None,
                idle_seconds=None,
            )
            return
        if win.pid == os.getpid():
            self._last_tick = None
            self._set_status(
                state="own_ui", detail_code=None, process=win.process, title=win.title, activity="",
                category="neutral", decision="allow", reason_code="own_ui", reason_params={},
                source="local", confidence=1.0, remaining_seconds=None, metrics=None, idle_seconds=None,
            )
            return
        if self._locked_fn() or (win.process or "").lower() in ("lockapp.exe", "logonui.exe"):
            self._last_tick = None
            self._set_status(
                state="idle", detail_code="locked", process=win.process, title=win.title, activity="",
                category="", decision="", reason_code="", reason_params={}, remaining_seconds=None,
                metrics=None, idle_seconds=None,
            )
            return
        idle = self._idle_fn()
        if idle >= float(cfg["monitor"]["idle_threshold_seconds"]):
            self._last_tick = None
            self._set_status(
                state="idle", detail_code="inactive", process=win.process, title=win.title, activity="",
                category="", decision="", reason_code="", reason_params={}, remaining_seconds=None,
                metrics=None, idle_seconds=int(idle),
            )
            return

        proc_l = (win.process or "").lower()
        norm_title = normalize_title(win.title)
        key = (proc_l, norm_title)

        # Grace period after minimize: re-check this window after recheck_delay_seconds.
        if self._grace_key == key:
            if now < self._grace_until:
                self._last_tick = None
                left = max(0, int(round(self._grace_until - now)))
                self._set_status(
                    state="grace", detail_code="recheck", process=win.process, title=win.title, activity="",
                    category="", decision="", reason_code="grace", reason_params={}, remaining_seconds=None,
                    source="", metrics=None, idle_seconds=None, recheck_seconds=left,
                )
                return
            self._grace_key = None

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
            return

        # Trusted local work apps never hit the API.
        trusted = {p.lower() for p in cfg["monitor"].get("trusted_processes", [])}
        if proc_l in trusted:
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
                    self._trigger_block(decision, win, v, key, now, offline=True)
                    return

        assert verdict is not None
        cat = verdict.category
        session_elapsed = 0.0
        if self._session_cat == cat and self._session_start is not None:
            session_elapsed = max(0.0, now - self._session_start)
        decision = evaluate_decision(cfg, policy, verdict, now, self.usage, session_elapsed, self._session_cat)
        accruing = False

        if cat in LEISURE_CATEGORIES and decision.reason_code != "low_confidence":
            if decision.allow:
                dt = 0.0
                if self._last_key == key and self._last_tick is not None:
                    dt = min(max(0.0, now - self._last_tick), 2.5)
                if dt > 0:
                    self.usage.add_usage(cat, dt, now)
                    gap = float(cfg["monitor"].get("session_gap_seconds", SESSION_GAP_DEFAULT))
                    if self._session_cat != cat or self._last_leisure_ts is None or (now - self._last_leisure_ts) > gap:
                        self._session_cat = cat
                        self._session_start = now
                    self._last_leisure_ts = now
                    session_elapsed = max(0.0, now - (self._session_start or now))
                    decision = evaluate_decision(cfg, policy, verdict, now, self.usage, session_elapsed, self._session_cat)
                elif self._session_cat != cat or self._last_leisure_ts is None or (now - self._last_leisure_ts) > float(cfg["monitor"].get("session_gap_seconds", SESSION_GAP_DEFAULT)):
                    self._session_cat = cat
                    self._session_start = now
                    self._last_leisure_ts = now
                    decision = evaluate_decision(cfg, policy, verdict, now, self.usage, 0.0, self._session_cat)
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
                self._trigger_block(decision, win, verdict, key, now, offline=False)
                return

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

    def _trigger_block(self, decision: Decision, win: Any, verdict: Verdict, key: tuple[str, str], now: float, *, offline: bool) -> None:
        if self.stop_event.is_set():
            return
        self._last_block_key = key
        minimize_window(win.hwnd)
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
            "ts": now,
            "offline": bool(offline),
        }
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
        log.info("Monitor stopped")
