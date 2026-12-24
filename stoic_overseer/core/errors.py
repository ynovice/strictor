"""Core error types.  `APIError` is defined in the shared contract module."""

from __future__ import annotations

from typing import Any

from ..contract import APIError


class PolicyError(Exception):
    """Domain error with a machine-readable code and parameters."""

    def __init__(self, code: str, **params: Any):
        self.code = code
        self.params = dict(params)
        super().__init__(code)

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "params": self.params}


__all__ = ["APIError", "PolicyError"]
