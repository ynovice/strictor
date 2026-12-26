"""Unit tests for frameless window geometry, resize gestures and maximize/drag state."""
from __future__ import annotations

from strictor.gui.window_chrome import (
    WindowChrome,
    fallback_restore_rect,
    install_drag_adapter,
    resize_rect,
)


class FakeBackend:
    def __init__(self, rect=(100, 80, 1440, 900), work=(0, 0, 1920, 1040), scale=1.0):
        self._rect = tuple(rect)
        self._work = tuple(work)
        self._scale = scale

    def scale(self, hwnd):
        return self._scale

    def rect(self, hwnd):
        return self._rect

    def work_rect(self, hwnd):
        return self._work

    def set_rect(self, hwnd, x, y, w, h, *, resize):
        if resize:
            self._rect = (int(x), int(y), int(w), int(h))
        else:
            self._rect = (int(x), int(y), self._rect[2], self._rect[3])


def make_chrome(rect=(100, 80, 1440, 900), work=(0, 0, 1920, 1040), min_size=(1000, 680), scale=1.0):
    backend = FakeBackend(rect=rect, work=work, scale=scale)
    chrome = WindowChrome(0x1234, min_size=min_size, backend=backend)
    return chrome, backend


def test_resize_rect_edges_keep_opposite_edges_fixed():
    start = (100, 80, 1440, 900)
    assert resize_rect(start, "right", 100, 0, 1000, 680) == (100, 80, 1540, 900)
    assert resize_rect(start, "left", 100, 0, 1000, 680) == (200, 80, 1340, 900)
    assert resize_rect(start, "bottom", 0, 50, 1000, 680) == (100, 80, 1440, 950)
    assert resize_rect(start, "top", 0, 50, 1000, 680) == (100, 130, 1440, 850)
    assert resize_rect(start, "top-left", -20, 10, 1000, 680) == (80, 90, 1460, 890)
    assert resize_rect(start, "bottom-right", 30, 40, 1000, 680) == (100, 80, 1470, 940)


def test_resize_rect_clamps_to_minimum_size():
    start = (100, 80, 1440, 900)
    # Dragging the right edge far left clamps width at min, left edge stays.
    assert resize_rect(start, "right", -2000, 0, 1000, 680) == (100, 80, 1000, 900)
    # Dragging the left edge far right keeps the right edge fixed at min width.
    assert resize_rect(start, "left", 2000, 0, 1000, 680) == (540, 80, 1000, 900)
    assert resize_rect(start, "top", 0, 2000, 1000, 680) == (100, 300, 1440, 680)
    assert resize_rect(start, "bottom", 0, -2000, 1000, 680) == (100, 80, 1440, 680)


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


def test_resize_move_from_handle_gesture_and_seq_ordering():
    chrome, backend = make_chrome(rect=(100, 80, 1440, 900))
    assert chrome.resize_move(1, 1, "right", 1000, 300, 1050, 300) is True
    assert backend.rect(0) == (100, 80, 1490, 900)
    # A stale sequence arriving late is ignored.
    assert chrome.resize_move(1, 1, "right", 1000, 300, 1200, 300) is False
    assert backend.rect(0) == (100, 80, 1490, 900)
    assert chrome.resize_move(1, 2, "right", 1000, 300, 1100, 300) is True
    assert backend.rect(0) == (100, 80, 1540, 900)
    # Dragging the left edge uses the same starting rect, not the intermediate one.
    assert chrome.resize_move(1, 3, "left", 1000, 300, 950, 300) is True
    assert backend.rect(0) == (50, 80, 1490, 900)
    # A new gesture captures a fresh starting rect.
    assert chrome.resize_move(2, 1, "left", 1000, 300, 950, 300) is True
    assert backend.rect(0) == (0, 80, 1540, 900)
    chrome.resize_end()
    assert chrome.resize_move(3, 1, "bottom", 500, 500, 500, 550) is True
    assert backend.rect(0) == (0, 80, 1540, 950)


def test_resize_move_scales_coordinates_and_respects_minimum():
    chrome, backend = make_chrome(rect=(0, 0, 2000, 1200), scale=1.5, min_size=(1000, 680))
    assert chrome.resize_move(1, 1, "left", 100, 100, 200, 100) is True
    # dx = 100 logical * 1.5 = 150 physical; left edge shifts right, right fixed.
    assert backend.rect(0) == (150, 0, 1850, 1200)
    assert chrome.resize_move(2, 1, "top", 100, 100, 100, 2000) is True
    # Clamped to 680 * 1.5 = 1020 physical min height, bottom edge stays at 1200.
    assert backend.rect(0) == (150, 180, 1850, 1020)


def test_resize_ignored_while_maximized():
    chrome, backend = make_chrome()
    chrome.maximize()
    assert chrome.resize_move(1, 1, "right", 0, 0, 100, 0) is False
    assert chrome.maximized is True
    assert backend.rect(0) == (0, 0, 1920, 1040)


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

    from strictor.gui.window_chrome import Win32Backend

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL

    hwnd = user32.CreateWindowExW(
        0, "STATIC", "StrictorChromeTest", 0x80000000,  # WS_POPUP, not visible
        100, 100, 400, 300, None, None, None, None,
    )
    assert hwnd
    try:
        backend = Win32Backend()
        chrome = WindowChrome(hwnd, min_size=(200, 150), backend=backend)
        assert chrome.toggle_maximize() is True
        assert chrome.maximized is True
        # Dragging the maximized window restores the saved normal size.
        chrome.move(150, 130)
        assert chrome.maximized is False
        rx, ry, rw, rh = backend.rect(hwnd)
        assert (rw, rh) == (400, 300)
        assert (rx, ry) == (150, 130)
        # Resize from the right edge grows the window by the drag delta.
        assert chrome.resize_move(1, 1, "right", 1000, 300, 1050, 300) is True
        rx, ry, rw, rh = backend.rect(hwnd)
        assert (rx, ry, rw, rh) == (150, 130, 450, 300)
        chrome.resize_end()
        assert chrome.toggle_maximize() is True
        assert chrome.toggle_maximize() is False
        rx, ry, rw, rh = backend.rect(hwnd)
        assert (rw, rh) == (450, 300)
    finally:
        user32.DestroyWindow(hwnd)
