"""Core application service: the single owner of state mutations and queries.

Used in-process by the daemon/agent (the only writer after setup) and, for
read-only fallbacks, by the CLI when the daemon is not running.  Methods return
typed DTOs from the shared contract; errors are `APIError(code, details)`.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .. import __version__
from ..contract import (
    AckResult,
    APIError,
    ChangeResult,
    ChatResultView,
    ConfigPreview,
    ConfigTextView,
    KeyCheckResult,
    MonitorStatus,
    PendingView,
    RulesView,
    StatsView,
    StatusView,
)
from .config import (
    CONFIG_SCHEMA,
    ConfigError,
    get_cfg,
    parse_toml,
    validate_config,
)
from .categories import leisure_categories
from .deepseek import DeepSeekClient, DeepSeekError
from .errors import PolicyError
from .models import State
from .policy import (
    apply_plan,
    attach_pending,
    cancel_pending_data,
    confirm_pending_data,
    make_pending,
    quota_snapshot,
    validate_ops,
)
from .rules_ai import RuleService
from .store import StateStore
from .timeutil import day_start_ts
from .usage import UsageStore

log = logging.getLogger("strictor.core.service")

_STATS_EVENT_KINDS = (
    "blocked", "offline_block", "policy_applied", "policy_pending", "pending_confirmed", "policy_applied_demo",
)


def default_client_factory(api_key: str, config: dict[str, Any], usage: Any) -> DeepSeekClient:
    api = config["api"]
    return DeepSeekClient(
        api_key, base_url=api["base_url"], model=api["model"], usage=usage,
        timeout=float(api["timeout_seconds"]), max_retries=int(api["max_retries"]),
    )


def _pending_effects(pending: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Return structured effects; legacy pending files may store a text string (ignored)."""
    if not pending:
        return []
    eff = pending.get("effects")
    return copy.deepcopy(eff) if isinstance(eff, list) else []


def _confirmation_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    c = cfg.get("confirmation", {})
    return {
        "max_attempts": int(c.get("max_attempts", 5)),
        "quote_min_chars": int(c.get("quote_min_chars", 30)),
        "quote_max_chars": int(c.get("quote_max_chars", 180)),
    }


class CoreService:
    def __init__(
        self,
        data_dir: str | os.PathLike[str],
        *,
        client_factory: Callable[[str, dict[str, Any], Any], Any] | None = None,
        clock: Callable[[], float] = time.time,
        monitor_status: Callable[[], dict[str, Any] | None] | None = None,
        runtime_callback: Callable[[], None] | None = None,
    ):
        self.data_dir = Path(data_dir)
        self.clock = clock
        self._monitor_status = monitor_status
        self._runtime_callback = runtime_callback
        self._op_lock = threading.RLock()
        self.store = StateStore(self.data_dir)
        if not self.store.load():
            raise APIError("not_configured")
        self.usage = UsageStore(self.data_dir / "history.db")
        st = self.store.get_state()
        self.client = (client_factory or default_client_factory)(self.store.get_api_key(), st.config, self.usage)
        self.rules = RuleService(self.store, self.usage, self.client, clock=clock)

    # ------------------------------------------------------------- lifecycle
    def set_runtime_callback(self, callback: Callable[[], None] | None) -> None:
        self._runtime_callback = callback

    def set_monitor_status(self, provider: Callable[[], dict[str, Any] | None] | None) -> None:
        self._monitor_status = provider

    def close(self) -> None:
        try:
            self.usage.close()
        except Exception:  # noqa: BLE001
            pass

    def _notify_runtime(self) -> None:
        if self._runtime_callback is not None:
            try:
                self._runtime_callback()
            except Exception:  # noqa: BLE001
                log.exception("runtime callback failed")

    # --------------------------------------------------------------- queries
    def status(self) -> StatusView:
        st = self.store.refresh_if_changed()
        now = float(self.clock())
        quotas = quota_snapshot(st.config, st.policy, self.usage, now)
        mon: MonitorStatus | None = None
        if self._monitor_status is not None:
            raw = self._monitor_status()
            if raw:
                mon = MonitorStatus.from_dict(raw)
        return StatusView(
            version=__version__,
            mode=str(st.runtime.get("mode", "demo")),
            enabled=bool(st.runtime.get("enabled", True)),
            pending=copy.deepcopy(st.pending),
            policy=copy.deepcopy(st.policy),
            cooldowns=copy.deepcopy(st.config["cooldowns"]),
            quotas=quotas,
            monitor=mon,
            now_ts=now,
            confirmation=_confirmation_settings(st.config),
            grace_seconds=int(st.config.get("fail_closed", {}).get("grace_seconds", 300)),
            config=copy.deepcopy(st.config),
        )

    def rules_view(self) -> RulesView:
        st = self.store.refresh_if_changed()
        return RulesView(
            mode=str(st.runtime.get("mode", "demo")),
            enabled=bool(st.runtime.get("enabled", True)),
            policy=copy.deepcopy(st.policy),
            cooldowns=copy.deepcopy(st.config["cooldowns"]),
            pending=copy.deepcopy(st.pending),
            now_ts=float(self.clock()),
            confirmation=_confirmation_settings(st.config),
        )

    def pending_view(self) -> PendingView:
        st = self.store.refresh_if_changed()
        now = float(self.clock())
        pending = copy.deepcopy(st.pending)
        not_before = float(pending["not_before_ts"]) if pending else 0.0
        remaining = max(0.0, not_before - now) if pending else 0.0
        return PendingView(
            pending=pending,
            now_ts=now,
            can_confirm=bool(pending is not None and now >= not_before),
            remaining_seconds=remaining,
            confirmation=_confirmation_settings(st.config),
        )

    def stats(self, period: str = "today") -> StatsView:
        if period not in ("today", "7d", "all"):
            raise APIError("invalid_period", details={"period": period})
        st = self.store.refresh_if_changed()
        now = float(self.clock())
        if period == "7d":
            start = now - 7 * 86400.0
        elif period == "all":
            start = 0.0
        else:
            start = day_start_ts(now)
        leisure = leisure_categories(st.policy)
        categories = {
            str(c.get("id")): self.usage.seconds_between((str(c.get("id")),), start, now + 1.0) for c in leisure
        }
        labels = {str(c.get("id")): str(c.get("name") or c.get("id")) for c in leisure}
        blocks = self.usage.count_events("blocked", start)
        offline_blocks = self.usage.count_events("offline_block", start)
        api = self.usage.api_summary(start)
        events = self.usage.recent_events(6, kinds=_STATS_EVENT_KINDS)
        return StatsView(
            period=period, start_ts=start, now_ts=now, categories=categories,
            blocks=blocks, offline_blocks=offline_blocks, api=api, events=events,
            category_labels=labels,
        )

    def get_config_text(self) -> ConfigTextView:
        self.store.refresh_if_changed()
        return ConfigTextView(text=self.store.read_config_text())

    # ------------------------------------------------------------- mutations
    def chat(self, text: str, history: list[dict[str, Any]] | None = None) -> ChatResultView:
        with self._op_lock:
            self.store.refresh_if_changed()
            res = self.rules.handle_message(text, history or [])
            self._notify_runtime()
        return ChatResultView.from_dict(res.to_dict())

    def confirm_pending(self, pending_id: str | None = None) -> ChangeResult:
        with self._op_lock:
            st = self.store.refresh_if_changed()
            if st.pending is None:
                raise APIError("no_pending")
            if pending_id and str(st.pending.get("id")) != str(pending_id):
                raise APIError("pending_mismatch", details={"expected": st.pending.get("id"), "actual": pending_id})
            now = float(self.clock())
            try:
                new_state, pending, plan = confirm_pending_data(st, now)
            except PolicyError as exc:
                raise APIError(exc.code, details=exc.params) from exc
            self.store.set_state(new_state)
            self.usage.log_event(
                "pending_confirmed", reason=pending.get("summary", ""),
                details=json.dumps(_pending_effects(pending), ensure_ascii=False), ts=now,
            )
            self._notify_runtime()
            return ChangeResult(
                action="confirm",
                outcome="applied" if (plan is not None and plan.has_changes) else "noop",
                summary=str(pending.get("summary") or ""),
                effects=_pending_effects(pending),
                pending=None,
                runtime=copy.deepcopy(new_state.runtime),
                details={"mode_before": st.runtime.get("mode"), "enabled_before": st.runtime.get("enabled", True)},
            )

    def cancel_pending(self) -> ChangeResult:
        with self._op_lock:
            st = self.store.refresh_if_changed()
            new = cancel_pending_data(st, float(self.clock()))
            if new is None:
                raise APIError("no_pending")
            self.store.set_state(new)
            self._notify_runtime()
            pending = st.pending or {}
            return ChangeResult(
                action="cancel", outcome="cancelled",
                summary=str(pending.get("summary") or ""),
                effects=_pending_effects(pending),
                pending=None, runtime=copy.deepcopy(new.runtime),
            )

    def _pending_exists_error(self, pending: dict[str, Any]) -> APIError:
        return APIError("pending_exists", details={"pending": copy.deepcopy(pending)})

    def control_off(self, summary: str | None = None) -> ChangeResult:
        summary = summary or ""
        with self._op_lock:
            st = self.store.refresh_if_changed()
            if not st.runtime.get("enabled", True):
                raise APIError("already_off")
            now = float(self.clock())
            if st.runtime["mode"] == "demo":
                new = st.copy()
                new.runtime["enabled"] = False
                self.store.set_state(new)
                self.usage.log_event("control_off", details="demo", ts=now)
                self._notify_runtime()
                return ChangeResult(
                    action="control_off", outcome="applied", summary=summary,
                    effects=[], pending=None, runtime=copy.deepcopy(new.runtime),
                    details={"mode": "demo"},
                )
            if st.pending is not None:
                raise self._pending_exists_error(st.pending)
            plan = validate_ops(st.config, st.policy, st.runtime, [{"op": "control_off"}], now)
            if not plan.valid:
                raise APIError("validation_failed", details={"issues": [i.to_dict() for i in plan.issues]})
            pending = make_pending(
                plan, now, user_request="strictor off", source="cli",
                summary=summary,
            )
            new = attach_pending(st, pending, now, pending["summary"], "cli")
            self.store.set_state(new)
            self._notify_runtime()
            return ChangeResult(
                action="control_off", outcome="pending", summary=pending["summary"],
                effects=_pending_effects(pending),
                pending=copy.deepcopy(pending), runtime=copy.deepcopy(st.runtime),
            )

    def control_on(self, summary: str | None = None) -> ChangeResult:
        with self._op_lock:
            st = self.store.refresh_if_changed()
            if st.runtime.get("enabled", True):
                raise APIError("already_on")
            new = st.copy()
            new.runtime["enabled"] = True
            new.runtime["mode"] = "demo"
            self.store.set_state(new)
            self.usage.log_event("control_on", details="demo", ts=float(self.clock()))
            self._notify_runtime()
            return ChangeResult(
                action="control_on", outcome="applied", summary=summary or "",
                effects=[], pending=copy.deepcopy(new.pending), runtime=copy.deepcopy(new.runtime),
            )

    def set_mode(self, mode: str, summary: str | None = None) -> ChangeResult:
        summary = summary or ""
        if mode not in ("strict", "demo"):
            raise APIError("invalid_mode", details={"mode": mode})
        with self._op_lock:
            st = self.store.refresh_if_changed()
            now = float(self.clock())
            if mode == "strict":
                if st.runtime["mode"] == "strict" and st.runtime.get("enabled", True):
                    raise APIError("already_strict")
                new = st.copy()
                new.runtime["mode"] = "strict"
                new.runtime["enabled"] = True
                self.store.set_state(new)
                self.usage.log_event("mode_changed", details="strict", ts=now)
                self._notify_runtime()
                return ChangeResult(
                    action="mode", outcome="applied", summary=summary,
                    effects=[], pending=copy.deepcopy(new.pending), runtime=copy.deepcopy(new.runtime),
                    details={"target": "strict"},
                )
            if st.runtime["mode"] == "demo":
                raise APIError("already_demo")
            if st.pending is not None:
                raise self._pending_exists_error(st.pending)
            plan = validate_ops(st.config, st.policy, st.runtime, [{"op": "set_mode", "mode": "demo"}], now)
            if not plan.valid:
                raise APIError("validation_failed", details={"issues": [i.to_dict() for i in plan.issues]})
            pending = make_pending(
                plan, now, user_request="strictor mode demo", source="cli", summary=summary,
            )
            new = attach_pending(st, pending, now, pending["summary"], "cli")
            self.store.set_state(new)
            self._notify_runtime()
            return ChangeResult(
                action="mode", outcome="pending", summary=pending["summary"],
                effects=_pending_effects(pending),
                pending=copy.deepcopy(pending), runtime=copy.deepcopy(st.runtime),
                details={"target": "demo"},
            )

    def set_api_key(self, api_key: str) -> KeyCheckResult:
        api_key = (api_key or "").strip()
        if not api_key:
            raise APIError("empty_key")
        with self._op_lock:
            st = self.store.refresh_if_changed()
            api = st.config["api"]
            try:
                bal = DeepSeekClient(
                    api_key, base_url=api["base_url"], model=api["model"], usage=None,
                    timeout=float(api["timeout_seconds"]), max_retries=0,
                ).check_key()
            except DeepSeekError as exc:
                raise APIError("key_rejected", details={"error": exc.to_dict()}) from exc
            self.store.set_api_key(api_key)
            if isinstance(self.client, DeepSeekClient):
                self.client.configure(api_key=api_key)
            return KeyCheckResult(balance=bal, available=bool(bal.get("is_available", True)))

    def check_api_key(self) -> KeyCheckResult:
        try:
            bal = self.client.check_key()
        except DeepSeekError as exc:
            raise APIError("key_check_failed", details={"error": exc.to_dict()}) from exc
        return KeyCheckResult(balance=bal, available=bool(bal.get("is_available", True)))

    # ------------------------------------------------------ config/reconfigure
    def _build_config_plan(self, text: str, st: State, now: float) -> tuple[dict[str, Any] | None, list[dict[str, Any]], Any]:
        """Return (normalized_config, issues, plan). plan is None when nothing changed."""
        try:
            parsed = parse_toml(text)
            cfg = validate_config(parsed)
        except ConfigError as exc:
            return None, [i.to_dict() for i in exc.issues], None
        ops: list[dict[str, Any]] = []
        issues: list[dict[str, Any]] = []
        for key, spec in CONFIG_SCHEMA.items():
            old, new = get_cfg(st.config, key), get_cfg(cfg, key)
            if old == new:
                continue
            if not spec.get("editable"):
                sec, leaf = key.split(".", 1)
                issues.append({"code": "fixed_key", "params": {"key": key, "section": sec, "leaf": leaf}})
                continue
            ops.append({"op": "set_config", "key": key, "value": copy.deepcopy(new)})
        if issues:
            return cfg, issues, None
        if not ops:
            return cfg, [], None
        plan = validate_ops(st.config, st.policy, st.runtime, ops, now)
        if not plan.valid:
            return cfg, [i.to_dict() for i in plan.issues], None
        return cfg, [], plan

    def preview_config(self, text: str) -> ConfigPreview:
        st = self.store.refresh_if_changed()
        cfg, issues, plan = self._build_config_plan(text, st, float(self.clock()))
        if issues:
            return ConfigPreview(valid=False, issues=issues, config=cfg, raw_text=text)
        if plan is None:
            return ConfigPreview(valid=True, has_changes=False, config=cfg)
        return ConfigPreview(
            valid=True,
            issues=[],
            effects=[e.to_dict() for e in plan.effects],
            requires_cooling=plan.requires_cooling,
            has_relaxation=plan.has_relaxation,
            has_changes=plan.has_changes,
            cooldown_hours=plan.cooldown_hours,
            config=cfg,
        )

    def apply_config(self, text: str, confirmed: bool = False, summary: str | None = None) -> ChangeResult:
        summary = summary or ""
        with self._op_lock:
            st = self.store.refresh_if_changed()
            now = float(self.clock())
            cfg, issues, plan = self._build_config_plan(text, st, now)
            if issues:
                raise APIError("config_invalid", details={"issues": issues})
            if plan is None or not plan.has_changes:
                return ChangeResult(
                    action="reconfigure", outcome="noop", summary=summary,
                    effects=[], pending=copy.deepcopy(st.pending), runtime=copy.deepcopy(st.runtime),
                )
            if st.pending is not None:
                raise self._pending_exists_error(st.pending)
            effects = [e.to_dict() for e in plan.effects]
            if st.runtime["mode"] == "demo":
                new_state = apply_plan(
                    st, plan, now, history_kind="demo_reconfigure", summary=summary, source="reconfigure",
                )
                self.store.set_state(new_state)
                self._notify_runtime()
                return ChangeResult(
                    action="reconfigure", outcome="applied", summary=summary, effects=effects,
                    pending=None, runtime=copy.deepcopy(new_state.runtime),
                    details={"mode_before": "demo"},
                )
            if plan.requires_cooling:
                pending = make_pending(
                    plan, now, user_request="strictor reconfigure", source="reconfigure", summary=summary,
                )
                new = attach_pending(st, pending, now, pending["summary"], "reconfigure")
                self.store.set_state(new)
                self._notify_runtime()
                return ChangeResult(
                    action="reconfigure", outcome="pending", summary=pending["summary"],
                    effects=effects, pending=copy.deepcopy(pending), runtime=copy.deepcopy(st.runtime),
                    details={"mode_before": "strict", "cooldown_hours": plan.cooldown_hours},
                )
            if not confirmed:
                raise APIError("quote_required")
            new_state = apply_plan(
                st, plan, now, history_kind="reconfigured", summary=summary, source="reconfigure",
            )
            self.store.set_state(new_state)
            self._notify_runtime()
            return ChangeResult(
                action="reconfigure", outcome="applied", summary=summary, effects=effects,
                pending=None, runtime=copy.deepcopy(new_state.runtime),
                details={"mode_before": "strict"},
            )

    def apply_ops(self, ops: Any, summary: str | None = None, confirmed: bool = False, source: str = "cli") -> ChangeResult:
        """Apply explicit policy ops (category management etc.) with the regular mode rules."""
        summary = summary or ""
        with self._op_lock:
            st = self.store.refresh_if_changed()
            now = float(self.clock())
            plan = validate_ops(st.config, st.policy, st.runtime, ops, now)
            if not plan.valid:
                raise APIError("validation_failed", details={"issues": [i.to_dict() for i in plan.issues]})
            if not plan.has_changes:
                return ChangeResult(
                    action="apply_ops", outcome="noop", summary=summary,
                    effects=[], pending=copy.deepcopy(st.pending), runtime=copy.deepcopy(st.runtime),
                )
            if st.pending is not None:
                raise self._pending_exists_error(st.pending)
            effects = [e.to_dict() for e in plan.effects]
            if st.runtime["mode"] == "demo":
                new_state = apply_plan(st, plan, now, history_kind="demo_applied", summary=summary, source=source)
                self.store.set_state(new_state)
                self.usage.log_event(
                    "policy_applied_demo", reason=summary, details=json.dumps(effects, ensure_ascii=False), ts=now,
                )
                self._notify_runtime()
                return ChangeResult(
                    action="apply_ops", outcome="applied", summary=summary, effects=effects,
                    pending=None, runtime=copy.deepcopy(new_state.runtime),
                    details={"mode_before": "demo"},
                )
            if plan.requires_cooling:
                pending = make_pending(plan, now, user_request="strictor categories", source=source, summary=summary)
                new = attach_pending(st, pending, now, pending["summary"], source)
                self.store.set_state(new)
                self.usage.log_event(
                    "policy_pending", reason=summary, details=json.dumps(effects, ensure_ascii=False), ts=now,
                )
                self._notify_runtime()
                return ChangeResult(
                    action="apply_ops", outcome="pending", summary=pending["summary"], effects=effects,
                    pending=copy.deepcopy(pending), runtime=copy.deepcopy(st.runtime),
                    details={"mode_before": "strict", "cooldown_hours": plan.cooldown_hours},
                )
            if not confirmed:
                raise APIError("quote_required")
            new_state = apply_plan(st, plan, now, history_kind="applied", summary=summary, source=source)
            self.store.set_state(new_state)
            self.usage.log_event(
                "policy_applied", reason=summary, details=json.dumps(effects, ensure_ascii=False), ts=now,
            )
            self._notify_runtime()
            return ChangeResult(
                action="apply_ops", outcome="applied", summary=summary, effects=effects,
                pending=None, runtime=copy.deepcopy(new_state.runtime),
                details={"mode_before": "strict"},
            )

    def reload(self) -> AckResult:
        with self._op_lock:
            self.store.refresh_if_changed()
            self._notify_runtime()
        return AckResult(outcome="reloaded")


__all__ = ["CoreService", "default_client_factory"]
