"""Filesystem layout shared by the desktop app, installer and watchdog process.

This module must stay dependency-free (stdlib only): it is imported by the
small neutral-named watchdog executable, which must not pull in GUI modules.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

EXE_NAME = "Strictor.exe"
WATCHDOG_EXE_NAME = "RuntimeHost.exe"
WATCHDOG_BUNDLE_DIR = "runtimehost"

# Signed state files of a configured Strictor profile. Kept here so the core
# store and the watchdog share one definition of "configured".
CONFIG_FILE = "strictor.toml"
CONFIG_SIG = "strictor.toml.sig"
POLICY_FILE = "policy.json"
RUNTIME_FILE = "runtime.json"
PENDING_FILE = "pending.json"
CACHE_FILE = "cache.json"
SECRETS_FILE = "secrets.dat"
KEY_FILE = "integrity.key"
TOKEN_FILE = "ipc.token"
LOCK_FILE = "state.lock"
CONFIGURED_FILES = (CONFIG_FILE, CONFIG_SIG, POLICY_FILE, RUNTIME_FILE, SECRETS_FILE)


def localappdata() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base)


def appdata() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(base)


def install_dir() -> Path:
    return localappdata() / "Programs" / "Strictor"


def installed_exe() -> Path:
    return install_dir() / EXE_NAME


def watchdog_exe(install: Path | None = None) -> Path:
    base = Path(install) if install is not None else install_dir()
    return base / WATCHDOG_EXE_NAME


def default_data_dir() -> Path:
    env = os.environ.get("STRICTOR_DATA_DIR")
    if env:
        return Path(env)
    return localappdata() / "Strictor"


def is_running_from_install_dir() -> bool:
    if not getattr(sys, "frozen", False):
        return False
    try:
        return Path(sys.executable).resolve() == installed_exe().resolve()
    except Exception:  # noqa: BLE001
        return False


def is_configured(data_dir: str | os.PathLike[str]) -> bool:
    base = Path(data_dir)
    return all((base / name).exists() for name in CONFIGURED_FILES)
