"""Core bootstrap and local inspection helpers used by CLI setup/diagnostics.

`bootstrap_setup` is the only supported way to create the initial signed state;
it runs before any agent/daemon exists.  After setup the daemon is the sole
writer and all mutations go through the typed API.
"""

from __future__ import annotations

import os
from typing import Any

from .deepseek import DeepSeekClient, DeepSeekError
from .errors import APIError
from .models import State
from .store import StateStore


def bootstrap_setup(data_dir: str | os.PathLike[str], config: dict[str, Any], policy: dict[str, Any], runtime: dict[str, Any], api_key: str) -> None:
    StateStore(data_dir).save_setup(config, policy, runtime, api_key)


def is_configured(data_dir: str | os.PathLike[str]) -> bool:
    return StateStore(data_dir).is_configured()


def load_state_snapshot(data_dir: str | os.PathLike[str]) -> State:
    """Read and verify signed state. Raises APIError('not_configured') for a fresh dir."""
    store = StateStore(data_dir)
    if not store.load():
        raise APIError("not_configured")
    return store.get_state()


def validate_api_key_direct(api_key: str, timeout: float = 15.0) -> dict[str, Any]:
    """Validate a DeepSeek key before state exists (setup wizard)."""
    return DeepSeekClient(api_key, timeout=timeout, max_retries=0).check_key()


__all__ = [
    "bootstrap_setup", "is_configured", "load_state_snapshot", "validate_api_key_direct", "DeepSeekError",
]
