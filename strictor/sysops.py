"""Windows process helpers used by the desktop UI and the background agent."""
from __future__ import annotations

import os
import subprocess

IS_WINDOWS = os.name == "nt"


def hidden_subprocess_flags() -> int:
    """Hide the console window of a helper process (CREATE_NO_WINDOW; not combined with DETACHED_PROCESS)."""
    if not IS_WINDOWS:
        return 0
    return int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))


def run_hidden(cmd: list[str], timeout: float = 15.0) -> subprocess.CompletedProcess[bytes]:
    # Binary capture: Windows console tools emit OEM-codepage text that is not always valid UTF-8.
    return subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=hidden_subprocess_flags())
