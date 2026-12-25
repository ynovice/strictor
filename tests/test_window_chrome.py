"""Unit tests for frameless window chrome geometry and maximize/drag state."""
from __future__ import annotations

from strictor.gui.window_chrome import (
    HTBOTTOM,
    HTBOTTOMLEFT,
    HTBOTTOMRIGHT,
    HTCLIENT,
    HTLEFT,
    HTRIGHT,
    HTTOP,
    HTTOPLEFT,
    HTTOPRIGHT,
    WM_NCHITTEST,
    WM_SETCURSOR,
    WindowChrome,
    fallback_restore_rect,
    install_drag_adapter,
    resize_hit_test,
)


class FakeBackend:
    def __init__(self, rect=(100, 80, 1440, 900), work=(0, 0, 1920, 1040), scale=1.0):
        self._rect = tuple(rect)
        self._work = tuple(work)
        self._scale = scale
        self._cursor = (500, 100)
        self.cursors: list[int] = []

    def attach(self, chrome):
        self.chrome = chrome

    def scale(self, hwnd):
        return self._scale

    def rect(self, hwnd):
        return self._rect

    def work_rect(self, hwnd):
        return self._work

    def cursor(self):
        return self._cursor

    def set_rect(self, hwnd, x, y, w, h, *, resize):
        if resize:
            self._rect = (int(x), int(y), int(w), int(h))
        else:
            self._rect = (int(x), int(y), self._rect[2], self._rect[3])

    def set_system_cursor(self, hit):
        self.cursors.append(hit)


def make_chrome(rect=(100, 80, 1440, 900), work=(0, 0, 1920, 1040), min_size=(1000, 680), scale=1.0):
    backend = FakeBackend(rect=rect, work=work, scale=scale)
    chrome = WindowChrome(0x1234, min_size=min_size, backend=backend)
    return chrome, backend


def test_resize_hit_test_edges_corners_and_client():
    w, h, b = 1000, 700, 8
    assert resize_hit_test(500, 350, w, h, b) == HTCLIENT
    assert resize_hit_test(0, 350, w, h, b) == HTLEFT
    assert resize_hit_test(w - 1, 350, w, h, b) == HTRIGHT
    assert resize_hit_test(500, 0, w, h, b) == HTTOP
    assert resize_hit_test(500, h - 1, w, h, b) == HTBOTTOM
    assert resize_hit_test(0, 0, w, h, b) == HTTOPLEFT
    assert resize_hit_test(w - 1, 0, w, h, b) == HTTOPRIGHT
    assert resize_hit_test(0, h - 1, w, h, b) == HTBOTTOMLEFT
    assert resize_hit_test(w - 1, h - 1, w, h, b) == HTBOTTOMRIGHT
    assert resize_hit_test(b, b, w, h, b) == HTCLIENT
    assert resize_hit_test(-1, 10, w, h, b) == HTCLIENT


def test_fallback_rect_is_strictly_smaller_than_work_area():
    work = (0, 0, 1920, 1040)
    x, y, w, h = fallback_restore_rect(work, 1000, 680)
    assert 0 < w < work[2] and 0 < h < work[3]
    assert work[0] <= x and x + w <= work[2]
    assert work[1] <= y and y + h <= work[3]


def test_toggle_maximize_saves_and_restores_normal_rect():
    chrome, backend = make_chrome()
    assert chrome.toggle_maximize() is True
    assert backend.rect(0) == (0, 0, 1920, 1040)
    assert chrome.maximized is True
    assert chrome.toggle_maximize() is False
    assert backend.rect(0) == (100, 80, 1440, 900)
    assert chrome.maximized is False


def test_maximize_from_full_work_area_restores_fallback_size():
    work = (0, 0, 1920, 1040)
    chrome, backend = make_chrome(rect=work, work=work)
    chrome.maximize()
    assert backend.rect(0) == work
    chrome.restore()
    x, y, w, h = backend.rect(0)
    assert 0 < w < work[2] and 0 < h < work[3]
    assert w >= 1000 and h >= 680


def test_drag_from_maximized_restores_size_and_follows_pointer():
    chrome, backend = make_chrome()
    chrome.maximize()
    # Drag-region coordinates include the grab offset inside the old window.
    chrome.move(640, 120)
    assert chrome.maximized is False
    assert backend.rect(0) == (640, 120, 1440, 900)
    # Subsequent moves only reposition the already-restored window.
    chrome.move(700, 160)
    assert backend.rect(0) == (700, 160, 1440, 900)


def test_drag_from_startup_fullscreen_uses_smaller_fallback():
    work = (0, 0, 1600, 900)
    chrome, backend = make_chrome(rect=work, work=work)
    chrome.move(10, 10)
    x, y, w, h = backend.rect(0)
    assert chrome.maximized is False
    assert (x, y) == (10, 10)
    assert 0 < w < work[2] and 0 < h < work[3]


def test_move_scales_logical_coordinates():
    work = (0, 0, 2880, 1800)
    chrome, backend = make_chrome(rect=(0, 0, 1440, 900), work=work, scale=1.5)
    chrome.move(100, 50)
    assert backend.rect(0) == (150, 75, 1440, 900)


def test_nchittest_returns_resize_codes_only_when_normal():
    chrome, backend = make_chrome(rect=(100, 80, 1000, 700), work=(0, 0, 1920, 1040))
    # Point 2px inside the left border, relative to screen.
    lp = ((80 + 350) << 16) | ((100 + 2) & 0xFFFF)
    assert chrome._on_message(0, WM_NCHITTEST, 0, lp) == HTLEFT
    # Center of the window delegates to the default window procedure.
    lp_center = ((80 + 350) << 16) | ((100 + 500) & 0xFFFF)
    assert chrome._on_message(0, WM_NCHITTEST, 0, lp_center) is None
    chrome.maximize()
    assert chrome._on_message(0, WM_NCHITTEST, 0, lp) == HTCLIENT


def test_setcursor_uses_system_resize_cursor():
    chrome, backend = make_chrome()
    assert chrome._on_message(0x1234, WM_SETCURSOR, 0x1234, HTLEFT) == 1
    assert backend.cursors == [HTLEFT]


def test_drag_adapter_routes_move_through_chrome():
    class FakeWindow:
        def __init__(self):
            self.calls = []

        def move(self, x, y):
            self.calls.append(("orig", x, y))

    class FakeChrome:
        def __init__(self):
            self.calls = []

        def move(self, x, y):
            self.calls.append((x, y))

    win = FakeWindow()
    holder = {"chrome": None}
    install_drag_adapter(win, lambda: holder["chrome"])
    win.move(1, 2)
    assert win.calls == [("orig", 1, 2)]
    chrome = FakeChrome()
    holder["chrome"] = chrome
    win.move(3, 4)
    assert chrome.calls == [(3, 4)]


def test_win32_backend_on_hidden_native_window():
    """Exercise the real Win32 backend on an invisible test window (no UI)."""
    import ctypes
    import os
    from ctypes import wintypes

    import pytest

    if os.name != "nt":
        pytest.skip("Windows only")

    from strictor.gui.window_chrome import WS_THICKFRAME, Win32Backend

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = ctypes.c_ssize_t

    hwnd = user32.CreateWindowExW(
        0, "STATIC", "StrictorChromeTest", 0x80000000,  # WS_POPUP, not visible
        100, 100, 400, 300, None, None, None, None,
    )
    assert hwnd
    try:
        backend = Win32Backend()
        chrome = WindowChrome(hwnd, min_size=(200, 150), backend=backend)
        assert int(user32.GetWindowLongW(hwnd, -16)) & WS_THICKFRAME
        left_lp = ((100 + 150) << 16) | ((100 + 2) & 0xFFFF)
        assert int(user32.SendMessageW(hwnd, WM_NCHITTEST, 0, left_lp)) == HTLEFT
        top_left_lp = ((100 + 2) << 16) | ((100 + 2) & 0xFFFF)
        assert int(user32.SendMessageW(hwnd, WM_NCHITTEST, 0, top_left_lp)) == HTTOPLEFT
        assert chrome.toggle_maximize() is True
        assert chrome.maximized is True
        # Dragging the maximized window restores the saved normal size.
        chrome.move(150, 130)
        assert chrome.maximized is False
        rx, ry, rw, rh = backend.rect(hwnd)
        assert (rw, rh) == (400, 300)
        assert (rx, ry) == (150, 130)
        assert chrome.toggle_maximize() is True
        assert chrome.toggle_maximize() is False
        rx, ry, rw, rh = backend.rect(hwnd)
        assert (rw, rh) == (400, 300)
    finally:
        user32.DestroyWindow(hwnd)
