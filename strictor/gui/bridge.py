"""Python bridge for the Strictor desktop UI (pywebview / WebView2).

The frontend never touches signed state directly: every query and mutation goes
through the typed core API (``CoreClient`` when the agent is running, otherwise
an in-process ``CoreService``).  Confirmation quotes are issued and verified
here, exactly like in the CLI.
"""
from __future__ import annotations

import copy
import ctypes
import functools
import getpass
import json
import logging
import os
import platform
import re
import secrets
import sqlite3
import sys
import threading
import time
import traceback
import webbrowser
from dataclasses import asdict, is_dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from .. import APP_NAME, __version__
from ..client import CoreClient, ping
from ..confirm import quote_from_config, quote_matches
from ..content import pick_quote
from ..contract import APIError, ChangeResult, ChatResultView, KeyCheckResult, StatsView
from ..core.categories import category_label, leisure_categories, policy_categories
from ..core.config import (
    CONFIG_SCHEMA,
    default_config,
    dump_toml,
    get_cfg,
    normalize_config_value,
    parse_toml,
    validate_config,
)
from ..core.models import State, default_policy, default_runtime
from ..core.policy import apply_plan, validate_ops
from ..core.service import CoreService
from ..core.setup import bootstrap_setup, is_configured, validate_api_key_direct
from ..core.timeutil import day_start_ts, local_dt
from ..core.trusted import process_key
from ..deepseek import DeepSeekError
from ..presentation import (
    CONFIG_LABELS,
    balance_is_zero,
    config_issue_text,
    decision_reason,
    deepseek_error_text,
    effect_text,
    format_balance,
    format_config_value,
    format_remaining,
    issue_text,
    render_api_error,
    summary_from_effects,
)

log = logging.getLogger("strictor.gui")

MAX_CHAT_HISTORY = 24
WEEKDAYS_SHORT = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
FIXED_KEYS = ("api.base_url", "api.model", "updates.repo")
WINDOW_TITLE = "Strictor — Страж дисциплины"


def _dto(value: Any) -> Any:
    if value is None:
        return None
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if is_dataclass(value):
        return asdict(value)
    return value


def _api(fn: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
    @functools.wraps(fn)
    def wrapper(self: "GuiBridge", *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            return fn(self, *args, **kwargs)
        except APIError as exc:
            return {"ok": False, "error": {"code": exc.code, "message": exc.message, "user": render_api_error(exc)}}
        except Exception as exc:  # noqa: BLE001
            log.exception("GUI bridge call failed: %s", fn.__name__)
            return {"ok": False, "error": {"code": "internal_error", "message": f"{type(exc).__name__}: {exc}", "user": f"Внутренняя ошибка интерфейса: {exc}"}}

    return wrapper


class _Backend:
    """Dispatches calls to the running agent or to an in-process CoreService."""

    def __init__(self, data_dir: Path, *, allow_agent: bool = True):
        self.data_dir = data_dir
        self.allow_agent = allow_agent
        self._lock = threading.RLock()
        self._offline: CoreService | None = None

    def agent_alive(self) -> bool:
        if not self.allow_agent:
            return False
        try:
            return bool(ping(self.data_dir, timeout=0.4))
        except Exception:  # noqa: BLE001
            return False

    def _get_offline(self) -> CoreService:
        with self._lock:
            if self._offline is None:
                self._offline = CoreService(self.data_dir)
            return self._offline

    def close_offline(self) -> None:
        with self._lock:
            if self._offline is not None:
                try:
                    self._offline.close()
                except Exception:  # noqa: BLE001
                    pass
                self._offline = None

    def close(self) -> None:
        self.close_offline()

    def call(self, method: str, *args: Any, timeout: float | None = None, **kwargs: Any) -> Any:
        if self.agent_alive():
            self.close_offline()
            client = CoreClient(self.data_dir, timeout=timeout or 60.0)
            fn = getattr(client, method)
            if method in ("chat",):
                return fn(*args, timeout=timeout or 240.0, **kwargs)
            if method in ("check_api_key", "set_api_key"):
                return fn(*args, timeout=timeout or 40.0, **kwargs)
            return fn(*args, **kwargs)
        svc = self._get_offline()
        # The agent client exposes pending()/rules(); the in-process service names them *_view().
        offline_name = {"pending": "pending_view", "rules": "rules_view"}.get(method, method)
        return getattr(svc, offline_name)(*args, **kwargs)


class GuiBridge:
    def __init__(self, data_dir: str | os.PathLike[str], *, allow_agent: bool = True, log_path: str | os.PathLike[str] | None = None, install_mode: bool = False):
        self.data_dir = Path(data_dir)
        self.allow_agent = allow_agent
        self.install_mode = bool(install_mode)
        self.backend = _Backend(self.data_dir, allow_agent=allow_agent)
        self._window: Any = None
        self._tray: Any = None
        self.on_show: Callable[[], None] | None = None
        self.quitting = False
        self._lock = threading.RLock()
        self._challenges: dict[str, dict[str, Any]] = {}
        self._balance_cache: dict[str, Any] = {"ts": 0.0, "inflight": False, "balance": None, "available": None, "error": None}
        self._diag_cache: dict[str, Any] = {"ts": 0.0, "data": None}
        self._platform_cache: dict[str, Any] | None = None
        self._log_path = Path(log_path) if log_path else (self.data_dir / "gui.log")
        self._error_log: list[str] = []

    # ------------------------------------------------------------ lifecycle
    def attach_window(self, window: Any) -> None:
        self._window = window

    def attach_tray(self, tray: Any) -> None:
        self._tray = tray

    def client_log(self, level: Any, message: Any, source: Any = "", line: Any = 0, col: Any = 0) -> dict[str, Any]:
        try:
            loc = f"{source}:{line}" + (f":{col}" if col else "")
            text = f"{datetime.now().isoformat(timespec='seconds')} [{level}] {loc} {message}"
            self._error_log.append(text)
            self._error_log = self._error_log[-200:]
            try:
                self._log_path.parent.mkdir(parents=True, exist_ok=True)
                with open(self._log_path, "a", encoding="utf-8") as fh:
                    fh.write(text + "\n")
            except Exception:  # noqa: BLE001
                pass
        except Exception:  # noqa: BLE001
            pass
        return {"ok": True}

    def _require_window(self) -> Any:
        if self._window is None:
            raise RuntimeError("window is not attached")
        return self._window

    @_api
    def win_minimize(self) -> dict[str, Any]:
        self._require_window().minimize()
        return {"ok": True}

    @_api
    def win_toggle_max(self) -> dict[str, Any]:
        win = self._require_window()
        state = getattr(self, "_maximized", False)
        if os.name == "nt" and self._win32_toggle_max(not state):
            self._maximized = not state
            return {"ok": True, "maximized": self._maximized}
        if state:
            win.restore()
            self._maximized = False
        else:
            win.maximize()
            self._maximized = True
        return {"ok": True, "maximized": self._maximized}

    def _win32_toggle_max(self, maximize: bool) -> bool:
        """Maximize to the monitor work area so the taskbar stays reachable.

        WinForms maximizes a borderless window to full screen bounds; resizing
        explicitly in the DPI-virtualized coordinate space avoids covering the
        taskbar and keeps restore geometry predictable.
        """
        try:
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            user32.FindWindowW.restype = wintypes.HWND
            hwnd = user32.FindWindowW(None, WINDOW_TITLE)
            if not hwnd:
                return False
            flags = 0x0004 | 0x0010  # SWP_NOZORDER | SWP_NOACTIVATE
            if maximize:
                rc = wintypes.RECT()
                if not user32.GetWindowRect(hwnd, ctypes.byref(rc)):
                    return False
                self._restore_rect = (rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top)
                area = wintypes.RECT()
                if not user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0):
                    return False
                user32.SetWindowPos(hwnd, wintypes.HWND(0), area.left, area.top, area.right - area.left, area.bottom - area.top, flags)
                return True
            rr = getattr(self, "_restore_rect", None)
            if not rr:
                return False
            user32.SetWindowPos(hwnd, wintypes.HWND(0), int(rr[0]), int(rr[1]), int(rr[2]), int(rr[3]), flags)
            self._restore_rect = None
            return True
        except Exception:  # noqa: BLE001
            return False

    def hide_to_tray(self) -> bool:
        if self._tray is None or self._window is None:
            return False
        try:
            self._window.hide()
            return True
        except Exception:  # noqa: BLE001
            return False

    @_api
    def win_close(self) -> dict[str, Any]:
        if self._tray is not None:
            if self.hide_to_tray():
                return {"ok": True, "hidden": True}
        self.quitting = True
        self._require_window().destroy()
        return {"ok": True, "hidden": False}

    @_api
    def win_exit(self) -> dict[str, Any]:
        self.quitting = True
        if self._tray is not None:
            try:
                self._tray.stop()
            except Exception:  # noqa: BLE001
                pass
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:  # noqa: BLE001
                pass
        return {"ok": True}

    @_api
    def show_window(self) -> dict[str, Any]:
        if self._window is not None:
            try:
                self._window.show()
                self._window.restore()
            except Exception:  # noqa: BLE001
                pass
            try:
                if callable(self.on_show):
                    self.on_show()
            except Exception:  # noqa: BLE001
                pass
        return {"ok": True}

    def close(self) -> None:
        self.backend.close()

    # ----------------------------------------------------------- platform/ui
    def _platform_info(self) -> dict[str, Any]:
        if self._platform_cache is not None:
            return self._platform_cache
        is_admin = False
        try:
            is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
        try:
            ver = sys.getwindowsversion()  # type: ignore[attr-defined]
            win_ver = f"{ver.major}.{ver.minor}.{ver.build}"
        except Exception:  # noqa: BLE001
            win_ver = platform.release()
        data_writable = False
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            probe = self.data_dir / ".gui-write-probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            data_writable = True
        except Exception:  # noqa: BLE001
            data_writable = False
        try:
            from .installer import autostart_enabled, install_dir, installed_exe, is_installed, is_running_from_install_dir

            installed = bool(is_installed())
            installed_running = bool(is_running_from_install_dir())
            install_dir_s = str(install_dir())
            installed_exe_s = str(installed_exe())
            autostart = bool(autostart_enabled())
        except Exception:  # noqa: BLE001
            installed = installed_running = autostart = False
            install_dir_s = installed_exe_s = ""
        info = {
            "os": f"Windows {platform.release()} ({win_ver})",
            "os_short": f"Windows {platform.release()} · {win_ver}",
            "build": win_ver,
            "admin": is_admin,
            "data_writable": data_writable,
            "python": platform.python_version(),
            "user": (getpass.getuser() or "").strip() or "друг",
            "data_dir": str(self.data_dir),
            "frozen": bool(getattr(sys, "frozen", False)),
            "tray": self._tray is not None,
            "installed": installed,
            "installed_running": installed_running,
            "install_dir": install_dir_s,
            "installed_exe": installed_exe_s,
            "autostart": autostart,
        }
        self._platform_cache = info
        return info

    def _boot(self) -> dict[str, Any]:
        """Install / configured / fresh / integrity-error decision."""
        if self.install_mode:
            return {"state": "install"}
        try:
            if is_configured(self.data_dir):
                return {"state": "configured"}
            state_files = [p for p in ("strictor.toml", "policy.json", "runtime.json") if (self.data_dir / p).exists()]
            if state_files:
                # files exist but do not verify -> try a read to get the exact diagnostic
                try:
                    self.backend.call("status")
                    return {"state": "configured"}
                except Exception as exc:  # noqa: BLE001
                    return {"state": "integrity", "message": str(exc)}
            return {"state": "fresh"}
        except Exception as exc:  # noqa: BLE001
            return {"state": "integrity", "message": str(exc)}

    @_api
    def get_bootstrap(self) -> dict[str, Any]:
        boot = self._boot()
        info = self._platform_info()
        result: dict[str, Any] = {
            "ok": True,
            "version": __version__,
            "app_name": APP_NAME,
            "data_dir": str(self.data_dir),
            "platform": info,
            "state": boot["state"],
            "integrity_error": boot.get("message"),
            "log_path": str(self._log_path),
        }
        if boot["state"] == "configured":
            try:
                result["balance"] = self._balance_snapshot(trigger=True)
            except Exception:  # noqa: BLE001
                result["balance"] = self._balance_cache_view()
        return result

    # -------------------------------------------------------------- balance
    def _balance_cache_view(self) -> dict[str, Any]:
        c = self._balance_cache
        bal = c.get("balance")
        text = format_balance(bal) if bal is not None else None
        cur = ""
        if isinstance(bal, dict):
            cur = str(bal.get("currency") or "CNY")
        return {
            "text": text,
            "raw": bal,
            "currency": cur,
            "available": c.get("available"),
            "zero": balance_is_zero(bal) if bal is not None else False,
            "checked_ts": c.get("ts") or 0.0,
            "error": c.get("error"),
            "loading": bool(c.get("inflight")),
        }

    def _balance_snapshot(self, trigger: bool = False) -> dict[str, Any]:
        c = self._balance_cache
        now = time.time()
        if trigger and (now - float(c.get("ts") or 0) > 20.0) and not c.get("inflight"):
            c["inflight"] = True

            def worker() -> None:
                try:
                    res = self.backend.call("check_api_key", timeout=25.0)
                    bal = _dto(res).get("balance")
                    with self._lock:
                        self._balance_cache.update({"ts": time.time(), "balance": bal, "available": bool(_dto(res).get("available", True)), "error": None})
                except APIError as exc:
                    with self._lock:
                        self._balance_cache.update({"ts": time.time(), "balance": None, "available": None, "error": render_api_error(exc)})
                except Exception as exc:  # noqa: BLE001
                    with self._lock:
                        self._balance_cache.update({"ts": time.time(), "balance": None, "available": None, "error": f"API недоступен: {exc}"})
                finally:
                    with self._lock:
                        self._balance_cache["inflight"] = False

            threading.Thread(target=worker, name="strictor-gui-balance", daemon=True).start()
        return self._balance_cache_view()

    # ---------------------------------------------------------------- stats
    def _db_rows(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        db = self.data_dir / "history.db"
        if not db.exists():
            return []
        try:
            uri = "file:" + db.resolve().as_posix() + "?mode=ro"
            con = sqlite3.connect(uri, uri=True, timeout=2.0)
            con.row_factory = sqlite3.Row
            try:
                return [dict(r) for r in con.execute(sql, params).fetchall()]
            finally:
                con.close()
        except Exception:  # noqa: BLE001
            return []

    def _insights(self, policy: dict[str, Any], now_ts: float) -> dict[str, Any]:
        cats = [str(c.get("id")) for c in leisure_categories(policy)]
        today = local_dt(now_ts).date()
        first = today - timedelta(days=6)
        start_ts = datetime(first.year, first.month, first.day).astimezone().timestamp()
        tomorrow = today + timedelta(days=1)
        end_ts = datetime(tomorrow.year, tomorrow.month, tomorrow.day).astimezone().timestamp()
        rows = self._db_rows(
            "SELECT bucket_ts, category, seconds FROM usage_buckets WHERE bucket_ts >= ? AND bucket_ts < ?",
            (float(start_ts), float(end_ts)),
        )
        days: dict[str, dict[str, float]] = {}
        for r in rows:
            d = local_dt(float(r["bucket_ts"])).date().isoformat()
            cat = str(r["category"])
            days.setdefault(d, {})
            days[d][cat] = days[d].get(cat, 0.0) + float(r["seconds"] or 0.0)
        week: list[dict[str, Any]] = []
        for i in range(6, -1, -1):
            d = today - timedelta(days=i)
            iso = d.isoformat()
            per = {c: round(days.get(iso, {}).get(c, 0.0), 1) for c in cats}
            week.append({
                "date": iso,
                "label": WEEKDAYS_SHORT[d.weekday()],
                "day_num": d.day,
                "is_today": i == 0,
                "categories": per,
                "total_sec": round(sum(per.values()), 1),
            })
        events = self._db_rows("SELECT * FROM events ORDER BY ts DESC LIMIT 80")
        return {"week": week, "events": events}

    def _stats_bundle(self, period: str = "today") -> dict[str, Any]:
        st = self.backend.call("status")
        policy = st.policy
        out: dict[str, Any] = {}
        for p in ("today", "7d", "all"):
            v = _dto(self.backend.call("stats", p))
            out[p] = v
        insights = self._insights(policy, float(st.now_ts))
        # per-day blocks for the 7-day period and today
        now_ts = float(st.now_ts)
        today0 = day_start_ts(now_ts)
        week0 = now_ts - 7 * 86400.0
        for e in insights["events"]:
            e["audit"] = True
        return {"stats": out, "insights": insights}

    # ------------------------------------------------------------- snapshot
    def _enrich_monitor(self, mon: dict[str, Any] | None, policy: dict[str, Any]) -> dict[str, Any] | None:
        if not mon:
            return None
        m = dict(mon)
        cat = str(m.get("category") or "")
        if cat:
            m["category_label"] = category_label(policy, cat, cat)
        m["reason_text"] = decision_reason(
            {"reason_code": m.get("reason_code") or "", "params": m.get("reason_params") or {}, "category": cat},
            m.get("category_label"),
        )
        m["verdict"] = {"allow": "permitted", "block": "prohibited", "skipped": "skipped"}.get(str(m.get("decision") or ""), str(m.get("decision") or ""))
        return m

    def _enrich_pending(self, pending: dict[str, Any] | None, now_ts: float, policy: dict[str, Any]) -> dict[str, Any] | None:
        if not pending:
            return None
        p = copy.deepcopy(pending)
        nb = float(p.get("not_before_ts") or 0.0)
        p["remaining_seconds"] = max(0.0, nb - now_ts)
        p["can_confirm"] = now_ts >= nb
        p["summary"] = str(p.get("summary") or pending_summary_from(p, policy))
        effects = p.get("effects") if isinstance(p.get("effects"), list) else []
        p["effect_lines"] = [effect_text(e, {c.get("id"): c.get("name") for c in policy_categories(policy)}) for e in effects]
        src = str(p.get("source") or "")
        p["source_label"] = {"chat": "Чат со Стражем"}.get(src, "Интерфейс Strictor")
        req = str(p.get("user_request") or "").strip()
        # apply_ops from the core CLI carries a technical "strictor <subcommand>" request string
        p["request_text"] = req if (src == "chat" and req) else ""
        return p

    def _snapshot_from_views(self, status: Any, stats_views: dict[str, Any] | None = None, insights: dict[str, Any] | None = None) -> dict[str, Any]:
        st = _dto(status)
        policy = st.get("policy") or {}
        now_ts = float(st.get("now_ts") or time.time())
        st["monitor"] = self._enrich_monitor(st.get("monitor"), policy)
        st["pending"] = self._enrich_pending(st.get("pending"), now_ts, policy)
        payload: dict[str, Any] = {
            "ok": True,
            "configured": True,
            "agent_alive": self.backend.agent_alive(),
            "backend": "agent" if self.backend.agent_alive() else "offline",
            "version": __version__,
            "now_ts": now_ts,
            "status": st,
            "balance": self._balance_snapshot(trigger=True),
            "platform": self._platform_info(),
        }
        if stats_views is not None:
            payload["stats"] = stats_views
        if insights is not None:
            payload["insights"] = insights
        return payload

    @_api
    def get_snapshot(self) -> dict[str, Any]:
        try:
            status = self.backend.call("status")
        except APIError as exc:
            if exc.code == "not_configured":
                return {"ok": True, "configured": False, "state": "fresh"}
            raise
        except Exception as exc:  # noqa: BLE001
            return {"ok": True, "configured": False, "state": "integrity", "integrity_error": str(exc)}
        bundle = self._stats_bundle()
        payload = self._snapshot_from_views(status, bundle["stats"], bundle["insights"])
        payload["state"] = "configured"
        payload["insights"]["events"] = self._annotate_events(payload["insights"]["events"], payload["status"]["policy"])
        return payload

    def _annotate_events(self, events: list[dict[str, Any]], policy: dict[str, Any]) -> list[dict[str, Any]]:
        out = []
        for e in events:
            item = dict(e)
            if item.get("category"):
                item["category_label"] = category_label(policy, str(item["category"]), str(item["category"]))
            out.append(item)
        return out

    # ----------------------------------------------------------- onboarding
    @_api
    def setup_check_key(self, api_key: str) -> dict[str, Any]:
        key = (api_key or "").strip()
        if not key:
            return {"ok": False, "error": {"code": "empty_key", "user": "Введите API-ключ DeepSeek."}}
        try:
            bal = validate_api_key_direct(key, timeout=15.0)
        except DeepSeekError as exc:
            return {"ok": False, "error": {"code": "key_rejected", "user": "Не удалось проверить ключ: " + deepseek_error_text(exc.to_dict())}}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": {"code": "key_check_failed", "user": f"Не удалось проверить ключ: {exc}"}}
        text = format_balance(bal) or "—"
        return {"ok": True, "balance": bal, "balance_text": text, "available": bool(bal.get("is_available", True)), "zero": balance_is_zero(bal)}

    @_api
    def setup_finish(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        p = payload or {}
        api_key = str(p.get("api_key") or "").strip()
        if not api_key:
            raise APIError("empty_key")
        allow_unverified = os.environ.get("STRICTOR_GUI_ALLOW_UNVERIFIED") == "1"
        if not allow_unverified and not p.get("key_checked"):
            return {"ok": False, "error": {"code": "key_not_checked", "user": "Сначала проверьте API-ключ."}}
        schedule_in = p.get("schedule")
        if schedule_in is None:
            schedule_in = [{"days": [0, 1, 2, 3, 4], "start": "09:00", "end": "18:00"}]
        cfg = default_config()
        cd_raw = p.get("cooldown_hours", cfg["cooldowns"]["hours"])
        try:
            cd = int(cd_raw)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": {"code": "validation_failed", "user": "Охлаждение должно быть целым числом 0–720."}}
        try:
            cfg["cooldowns"]["hours"] = normalize_config_value("cooldowns.hours", cd)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": {"code": "validation_failed", "user": "Охлаждение должно быть целым числом 0–720."}}
        policy = default_policy([])
        runtime = default_runtime()
        state = State(cfg, policy, runtime, None)
        if schedule_in:
            plan = validate_ops(cfg, policy, runtime, [{"op": "set_protected_hours", "schedule": schedule_in}], time.time())
            if not plan.valid:
                return {"ok": False, "error": {"code": "validation_failed", "user": "; ".join(issue_text(i.to_dict()) for i in plan.issues)}}
            state = apply_plan(state, plan, time.time(), history_kind="setup", summary="Защищённые часы", source="setup")
        starters = p.get("starters") if isinstance(p.get("starters"), dict) else {}
        for cid in ("gaming", "entertainment", "music"):
            if starters.get(cid):
                op = {"op": "set_allowance", "category": cid, "daily_minutes": 60, "weekly_minutes": None, "session_minutes": None,
                      "max_days_per_week": None, "rest_days_between": 0, "allowed_days": None, "window": None, "note": "Стартовое разрешение"}
                plan = validate_ops(state.config, state.policy, state.runtime, [op], time.time())
                if plan.valid:
                    state = apply_plan(state, plan, time.time(), history_kind="setup", summary=f"Стартовое разрешение: {category_label(state.policy, cid)}", source="setup")
        bootstrap_setup(self.data_dir, state.config, state.policy, state.runtime, api_key)
        if p.get("autostart") is not None:
            try:
                from .installer import set_autostart

                set_autostart(bool(p.get("autostart")))
            except Exception:  # noqa: BLE001
                log.debug("autostart setup skipped", exc_info=True)
        self._platform_cache = None
        self._balance_cache.update({"ts": 0.0, "balance": None, "available": None, "error": None})
        if self.allow_agent:
            threading.Thread(target=self._ensure_agent_bg, name="strictor-gui-agent", daemon=True).start()
        return {"ok": True}

    def _ensure_agent_bg(self) -> None:
        try:
            from .agent_boot import ensure_agent

            ensure_agent(self.data_dir)
        except Exception:  # noqa: BLE001
            log.exception("failed to ensure agent")

    # ------------------------------------------------------------ mutations
    def _result_payload(self, res: Any) -> dict[str, Any]:
        r = _dto(res) or {}
        effects = r.get("effects") if isinstance(r.get("effects"), list) else []
        try:
            st = self.backend.call("status")
            labels = {c.get("id"): c.get("name") for c in policy_categories(st.policy)}
        except Exception:  # noqa: BLE001
            labels = {}
        r["effect_lines"] = [effect_text(e, labels) for e in effects]
        r["issues_text"] = [issue_text(i) for i in (r.get("issues") or []) if isinstance(i, dict)]
        sp = r.get("status_params") or {}
        if isinstance(sp, dict) and isinstance(sp.get("error"), dict) and r.get("status_code") in ("ai_error", "guardian_unavailable"):
            r["error_text"] = deepseek_error_text(sp["error"])
        if isinstance(sp, dict) and sp.get("reason"):
            r["guardian_reason"] = str(sp.get("reason"))
        return r

    def _after_mutation(self) -> None:
        try:
            self._balance_snapshot(trigger=True)
        except Exception:  # noqa: BLE001
            pass

    def _run_or_quote(self, fn: Callable[[], Any], retry_fn: Callable[[], Any], *, kind: str, title: str, summary: str = "") -> dict[str, Any]:
        try:
            res = fn()
        except APIError as exc:
            if exc.code != "quote_required":
                raise
            return self._issue_challenge(kind=kind, title=title, summary=summary, exec_fn=retry_fn)
        r = self._result_payload(res)
        self._after_mutation()
        return {"ok": True, "needs_quote": False, "result": r}

    def _issue_challenge(self, *, kind: str, title: str, summary: str, exec_fn: Callable[[], Any], extra: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            st = self.backend.call("status")
            cfg = st.config
        except Exception:  # noqa: BLE001
            cfg = {"confirmation": {"max_attempts": 5, "quote_min_chars": 30, "quote_max_chars": 180}}
        quote = quote_from_config(cfg)
        conf = cfg.get("confirmation", {})
        max_attempts = int(conf.get("max_attempts", 5))
        cid = secrets.token_hex(8)
        with self._lock:
            self._challenges[cid] = {
                "kind": kind, "title": title, "summary": summary, "exec_fn": exec_fn,
                "quote": quote, "attempts_left": max_attempts, "max_attempts": max_attempts,
                "created": time.time(), "extra": extra or {},
            }
        return {
            "ok": True, "needs_quote": True,
            "challenge": {
                "id": cid, "kind": kind, "title": title, "summary": summary,
                "quote": quote, "attempts_left": max_attempts, "max_attempts": max_attempts,
                "attempt": 1, **(extra or {}),
            },
        }

    @_api
    def quote_submit(self, challenge_id: str, typed: str) -> dict[str, Any]:
        with self._lock:
            ch = self._challenges.get(str(challenge_id))
        if ch is None:
            return {"ok": False, "error": {"code": "challenge_expired", "user": "Подтверждение устарело. Откройте его заново."}}
        if quote_matches(ch["quote"]["text"], typed or ""):
            with self._lock:
                self._challenges.pop(str(challenge_id), None)
            try:
                res = ch["exec_fn"]()
            except APIError as exc:
                return {"ok": False, "error": {"code": exc.code, "message": exc.message, "user": render_api_error(exc)}}
            r = self._result_payload(res)
            self._after_mutation()
            return {"ok": True, "matched": True, "result": r, "kind": ch["kind"]}
        with self._lock:
            ch["attempts_left"] = int(ch["attempts_left"]) - 1
            left = ch["attempts_left"]
            if left <= 0:
                self._challenges.pop(str(challenge_id), None)
        if left <= 0:
            return {"ok": True, "matched": False, "exhausted": True, "attempts_left": 0, "error": {"code": "attempts_exhausted", "user": "Попытки исчерпаны. Действие отменено."}}
        return {"ok": True, "matched": False, "exhausted": False, "attempts_left": left, "attempt": ch["max_attempts"] - left + 1, "error": {"code": "quote_mismatch", "user": f"Цитата не совпала. Осталось {left} {_attempt_word(left)}."}}

    @_api
    def quote_cancel(self, challenge_id: str) -> dict[str, Any]:
        with self._lock:
            self._challenges.pop(str(challenge_id), None)
        return {"ok": True}

    @_api
    def set_mode(self, mode: str) -> dict[str, Any]:
        target = str(mode or "")
        summary = "Возврат в мягкий режим" if target == "demo" else "Переход в строгий режим"
        res = self.backend.call("set_mode", target, summary)
        r = self._result_payload(res)
        self._after_mutation()
        return {"ok": True, "result": r}

    @_api
    def control_on(self) -> dict[str, Any]:
        res = self.backend.call("control_on", "Включение контроля")
        r = self._result_payload(res)
        self._after_mutation()
        return {"ok": True, "result": r}

    @_api
    def control_off(self) -> dict[str, Any]:
        res = self.backend.call("control_off", "Выключение контроля")
        r = self._result_payload(res)
        self._after_mutation()
        return {"ok": True, "result": r}

    @_api
    def cancel_pending(self) -> dict[str, Any]:
        res = self.backend.call("cancel_pending")
        r = self._result_payload(res)
        self._after_mutation()
        return {"ok": True, "result": r}

    @_api
    def confirm_pending_request(self, pending_id: str | None = None) -> dict[str, Any]:
        pv = self.backend.call("pending")
        if not pv.pending:
            raise APIError("no_pending")
        if not pv.can_confirm:
            rem = float(pv.remaining_seconds)
            raise APIError("cooldown_active", details={"not_before_ts": pv.pending.get("not_before_ts", 0), "remaining_seconds": rem})
        pid = pending_id or str(pv.pending.get("id") or "")
        summary = str(pv.pending.get("summary") or "")
        title = "Подтверждение отложенного изменения"

        def exec_fn() -> Any:
            return self.backend.call("confirm_pending", pending_id=pid or None)

        return self._issue_challenge(kind="pending_confirm", title=title, summary=summary, exec_fn=exec_fn, extra={"pending_id": pid})

    # ----------------------------------------------------------- ops / config
    @_api
    def preview_ops(self, ops: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        st = self.backend.call("status")
        st_dict = _dto(st)
        plan = validate_ops(st_dict["config"], st_dict["policy"], {"mode": st_dict["mode"], "enabled": st_dict["enabled"]}, ops or [], float(st_dict["now_ts"]))
        labels = {c.get("id"): c.get("name") for c in policy_categories(st_dict["policy"])}
        return {
            "ok": True,
            "valid": bool(plan.valid),
            "issues": [issue_text(i.to_dict()) for i in plan.issues],
            "effects": [e.to_dict() for e in plan.effects],
            "effect_lines": [effect_text(e.to_dict(), labels) for e in plan.effects],
            "requires_cooling": bool(plan.requires_cooling),
            "has_relaxation": bool(plan.has_relaxation),
            "has_changes": bool(plan.has_changes),
            "cooldown_hours": float(plan.cooldown_hours),
            "mode": st_dict["mode"],
            "enabled": st_dict["enabled"],
        }

    @_api
    def apply_ops(self, ops: list[dict[str, Any]] | None = None, summary: str = "") -> dict[str, Any]:
        ops_list = list(ops or [])
        return self._run_or_quote(
            lambda: self.backend.call("apply_ops", ops_list, summary=summary or None, confirmed=False),
            lambda: self.backend.call("apply_ops", ops_list, summary=summary or None, confirmed=True),
            kind="apply_ops",
            title=summary or "Подтверждение изменения",
            summary=summary or "",
        )

    def _config_with_changes(self, changes: dict[str, Any] | None) -> tuple[dict[str, Any], list[str]]:
        st = self.backend.call("status")
        cfg = copy.deepcopy(_dto(st)["config"])
        errors: list[str] = []
        for key, raw in (changes or {}).items():
            if key not in CONFIG_SCHEMA or not CONFIG_SCHEMA[key].get("editable"):
                errors.append(f"{key}: параметр нельзя изменить")
                continue
            try:
                sec, leaf = key.split(".", 1)
                cfg.setdefault(sec, {})[leaf] = normalize_config_value(key, raw)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{CONFIG_LABELS.get(key, key)}: {exc}")
        return cfg, errors

    @_api
    def preview_config_changes(self, changes: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg, errors = self._config_with_changes(changes)
        if errors:
            return {"ok": True, "valid": False, "issues": errors, "effect_lines": [], "has_changes": False, "requires_cooling": False, "cooldown_hours": 0}
        text = dump_toml(cfg)
        pv = _dto(self.backend.call("preview_config", text))
        st = _dto(self.backend.call("status"))
        labels = {c.get("id"): c.get("name") for c in policy_categories(st["policy"])}
        return {
            "ok": True,
            "valid": bool(pv.get("valid")),
            "issues": [config_issue_text(i) for i in (pv.get("issues") or [])],
            "effects": pv.get("effects") or [],
            "effect_lines": [effect_text(e, labels) for e in (pv.get("effects") or [])],
            "requires_cooling": bool(pv.get("requires_cooling")),
            "has_changes": bool(pv.get("has_changes")),
            "cooldown_hours": float(pv.get("cooldown_hours") or 0.0),
            "mode": str(pv.get("details", {}).get("mode") or "") or None,
        }

    @_api
    def apply_config_changes(self, changes: dict[str, Any] | None = None, summary: str = "") -> dict[str, Any]:
        cfg, errors = self._config_with_changes(changes)
        if errors:
            return {"ok": False, "error": {"code": "config_invalid", "user": "; ".join(errors)}}
        text = dump_toml(cfg)
        prev = _dto(self.backend.call("preview_config", text))
        if not prev.get("valid"):
            issues = [config_issue_text(i) for i in (prev.get("issues") or [])]
            return {"ok": False, "error": {"code": "config_invalid", "user": "; ".join(issues) or "Некорректная конфигурация."}}
        if not prev.get("has_changes"):
            return {"ok": True, "needs_quote": False, "result": {"outcome": "noop", "summary": "Изменений нет", "effect_lines": []}}
        return self._run_or_quote(
            lambda: self.backend.call("apply_config", text, confirmed=False, summary=summary or "Изменение конфигурации"),
            lambda: self.backend.call("apply_config", text, confirmed=True, summary=summary or "Изменение конфигурации"),
            kind="apply_config",
            title=summary or "Изменение конфигурации",
            summary=summary or "",
        )

    # ------------------------------------------------------------ api key
    @_api
    def check_key(self) -> dict[str, Any]:
        try:
            res = _dto(self.backend.call("check_api_key", timeout=25.0))
            bal = res.get("balance")
            with self._lock:
                self._balance_cache.update({"ts": time.time(), "balance": bal, "available": bool(res.get("available", True)), "error": None})
            return {"ok": True, "balance": bal, "balance_text": format_balance(bal) or "—", "available": bool(res.get("available", True)), "zero": balance_is_zero(bal)}
        except APIError as exc:
            with self._lock:
                self._balance_cache.update({"ts": time.time(), "balance": None, "available": None, "error": render_api_error(exc)})
            return {"ok": False, "error": {"code": exc.code, "message": exc.message, "user": render_api_error(exc)}}

    @_api
    def set_api_key(self, api_key: str) -> dict[str, Any]:
        key = (api_key or "").strip()
        if not key:
            return {"ok": False, "error": {"code": "empty_key", "user": "Введите новый API-ключ DeepSeek."}}
        try:
            res = _dto(self.backend.call("set_api_key", key, timeout=40.0))
        except APIError as exc:
            return {"ok": False, "error": {"code": exc.code, "message": exc.message, "user": render_api_error(exc)}}
        bal = res.get("balance")
        with self._lock:
            self._balance_cache.update({"ts": time.time(), "balance": bal, "available": bool(res.get("available", True)), "error": None})
        return {"ok": True, "balance": bal, "balance_text": format_balance(bal) or "—", "available": bool(res.get("available", True))}

    def _masked_key(self) -> str | None:
        try:
            from ..core.store import StateStore

            st = StateStore(self.data_dir)
            if not st.is_configured():
                return None
            key = st.get_api_key()
            if not key:
                return None
            if len(key) <= 8:
                return key[:2] + "••••"
            return key[:3] + "•" * 16 + key[-4:]
        except Exception:  # noqa: BLE001
            return None

    # --------------------------------------------------------------- chat
    def _local_reply(self, text: str) -> dict[str, Any] | None:
        t = text.strip()
        low = t.lower()
        if low not in ("/pending", "/confirm", "/cancel", "/mode", "/exit"):
            return None
        if low == "/pending":
            pv = self.backend.call("pending")
            p = _dto(pv)
            if not p.get("pending"):
                return {"ok": True, "local": True, "reply": "Сейчас нет отложенных изменений.", "result": {"reply": "Сейчас нет отложенных изменений.", "used_ai": False, "effects": [], "ops": []}}
            p["pending"] = self._enrich_pending(p["pending"], float(p.get("now_ts") or time.time()), {"categories": [], "allowances": {}})
            p["effect_lines"] = self._enrich_pending(p["pending"], float(p.get("now_ts") or time.time()), {"categories": [], "allowances": {}}).get("effect_lines", [])
            return {"ok": True, "local": True, "pending": p, "reply": f"Отложенное изменение: {p['pending']['summary']}", "result": {"reply": f"Отложенное изменение: {p['pending']['summary']}", "used_ai": False, "effects": p["pending"].get("effects") or [], "ops": [], "pending": p.get("pending")}}
        if low == "/mode":
            st = _dto(self.backend.call("status"))
            mode = "мягкий" if st.get("mode") == "demo" else "строгий"
            state = "включён" if st.get("enabled") else "выключен"
            reply = f"Режим: {mode}, контроль {state}. Охлаждение: {int((st.get('cooldowns') or {}).get('hours', 0))} ч."
            return {"ok": True, "local": True, "reply": reply, "result": {"reply": reply, "used_ai": False, "effects": [], "ops": []}}
        if low == "/cancel":
            pv = self.backend.call("pending")
            if not pv.pending:
                reply = "Сейчас нет отложенных изменений."
                return {"ok": True, "local": True, "reply": reply, "result": {"reply": reply, "used_ai": False, "effects": [], "ops": []}}
            res = self.backend.call("cancel_pending")
            r = self._result_payload(res)
            reply = "Отложенное изменение отменено. Правила остались прежними."
            return {"ok": True, "local": True, "reply": reply, "result": {**r, "reply": reply, "used_ai": False}}
        if low == "/confirm":
            pv = self.backend.call("pending")
            if not pv.pending:
                reply = "Сейчас нет отложенных изменений."
                return {"ok": True, "local": True, "reply": reply, "result": {"reply": reply, "used_ai": False, "effects": [], "ops": []}}
            if not pv.can_confirm:
                reply = f"Пауза ещё не закончилась. Осталось {format_remaining(float(pv.remaining_seconds))}."
                return {"ok": True, "local": True, "reply": reply, "result": {"reply": reply, "used_ai": False, "effects": [], "ops": []}}
            return self.confirm_pending_request(str(pv.pending.get("id") or ""))
        if low == "/exit":
            reply = "Команда /exit доступна только в консольном чате. Закройте окно, чтобы свернуть интерфейс в трей."
            return {"ok": True, "local": True, "reply": reply, "result": {"reply": reply, "used_ai": False, "effects": [], "ops": []}}
        return None

    @_api
    def chat_send(self, text: str, history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        msg = (text or "").strip()
        if not msg:
            return {"ok": False, "error": {"code": "empty", "user": "Введите сообщение."}}
        local = self._local_reply(msg)
        if local is not None:
            return local
        hist = []
        for h in (history or [])[-MAX_CHAT_HISTORY:]:
            if isinstance(h, dict) and h.get("role") in ("user", "assistant") and isinstance(h.get("content"), str):
                hist.append({"role": h["role"], "content": h["content"]})
        try:
            res = self.backend.call("chat", msg, hist, timeout=240.0)
        except APIError as exc:
            return {"ok": False, "error": {"code": exc.code, "message": exc.message, "user": render_api_error(exc)}}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": {"code": "internal_error", "message": str(exc), "user": f"Не удалось получить ответ Стража: {exc}"}}
        r = self._result_payload(res)
        r["reply"] = str(r.get("reply") or "")
        self._after_mutation()
        return {"ok": True, "local": False, "result": r, "reply": r["reply"]}

    # ----------------------------------------------------- diagnostics/about
    @_api
    def get_diagnostics(self, force: bool = False) -> dict[str, Any]:
        now = time.time()
        cached = self._diag_cache.get("data")
        if cached is not None and not force and now - float(self._diag_cache.get("ts") or 0) < 12.0:
            return {"ok": True, **cached}
        info = self._platform_info()
        agent_alive = self.backend.agent_alive()
        checks: list[dict[str, Any]] = []
        st_dict: dict[str, Any] | None = None
        try:
            st_dict = _dto(self.backend.call("status"))
        except Exception:  # noqa: BLE001
            checks.append({"key": "state", "title": "Состояние Strictor", "sub": "не удалось прочитать данные", "status": "error", "icon": "gpp_bad"})
        if st_dict is not None:
            if info.get("installed"):
                if info.get("autostart"):
                    checks.append({"key": "autostart", "title": "Автозапуск при входе", "sub": "включён", "status": "ok", "icon": "rocket_launch"})
                else:
                    checks.append({"key": "autostart", "title": "Автозапуск при входе", "sub": "выключен — запуск вручную из меню «Пуск»", "status": "warn", "icon": "rocket_launch"})
            mon = st_dict.get("monitor")
            if agent_alive:
                checks.append({"key": "monitoring", "title": "Мониторинг", "sub": _monitor_state_text(mon) if mon else "запуск…", "status": "ok", "icon": "sensors"})
            else:
                checks.append({"key": "monitoring", "title": "Мониторинг", "sub": "не запущен", "status": "warn", "icon": "sensors"})
            if st_dict.get("enabled", True):
                overlay_ok = agent_alive
                checks.append({"key": "overlay", "title": "Оверлей", "sub": "готов" if overlay_ok else "будет доступен после запуска", "status": "ok" if overlay_ok else "warn", "icon": "layers"})
            else:
                checks.append({"key": "overlay", "title": "Оверлей", "sub": "контроль выключен — оверлей не показывается", "status": "ok", "icon": "layers"})
            b = self._balance_snapshot(trigger=bool(force))
            if b.get("error"):
                checks.append({"key": "api", "title": "API-ключ DeepSeek", "sub": b["error"], "status": "warn", "icon": "key"})
                checks.append({"key": "balance", "title": "Баланс API", "sub": "нет данных, пока ключ не проверен", "status": "unknown", "icon": "account_balance_wallet"})
            elif b.get("text"):
                checks.append({"key": "api", "title": "API-ключ DeepSeek", "sub": "действителен · проверен " + time.strftime("%H:%M", time.localtime(b.get("checked_ts") or now)), "status": "ok", "icon": "key"})
                avail = b.get("available")
                checks.append({"key": "balance", "title": "Баланс API", "sub": f"{b['text']} · " + ("доступен" if avail else "недостаточно средств"), "status": "ok" if avail else "warn", "icon": "account_balance_wallet"})
            else:
                checks.append({"key": "api", "title": "API-ключ DeepSeek", "sub": "проверка ключа и баланса…", "status": "unknown", "icon": "key"})
                checks.append({"key": "balance", "title": "Баланс API", "sub": "ожидание ответа DeepSeek", "status": "unknown", "icon": "account_balance_wallet"})
        ok_count = sum(1 for c in checks if c["status"] == "ok")
        warn_count = sum(1 for c in checks if c["status"] == "warn")
        err_count = sum(1 for c in checks if c["status"] == "error")
        total = len(checks)
        if err_count:
            summary = {"label": "Обнаружены ошибки", "tone": "red", "ok": ok_count, "total": total}
        elif warn_count:
            summary = {"label": "Есть замечания", "tone": "amber", "ok": ok_count, "total": total}
        else:
            summary = {"label": "Все системы в норме", "tone": "lime", "ok": ok_count, "total": total}
        env = [
            ("Версия", __version__),
            ("Windows", info["os_short"]),
            ("Автозапуск", "включён" if info.get("autostart") else "выключен"),
        ]
        data = {"checks": checks, "summary": summary, "env": env, "checked_ts": now, "agent_alive": agent_alive, "mode": st_dict.get("mode") if st_dict else None, "enabled": st_dict.get("enabled") if st_dict else None}
        self._diag_cache = {"ts": now, "data": data}
        return {"ok": True, **data}

    @_api
    def get_about(self) -> dict[str, Any]:
        info = self._platform_info()
        return {
            "ok": True,
            "version": __version__,
            "data_dir": info["data_dir"],
            "platform": info["os_short"],
            "python": info["python"],
            "license": "MIT",
            "channel": "GitHub Releases",
            "installed": bool(info.get("installed")),
            "install_dir": (info.get("install_dir") or "") if info.get("installed") else "",
            "autostart": bool(info.get("autostart")),
            "whats_new": [
                "Установка как обычного приложения Windows: меню «Пуск», автозапуск, удаление",
                "Единый интерфейс с мобильным приложением: те же разделы и сценарии",
                "Чат со Стражем: правила словами, diff и локальные команды",
                "Охлаждение и подтверждение цитатой",
                "Статистика, события и диагностика Windows",
            ],
        }

    # ------------------------------------------------------ install/uninstall
    @_api
    def install_app(self, autostart: bool = True) -> dict[str, Any]:
        from .installer import install_from_running_exe

        try:
            res = install_from_running_exe(autostart=bool(autostart))
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": {"code": "install_failed", "user": str(exc) or "Не удалось установить Strictor."}}
        self._platform_cache = None
        return {"ok": True, **res}

    def _quit_window(self) -> None:
        self.quitting = True
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:  # noqa: BLE001
                pass

    @_api
    def install_launch(self) -> dict[str, Any]:
        from .installer import launch_installed

        if not launch_installed():
            return {"ok": False, "error": {"code": "launch_failed", "user": "Не удалось запустить установленный Strictor."}}
        threading.Timer(0.25, self._quit_window).start()
        return {"ok": True}

    @_api
    def uninstall_app(self, purge: bool = False) -> dict[str, Any]:
        from .installer import spawn_uninstall_worker

        if not spawn_uninstall_worker(bool(purge), self.data_dir):
            return {"ok": False, "error": {"code": "not_installed", "user": "Удаление доступно только в установленной версии Strictor."}}
        threading.Timer(0.25, self._quit_window).start()
        return {"ok": True}

    def _updates_repo(self) -> str:
        st = self.backend.call("status")
        return str(((_dto(st).get("config") or {}).get("updates") or {}).get("repo") or "")

    @_api
    def check_updates(self) -> dict[str, Any]:
        try:
            from ..updater import fetch_latest_release, is_newer, release_version

            repo = self._updates_repo()
            rel = fetch_latest_release(repo, timeout=12.0)
            tag = release_version(rel)
            newer = bool(tag) and is_newer(tag, __version__)
            return {
                "ok": True, "latest": tag, "newer": newer, "url": rel.get("html_url") or "",
                "body": str(rel.get("body") or "")[:1200], "published": rel.get("published_at") or "",
                "repo": repo, "can_install": bool(getattr(sys, "frozen", False)),
            }
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": {"code": "update_failed", "user": f"Не удалось проверить обновления: {exc}"}}

    @_api
    def install_update(self) -> dict[str, Any]:
        """Download the latest GitHub release, verify it and hand over to the update worker."""
        if not getattr(sys, "frozen", False):
            return {"ok": False, "error": {"code": "update_unavailable", "user": "Автоматическое обновление доступно в собранной версии Strictor Desktop."}}
        staged: str | None = None
        try:
            from ..updater import UpdateError, download_release_exe, fetch_latest_release, is_newer, release_version

            repo = self._updates_repo()
            rel = fetch_latest_release(repo, timeout=20.0)
            latest = release_version(rel)
            if not latest:
                raise UpdateError("В ответе GitHub нет версии релиза.")
            if not is_newer(latest, __version__):
                return {"ok": True, "up_to_date": True, "latest": latest, "version": latest, "repo": repo}
            downloaded = download_release_exe(repo, rel, timeout=180.0)
            staged = str(downloaded.get("exe_path") or "")
            from .installer import spawn_update_worker

            worker_pid = spawn_update_worker(Path(staged), self.data_dir, wait_pid=os.getpid())
            log.info("Update %s staged at %s; worker pid %s", latest, staged, worker_pid)
            # Give the UI a moment to show the success toast, then close so the worker can replace the exe.
            threading.Timer(0.9, self._quit_window).start()
            return {
                "ok": True, "installed": True, "restarting": True, "latest": latest,
                "version": downloaded.get("version") or latest, "size": downloaded.get("size") or 0,
                "sha256": downloaded.get("sha256") or "", "signature_verified": bool(downloaded.get("signature_verified")),
                "worker_pid": worker_pid, "repo": repo,
            }
        except Exception as exc:  # noqa: BLE001
            if staged:
                try:
                    from .installer import cleanup_update_temp_dirs
                    cleanup_update_temp_dirs()
                except Exception:  # noqa: BLE001
                    pass
            msg = str(exc)
            if exc.__class__.__name__ == "UpdateError":
                user = f"Не удалось установить обновление: {msg}"
            else:
                log.exception("install_update failed")
                user = f"Не удалось установить обновление: {msg}"
            return {"ok": False, "error": {"code": "update_failed", "user": user}}

    # ---------------------------------------------------------- small utils
    @_api
    def open_data_dir(self) -> dict[str, Any]:
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                os.startfile(str(self.data_dir))  # type: ignore[attr-defined]
            else:
                webbrowser.open(self.data_dir.as_uri())
            return {"ok": True}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": {"code": "open_failed", "user": str(exc)}}

    @_api
    def open_url(self, url: str) -> dict[str, Any]:
        u = str(url or "")
        if not re.match(r"^https?://", u):
            return {"ok": False, "error": {"code": "bad_url", "user": "Некорректная ссылка."}}
        webbrowser.open(u)
        return {"ok": True}

    @_api
    def get_masked_key(self) -> dict[str, Any]:
        return {"ok": True, "masked": self._masked_key()}

    @_api
    def get_config_data(self) -> dict[str, Any]:
        st = _dto(self.backend.call("status"))
        cfg = st.get("config") or {}
        fields = []
        for key, spec in CONFIG_SCHEMA.items():
            if key == "monitor.trusted_processes":
                continue
            fields.append({
                "key": key,
                "section": key.split(".", 1)[0],
                "label": CONFIG_LABELS.get(key, key),
                "value": get_cfg(cfg, key),
                "display": format_config_value(key, get_cfg(cfg, key)),
                "type": spec.get("type"),
                "min": spec.get("min"),
                "max": spec.get("max"),
                "editable": bool(spec.get("editable")),
                "direction": spec.get("direction"),
            })
        try:
            raw = self.backend.call("get_config_text").text
        except Exception:  # noqa: BLE001
            raw = ""
        return {"ok": True, "fields": fields, "raw": raw, "version": __version__}

    @_api
    def get_events(self, limit: int = 80) -> dict[str, Any]:
        st = _dto(self.backend.call("status"))
        ev = self._db_rows("SELECT * FROM events ORDER BY ts DESC LIMIT ?", (int(limit),))
        return {"ok": True, "events": self._annotate_events(ev, st.get("policy") or {}), "now_ts": st.get("now_ts") or time.time()}


def pending_summary_from(pending: dict[str, Any], policy: dict[str, Any]) -> str:
    effects = pending.get("effects") if isinstance(pending.get("effects"), list) else []
    labels = {c.get("id"): c.get("name") for c in policy_categories(policy)}
    return summary_from_effects(effects, labels) or "Отложенное изменение"


def _attempt_word(n: int) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return "попытка"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return "попытки"
    return "попыток"


def _monitor_state_text(mon: dict[str, Any]) -> str:
    state = str(mon.get("state") or "")
    return {
        "monitoring": "работает",
        "grace": "ожидание повторной проверки",
        "disabled": "контроль выключен",
        "starting": "запуск…",
        "idle": "ожидание",
        "own_ui": "ожидание",
        "skipped_threshold": "работает",
        "error": "ошибка мониторинга",
    }.get(state, "работает")
