"""Desktop UI shell: a frameless WebView2 window powered by pywebview."""
from __future__ import annotations

import logging
import os
import sys
import threading
from pathlib import Path
from typing import Any

from .bridge import WINDOW_TITLE, GuiBridge
from .server import WEB_DIR, start_static_server

log = logging.getLogger("strictor.gui")

ICON_PATH = WEB_DIR / "img" / "icon.png"
ICON_ICO = WEB_DIR / "img" / "icon.ico"


def _set_app_id() -> None:
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Strictor.Desktop.1")
        except Exception:  # noqa: BLE001
            pass


def _make_tray(bridge: GuiBridge) -> Any:
    """Create the pystray icon (returns None when unavailable)."""
    try:
        import pystray
        from PIL import Image
    except Exception:  # noqa: BLE001
        return None
    try:
        image = Image.open(ICON_PATH)
    except Exception:  # noqa: BLE001
        return None

    def on_open(icon: Any, item: Any) -> None:
        bridge.show_window()

    def on_exit(icon: Any, item: Any) -> None:
        bridge.win_exit()

    menu = pystray.Menu(
        pystray.MenuItem("Открыть Strictor", on_open, default=True),
        pystray.MenuItem("Свернуть в трей", lambda icon, item: bridge.hide_to_tray()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Выйти из интерфейса", on_exit),
    )
    try:
        icon = pystray.Icon("strictor-desktop", image, WINDOW_TITLE, menu)
        return icon
    except Exception:  # noqa: BLE001
        return None


def _work_area() -> tuple[int, int] | None:
    """Logical work area of the primary monitor (for clamping the initial window)."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        rect = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
            return int(rect.right - rect.left), int(rect.bottom - rect.top)
    except Exception:  # noqa: BLE001
        pass
    return None


def _center_window(title: str) -> None:
    """Move the window into the visible work area.

    pywebview/WinForms centres the form using the physical screen size while the
    process is DPI-unaware, so on scaled displays (125%, 150%) a 1440x900 window
    ends up partly off-screen. Re-centre it in the virtualized coordinate space.
    """
    if os.name != "nt":
        return
    try:
        import ctypes
        import time
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.FindWindowW.restype = wintypes.HWND
        hwnd = None
        for _ in range(60):
            hwnd = user32.FindWindowW(None, title)
            if hwnd:
                break
            time.sleep(0.05)
        if not hwnd:
            return
        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return
        ww, wh = rect.right - rect.left, rect.bottom - rect.top
        area = wintypes.RECT()
        if not user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0):
            return
        aw, ah = area.right - area.left, area.bottom - area.top
        if rect.left >= area.left and rect.top >= area.top and rect.left + ww <= area.left + aw and rect.top + wh <= area.top + ah:
            return  # already fully visible
        x = area.left + max(0, (aw - ww) // 2)
        y = area.top + max(0, (ah - wh) // 2)
        user32.SetWindowPos(hwnd, wintypes.HWND(0), int(x), int(y), 0, 0, 0x0001 | 0x0004 | 0x0010)
    except Exception:  # noqa: BLE001
        pass


def _center_async() -> None:
    threading.Thread(target=_center_window, args=(WINDOW_TITLE,), name="strictor-gui-center", daemon=True).start()


def _attach_window_chrome(bridge: GuiBridge, window: Any, min_size: tuple[int, int]) -> None:
    """Wait for the native window and install frameless resize/maximize chrome.

    SetWindowSubclass must run on the window's owning UI thread, so the actual
    attachment is marshalled through the WinForms form (window.native.Invoke).
    """
    if os.name != "nt" or bridge.chrome is not None:
        return
    try:
        import ctypes
        import time
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.FindWindowW.restype = wintypes.HWND
        hwnd = 0
        for _ in range(240):
            if bridge.quitting:
                return
            hwnd = int(user32.FindWindowW(None, WINDOW_TITLE) or 0)
            if hwnd:
                break
            time.sleep(0.05)
        if not hwnd:
            log.warning("window chrome not attached: window %r not found", WINDOW_TITLE)
            bridge.client_log("warn", "Window chrome not attached: window not found", "app.py", 0, 0)
            return
        if bridge.chrome is not None:
            return
        native = getattr(window, "native", None)
        result: dict[str, Any] = {}

        def install() -> None:
            try:
                if bridge.chrome is not None:
                    return
                from .window_chrome import WindowChrome

                chrome = WindowChrome(hwnd, min_size=min_size)
                bridge.attach_chrome(chrome)
                result["ok"] = True
            except Exception as exc:  # noqa: BLE001
                result["error"] = exc

        if native is not None:
            from System import Func, Type

            native.Invoke(Func[Type](install))
        else:
            install()
        err = result.get("error")
        if err is not None:
            raise RuntimeError(str(err)) from err
        if result.get("ok"):
            msg = f"Window chrome attached hwnd={hwnd} min_size={min_size}"
            log.info(msg)
            bridge.client_log("info", msg, "app.py", 0, 0)
    except Exception as exc:  # noqa: BLE001
        log.exception("failed to attach window chrome")
        bridge.client_log("error", f"Window chrome attach failed: {exc}", "app.py", 0, 0)


def _attach_chrome_async(bridge: GuiBridge, window: Any, min_size: tuple[int, int]) -> None:
    if os.name != "nt" or bridge.chrome is not None:
        return
    threading.Thread(
        target=_attach_window_chrome,
        args=(bridge, window, min_size),
        name="strictor-gui-chrome",
        daemon=True,
    ).start()


def _agent_watchdog(bridge: GuiBridge, data_path: Path) -> None:
    """Keep the background agent alive while the UI is running (no Task Scheduler)."""
    while not bridge.quitting:
        time.sleep(12.0)
        if bridge.quitting:
            break
        try:
            from ..client import ping
            from ..core.setup import is_configured
            from .agent_boot import ensure_agent

            if is_configured(data_path) and not ping(data_path, timeout=0.4):
                ensure_agent(data_path, timeout=8.0)
        except Exception:  # noqa: BLE001
            log.debug("agent watchdog skipped", exc_info=True)


def run_gui(
    data_dir: str | os.PathLike[str],
    *,
    allow_agent: bool = True,
    allow_tray: bool = True,
    width: int = 1440,
    height: int = 900,
    debug: bool = False,
    install_mode: bool = False,
    start_minimized: bool = False,
) -> int:
    data_path = Path(data_dir)
    _set_app_id()
    # Let the agent keep the same data directory; the GUI itself never writes signed files.
    try:
        os.environ.setdefault("STRICTOR_GUI", "1")
    except Exception:  # noqa: BLE001
        pass
    try:
        import webview
    except Exception as exc:  # noqa: BLE001
        print(f"Strictor UI: не удалось загрузить pywebview ({exc}). Установите зависимости: pip install -r requirements.txt", file=sys.stderr)
        return 1
    # Debug aid for UI automation: opt-in WebView2 remote debugging port (not set in normal runs).
    dbg_port = os.environ.get("STRICTOR_UI_REMOTE_DEBUG")
    if dbg_port:
        try:
            webview.settings["REMOTE_DEBUGGING_PORT"] = int(dbg_port)
        except Exception:  # noqa: BLE001
            pass

    log_path = data_path / "gui.log"
    bridge = GuiBridge(data_path, allow_agent=allow_agent, log_path=log_path, install_mode=install_mode)
    server, url = start_static_server()
    w, h = int(width), int(height)
    area = _work_area()
    if area:
        min_w = 960 if install_mode else 1000
        min_h = 660 if install_mode else 680
        w = max(min_w, min(w, area[0] - 48))
        h = max(min_h, min(h, area[1] - 32))
    hidden_start = bool(start_minimized and allow_tray)
    min_size = (min(1180, w), min(700, h)) if not install_mode else (min(920, w), min(640, h))
    window = webview.create_window(
        WINDOW_TITLE,
        url,
        js_api=bridge,
        width=w,
        height=h,
        min_size=min_size,
        resizable=True,
        frameless=True,
        easy_drag=False,
        hidden=hidden_start,
        focus=not hidden_start,
        background_color="#F5F6F1",
        text_select=True,
        zoomable=False,
        confirm_close=False,
    )
    bridge.attach_window(window)
    from .window_chrome import install_drag_adapter

    install_drag_adapter(window, lambda: bridge.chrome)

    def on_show() -> None:
        _center_async()
        _attach_chrome_async(bridge, window, min_size)

    bridge.on_show = on_show

    def after_shown() -> None:
        _attach_chrome_async(bridge, window, min_size)
        if hidden_start:
            return
        _center_async()

    try:
        window.events.shown += after_shown
    except Exception:  # noqa: BLE001
        pass
    tray = None
    if allow_tray and os.name == "nt" and not install_mode:
        tray = _make_tray(bridge)
        if tray is not None:
            bridge.attach_tray(tray)

            def cancel_close() -> bool:
                if bridge.quitting:
                    return True
                if bridge.hide_to_tray():
                    return False
                return True

            try:
                window.events.closing += cancel_close
            except Exception:  # noqa: BLE001
                pass
            try:
                tray.run_detached()
            except Exception:  # noqa: BLE001
                tray = None
                bridge.attach_tray(None)

    if allow_agent and not install_mode:
        def ensure_bg() -> None:
            try:
                from ..core.setup import is_configured
                from .agent_boot import ensure_agent

                if is_configured(data_path):
                    ensure_agent(data_path)
            except Exception:  # noqa: BLE001
                log.debug("agent bootstrap skipped", exc_info=True)

        threading.Thread(target=ensure_bg, name="strictor-gui-agent-boot", daemon=True).start()
        threading.Thread(target=_agent_watchdog, args=(bridge, data_path), name="strictor-gui-agent-watchdog", daemon=True).start()

    try:
        webview.start(gui="edgechromium", debug=bool(debug), icon=str(ICON_ICO) if ICON_ICO.exists() else None)
    finally:
        try:
            if tray is not None:
                tray.stop()
        except Exception:  # noqa: BLE001
            pass
        bridge.close()
        try:
            server.shutdown()
            server.server_close()
        except Exception:  # noqa: BLE001
            pass
    return 0


def main(argv: list[str] | None = None) -> int:
    from .entry import main as entry_main

    return entry_main(argv)
