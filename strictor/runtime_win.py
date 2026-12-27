"""Low-level Windows runtime primitives used by the monitoring core and overlay.

Foreground window, monitors, idle/lock state, screen capture and process/window
actions.  Administrative/installation helpers live in `sysops.py`.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Callable

import psutil

IS_WINDOWS = os.name == "nt"

if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
else:  # pragma: no cover
    user32 = kernel32 = None

SW_MINIMIZE = 6
SW_SHOW = 5
SW_RESTORE = 9
DESKTOP_READOBJECTS = 0x0001
MONITOR_DEFAULTTONEAREST = 2

BROWSER_PROCESSES = frozenset({
    "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "opera_gx.exe",
    "vivaldi.exe", "yandex.exe", "browser.exe", "arc.exe", "chromium.exe", "iexplore.exe",
    "waterfox.exe", "librewolf.exe", "floorp.exe", "zen.exe",
})


def is_browser_process(process: str) -> bool:
    return (process or "").strip().lower() in BROWSER_PROCESSES


@dataclass
class WindowInfo:
    hwnd: int
    pid: int
    process: str
    title: str
    class_name: str = ""


def set_dpi_awareness() -> None:
    if not IS_WINDOWS:
        return
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:  # noqa: BLE001
            try:
                user32.SetProcessDPIAware()
            except Exception:  # noqa: BLE001
                pass


class _RECT(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG), ("right", wt.LONG), ("bottom", wt.LONG)]


class _MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD), ("rcMonitor", _RECT), ("rcWork", _RECT), ("dwFlags", wt.DWORD), ("szDevice", wt.WCHAR * 32),
    ]


def _configure() -> None:
    if not IS_WINDOWS:
        return
    user32.GetForegroundWindow.restype = wt.HWND
    user32.GetWindowTextLengthW.argtypes = [wt.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    user32.GetWindowThreadProcessId.restype = wt.DWORD
    user32.IsWindow.argtypes = [wt.HWND]
    user32.IsWindow.restype = wt.BOOL
    user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wt.BOOL
    user32.IsIconic.argtypes = [wt.HWND]
    user32.IsIconic.restype = wt.BOOL
    user32.OpenInputDesktop.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    user32.OpenInputDesktop.restype = wt.HANDLE
    user32.CloseDesktop.argtypes = [wt.HANDLE]
    user32.CloseDesktop.restype = wt.BOOL
    user32.GetUserObjectInformationW.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)]
    user32.GetUserObjectInformationW.restype = wt.BOOL
    user32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
    user32.MonitorFromWindow.restype = wt.HANDLE
    user32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.c_void_p]
    user32.GetMonitorInfoW.restype = wt.BOOL
    _MONITORENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_RECT), ctypes.c_void_p)
    user32.EnumDisplayMonitors.argtypes = [ctypes.c_void_p, ctypes.c_void_p, _MONITORENUMPROC, ctypes.c_void_p]
    user32.EnumDisplayMonitors.restype = wt.BOOL
    user32.SetForegroundWindow.argtypes = [wt.HWND]
    user32.SetForegroundWindow.restype = wt.BOOL
    user32.keybd_event.argtypes = [wt.BYTE, wt.BYTE, wt.DWORD, ctypes.c_size_t]
    user32.keybd_event.restype = None
    user32.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM), wt.LPARAM]
    user32.EnumWindows.restype = wt.BOOL
    user32.IsWindowVisible.argtypes = [wt.HWND]
    user32.IsWindowVisible.restype = wt.BOOL


_configure()

_PROC_NAME_CACHE: dict[int, tuple[str, float]] = {}


def process_name(pid: int) -> str:
    now = time.time()
    cached = _PROC_NAME_CACHE.get(pid)
    if cached and now - cached[1] < 30:
        return cached[0]
    try:
        name = psutil.Process(pid).name()
    except Exception:  # noqa: BLE001
        name = ""
    if len(_PROC_NAME_CACHE) > 512:
        _PROC_NAME_CACHE.clear()
    _PROC_NAME_CACHE[pid] = (name, now)
    return name


def get_foreground_window() -> WindowInfo | None:
    if not IS_WINDOWS:
        return None
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(max(length + 2, 256))
    user32.GetWindowTextW(hwnd, buf, len(buf))
    title = buf.value.strip()
    cls_buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, cls_buf, len(cls_buf))
    class_name = cls_buf.value.strip()
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return None
    proc = process_name(pid.value)
    return WindowInfo(hwnd=int(hwnd), pid=int(pid.value), process=proc, title=title, class_name=class_name)


def find_app_window_for_pid(pid: int) -> WindowInfo | None:
    """Find the visible top-level window of the app that owns ``pid``.

    Multi-process apps (browsers, Electron) perform work such as audio playback
    in helper child processes that have no window of their own; the app window
    belongs to the root process.  Check the process itself, then walk up
    ancestors of the same executable family until a window is found.
    """
    if not IS_WINDOWS or not pid:
        return None
    win = find_window_for_pid(pid)
    if win is not None:
        return win
    try:
        proc = psutil.Process(int(pid))
        family = (proc.name() or "").strip().lower()
        if not family:
            return None
        seen = {proc.pid}
        for _ in range(8):
            parent = proc.parent()
            if parent is None or parent.pid <= 0 or parent.pid in seen:
                break
            seen.add(parent.pid)
            if (parent.name() or "").strip().lower() != family:
                break
            win = find_window_for_pid(parent.pid)
            if win is not None:
                return win
            proc = parent
    except Exception:  # noqa: BLE001
        return None
    return None


def find_window_for_pid(pid: int) -> WindowInfo | None:
    """Find the main visible top-level window belonging to a process."""
    if not IS_WINDOWS or not pid:
        return None
    try:
        found: list[tuple[int, str, str]] = []
        proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

        def _cb(hwnd: int, _lparam: int) -> bool:
            try:
                if not user32.IsWindowVisible(hwnd):
                    return True
                wpid = wt.DWORD(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
                if int(wpid.value) != int(pid):
                    return True
                length = user32.GetWindowTextLengthW(hwnd)
                title = ""
                if length > 0:
                    buf = ctypes.create_unicode_buffer(max(length + 2, 256))
                    user32.GetWindowTextW(hwnd, buf, len(buf))
                    title = buf.value.strip()
                cls_buf = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(hwnd, cls_buf, len(cls_buf))
                found.append((int(hwnd), title, cls_buf.value.strip()))
            except Exception:  # noqa: BLE001
                pass
            return True

        user32.EnumWindows(proc(_cb), 0)
        if not found:
            return None
        # Prefer a titled, non-minimized window; fall back to any titled/visible one.
        def score(item: tuple[int, str, str]) -> tuple[int, int, int]:
            hwnd, title, _cls = item
            iconic = 1 if user32.IsIconic(hwnd) else 0
            return (0 if title else 1, iconic, -len(title))
        found.sort(key=score)
        hwnd, title, cls_name = found[0]
        return WindowInfo(hwnd=hwnd, pid=int(pid), process=process_name(int(pid)), title=title, class_name=cls_name)
    except Exception:  # noqa: BLE001
        return None


_UNREAD_RE = re.compile(r"^\(\d+\)\s+")


def normalize_title(title: str) -> str:
    t = _UNREAD_RE.sub("", (title or "").strip())
    t = re.sub(r"\s+", " ", t)
    return t[:220]


def get_idle_seconds() -> float:
    if not IS_WINDOWS:
        return 0.0
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]
    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(LASTINPUTINFO)
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    return float((kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0


def is_session_locked() -> bool:
    if not IS_WINDOWS:
        return False
    hdesk = user32.OpenInputDesktop(0, False, DESKTOP_READOBJECTS)
    if not hdesk:
        return False
    try:
        buf = ctypes.create_unicode_buffer(256)
        needed = wt.DWORD(0)
        if not user32.GetUserObjectInformationW(hdesk, 2, buf, ctypes.sizeof(buf), ctypes.byref(needed)):
            return False
        return buf.value.lower() not in ("default", "")
    finally:
        user32.CloseDesktop(hdesk)


def minimize_window(hwnd: int) -> bool:
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        if not user32.IsWindow(hwnd):
            return False
        if user32.IsIconic(hwnd):
            return True
        return bool(user32.ShowWindow(hwnd, SW_MINIMIZE))
    except Exception:  # noqa: BLE001
        return False


def get_monitors() -> list[dict[str, Any]]:
    monitors: list[dict[str, Any]] = []
    if IS_WINDOWS:
        try:
            proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(_RECT), ctypes.c_void_p)

            def _cb(hmon, hdc, lprect, lparam):  # noqa: ANN001
                info = _MONITORINFOEXW()
                info.cbSize = ctypes.sizeof(_MONITORINFOEXW)
                if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                    r = info.rcMonitor
                    monitors.append({"x": int(r.left), "y": int(r.top), "w": int(r.right - r.left), "h": int(r.bottom - r.top), "primary": bool(info.dwFlags & 1)})
                return True
            user32.EnumDisplayMonitors(None, None, proc(_cb), 0)
        except Exception:  # noqa: BLE001
            monitors = []
    if not monitors:
        try:
            sw, sh = int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))
        except Exception:  # noqa: BLE001
            sw, sh = 1920, 1080
        monitors = [{"x": 0, "y": 0, "w": sw, "h": sh, "primary": True}]
    monitors.sort(key=lambda m: (not m["primary"], m["y"], m["x"]))
    return monitors


def primary_monitor() -> dict[str, Any]:
    mons = get_monitors()
    return next((m for m in mons if m["primary"]), mons[0])


def monitor_for_window(hwnd: int) -> dict[str, Any]:
    if IS_WINDOWS and hwnd:
        try:
            hmon = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
            if hmon:
                info = _MONITORINFOEXW()
                info.cbSize = ctypes.sizeof(_MONITORINFOEXW)
                if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                    r = info.rcMonitor
                    return {"x": int(r.left), "y": int(r.top), "w": int(r.right - r.left), "h": int(r.bottom - r.top), "primary": bool(info.dwFlags & 1)}
        except Exception:  # noqa: BLE001
            pass
    return primary_monitor()


def capture_monitor(mon: dict[str, Any]) -> Any:
    from PIL import ImageGrab

    bbox = (mon["x"], mon["y"], mon["x"] + mon["w"], mon["y"] + mon["h"])
    img = ImageGrab.grab(bbox=bbox, all_screens=True)
    return img.convert("RGB")


def capture_for_window(hwnd: int) -> Any:
    return capture_monitor(monitor_for_window(hwnd))


def terminate_process_tree(pid: int, timeout: float = 3.0) -> tuple[bool, str]:
    """Terminate a process and its children. Returns (success, technical code/detail)."""
    if not pid:
        return True, "process_not_running"
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return True, "process_already_exited"
    except Exception as exc:  # noqa: BLE001
        return False, f"access_denied: {exc}"
    procs = []
    try:
        procs = parent.children(recursive=True)
    except Exception:  # noqa: BLE001
        procs = []
    procs.append(parent)
    # Never kill our own agent/CLI accidentally.
    me = os.getpid()
    procs = [p for p in procs if p.pid != me]
    for p in procs:
        try:
            p.terminate()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    _gone, alive = psutil.wait_procs(procs, timeout=max(0.2, float(timeout)))
    for p in alive:
        try:
            p.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    if alive:
        psutil.wait_procs(alive, timeout=2.0)
    still = [p for p in alive if p.is_running() and p.status() != psutil.STATUS_ZOMBIE]
    if still:
        return False, "terminate_failed: " + ",".join(str(p.pid) for p in still)
    return True, "process_terminated"


VK_CONTROL = 0x11
VK_W = 0x57
KEYEVENTF_KEYUP = 0x0002


def _window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(max(length + 2, 256))
    user32.GetWindowTextW(hwnd, buf, len(buf))
    return buf.value


def close_browser_tab(hwnd: int, *, timeout: float = 0.8, after_focus: Callable[[], None] | None = None) -> tuple[bool, str]:
    """Close the active tab of a browser window (Ctrl+W) instead of killing the whole browser."""
    if not IS_WINDOWS or not hwnd:
        return False, "invalid_window"
    try:
        if not user32.IsWindow(hwnd):
            return True, "window_already_closed"
        before = _window_title(hwnd)
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        else:
            user32.ShowWindow(hwnd, SW_SHOW)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.08)
        if after_focus is not None:
            after_focus()
        deadline_fg = time.time() + 0.35
        while time.time() < deadline_fg and user32.GetForegroundWindow() != hwnd:
            time.sleep(0.03)
        if user32.GetForegroundWindow() != hwnd:
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.08)
        if user32.GetForegroundWindow() != hwnd:
            return False, "focus_failed"
        try:
            user32.keybd_event(VK_CONTROL, 0, 0, 0)
            time.sleep(0.02)
            user32.keybd_event(VK_W, 0, 0, 0)
            time.sleep(0.03)
            user32.keybd_event(VK_W, 0, KEYEVENTF_KEYUP, 0)
        finally:
            user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
        deadline = time.time() + max(0.2, float(timeout))
        while time.time() < deadline:
            time.sleep(0.05)
            if not user32.IsWindow(hwnd):
                return True, "tab_closed_window_closed"
            if _window_title(hwnd) != before:
                return True, "tab_closed"
        return False, "tab_not_closed"
    except Exception as exc:  # noqa: BLE001
        return False, f"tab_close_error: {exc}"
