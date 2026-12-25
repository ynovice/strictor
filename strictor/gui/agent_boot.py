"""Start the hidden background agent process for the desktop UI."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from ..client import ping
from ..core import is_configured
from ..sysops import hidden_subprocess_flags


def agent_command(data_dir: Path) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--agent", "--data-dir", str(data_dir)]
    return [sys.executable, "-m", "strictor", "--agent", "--data-dir", str(data_dir)]


def ensure_agent(data_dir: Path, timeout: float = 9.0) -> bool:
    """Return True when the agent responds (starting it hidden when necessary)."""
    try:
        if ping(data_dir, timeout=0.5):
            return True
        if not is_configured(data_dir):
            return False
    except Exception:  # noqa: BLE001
        return False
    kwargs: dict = dict(
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=hidden_subprocess_flags(), close_fds=True,
    )
    if getattr(sys, "frozen", False):
        kwargs["cwd"] = str(Path(sys.executable).resolve().parent)
    else:
        root = Path(__file__).resolve().parent.parent.parent
        env = dict(os.environ)
        env["PYTHONPATH"] = str(root) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        kwargs["cwd"] = str(root)
        kwargs["env"] = env
    try:
        subprocess.Popen(agent_command(data_dir), **kwargs)
    except Exception:  # noqa: BLE001
        return False
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if ping(data_dir, timeout=0.5):
                return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.25)
    return False
