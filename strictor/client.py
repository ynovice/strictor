"""Typed local client for the core service.

CLI (and, later, the graphical UI) depends on this module and the shared
contract instead of importing daemon internals or writing signed state files.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from . import ipc
from .contract import (
    API_VERSION,
    AckResult,
    APIError,
    ChangeResult,
    ChatResultView,
    ConfigPreview,
    ConfigTextView,
    KeyCheckResult,
    PendingView,
    PingResult,
    RulesView,
    StatsView,
    StatusView,
    CMD_APPLY_CONFIG,
    CMD_APPLY_OPS,
    CMD_CANCEL_PENDING,
    CMD_CHAT,
    CMD_CHECK_API_KEY,
    CMD_CONFIRM_PENDING,
    CMD_CONTROL_OFF,
    CMD_CONTROL_ON,
    CMD_GET_CONFIG,
    CMD_PENDING,
    CMD_PING,
    CMD_PREVIEW_CONFIG,
    CMD_RELOAD,
    CMD_RULES,
    CMD_SET_API_KEY,
    CMD_SET_MODE,
    CMD_SHUTDOWN,
    CMD_STATS,
    CMD_STATUS,
)


class CoreClient:
    def __init__(self, data_dir: str | os.PathLike[str], *, timeout: float = 180.0):
        self.data_dir = Path(data_dir)
        self.timeout = float(timeout)

    def _call(self, command: str, params: dict[str, Any] | None = None, *, timeout: float | None = None) -> Any:
        request = {"v": API_VERSION, "command": command, "params": params or {}}
        resp = ipc.roundtrip(self.data_dir, request, timeout=self.timeout if timeout is None else timeout)
        if not resp.get("ok"):
            err = resp.get("error")
            raise APIError.from_dict(err if isinstance(err, dict) else {"code": "unknown_error"})
        return resp.get("result")

    # ------------------------------------------------------------- lifecycle
    def ping(self, timeout: float = 1.0) -> bool:
        try:
            self._call(CMD_PING, timeout=timeout)
            return True
        except (ipc.IPCFailure, APIError):
            return False

    def version(self, timeout: float = 2.0) -> str:
        return PingResult.from_dict(self._call(CMD_PING, timeout=timeout)).version

    def shutdown(self, timeout: float = 3.0) -> AckResult:
        return AckResult.from_dict(self._call(CMD_SHUTDOWN, timeout=timeout))

    # --------------------------------------------------------------- queries
    def status(self) -> StatusView:
        return StatusView.from_dict(self._call(CMD_STATUS))

    def rules(self) -> RulesView:
        return RulesView.from_dict(self._call(CMD_RULES))

    def pending(self) -> PendingView:
        return PendingView.from_dict(self._call(CMD_PENDING))

    def stats(self, period: str = "today") -> StatsView:
        return StatsView.from_dict(self._call(CMD_STATS, {"period": period}))

    def get_config_text(self) -> ConfigTextView:
        return ConfigTextView.from_dict(self._call(CMD_GET_CONFIG))

    # ------------------------------------------------------------- mutations
    def chat(self, text: str, history: list[dict[str, Any]] | None = None, timeout: float = 240.0) -> ChatResultView:
        return ChatResultView.from_dict(self._call(CMD_CHAT, {"text": text, "history": history or []}, timeout=timeout))

    def confirm_pending(self, pending_id: str | None = None) -> ChangeResult:
        params = {"pending_id": pending_id} if pending_id else {}
        return ChangeResult.from_dict(self._call(CMD_CONFIRM_PENDING, params))

    def cancel_pending(self) -> ChangeResult:
        return ChangeResult.from_dict(self._call(CMD_CANCEL_PENDING))

    def control_off(self, summary: str | None = None) -> ChangeResult:
        return ChangeResult.from_dict(self._call(CMD_CONTROL_OFF, {"summary": summary or ""}))

    def control_on(self, summary: str | None = None) -> ChangeResult:
        return ChangeResult.from_dict(self._call(CMD_CONTROL_ON, {"summary": summary or ""}))

    def set_mode(self, mode: str, summary: str | None = None) -> ChangeResult:
        return ChangeResult.from_dict(self._call(CMD_SET_MODE, {"mode": mode, "summary": summary or ""}))

    def set_api_key(self, api_key: str, timeout: float = 40.0) -> KeyCheckResult:
        return KeyCheckResult.from_dict(self._call(CMD_SET_API_KEY, {"api_key": api_key}, timeout=timeout))

    def check_api_key(self, timeout: float = 40.0) -> KeyCheckResult:
        return KeyCheckResult.from_dict(self._call(CMD_CHECK_API_KEY, timeout=timeout))

    def preview_config(self, text: str) -> ConfigPreview:
        return ConfigPreview.from_dict(self._call(CMD_PREVIEW_CONFIG, {"text": text}))

    def apply_config(self, text: str, *, confirmed: bool = False, summary: str | None = None) -> ChangeResult:
        return ChangeResult.from_dict(
            self._call(CMD_APPLY_CONFIG, {"text": text, "confirmed": bool(confirmed), "summary": summary or ""})
        )

    def apply_ops(self, ops: list[dict[str, Any]], *, confirmed: bool = False, summary: str | None = None) -> ChangeResult:
        return ChangeResult.from_dict(
            self._call(CMD_APPLY_OPS, {"ops": ops, "confirmed": bool(confirmed), "summary": summary or ""})
        )

    def reload(self, timeout: float = 10.0) -> AckResult:
        return AckResult.from_dict(self._call(CMD_RELOAD, timeout=timeout))


def ping(data_dir: str | os.PathLike[str], timeout: float = 1.0) -> bool:
    """Module-level liveness helper for callers that do not need a client instance."""
    return CoreClient(data_dir, timeout=timeout).ping(timeout=timeout)
