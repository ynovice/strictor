"""Versioned contract shared by the core service, the IPC transport and clients.

Only JSON-serialisable dataclasses live here.  CLI and the future GUI import
these types (see `strictor.api`) instead of reaching into core internals.
User-facing text is deliberately absent: results carry codes and parameters.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from typing import Any

API_VERSION = 1

CMD_PING = "core.ping"
CMD_SHUTDOWN = "core.shutdown"
CMD_STATUS = "core.status"
CMD_RULES = "core.rules"
CMD_STATS = "core.stats"
CMD_PENDING = "core.pending"
CMD_CHAT = "core.chat"
CMD_CONFIRM_PENDING = "core.confirm_pending"
CMD_CANCEL_PENDING = "core.cancel_pending"
CMD_CONTROL_OFF = "core.control_off"
CMD_CONTROL_ON = "core.control_on"
CMD_SET_MODE = "core.set_mode"
CMD_SET_API_KEY = "core.set_api_key"
CMD_CHECK_API_KEY = "core.check_api_key"
CMD_GET_CONFIG = "core.get_config"
CMD_PREVIEW_CONFIG = "core.preview_config"
CMD_APPLY_CONFIG = "core.apply_config"
CMD_APPLY_OPS = "core.apply_ops"
CMD_RELOAD = "core.reload"


class APIError(Exception):
    """Typed error crossing the API boundary.

    `code` and `details` are the contract; `message` is a technical diagnostic
    and must not be shown to end users verbatim.
    """

    def __init__(self, code: str, message: str = "", details: dict[str, Any] | None = None):
        self.code = code
        self.message = message or code
        self.details = dict(details or {})
        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "APIError":
        return cls(
            str(data.get("code") or "unknown_error"),
            str(data.get("message") or ""),
            data.get("details") if isinstance(data.get("details"), dict) else {},
        )


class _DTO:
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)  # type: ignore[arg-type]

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None):
        data = data or {}
        names = {f.name for f in fields(cls)}  # type: ignore[arg-type]
        return cls(**{k: v for k, v in data.items() if k in names})  # type: ignore[call-arg]


@dataclass
class PingResult(_DTO):
    version: str


@dataclass
class AckResult(_DTO):
    outcome: str = "ok"


@dataclass
class MonitorStatus(_DTO):
    state: str = "starting"
    process: str = ""
    title: str = ""
    activity: str = ""
    category: str = ""
    confidence: float = 0.0
    verdict_reason: str = ""
    source: str = ""
    decision: str = ""
    reason_code: str = ""
    reason_params: dict[str, Any] = field(default_factory=dict)
    remaining_seconds: float | None = None
    api_ok: bool = True
    api_error: str | None = None
    outage_seconds: float = 0.0
    updated_ts: float = 0.0
    last_non_terminal: dict[str, Any] | None = None
    metrics: dict[str, Any] | None = None
    detail_code: str | None = None
    idle_seconds: int | None = None
    recheck_seconds: int | None = None


@dataclass
class StatusView(_DTO):
    version: str
    mode: str
    enabled: bool
    pending: dict[str, Any] | None
    policy: dict[str, Any]
    cooldowns: dict[str, Any]
    quotas: dict[str, Any]
    monitor: MonitorStatus | None
    now_ts: float
    confirmation: dict[str, Any] = field(default_factory=dict)
    grace_seconds: int = 300
    config: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "StatusView":
        data = dict(data or {})
        mon = data.get("monitor")
        data["monitor"] = MonitorStatus.from_dict(mon) if isinstance(mon, dict) else None
        return super().from_dict(data)  # type: ignore[return-value]


@dataclass
class RulesView(_DTO):
    mode: str
    enabled: bool
    policy: dict[str, Any]
    cooldowns: dict[str, Any]
    pending: dict[str, Any] | None
    now_ts: float
    confirmation: dict[str, Any] = field(default_factory=dict)


@dataclass
class PendingView(_DTO):
    pending: dict[str, Any] | None
    now_ts: float
    can_confirm: bool
    remaining_seconds: float
    confirmation: dict[str, Any] = field(default_factory=dict)


@dataclass
class StatsView(_DTO):
    period: str
    start_ts: float
    now_ts: float
    categories: dict[str, float]
    blocks: int
    offline_blocks: int
    api: dict[str, Any]
    events: list[dict[str, Any]]
    category_labels: dict[str, str] = field(default_factory=dict)


@dataclass
class ChatResultView(_DTO):
    reply: str = ""
    status_code: str | None = None
    status_kind: str | None = None
    status_params: dict[str, Any] = field(default_factory=dict)
    issues: list[dict[str, Any]] = field(default_factory=list)
    effects: list[dict[str, Any]] = field(default_factory=list)
    ops: list[dict[str, Any]] = field(default_factory=list)
    summary: str = ""
    used_ai: bool = False
    policy_changed: bool = False
    state_changed: bool = False


@dataclass
class ChangeResult(_DTO):
    action: str
    outcome: str  # applied | pending | cancelled | noop
    summary: str = ""
    effects: list[dict[str, Any]] = field(default_factory=list)
    pending: dict[str, Any] | None = None
    runtime: dict[str, Any] = field(default_factory=dict)
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class KeyCheckResult(_DTO):
    balance: dict[str, Any]
    available: bool = True


@dataclass
class ConfigPreview(_DTO):
    valid: bool
    issues: list[dict[str, Any]] = field(default_factory=list)
    effects: list[dict[str, Any]] = field(default_factory=list)
    requires_cooling: bool = False
    has_relaxation: bool = False
    has_changes: bool = False
    cooldown_hours: float = 0.0
    config: dict[str, Any] | None = None
    raw_text: str | None = None


@dataclass
class ConfigTextView(_DTO):
    text: str
