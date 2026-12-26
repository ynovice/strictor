"""Native window geometry for the frameless desktop window.

The frameless WebView2 window is covered edge-to-edge by its child web view,
so native WM_NCHITTEST resize borders on the top-level Win32 window never see
the pointer. Resize handles therefore live in the web UI (pointer events with
CSS resize cursors); this module owns the actual geometry operations:

* programmatic resizing from a handle gesture (with minimum size clamping);
* maximize/restore to the monitor work area with a saved restore rectangle;
* dragging a maximized/full-work-area window restores it to a smaller size
  (the saved normal size, or a sensible fallback when no normal size exists).

The state machine is testable through a small backend protocol; the Win32
backend is the only place that talks to user32.
"""
from __future__ import annotations

import ctypes
import logging
import os
import threading
from typing import Any, Callable, Protocol

SWP_NOSIZE = 0x0001
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040

MONITOR_DEFAULTTONEAREST = 2
SPI_GETWORKAREA = 0x0030

log = logging.getLogger("strictor.gui.chrome")


def _fills_rect(inner: tuple[int, int, int, int], outer: tuple[int, int, int, int], tol: int = 2) -> bool:
    """True when ``inner`` covers ``outer`` (within tolerance)."""
    ix, iy, iw, ih = inner
    ox, oy, ow, oh = outer
    return (
        ix <= ox + tol
        and iy <= oy + tol
        and ix + iw >= ox + ow - tol
        and iy + ih >= oy + oh - tol
    )


def fallback_restore_rect(
    work: tuple[int, int, int, int],
    min_w: int = 1000,
    min_h: int = 680,
) -> tuple[int, int, int, int]:
    """A comfortable normal window rect that is strictly smaller than ``work``."""
    wx, wy, ww, wh = work
    max_w = max(200, ww - 48)
    max_h = max(200, wh - 48)
    w = min(max(int(min_w), int(round(ww * 0.8))), max_w)
    h = min(max(int(min_h), int(round(wh * 0.8))), max_h)
    x = wx + max(0, (ww - w) // 2)
    y = wy + max(0, (wh - h) // 2)
    return (int(x), int(y), int(w), int(h))


def resize_rect(
    rect: tuple[int, int, int, int],
    direction: str,
    dx: int,
    dy: int,
    min_w: int,
    min_h: int,
) -> tuple[int, int, int, int]:
    """Apply a handle drag delta to a starting rect, keeping opposite edges fixed."""
    x, y, w, h = rect
    d = (direction or "").lower()
    if "left" in d:
        new_w = max(int(min_w), w - dx)
        x = x + w - new_w
        w = new_w
    elif "right" in d:
        w = max(int(min_w), w + dx)
    if "top" in d:
        new_h = max(int(min_h), h - dy)
        y = y + h - new_h
        h = new_h
    elif "bottom" in d:
        h = max(int(min_h), h + dy)
    return (int(round(x)), int(round(y)), int(round(w)), int(round(h)))


def install_drag_adapter(window: Any, chrome_getter: Callable[[], Any]) -> None:
    """Route pywebview's drag-region ``window.move`` calls through WindowChrome.

    pywebview's drag-region script computes absolute logical window coordinates
    and calls ``window.move(x, y)``. Intercepting that single entry point keeps
    drag-from-maximized restoration in one place and preserves normal dragging.
    """
    original_move = window.move

    def move(x: Any, y: Any) -> None:
        chrome = chrome_getter()
        if chrome is not None:
            chrome.move(x, y)
            return
        original_move(x, y)

    window.move = move


class ChromeBackend(Protocol):
    def scale(self, hwnd: int) -> float: ...
    def rect(self, hwnd: int) -> tuple[int, int, int, int]: ...
    def work_rect(self, hwnd: int) -> tuple[int, int, int, int]: ...
    def set_rect(self, hwnd: int, x: int, y: int, w: int, h: int, *, resize: bool) -> None: ...


class WindowChrome:
    """Frameless window geometry state and operations."""

    def __init__(
        self,
        hwnd: int,
        *,
        min_size: tuple[int, int] = (1000, 680),
        backend: ChromeBackend | None = None,
    ):
        self.hwnd = int(hwnd)
        self._min_size = (int(min_size[0]), int(min_size[1]))
        self._backend: ChromeBackend = backend or Win32Backend()
        self._lock = threading.RLock()
        self.maximized = False
        self._restore_rect: tuple[int, int, int, int] | None = None
        self._resize_gesture: int | None = None
        self._resize_start_rect: tuple[int, int, int, int] | None = None
        self._resize_last_seq = -1
        self._highest_resize_gesture = 0

    # ------------------------------------------------------------- helpers
    def _scale(self) -> float:
        try:
            scale = float(self._backend.scale(self.hwnd))
            return scale if scale > 0 else 1.0
        except Exception:  # noqa: BLE001
            return 1.0

    def _min_rect_size(self) -> tuple[int, int]:
        scale = self._scale()
        return max(1, int(round(self._min_size[0] * scale))), max(1, int(round(self._min_size[1] * scale)))

    def _rect(self) -> tuple[int, int, int, int]:
        return self._backend.rect(self.hwnd)

    def _work_rect(self) -> tuple[int, int, int, int]:
        return self._backend.work_rect(self.hwnd)

    def _restore_size(self) -> tuple[int, int]:
        work = self._work_rect()
        min_w, min_h = self._min_rect_size()
        saved = self._restore_rect
        if saved is not None and saved[2] > 0 and saved[3] > 0 and not _fills_rect(saved, work):
            return int(saved[2]), int(saved[3])
        fb = fallback_restore_rect(work, min_w, min_h)
        return fb[2], fb[3]

    # ------------------------------------------------------------- maximize
    def toggle_maximize(self) -> bool:
        with self._lock:
            if self.maximized:
                self.restore()
                return False
            self.maximize()
            return True

    def maximize(self) -> None:
        with self._lock:
            if self.maximized:
                return
            current = self._rect()
            work = self._work_rect()
            # Only a window that is not already full-work-area gives a meaningful
            # restore geometry. A window launched fullscreen uses the fallback size.
            self._restore_rect = None if _fills_rect(current, work) else current
            self._backend.set_rect(self.hwnd, work[0], work[1], work[2], work[3], resize=True)
            self.maximized = True
            log.debug("window maximized work=%s restore=%s", work, self._restore_rect)

    def restore(self) -> None:
        with self._lock:
            if not self.maximized:
                return
            work = self._work_rect()
            saved = self._restore_rect
            if saved is not None and saved[2] > 0 and saved[3] > 0 and not _fills_rect(saved, work):
                target = saved
            else:
                min_w, min_h = self._min_rect_size()
                target = fallback_restore_rect(work, min_w, min_h)
            self._backend.set_rect(self.hwnd, target[0], target[1], target[2], target[3], resize=True)
            self._restore_rect = None
            self.maximized = False
            log.debug("window restored rect=%s", target)

    def move(self, logical_x: float, logical_y: float) -> None:
        """Move the window by drag-region coordinates (logical/CSS pixels).

        Dragging a maximized (or full-work-area) window restores it to its
        normal size first, keeping the grab point under the cursor because the
        top-left position sent by the drag region already carries the pointer
        offset inside the old window.
        """
        with self._lock:
            scale = self._scale()
            x = int(round(float(logical_x) * scale))
            y = int(round(float(logical_y) * scale))
            current = self._rect()
            work = self._work_rect()
            full = self.maximized or _fills_rect(current, work)
            if full:
                w, h = self._restore_size()
                self._backend.set_rect(self.hwnd, x, y, w, h, resize=True)
                self.maximized = False
                self._restore_rect = None
                log.debug("window dragged from fullscreen -> rect=(%s, %s, %s, %s)", x, y, w, h)
            else:
                self._backend.set_rect(self.hwnd, x, y, 0, 0, resize=False)

    # ------------------------------------------------------------- resize
    def resize_move(
        self,
        gesture: int,
        seq: int,
        direction: str,
        start_x: float,
        start_y: float,
        cur_x: float,
        cur_y: float,
    ) -> bool:
        """Resize from a UI handle drag; all coordinates are logical/CSS pixels."""
        with self._lock:
            if self.maximized:
                return False
            try:
                gesture_i = int(gesture)
                seq_i = int(seq)
            except (TypeError, ValueError):
                return False
            if gesture_i < self._highest_resize_gesture:
                return False
            self._highest_resize_gesture = max(self._highest_resize_gesture, gesture_i)
            if self._resize_gesture != gesture_i or self._resize_start_rect is None:
                self._resize_gesture = gesture_i
                self._resize_start_rect = self._rect()
                self._resize_last_seq = -1
            if seq_i <= self._resize_last_seq:
                return False
            self._resize_last_seq = seq_i
            scale = self._scale()
            dx = int(round((float(cur_x) - float(start_x)) * scale))
            dy = int(round((float(cur_y) - float(start_y)) * scale))
            min_w, min_h = self._min_rect_size()
            target = resize_rect(self._resize_start_rect, direction, dx, dy, min_w, min_h)
            if target != self._rect():
                self._backend.set_rect(self.hwnd, target[0], target[1], target[2], target[3], resize=True)
            return True

    def resize_end(self) -> None:
        with self._lock:
            self._resize_gesture = None
            self._resize_start_rect = None
            self._resize_last_seq = -1


class Win32Backend:
    """user32 implementation of WindowChrome's native geometry operations."""

    def __init__(self) -> None:
        self._user32 = ctypes.WinDLL("user32", use_last_error=True) if os.name == "nt" else None
        if os.name == "nt":
            self._configure()

    def _configure(self) -> None:
        from ctypes import wintypes

        u = self._user32
        assert u is not None

        self._RECT = type("RECT", (ctypes.Structure,), {
            "_fields_": [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG), ("bottom", wintypes.LONG)],
        })
        self._POINT = type("POINT", (ctypes.Structure,), {
            "_fields_": [("x", wintypes.LONG), ("y", wintypes.LONG)],
        })
        self._MONITORINFO = type("MONITORINFO", (ctypes.Structure,), {
            "_fields_": [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", self._RECT),
                ("rcWork", self._RECT),
                ("dwFlags", wintypes.DWORD),
            ],
        })

        u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(self._RECT)]
        u.GetWindowRect.restype = wintypes.BOOL
        u.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        u.MonitorFromWindow.restype = wintypes.HANDLE
        u.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(self._MONITORINFO)]
        u.GetMonitorInfoW.restype = wintypes.BOOL
        u.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
        u.SystemParametersInfoW.restype = wintypes.BOOL
        u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        u.SetWindowPos.restype = wintypes.BOOL
        u.GetDpiForWindow.argtypes = [wintypes.HWND]
        u.GetDpiForWindow.restype = wintypes.UINT

    def scale(self, hwnd: int) -> float:
        try:
            dpi = int(self._user32.GetDpiForWindow(hwnd)) if os.name == "nt" else 96
            return (dpi / 96.0) if dpi > 0 else 1.0
        except Exception:  # noqa: BLE001
            return 1.0

    def rect(self, hwnd: int) -> tuple[int, int, int, int]:
        if os.name != "nt":
            return (0, 0, 0, 0)
        rc = self._RECT()
        if not self._user32.GetWindowRect(hwnd, ctypes.byref(rc)):
            raise OSError(f"GetWindowRect failed: {ctypes.get_last_error()}")
        return (int(rc.left), int(rc.top), int(rc.right - rc.left), int(rc.bottom - rc.top))

    def work_rect(self, hwnd: int) -> tuple[int, int, int, int]:
        if os.name != "nt":
            return (0, 0, 1920, 1080)
        try:
            hmon = self._user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
            if hmon:
                info = self._MONITORINFO()
                info.cbSize = ctypes.sizeof(self._MONITORINFO)
                if self._user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                    r = info.rcWork
                    return (int(r.left), int(r.top), int(r.right - r.left), int(r.bottom - r.top))
        except Exception:  # noqa: BLE001
            pass
        rc = self._RECT()
        if self._user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rc), 0):
            return (int(rc.left), int(rc.top), int(rc.right - rc.left), int(rc.bottom - rc.top))
        return (0, 0, 1920, 1080)

    def set_rect(self, hwnd: int, x: int, y: int, w: int, h: int, *, resize: bool) -> None:
        if os.name != "nt":
            return
        flags = SWP_NOZORDER | SWP_NOACTIVATE | SWP_SHOWWINDOW
        if not resize:
            flags |= SWP_NOSIZE
        if not self._user32.SetWindowPos(
            hwnd, 0, int(x), int(y), int(w) if resize else 0, int(h) if resize else 0, flags
        ):
            raise OSError(f"SetWindowPos failed: {ctypes.get_last_error()}")
