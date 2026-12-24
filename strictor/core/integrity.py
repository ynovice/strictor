"""Windows DPAPI helpers for local secrets (HMAC key, API key).

Current-user scope: a copied data directory cannot be verified or decrypted
by another user or on another machine.
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wt
import os

IS_WINDOWS = os.name == "nt"
_ENTROPY = b"stoic-overseer.v1.local-secret"
_CRYPTPROTECT_UI_FORBIDDEN = 0x01

if IS_WINDOWS:
    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB), wt.LPCWSTR, ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(_DATA_BLOB),
    ]
    _crypt32.CryptProtectData.restype = wt.BOOL
    _crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB), ctypes.c_void_p, ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(_DATA_BLOB),
    ]
    _crypt32.CryptUnprotectData.restype = wt.BOOL
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p

    def _blob(data: bytes) -> tuple[_DATA_BLOB, ctypes.Array]:
        buf = ctypes.create_string_buffer(data, len(data))
        return _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf

    def dpapi_protect(data: bytes) -> bytes:
        src, _src_buf = _blob(data)
        ent, _ent_buf = _blob(_ENTROPY)
        out = _DATA_BLOB()
        ok = _crypt32.CryptProtectData(
            ctypes.byref(src), "StoicOverseer", ctypes.byref(ent), None, None,
            _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out),
        )
        if not ok:
            raise OSError(f"CryptProtectData failed: {ctypes.get_last_error()}")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            _kernel32.LocalFree(out.pbData)

    def dpapi_unprotect(data: bytes) -> bytes:
        src, _src_buf = _blob(data)
        ent, _ent_buf = _blob(_ENTROPY)
        out = _DATA_BLOB()
        ok = _crypt32.CryptUnprotectData(
            ctypes.byref(src), None, ctypes.byref(ent), None, None,
            _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out),
        )
        if not ok:
            raise OSError(f"CryptUnprotectData failed: {ctypes.get_last_error()}")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            _kernel32.LocalFree(out.pbData)

else:  # pragma: no cover - tests run on Windows; fallback keeps imports portable

    def dpapi_protect(data: bytes) -> bytes:
        return base64.b64encode(data)

    def dpapi_unprotect(data: bytes) -> bytes:
        return base64.b64decode(data)
