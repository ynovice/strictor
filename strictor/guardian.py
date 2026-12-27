"""Watchdog protocol shared by Strictor Desktop and the RuntimeHost process.

The watchdog is a small neutral-named executable installed next to Strictor.exe.
Its only responsibility: while Strictor is installed and configured, keep the
background agent alive — when the agent does not answer IPC ping, start
Strictor again.  Strictor reciprocally ensures that the watchdog is running.

The module is imported by the watchdog executable itself, so it must not pull
in GUI modules; install/data paths live in the dependency-free `locations`.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterable

from .locations import (
    WATCHDOG_BUNDLE_DIR,
    WATCHDOG_EXE_NAME,
    default_data_dir,
    install_dir,
    installed_exe,
    is_configured,
    is_running_from_install_dir,
    watchdog_exe,
)
from .sysops import hidden_subprocess_flags

MAINTENANCE_FILE = "maintenance.lock"
MAINTENANCE_TTL_SECONDS = 300.0

__all__ = [
    "MAINTENANCE_FILE", "MAINTENANCE_TTL_SECONDS", "WATCHDOG_BUNDLE_DIR", "WATCHDOG_EXE_NAME",
    "maintenance_path", "write_maintenance", "clear_maintenance", "maintenance_active",
    "embedded_watchdog_source", "install_watchdog_binary", "watchdog_running", "gui_running",
    "launch_detached", "launch_agent", "launch_app", "spawn_watchdog", "ensure_watchdog",
    "default_data_dir", "install_dir", "installed_exe", "watchdog_exe", "is_running_from_install_dir",
]


# --------------------------------------------------------------- maintenance
def maintenance_path(data_dir: str | os.PathLike[str]) -> Path:
    return Path(data_dir) / MAINTENANCE_FILE


def write_maintenance(
    data_dir: str | os.PathLike[str], reason: str, *, ttl: float = MAINTENANCE_TTL_SECONDS, now: float | None = None,
) -> bool:
    """Tell the watchdog to stand down while the app is being updated or removed."""
    try:
        base = Path(data_dir)
        base.mkdir(parents=True, exist_ok=True)
        payload = {
            "pid": os.getpid(),
            "reason": str(reason),
            "until": (time.time() if now is None else float(now)) + float(ttl),
        }
        tmp = base / (MAINTENANCE_FILE + ".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, base / MAINTENANCE_FILE)
        return True
    except Exception:  # noqa: BLE001
        return False


def clear_maintenance(data_dir: str | os.PathLike[str]) -> None:
    try:
        maintenance_path(data_dir).unlink()
    except OSError:
        pass


def maintenance_active(data_dir: str | os.PathLike[str], *, now: float | None = None) -> bool:
    """True while a fresh maintenance marker is present; stale markers are removed."""
    path = maintenance_path(data_dir)
    current = time.time() if now is None else float(now)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        until = float(raw.get("until", 0.0))
    except FileNotFoundError:
        return False
    except Exception:  # noqa: BLE001
        clear_maintenance(data_dir)
        return False
    if until > current:
        return True
    clear_maintenance(data_dir)
    return False


# ---------------------------------------------------------- watchdog binary
def embedded_watchdog_source() -> Path | None:
    """Path of the watchdog executable bundled inside the frozen Strictor.exe."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
        candidate = base / WATCHDOG_BUNDLE_DIR / WATCHDOG_EXE_NAME
        return candidate if candidate.is_file() else None
    candidate = Path(__file__).resolve().parent.parent / "build" / "watchdog" / WATCHDOG_EXE_NAME
    return candidate if candidate.is_file() else None


def _same_content(left: Path, right: Path) -> bool:
    try:
        if left.stat().st_size != right.stat().st_size:
            return False
        left_hash = hashlib.sha256()
        right_hash = hashlib.sha256()
        with left.open("rb") as lfh, right.open("rb") as rfh:
            for chunk in iter(lambda: lfh.read(1024 * 1024), b""):
                left_hash.update(chunk)
            for chunk in iter(lambda: rfh.read(1024 * 1024), b""):
                right_hash.update(chunk)
        return left_hash.digest() == right_hash.digest()
    except OSError:
        return False


def install_watchdog_binary(install: Path | None = None, *, source: Path | None = None) -> bool:
    """Copy the bundled RuntimeHost.exe into the install directory (atomically, if changed)."""
    src = Path(source) if source is not None else embedded_watchdog_source()
    if src is None or not src.is_file():
        return False
    target = watchdog_exe(install)
    tmp = target.with_name(f"{WATCHDOG_EXE_NAME}.{os.getpid()}.tmp")
    try:
        if target.is_file() and _same_content(src, target):
            return True
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, tmp)
        os.replace(tmp, target)
        return True
    except Exception:  # noqa: BLE001
        try:
            tmp.unlink()
        except OSError:
            pass
        return False


# --------------------------------------------------------------- processes
def _norm_path(value: Any) -> str:
    try:
        text = str(value or "").strip()
        if not text:
            return ""
        return os.path.normcase(os.path.abspath(text))
    except Exception:  # noqa: BLE001
        return ""


def _iter_processes() -> Iterable[tuple[str, list[str]]]:
    try:
        import psutil
    except Exception:  # noqa: BLE001
        return
    try:
        iterator = psutil.process_iter(["exe", "cmdline"])
    except Exception:  # noqa: BLE001
        return
    for proc in iterator:
        try:
            info = proc.info
            exe = str(info.get("exe") or "")
            cmdline = [str(arg) for arg in (info.get("cmdline") or [])]
        except Exception:  # noqa: BLE001
            continue
        yield exe, cmdline


def watchdog_running(install: Path | None = None) -> bool:
    target = _norm_path(watchdog_exe(install))
    if not target:
        return False
    return any(_norm_path(proc_exe) == target for proc_exe, _cmdline in _iter_processes())


def gui_running(exe: Path | None = None) -> bool:
    """True when a Strictor GUI process (not the hidden --agent) is running."""
    target = _norm_path(exe if exe is not None else installed_exe())
    if not target:
        return False
    for proc_exe, cmdline in _iter_processes():
        if _norm_path(proc_exe) != target:
            continue
        if any(arg.lower() == "--agent" for arg in cmdline):
            continue
        return True
    return False


def launch_detached(exe: Path, args: list[str], *, cwd: Path | None = None) -> bool:
    """Start exe outside the caller's process tree (via a short-lived cmd broker)."""
    exe = Path(exe)
    if not exe.is_file():
        return False
    cmd = ["cmd.exe", "/d", "/c", "start", "", str(exe), *[str(arg) for arg in args]]
    try:
        subprocess.Popen(
            cmd,
            cwd=str(cwd or exe.parent),
            creationflags=hidden_subprocess_flags(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
        return True
    except Exception:  # noqa: BLE001
        return False


def launch_agent(data_dir: str | os.PathLike[str]) -> bool:
    exe = installed_exe()
    return launch_detached(exe, ["--agent", "--data-dir", str(data_dir)])


def launch_app(data_dir: str | os.PathLike[str]) -> bool:
    exe = installed_exe()
    return launch_detached(exe, ["--autostart", "--data-dir", str(data_dir)])


def spawn_watchdog(
    data_dir: str | os.PathLike[str], *, install: Path | None = None, source: Path | None = None,
) -> bool:
    target = watchdog_exe(install)
    if not install_watchdog_binary(install, source=source):
        return False
    return launch_detached(target, ["--data-dir", str(data_dir)], cwd=target.parent)


def ensure_watchdog(data_dir: str | os.PathLike[str]) -> bool:
    """Start the watchdog for the installed, configured app; never raises."""
    try:
        if not getattr(sys, "frozen", False) or not is_running_from_install_dir():
            return False
        data = Path(data_dir)
        if maintenance_active(data) or not is_configured(data):
            return False
        if watchdog_running():
            return True
        return spawn_watchdog(data)
    except Exception:  # noqa: BLE001
        return False
