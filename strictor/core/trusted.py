"""Trusted-process matching helpers (pure; no OS calls)."""

from __future__ import annotations

from typing import Iterable


def process_key(name: str) -> str:
    """Normalize a process name for trusted-list matching.

    Accepts "ShellHost.exe", "shellhost", "C:\\Windows\\System32\\ShellHost.exe"
    or quoted variants and returns "shellhost".  Matching is case-insensitive
    and ignores the optional ".exe" suffix.
    """
    value = (name or "").strip().strip("\"'").strip().lower()
    if "\\" in value:
        value = value.rsplit("\\", 1)[-1]
    if "/" in value:
        value = value.rsplit("/", 1)[-1]
    if value.endswith(".exe"):
        value = value[:-4]
    return value


def trusted_keys(entries: Iterable[str]) -> frozenset[str]:
    """Normalized lookup set for `monitor.trusted_processes`."""
    return frozenset(key for key in (process_key(item) for item in entries) if key)


def is_trusted_process(process: str, trusted_entries: Iterable[str]) -> bool:
    key = process_key(process)
    return bool(key) and key in trusted_keys(trusted_entries)
