"""Daemon/agent host: owns the core service, monitor, overlay UI and typed IPC server.

The host knows nothing about user-facing wording.  Commands arriving over the
typed pipe are dispatched to `CoreService`; results are JSON-serialisable DTOs.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import logging
import os
import queue
import sys
import threading
import time
import tkinter as tk
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Callable

from . import MUTEX_PREFIX, __version__
from .contract import (
    API_VERSION,
    AckResult,
    APIError,
    PingResult,
    CMD_APPLY_CONFIG,
    CMD_APPLY_OPS,
    CMD_CANCEL_PENDING,
    CMD_CHAT,
    CMD_CHECK_API_KEY,
    CMD_CONFIRM_PENDING,
    CMD_CONTROL_OFF,
    CMD_CONTROL_ON,
    CMD_GET_CONFIG,
    CMD_PENDING,
    CMD_PING,
    CMD_PREVIEW_CONFIG,
    CMD_RELOAD,
    CMD_RULES,
    CMD_SET_API_KEY,
    CMD_SET_MODE,
    CMD_SHUTDOWN,
    CMD_STATS,
    CMD_STATUS,
)
from .core import CoreService, Monitor
from .guardian import ensure_watchdog
from .ipc import MAX_MESSAGE_BYTES, decode_message, encode_message, make_listener
from .logging_setup import setup_logging
from .overlay import OverlayController
from .runtime_win import (
    close_browser_tab,
    is_browser_process,
    minimize_window,
    set_dpi_awareness,
    terminate_process_tree,
)

log = logging.getLogger("strictor.agent")


def _jsonable(result: Any) -> Any:
    if hasattr(result, "to_dict"):
        return result.to_dict()
    if is_dataclass(result):
        return asdict(result)
    return result


class Agent:
    def __init__(
        self,
        data_dir: str | os.PathLike[str],
        *,
        enable_overlay: bool = True,
        client_factory: Callable[[str, dict[str, Any], Any], Any] | None = None,
        use_tk: bool = True,
        headless_action: str = "minimize",
        clock: Callable[[], float] = time.time,
        monitor_factory: Callable[..., Any] | None = None,
    ):
        self.data_dir = Path(data_dir)
        self.clock = clock
        self._monitor_factory = monitor_factory
        self.enable_overlay = enable_overlay and use_tk
        self.use_tk = use_tk
        self.headless_action = headless_action

        self.root: tk.Tk | None = None
        self.queue: "queue.Queue[tuple[Any, ...]]" = queue.Queue()
        self.stop_event = threading.Event()
        self._quitting = False
        self._op_lock = threading.RLock()
        self._listener: Any = None
        self._ipc_thread: threading.Thread | None = None
        self.monitor: Any = None
        self.overlay: OverlayController | None = None
        self._overlay_req: dict[str, Any] | None = None
        self._status: dict[str, Any] = {"state": "starting"}

        self.service = CoreService(
            self.data_dir,
            client_factory=client_factory,
            clock=clock,
            monitor_status=self._get_monitor_status,
        )
        self.store = self.service.store
        self.usage = self.service.usage
        self.client = self.service.client
        self.service.set_runtime_callback(self._reconcile_runtime)

    # ------------------------------------------------------------- core hooks
    def _get_monitor_status(self) -> dict[str, Any] | None:
        if self.monitor is not None and self.monitor.is_alive():
            return self.monitor.get_status()
        return None

    # ------------------------------------------------------------------ run
    def run(self) -> None:
        set_dpi_awareness()
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("Strictor — agent")
        self.root.protocol("WM_DELETE_WINDOW", lambda: None)
        self.root.report_callback_exception = lambda *a: log.error("Tk callback error", exc_info=a)  # type: ignore[assignment]
        self.root.after(50, self._poll_ui)
        self._start_ipc()
        self._start_watchdog_keeper()
        self._reconcile_runtime()
        log.info("Agent UI loop started")
        self.root.mainloop()
        self._cleanup()

    def run_headless(self) -> None:
        self._start_ipc()
        self._start_watchdog_keeper()
        self._reconcile_runtime()
        while not self.stop_event.wait(0.1):
            pass
        self._cleanup()

    def _start_watchdog_keeper(self) -> None:
        threading.Thread(target=self._watchdog_keeper_loop, name="strictor-agent-watchdog", daemon=True).start()

    def _watchdog_keeper_loop(self) -> None:
        """Reciprocal supervision: if RuntimeHost was stopped, bring it back."""
        while not self.stop_event.is_set():
            try:
                ensure_watchdog(self.data_dir)
            except Exception:  # noqa: BLE001
                log.debug("watchdog ensure skipped", exc_info=True)
            if self.stop_event.wait(2.0):
                return

    def _cleanup(self) -> None:
        self.stop_event.set()
        try:
            if self.monitor is not None:
                self.monitor.stop()
                self.monitor.join(timeout=2.0)
                self.monitor = None
        except Exception:  # noqa: BLE001
            pass
        try:
            if self._listener is not None:
                self._listener.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self.root is not None:
                self.root.destroy()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.service.close()
        except Exception:  # noqa: BLE001
            pass
        log.info("Agent stopped")

    # -------------------------------------------------------------- UI thread
    def _poll_ui(self) -> None:
        self._drain_ui_queue()
        if self.stop_event.is_set():
            if self.root is not None and not self._quitting:
                self._quitting = True
                try:
                    self.root.quit()
                except tk.TclError:
                    pass
            return
        if self.root is not None:
            self.root.after(50, self._poll_ui)

    def _drain_ui_queue(self) -> None:
        while True:
            try:
                item = self.queue.get_nowait()
            except queue.Empty:
                break
            kind = item[0]
            try:
                if kind == "overlay":
                    self._show_overlay(item[1])
                elif kind == "call":
                    fn, evt = item[1], item[2]
                    try:
                        fn()
                    finally:
                        evt.set()
            except Exception:  # noqa: BLE001
                log.exception("UI queue item failed: %r", kind)

    def _run_on_ui(self, fn: Callable[[], None], wait: bool = True) -> None:
        if self.root is None or threading.current_thread() is threading.main_thread():
            fn()
            return
        evt = threading.Event()
        self.queue.put(("call", fn, evt))
        if wait:
            evt.wait(4.0)

    def _do_close_overlay(self) -> None:
        if self.overlay is not None:
            try:
                self.overlay.close()
            except Exception:  # noqa: BLE001
                pass
            self.overlay = None
        self._overlay_req = None

    def _close_overlay(self) -> None:
        self._run_on_ui(self._do_close_overlay, wait=True)

    # ------------------------------------------------------------ overlay
    def _show_overlay(self, req: dict[str, Any]) -> None:
        if self.root is None:
            if self.monitor is not None:
                self.monitor.overlay_closed("dismiss")
            return
        if self.overlay is not None:
            try:
                self.overlay.close()
            except Exception:  # noqa: BLE001
                pass
        try:
            cfg = self.store.get_state().config
            self._overlay_req = req
            self.overlay = OverlayController(self.root, cfg, req, self._on_overlay_action)
        except Exception:  # noqa: BLE001
            log.exception("Failed to show overlay")
            self._do_close_overlay()
            if self.monitor is not None:
                self.monitor.overlay_closed("dismiss")

    def _on_overlay_action(self, action: str) -> None:
        req = self._overlay_req or {}
        win = req.get("window") or {}
        proc = str(win.get("process") or "")
        hwnd = int(win.get("hwnd") or 0)
        final_action = action
        try:
            cfg = self.store.get_state().config
        except Exception:  # noqa: BLE001
            cfg = {"overlay": {"kill_timeout_seconds": 3.0}}
        ok, msg = True, ""
        if action == "kill":
            if is_browser_process(proc):
                # Never kill the whole browser with all its tabs: close only the offending tab.
                ok, msg = close_browser_tab(hwnd, after_focus=self._do_close_overlay)
                self.usage.log_event(
                    "overlay_close_tab" if ok else "overlay_close_tab_failed", app=proc, title=win.get("title"),
                    details=msg, ts=self.clock(),
                )
            else:
                ok, msg = terminate_process_tree(int(win.get("pid") or 0), timeout=float(cfg["overlay"].get("kill_timeout_seconds", 3.0)))
                self.usage.log_event(
                    "overlay_kill" if ok else "overlay_kill_failed", app=proc, title=win.get("title"),
                    details=msg, ts=self.clock(),
                )
            if not ok:
                minimize_window(hwnd)
                final_action = "minimize"
        else:
            if hwnd:
                minimize_window(hwnd)
            final_action = "minimize"
            self.usage.log_event("overlay_minimize", app=proc, title=win.get("title"), ts=self.clock())
        self._do_close_overlay()
        if self.monitor is not None:
            self.monitor.overlay_closed(final_action)

    def _on_block(self, req: dict[str, Any]) -> None:
        if not self.enable_overlay:
            win = req.get("window") or {}
            proc = str(win.get("process") or "")
            hwnd = int(win.get("hwnd") or 0)
            if self.headless_action == "kill":
                if is_browser_process(proc):
                    ok, msg = close_browser_tab(hwnd)
                    self.usage.log_event("overlay_close_tab" if ok else "overlay_close_tab_failed", details=msg, ts=self.clock())
                else:
                    ok, msg = terminate_process_tree(int(win.get("pid") or 0), timeout=1.0)
                    self.usage.log_event("overlay_kill" if ok else "overlay_kill_failed", details=msg, ts=self.clock())
                action = "kill" if ok else "minimize"
                if not ok:
                    minimize_window(hwnd)
            else:
                action = "minimize"
                self.usage.log_event("overlay_minimize", ts=self.clock())
            if self.monitor is not None:
                self.monitor.overlay_closed(action)
            return
        self.queue.put(("overlay", req))

    def _on_event(self, event_type: str, data: Any) -> None:
        try:
            self.usage.log_event(event_type, details=None if data is None else str(data), ts=self.clock())
        except Exception:  # noqa: BLE001
            pass
        if event_type == "api_error":
            log.warning("DeepSeek API error: %s", data)
        elif event_type == "api_restored":
            log.info("DeepSeek API connection restored")

    def _on_status(self, status: dict[str, Any]) -> None:
        self._status = status

    # -------------------------------------------------------------- runtime
    def _make_configured_client(self) -> Any:
        try:
            cfg = self.store.get_state().config["api"]
            if hasattr(self.client, "configure"):
                self.client.configure(
                    timeout=float(cfg["timeout_seconds"]), max_retries=int(cfg["max_retries"]),
                    base_url=cfg["base_url"], model=cfg["model"],
                )
        except Exception:  # noqa: BLE001
            pass
        return self.client

    def _reconcile_runtime(self) -> None:
        with self._op_lock:
            try:
                st = self.store.refresh_if_changed()
            except Exception:  # noqa: BLE001
                log.exception("Cannot refresh state")
                return
            enabled = bool(st.runtime.get("enabled", True))
            client = self._make_configured_client()
            if enabled:
                if self.monitor is None or not self.monitor.is_alive():
                    factory = self._monitor_factory or Monitor
                    self.monitor = factory(
                        self.store, self.usage, client, self._on_block, on_event=self._on_event,
                        on_status=self._on_status, clock=self.clock,
                    )
                    if hasattr(self.monitor, "overlay_active"):
                        self.monitor.overlay_active.clear()
                    self.monitor.start()
            else:
                if self.monitor is not None:
                    self.monitor.stop()
                    self.monitor.join(timeout=2.0)
                    self.monitor = None
                self._status = {"state": "disabled"}
                self._close_overlay()

    # ----------------------------------------------------------------- IPC
    def _start_ipc(self) -> None:
        self._listener = make_listener(self.data_dir)
        self._ipc_thread = threading.Thread(target=self._ipc_accept_loop, name="strictor-ipc", daemon=True)
        self._ipc_thread.start()

    def _ipc_accept_loop(self) -> None:
        failures = 0
        while not self.stop_event.is_set():
            try:
                conn = self._listener.accept()
            except Exception as exc:  # noqa: BLE001
                if self.stop_event.is_set():
                    break
                failures += 1
                if failures >= 20:
                    log.error("IPC accept loop stopped after repeated failures: %s", exc)
                    break
                log.debug("IPC accept failed: %s", exc)
                time.sleep(0.05)
                continue
            failures = 0
            threading.Thread(target=self._ipc_conn, args=(conn,), daemon=True).start()

    def _ipc_conn(self, conn: Any) -> None:
        resp: dict[str, Any] | None = None
        try:
            raw = conn.recv_bytes(MAX_MESSAGE_BYTES)
            req = decode_message(raw)
            if req.get("v") != API_VERSION:
                resp = {
                    "v": API_VERSION, "ok": False,
                    "error": {"code": "version_mismatch", "message": "incompatible IPC protocol version",
                              "details": {"expected": API_VERSION, "got": req.get("v")}},
                }
            else:
                command = req.get("command")
                params = req.get("params") if isinstance(req.get("params"), dict) else {}
                try:
                    result = self.handle_command(str(command or ""), params)
                    resp = {"v": API_VERSION, "ok": True, "result": _jsonable(result)}
                except APIError as exc:
                    resp = {"v": API_VERSION, "ok": False, "error": exc.to_dict()}
                except Exception as exc:  # noqa: BLE001
                    log.exception("IPC command failed: %s", command)
                    resp = {
                        "v": API_VERSION, "ok": False,
                        "error": {"code": "internal_error", "message": str(exc), "details": {}},
                    }
        except Exception as exc:  # noqa: BLE001
            log.exception("IPC request failed")
            resp = {
                "v": API_VERSION, "ok": False,
                "error": {"code": "internal_error", "message": f"ipc request failed: {exc}", "details": {}},
            }
        try:
            conn.send_bytes(encode_message(resp))
        except Exception as exc:  # noqa: BLE001
            log.exception("IPC response serialization/send failed")
            try:
                fallback = {
                    "v": API_VERSION, "ok": False,
                    "error": {"code": "internal_error", "message": f"ipc response failed: {exc}", "details": {}},
                }
                conn.send_bytes(encode_message(fallback))
            except Exception:  # noqa: BLE001
                pass
        finally:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------ dispatch
    def handle_command(self, command: str, params: dict[str, Any] | None = None) -> Any:
        p = params or {}
        svc = self.service
        if command == CMD_PING:
            return PingResult(version=__version__)
        if command == CMD_SHUTDOWN:
            self.stop_event.set()
            return AckResult(outcome="shutting_down")
        if command == CMD_STATUS:
            return svc.status()
        if command == CMD_RULES:
            return svc.rules_view()
        if command == CMD_STATS:
            return svc.stats(str(p.get("period") or "today"))
        if command == CMD_PENDING:
            return svc.pending_view()
        if command == CMD_CHAT:
            history = p.get("history") if isinstance(p.get("history"), list) else []
            return svc.chat(str(p.get("text") or ""), history)
        if command == CMD_CONFIRM_PENDING:
            return svc.confirm_pending(p.get("pending_id") or None)
        if command == CMD_CANCEL_PENDING:
            return svc.cancel_pending()
        if command == CMD_CONTROL_OFF:
            return svc.control_off(p.get("summary") or None)
        if command == CMD_CONTROL_ON:
            return svc.control_on(p.get("summary") or None)
        if command == CMD_SET_MODE:
            return svc.set_mode(str(p.get("mode") or ""), p.get("summary") or None)
        if command == CMD_SET_API_KEY:
            return svc.set_api_key(str(p.get("api_key") or ""))
        if command == CMD_CHECK_API_KEY:
            return svc.check_api_key()
        if command == CMD_GET_CONFIG:
            return svc.get_config_text()
        if command == CMD_PREVIEW_CONFIG:
            return svc.preview_config(str(p.get("text") or ""))
        if command == CMD_APPLY_CONFIG:
            return svc.apply_config(
                str(p.get("text") or ""), confirmed=bool(p.get("confirmed")), summary=p.get("summary") or None,
            )
        if command == CMD_APPLY_OPS:
            return svc.apply_ops(
                p.get("ops") if isinstance(p.get("ops"), list) else [],
                summary=p.get("summary") or None, confirmed=bool(p.get("confirmed")),
            )
        if command == CMD_RELOAD:
            return svc.reload()
        raise APIError("unknown_command", details={"command": command})


# ---------------------------------------------------------------------------
# Daemon process entry (called by the hidden `_agent` role and tests)
# ---------------------------------------------------------------------------


def acquire_agent_mutex(data_dir: Path) -> Any:
    if os.name != "nt":
        return True
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    h = hashlib.sha256(str(data_dir.resolve()).lower().encode("utf-8")).hexdigest()[:20]
    name = f"{MUTEX_PREFIX}{h}"
    handle = kernel32.CreateMutexW(None, False, name)
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        return None
    return handle


def run_agent_process(data_dir: Path, debug: bool = False) -> int:
    setup_logging(data_dir, debug)
    mutex = acquire_agent_mutex(data_dir)
    if mutex is None:
        log.info("Agent already running for %s; exiting.", data_dir)
        return 0
    try:
        agent = Agent(data_dir)
    except Exception as exc:  # noqa: BLE001
        log.exception("Agent construction failed")
        try:
            (data_dir / "logs").mkdir(parents=True, exist_ok=True)
            with open(data_dir / "logs" / "agent_error.log", "a", encoding="utf-8") as fh:
                fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {exc}\n")
        except Exception:  # noqa: BLE001
            pass
        return 1
    try:
        agent.run()
    except Exception:  # noqa: BLE001
        log.exception("Agent crashed")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    """Dedicated daemon entry point (future separate binary / `python -m strictor.agent`)."""
    parser = argparse.ArgumentParser(prog="strictor-agent", description="Strictor background daemon")
    parser.add_argument("--data-dir", required=True, help="Data directory")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    data_dir = Path(args.data_dir).expanduser().resolve()
    return run_agent_process(data_dir, bool(args.debug))


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
