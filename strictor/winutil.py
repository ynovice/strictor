"""Compatibility facade: Windows helpers split into runtime_win (core) and sysops (CLI/ops).

New code should import `runtime_win` from core/runtime code and `sysops` from
CLI/ops code.  This module only re-exports both for backwards compatibility.
"""

from __future__ import annotations

from .runtime_win import *  # noqa: F401,F403
from .sysops import *  # noqa: F401,F403
