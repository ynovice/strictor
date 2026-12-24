"""Stoic Overseer core.

Public surface for adapters (CLI, future GUI, tests):
- `CoreService` — queries and state mutations, the single writer after setup;
- setup helpers (`bootstrap_setup`, `is_configured`, `load_state_snapshot`,
  `validate_api_key_direct`);
- pure config/policy API used by the setup wizard and tests.

The core has no dependency on the CLI package, prints nothing, contains no
user-facing prose and no Tk/overlay code.
"""

from __future__ import annotations

from ..contract import APIError
from .config import (
    CONFIG_SCHEMA,
    ConfigError,
    ConfigIssue,
    default_config,
    dump_toml,
    get_cfg,
    load_toml,
    normalize_config_value,
    parse_toml,
    set_cfg,
    validate_config,
)
from .constants import ALLOWANCE_CATEGORIES, CATEGORIES, DENY_CATEGORIES, LEISURE_CATEGORIES
from .errors import PolicyError
from .models import State, default_policy, default_protected_hours, default_runtime, now_iso
from .policy import (
    ChangePlan,
    Decision,
    Effect,
    Issue,
    apply_plan,
    attach_pending,
    cancel_pending_data,
    confirm_pending_data,
    evaluate_decision,
    make_pending,
    quota_snapshot,
    validate_ops,
)
from .monitor import Monitor
from .service import CoreService, default_client_factory
from .setup import bootstrap_setup, is_configured, load_state_snapshot, validate_api_key_direct
from .store import ConfigStoreError, IntegrityError, StateStore
from .validators import (
    FieldError,
    validate_allowance_structure,
    validate_deny_rule_structure,
    validate_pending_structure,
    validate_policy_structure,
    validate_runtime_structure,
    validate_schedule,
    validate_window,
)

__all__ = [
    "APIError", "CoreService", "default_client_factory", "Monitor", "bootstrap_setup", "is_configured",
    "load_state_snapshot", "validate_api_key_direct", "StateStore", "State", "IntegrityError",
    "ConfigStoreError", "ConfigError", "ConfigIssue", "PolicyError", "FieldError",
    "CONFIG_SCHEMA", "default_config", "dump_toml", "get_cfg", "load_toml", "normalize_config_value",
    "parse_toml", "set_cfg", "validate_config",
    "CATEGORIES", "LEISURE_CATEGORIES", "ALLOWANCE_CATEGORIES", "DENY_CATEGORIES",
    "default_policy", "default_protected_hours", "default_runtime", "now_iso",
    "ChangePlan", "Decision", "Effect", "Issue", "apply_plan", "attach_pending",
    "cancel_pending_data", "confirm_pending_data", "evaluate_decision", "make_pending",
    "quota_snapshot", "validate_ops",
    "validate_allowance_structure", "validate_deny_rule_structure", "validate_pending_structure",
    "validate_policy_structure", "validate_runtime_structure", "validate_schedule", "validate_window",
]
