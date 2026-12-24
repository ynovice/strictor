"""Public API façade for interfaces (CLI now, GUI later).

Import contracts/DTOs and the typed client from here rather than from core
internals or the IPC transport.
"""

from __future__ import annotations

from .contract import *  # noqa: F401,F403
from .contract import API_VERSION, APIError
from .client import CoreClient, ping

__all__ = [
    "API_VERSION", "APIError", "CoreClient", "ping",
    "PingResult", "AckResult", "MonitorStatus", "StatusView", "RulesView", "PendingView",
    "StatsView", "ChatResultView", "ChangeResult", "KeyCheckResult", "ConfigPreview", "ConfigTextView",
    "CMD_PING", "CMD_SHUTDOWN", "CMD_STATUS", "CMD_RULES", "CMD_STATS", "CMD_PENDING", "CMD_CHAT",
    "CMD_CONFIRM_PENDING", "CMD_CANCEL_PENDING", "CMD_CONTROL_OFF", "CMD_CONTROL_ON", "CMD_SET_MODE",
    "CMD_SET_API_KEY", "CMD_CHECK_API_KEY", "CMD_GET_CONFIG", "CMD_PREVIEW_CONFIG", "CMD_APPLY_CONFIG",
    "CMD_RELOAD",
]
