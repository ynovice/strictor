"""Local JSON-over-named-pipe transport between clients and the daemon (Windows).

The pipe is protected by an ACL (SYSTEM, Administrators, current user; Low
integrity label) and an authkey read from `<data_dir>/ipc.token`.  The payload
is a versioned JSON envelope; no Python objects are pickled:

    request:  {"v": 1, "command": "core.status", "params": {...}}
    response: {"v": 1, "ok": true,  "result": {...}}
              {"v": 1, "ok": false, "error": {"code": ..., "message": ..., "details": {...}}}
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import dataclasses
import datetime as _dt
import hashlib
import json
import os
from multiprocessing.connection import AuthenticationError, Client, Listener
from pathlib import Path
from typing import Any

from .contract import API_VERSION

PIPE_FAMILY = "AF_PIPE"
MAX_MESSAGE_BYTES = 16 * 1024 * 1024


class IPCFailure(Exception):
    """Transport-level failure (agent not running, pipe closed, timeout, bad envelope)."""


def pipe_address(data_dir: str | os.PathLike[str]) -> str:
    h = hashlib.sha256(str(Path(data_dir).resolve()).lower().encode("utf-8")).hexdigest()[:20]
    return r"\\.\pipe\stoic_overseer_" + h


def read_token(data_dir: str | os.PathLike[str]) -> bytes:
    path = Path(data_dir) / "ipc.token"
    try:
        tok = path.read_text(encoding="ascii").strip()
        if tok:
            return tok.encode("ascii")
    except OSError:
        pass
    raise IPCFailure("Не найден токен локального IPC (агент ещё не запускался).")


if os.name == "nt":
    import _winapi
    import multiprocessing.connection as _mp_conn
    from multiprocessing.connection import PipeListener

    _PIPE_BUFSIZE = getattr(_mp_conn, "BUFSIZE", 8192)
    _SDDL_REVISION_1 = 1
    _TOKEN_QUERY = 0x0008
    _TOKEN_USER = 1

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

    _kernel32.GetCurrentProcess.restype = wt.HANDLE
    _kernel32.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]
    _kernel32.OpenProcessToken.restype = wt.BOOL
    _kernel32.CreateNamedPipeW.argtypes = [
        wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_void_p,
    ]
    _kernel32.CreateNamedPipeW.restype = wt.HANDLE
    _kernel32.CloseHandle.argtypes = [wt.HANDLE]
    _kernel32.CloseHandle.restype = wt.BOOL
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p

    _advapi32.GetTokenInformation.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)]
    _advapi32.GetTokenInformation.restype = wt.BOOL
    _advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wt.LPWSTR)]
    _advapi32.ConvertSidToStringSidW.restype = wt.BOOL
    _advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wt.LPCWSTR, wt.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wt.DWORD),
    ]
    _advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = wt.BOOL

    class _SecurityAttributes(ctypes.Structure):
        _fields_ = [
            ("nLength", wt.DWORD),
            ("lpSecurityDescriptor", ctypes.c_void_p),
            ("bInheritHandle", wt.BOOL),
        ]

    def _current_user_sid() -> str:
        tok = wt.HANDLE()
        if not _kernel32.OpenProcessToken(_kernel32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(tok)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            size = wt.DWORD(0)
            _advapi32.GetTokenInformation(tok, _TOKEN_USER, None, 0, ctypes.byref(size))
            buf = ctypes.create_string_buffer(size.value)
            if not _advapi32.GetTokenInformation(tok, _TOKEN_USER, buf, size.value, ctypes.byref(size)):
                raise ctypes.WinError(ctypes.get_last_error())
            psid = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]
            sid = wt.LPWSTR()
            if not _advapi32.ConvertSidToStringSidW(psid, ctypes.byref(sid)):
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                return str(sid.value)
            finally:
                _kernel32.LocalFree(sid)
        finally:
            _kernel32.CloseHandle(tok)

    def _make_pipe_security_attributes() -> tuple[_SecurityAttributes, ctypes.c_void_p]:
        """DACL: SYSTEM, Administrators and the current user; Low integrity label."""
        sddl = f"D:(A;;GA;;;SY)(A;;GA;;;BA)(A;;GA;;;{_current_user_sid()})S:(ML;;NW;;;LW)"
        psd = ctypes.c_void_p()
        if not _advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, _SDDL_REVISION_1, ctypes.byref(psd), None):
            raise ctypes.WinError(ctypes.get_last_error())
        sa = _SecurityAttributes(ctypes.sizeof(_SecurityAttributes), psd, False)
        return sa, psd

    class _SecurePipeBackend(PipeListener):
        def __init__(self, address: str):
            # Built before super().__init__() because it creates the first pipe instance.
            self._sa, self._sd = _make_pipe_security_attributes()
            super().__init__(address)

        def _new_handle(self, first: bool = False) -> int:
            flags = _winapi.PIPE_ACCESS_DUPLEX | _winapi.FILE_FLAG_OVERLAPPED
            if first:
                flags |= _winapi.FILE_FLAG_FIRST_PIPE_INSTANCE
            handle = _kernel32.CreateNamedPipeW(
                self._address, flags,
                _winapi.PIPE_TYPE_MESSAGE | _winapi.PIPE_READMODE_MESSAGE | _winapi.PIPE_WAIT,
                _winapi.PIPE_UNLIMITED_INSTANCES, _PIPE_BUFSIZE, _PIPE_BUFSIZE,
                _winapi.NMPWAIT_WAIT_FOREVER, ctypes.byref(self._sa),
            )
            if not handle or handle == wt.HANDLE(-1).value:
                raise ctypes.WinError(ctypes.get_last_error())
            return int(handle)

    class _SecurePipeListener(Listener):
        def __init__(self, address: str, authkey: bytes | None = None):
            if authkey is not None and not isinstance(authkey, bytes):
                raise TypeError("authkey should be a byte string")
            self._listener = _SecurePipeBackend(address)
            self._authkey = authkey


def make_listener(data_dir: str | os.PathLike[str]) -> Listener:
    token = read_token(data_dir)
    address = pipe_address(data_dir)
    if os.name == "nt":
        return _SecurePipeListener(address, authkey=token)
    return Listener(address, family=PIPE_FAMILY, authkey=token)


def _json_default(obj: Any) -> Any:
    """Defensive conversion for values that should already be JSON-ready in the contract."""
    if isinstance(obj, (_dt.date, _dt.datetime)):
        return obj.isoformat()
    if isinstance(obj, Path):
        return str(obj)
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.asdict(obj)
    to_dict = getattr(obj, "to_dict", None)
    if callable(to_dict):
        return to_dict()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def encode_message(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=_json_default).encode("utf-8")


def decode_message(raw: bytes) -> dict[str, Any]:
    try:
        obj = json.loads(raw.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise IPCFailure("Некорректный формат сообщения IPC.") from exc
    if not isinstance(obj, dict):
        raise IPCFailure("Некорректный формат сообщения IPC.")
    return obj


def roundtrip(data_dir: str | os.PathLike[str], request: dict[str, Any], timeout: float = 180.0) -> dict[str, Any]:
    """Send one JSON request envelope and return the decoded response envelope."""
    try:
        token = read_token(data_dir)
        conn = Client(pipe_address(data_dir), family=PIPE_FAMILY, authkey=token)
    except (IPCFailure, OSError, EOFError, AuthenticationError) as exc:
        raise IPCFailure(f"Агент недоступен: {exc}") from exc
    try:
        conn.send_bytes(encode_message(request))
        if not conn.poll(timeout):
            raise IPCFailure("Агент не ответил вовремя.")
        raw = conn.recv_bytes(MAX_MESSAGE_BYTES)
    except (TimeoutError, EOFError, OSError, AuthenticationError) as exc:
        raise IPCFailure(f"Ошибка связи с агентом: {exc}") from exc
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass
    resp = decode_message(raw)
    if resp.get("v") != API_VERSION:
        raise IPCFailure("Несовместимая версия протокола локального IPC.")
    return resp


def ping(data_dir: str | os.PathLike[str], timeout: float = 1.0) -> bool:
    """Cheap liveness check used for process supervision/ops."""
    try:
        resp = roundtrip(data_dir, {"v": API_VERSION, "command": "core.ping", "params": {}}, timeout=timeout)
        return bool(resp.get("ok"))
    except IPCFailure:
        return False
