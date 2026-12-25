"""Native window-chrome behaviour for the frameless desktop window.

Owns everything that belongs to the top-level Win32 window rather than the web
UI or the business bridge:

* invisible resize borders with proper resize cursors (WM_NCHITTEST / WM_SETCURSOR);
* maximize/restore to the monitor work area with a saved restore rectangle;
* dragging a maximized/full-work-area window restores it to a smaller size
  (the saved normal size, or a sensible fallback when no normal size exists).

The geometry/state logic is testable through a small backend protocol; the
Win32 backend is the only place that talks to user32/comctl32.
"""
from __future__ import annotations

import ctypes
import logging
import os
import threading
from typing import Any, Callable, Protocol

# Hit-test results (winuser.h)
HTCLIENT = 1
HTLEFT = 10
HTRIGHT = 11
HTTOP = 12
HTTOPLEFT = 13
HTTOPRIGHT = 14
HTBOTTOM = 15
HTBOTTOMLEFT = 16
HTBOTTOMRIGHT = 17
RESIZE_HIT_CODES = frozenset({
    HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT, HTTOPRIGHT, HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT,
})

WM_NCHITTEST = 0x0084
WM_SETCURSOR = 0x0020
WM_NCCALCSIZE = 0x0083
WM_NCDESTROY = 0x0082
WM_GETMINMAXINFO = 0x0024

GWL_STYLE = -16
WS_THICKFRAME = 0x00040000

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040

MONITOR_DEFAULTTONEAREST = 2
SPI_GETWORKAREA = 0x0030

_CURSOR_RESOURCE_IDS = {
    HTLEFT: 32644,       # IDC_SIZEWE
    HTRIGHT: 32644,
    HTTOP: 32645,        # IDC_SIZENS
    HTBOTTOM: 32645,
    HTTOPLEFT: 32642,    # IDC_SIZENWSE
    HTBOTTOMRIGHT: 32642,
    HTTOPRIGHT: 32643,   # IDC_SIZENESW
    HTBOTTOMLEFT: 32643,
}

log = logging.getLogger("strictor.gui.chrome")


def resize_hit_test(x: int, y: int, width: int, height: int, border: int) -> int:
    """Return the Win32 hit-test code for a point inside a resizable window.

    ``border`` is the invisible resize edge thickness in the same coordinates
    as ``x/y/width/height``. Points outside the window are not resize zones.
    """
    if width <= 0 or height <= 0 or border <= 0:
        return HTCLIENT
    if x < 0 or y < 0 or x >= width or y >= height:
        return HTCLIENT
    left = x < border
    right = x >= width - border
    top = y < border
    bottom = y >= height - border
    if top and left:
        return HTTOPLEFT
    if top and right:
        return HTTOPRIGHT
    if bottom and left:
        return HTBOTTOMLEFT
    if bottom and right:
        return HTBOTTOMRIGHT
    if left:
        return HTLEFT
    if right:
        return HTRIGHT
    if top:
        return HTTOP
    if bottom:
        return HTBOTTOM
    return HTCLIENT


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
    def attach(self, chrome: "WindowChrome") -> None: ...
    def scale(self, hwnd: int) -> float: ...
    def rect(self, hwnd: int) -> tuple[int, int, int, int]: ...
    def work_rect(self, hwnd: int) -> tuple[int, int, int, int]: ...
    def cursor(self) -> tuple[int, int]: ...
    def set_rect(self, hwnd: int, x: int, y: int, w: int, h: int, *, resize: bool) -> None: ...
    def set_system_cursor(self, hit: int) -> None: ...


class WindowChrome:
    """Frameless window chrome state and operations."""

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
        self._backend.attach(self)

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

    # ------------------------------------------------------------- messages
    def _on_message(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int | None:
        if msg == WM_NCHITTEST:
            if self.maximized:
                return HTCLIENT
            sx = ctypes.c_short(lparam & 0xFFFF).value
            sy = ctypes.c_short((lparam >> 16) & 0xFFFF).value
            rx, ry, rw, rh = self._rect()
            border = max(6, int(round(8 * self._scale())))
            hit = resize_hit_test(sx - rx, sy - ry, rw, rh, border)
            return hit if hit != HTCLIENT else None
        if msg == WM_SETCURSOR:
            if (wparam & 0xFFFF) == (self.hwnd & 0xFFFF):
                hit = lparam & 0xFFFF
                if hit in RESIZE_HIT_CODES:
                    self._backend.set_system_cursor(hit)
                    return 1
            return None
        return None


class Win32Backend:
    """user32/comctl32 implementation of WindowChrome's native operations."""

    _SUBCLASS_ID = 0x53545201  # 'STR' + 1

    def __init__(self) -> None:
        self._user32 = ctypes.WinDLL("user32", use_last_error=True) if os.name == "nt" else None
        self._comctl32 = ctypes.WinDLL("comctl32", use_last_error=True) if os.name == "nt" else None
        self._chrome: WindowChrome | None = None
        self._hwnd = 0
        self._subclass_proc: Any = None
        self._cursors: dict[int, Any] = {}
        if os.name == "nt":
            self._configure()

    def _configure(self) -> None:
        from ctypes import wintypes

        u = self._user32
        c = self._comctl32
        assert u is not None and c is not None

        self._SubclassProc = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t,
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
            ctypes.c_size_t,
            ctypes.c_size_t,
        )
        self._RECT = type("RECT", (ctypes.Structure,), {
            "_fields_": [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG), ("bottom", wintypes.LONG)],
        })
        self._POINT = type("POINT", (ctypes.Structure,), {
            "_fields_": [("x", wintypes.LONG), ("y", wintypes.LONG)],
        })
        self._MINMAXINFO = type("MINMAXINFO", (ctypes.Structure,), {
            "_fields_": [
                ("ptReserved", self._POINT),
                ("ptMaxSize", self._POINT),
                ("ptMaxPosition", self._POINT),
                ("ptMinTrackSize", self._POINT),
                ("ptMaxTrackSize", self._POINT),
            ],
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
        u.GetCursorPos.argtypes = [ctypes.POINTER(self._POINT)]
        u.GetCursorPos.restype = wintypes.BOOL
        u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        u.SetWindowPos.restype = wintypes.BOOL
        u.GetDpiForWindow.argtypes = [wintypes.HWND]
        u.GetDpiForWindow.restype = wintypes.UINT
        u.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
        u.LoadCursorW.restype = wintypes.HANDLE
        u.SetCursor.argtypes = [wintypes.HANDLE]
        u.SetCursor.restype = wintypes.HANDLE

        get_long = getattr(u, "GetWindowLongPtrW", None) or u.GetWindowLongW
        set_long = getattr(u, "SetWindowLongPtrW", None) or u.SetWindowLongW
        get_long.argtypes = [wintypes.HWND, ctypes.c_int]
        get_long.restype = ctypes.c_ssize_t
        set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        set_long.restype = ctypes.c_ssize_t
        self._get_long = get_long
        self._set_long = set_long

        c.SetWindowSubclass.argtypes = [wintypes.HWND, self._SubclassProc, ctypes.c_size_t, ctypes.c_size_t]
        c.SetWindowSubclass.restype = wintypes.BOOL
        c.RemoveWindowSubclass.argtypes = [wintypes.HWND, self._SubclassProc, ctypes.c_size_t]
        c.RemoveWindowSubclass.restype = wintypes.BOOL
        c.DefSubclassProc.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        c.DefSubclassProc.restype = ctypes.c_ssize_t

    # ------------------------------------------------------------- attach
    def attach(self, chrome: WindowChrome) -> None:
        self._chrome = chrome
        self._hwnd = chrome.hwnd
        if os.name != "nt":
            return
        assert self._comctl32 is not None and self._user32 is not None
        self._subclass_proc = self._SubclassProc(self._wndproc)
        ok = self._comctl32.SetWindowSubclass(
            self._hwnd, self._subclass_proc, self._SUBCLASS_ID, 0
        )
        if not ok:
            raise OSError(f"SetWindowSubclass failed: {ctypes.get_last_error()}")
        # Give the popup an (invisible via WM_NCCALCSIZE) thick frame so the
        # system sizing loop and resize semantics are available.
        style = int(self._get_long(self._hwnd, GWL_STYLE))
        self._set_long(self._hwnd, GWL_STYLE, style | WS_THICKFRAME)
        self._user32.SetWindowPos(
            self._hwnd, 0, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )

    def _wndproc(self, hwnd: int, msg: int, wparam: int, lparam: int, _uid: int, _ref: int) -> int:
        assert self._comctl32 is not None
        if msg == WM_NCDESTROY:
            result = self._comctl32.DefSubclassProc(hwnd, msg, wparam, lparam)
            self._comctl32.RemoveWindowSubclass(hwnd, self._subclass_proc, self._SUBCLASS_ID)
            return result
        if msg == WM_NCCALCSIZE and wparam:
            return 0
        if msg == WM_GETMINMAXINFO:
            result = self._comctl32.DefSubclassProc(hwnd, msg, wparam, lparam)
            try:
                if lparam and self._chrome is not None:
                    info = ctypes.cast(ctypes.c_void_p(lparam), ctypes.POINTER(self._MINMAXINFO)).contents
                    min_w, min_h = self._chrome._min_rect_size()
                    info.ptMinTrackSize.x = min_w
                    info.ptMinTrackSize.y = min_h
            except Exception:  # noqa: BLE001
                log.debug("WM_GETMINMAXINFO update failed", exc_info=True)
            return result
        if self._chrome is not None:
            try:
                handled = self._chrome._on_message(hwnd, msg, wparam, lparam)
            except Exception:  # noqa: BLE001
                log.exception("window chrome message 0x%04x failed", msg)
                handled = None
            if handled is not None:
                return int(handled)
        return self._comctl32.DefSubclassProc(hwnd, msg, wparam, lparam)

    # ------------------------------------------------------------- geometry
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

    def cursor(self) -> tuple[int, int]:
        if os.name != "nt":
            return (0, 0)
        pt = self._POINT()
        if self._user32.GetCursorPos(ctypes.byref(pt)):
            return (int(pt.x), int(pt.y))
        return (0, 0)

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

    def set_system_cursor(self, hit: int) -> None:
        if os.name != "nt" or hit not in _CURSOR_RESOURCE_IDS:
            return
        handle = self._cursors.get(hit)
        if handle is None:
            handle = self._user32.LoadCursorW(None, ctypes.c_void_p(_CURSOR_RESOURCE_IDS[hit]))
            if not handle:
                return
            self._cursors[hit] = handle
        self._user32.SetCursor(handle)
