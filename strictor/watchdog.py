"""Neutral-named watchdog process (RuntimeHost.exe) that keeps Strictor running.

The watchdog is a small hidden executable with no icon, started by Strictor and
installed next to it.  It pings the background agent over local IPC and, when
the agent does not answer, starts Strictor again: only the agent when the GUI
is still running, or the full app (hidden in tray + agent) when nothing is left.

It deliberately does not fight legitimate exits:
* "Выйти из интерфейса" leaves the agent running, so the watchdog stays idle;
* a fresh maintenance marker (update/uninstall) suspends restarts;
* Windows sign-out/shutdown stops the watchdog via WM_QUERYENDSESSION.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from . import guardian, locations
from .ipc import ping as ipc_ping
from .logging_setup import setup_logging

log = logging.getLogger("runtimehost")

MUTEX_PREFIX = "Local\\RuntimeHost_"

_WM_QUERYENDSESSION = 0x0011
_WM_ENDSESSION = 0x0016
_KEEP_ALIVE: list[Any] = []


class Watchdog:
    """Decides when the Strictor agent/app must be brought back after it was stopped."""

    def __init__(
        self,
        data_dir: str | os.PathLike[str],
        *,
        agent_alive: Callable[[Path], bool] | None = None,
        configured: Callable[[Path], bool] | None = None,
        maintenance: Callable[[Path], bool] | None = None,
        gui_running: Callable[[], bool] | None = None,
        launch_agent: Callable[[Path], bool] | None = None,
        launch_app: Callable[[Path], bool] | None = None,
        exe_path: Callable[[], Path] | None = None,
        clock: Callable[[], float] = time.monotonic,
        startup_grace: float = 2.0,
        retry_delay: float = 3.0,
        max_retry_delay: float = 10.0,
        ping_timeout: float = 0.5,
    ):
        self.data_dir = Path(data_dir)
        self._agent_alive = agent_alive or (lambda d: ipc_ping(d, timeout=ping_timeout))
        self._configured = configured or locations.is_configured
        self._maintenance = maintenance or guardian.maintenance_active
        self._gui_running = gui_running or guardian.gui_running
        self._launch_agent = launch_agent or guardian.launch_agent
        self._launch_app = launch_app or guardian.launch_app
        self._exe_path = exe_path or locations.installed_exe
        self._clock = clock
        self.startup_grace = float(startup_grace)
        self.retry_delay = float(retry_delay)
        self.max_retry_delay = float(max_retry_delay)
        self._next_attempt = self._clock() + self.startup_grace
        self._attempts = 0

    def tick(self) -> str | None:
        """One supervision step; returns the action taken ("agent"/"app") or None."""
        now = self._clock()
        if now < self._next_attempt:
            return None
        try:
            if not self._exe_path().is_file():
                return None
            if self._maintenance(self.data_dir):
                return None
            if not self._configured(self.data_dir):
                return None
            if self._agent_alive(self.data_dir):
                self._attempts = 0
                return None
        except Exception:  # noqa: BLE001
            log.debug("watchdog decision failed", exc_info=True)
            return None
        try:
            target = "agent" if self._gui_running() else "app"
        except Exception:  # noqa: BLE001
            target = "app"
        ok = False
        try:
            ok = bool(self._launch_agent(self.data_dir) if target == "agent" else self._launch_app(self.data_dir))
        except Exception:  # noqa: BLE001
            log.exception("watchdog launch failed")
        delay = min(self.max_retry_delay, self.retry_delay * (2 ** min(self._attempts, 4)))
        self._attempts += 1
        self._next_attempt = now + delay
        if ok:
            log.warning("Strictor agent is not running; restarted Strictor (%s)", target)
            return target
        log.error("Strictor agent is not running and restart failed (%s)", target)
        return None

    def run(self, stop_event: threading.Event, *, interval: float = 0.5) -> None:
        log.info("RuntimeHost started for %s", self.data_dir)
        while not stop_event.is_set():
            self.tick()
            stop_event.wait(max(0.05, float(interval)))
        log.info("RuntimeHost stopped")


# ------------------------------------------------------------ single instance
def acquire_watchdog_mutex(data_dir: Path) -> Any:
    """Return a mutex handle, or None when another watchdog owns this data dir."""
    if os.name != "nt":
        return True
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    digest = hashlib.sha256(str(Path(data_dir).resolve()).lower().encode("utf-8")).hexdigest()[:20]
    handle = kernel32.CreateMutexW(None, False, f"{MUTEX_PREFIX}{digest}")
    if not handle or ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        return None
    return handle


# ------------------------------------------------------ session end watcher
def install_session_end_watcher(stop_event: threading.Event) -> int:
    """Create a hidden top-level window that stops the watchdog on Windows sign-out.

    Returns the window handle (0 when unavailable / non-Windows).
    """
    if os.name != "nt":
        return 0
    try:
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        lresult = ctypes.c_ssize_t
        wndproc_type = ctypes.WINFUNCTYPE(lresult, ctypes.c_void_p, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        class _WndClassW(ctypes.Structure):
            _fields_ = [
                ("style", wintypes.UINT),
                ("lpfnWndProc", wndproc_type),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", ctypes.c_void_p),
                ("hIcon", ctypes.c_void_p),
                ("hCursor", ctypes.c_void_p),
                ("hbrBackground", ctypes.c_void_p),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
            ]

        def window_proc(hwnd: Any, msg: int, wparam: Any, lparam: Any) -> int:
            if msg == _WM_QUERYENDSESSION:
                stop_event.set()
                return 1
            if msg == _WM_ENDSESSION:
                if wparam:
                    stop_event.set()
                return 0
            return int(user32.DefWindowProcW(hwnd, msg, wparam, lparam))

        user32.DefWindowProcW.argtypes = [ctypes.c_void_p, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = lresult
        user32.RegisterClassW.argtypes = [ctypes.c_void_p]
        user32.RegisterClassW.restype = wintypes.ATOM
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ]
        user32.CreateWindowExW.restype = ctypes.c_void_p
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = ctypes.c_void_p
        user32.GetMessageW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.restype = wintypes.BOOL
        user32.TranslateMessage.argtypes = [ctypes.c_void_p]
        user32.DispatchMessageW.argtypes = [ctypes.c_void_p]
        user32.DispatchMessageW.restype = lresult

        proc = wndproc_type(window_proc)
        hinstance = kernel32.GetModuleHandleW(None)
        class_name = f"RuntimeHostSessionWindow{os.getpid()}"
        ready = threading.Event()
        state: dict[str, int] = {"hwnd": 0}

        def run_window() -> None:
            try:
                wc = _WndClassW()
                wc.lpfnWndProc = proc
                wc.hInstance = hinstance
                wc.lpszClassName = class_name
                if not user32.RegisterClassW(ctypes.byref(wc)) and ctypes.get_last_error() != 1410:
                    ready.set()
                    return
                style = 0x00CF0000  # WS_OVERLAPPEDWINDOW, never shown
                hwnd = user32.CreateWindowExW(0, class_name, "RuntimeHost", style, 0, 0, 0, 0, None, None, hinstance, None)
                if not hwnd:
                    ready.set()
                    return
                state["hwnd"] = int(hwnd)
                _KEEP_ALIVE.append((proc, hwnd, wc, user32))
                ready.set()
                msg = wintypes.MSG()
                while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
            except Exception:  # noqa: BLE001
                ready.set()

        threading.Thread(target=run_window, name="runtimehost-session", daemon=True).start()
        ready.wait(2.0)
        return state["hwnd"]
    except Exception:  # noqa: BLE001
        log.debug("session-end watcher unavailable", exc_info=True)
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="RuntimeHost")
    parser.add_argument("--data-dir", default=None)
    args, _unknown = parser.parse_known_args(argv)
    data_dir = Path(args.data_dir).expanduser().resolve() if args.data_dir else locations.default_data_dir()
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
    except Exception:  # noqa: BLE001
        pass
    setup_logging(data_dir, False)
    mutex = acquire_watchdog_mutex(data_dir)
    if mutex is None:
        log.info("RuntimeHost already running for %s", data_dir)
        return 0
    stop_event = threading.Event()
    install_session_end_watcher(stop_event)
    Watchdog(data_dir).run(stop_event)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
