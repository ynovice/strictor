"""Administrative / installation Windows helpers used only by CLI and ops layers.

Elevation (UAC), Task Scheduler, hidden subprocess flags.  The monitoring core
never imports this module.
"""

from __future__ import annotations

import ctypes
import os
import subprocess

IS_WINDOWS = os.name == "nt"

if IS_WINDOWS:
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.IsUserAnAdmin.restype = ctypes.c_bool
else:  # pragma: no cover
    shell32 = None


def is_admin() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return bool(shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False


def current_user() -> str:
    domain = os.environ.get("USERDOMAIN", "")
    user = os.environ.get("USERNAME", "")
    return f"{domain}\\{user}" if domain else user


def run_as_admin(exe: str, params: str, wait: bool = False) -> bool:
    """Launch a command elevated via UAC. Returns False if UAC was declined."""
    if not IS_WINDOWS:
        return False
    try:
        rc = shell32.ShellExecuteW(None, "runas", exe, params, None, 1 if wait else 1)
        return int(rc) > 32
    except Exception:  # noqa: BLE001
        return False


def hidden_subprocess_flags() -> int:
    if not IS_WINDOWS:
        return 0
    return int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(subprocess, "DETACHED_PROCESS", 0x00000008))


def run_hidden(cmd: list[str], timeout: float = 15.0) -> subprocess.CompletedProcess[bytes]:
    # Binary capture: Windows console tools emit OEM-codepage text that is not always valid UTF-8.
    return subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=hidden_subprocess_flags())


def run_schtasks(args: list[str], timeout: float = 15.0) -> subprocess.CompletedProcess[bytes]:
    return run_hidden(["schtasks.exe", *args], timeout=timeout)
