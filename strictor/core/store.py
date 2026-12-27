"""Signed state storage: static config, policy, runtime mode, pending change, cache, secrets."""

from __future__ import annotations

import base64
import copy
import hashlib
import hmac
import json
import os
import secrets as pysecrets
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from ..locations import (
    CACHE_FILE as _CACHE_FILE,
    CONFIG_FILE as _CONFIG_FILE,
    CONFIG_SIG as _CONFIG_SIG,
    KEY_FILE as _KEY_FILE,
    LOCK_FILE as _LOCK_FILE,
    PENDING_FILE as _PENDING_FILE,
    POLICY_FILE as _POLICY_FILE,
    RUNTIME_FILE as _RUNTIME_FILE,
    SECRETS_FILE as _SECRETS_FILE,
    TOKEN_FILE as _TOKEN_FILE,
    is_configured as _state_is_configured,
)
from .categories import ensure_policy_categories
from .config import (
    ConfigError,
    dump_toml,
    parse_toml,
    is_legacy_cooldown_config,
    migrate_legacy_cooldowns,
    upgrade_legacy_trusted_processes,
    upgrade_update_repo,
    validate_config,
    validate_legacy_config,
)
from .integrity import dpapi_protect, dpapi_unprotect
from .models import State, now_iso  # noqa: F401  (re-exported for convenience)
from .validators import validate_pending_structure, validate_policy_structure, validate_runtime_structure

try:  # Windows cross-process file lock around signed writes
    import msvcrt  # type: ignore
except Exception:  # pragma: no cover
    msvcrt = None  # type: ignore


def canonical_json(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


class IntegrityError(Exception):
    """Raised when signed files were modified, deleted or belong to another user."""


class ConfigStoreError(Exception):
    pass


class StateStore:
    CONFIG_FILE = _CONFIG_FILE
    CONFIG_SIG = _CONFIG_SIG
    POLICY_FILE = _POLICY_FILE
    RUNTIME_FILE = _RUNTIME_FILE
    PENDING_FILE = _PENDING_FILE
    CACHE_FILE = _CACHE_FILE
    SECRETS_FILE = _SECRETS_FILE
    KEY_FILE = _KEY_FILE
    TOKEN_FILE = _TOKEN_FILE
    LOCK_FILE = _LOCK_FILE

    def __init__(self, data_dir: str | os.PathLike[str]):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir = self.data_dir / "logs"
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.state: State | None = None
        self._mtimes: dict[str, float] = {}
        self._api_key: str | None = None

    # ----------------------------------------------------------------- paths
    def _p(self, name: str) -> Path:
        return self.data_dir / name

    # ------------------------------------------------------------------ keys
    def _hmac_key(self, create: bool = True) -> bytes:
        path = self._p(self.KEY_FILE)
        if path.exists():
            try:
                raw = base64.b64decode(path.read_bytes().strip())
                key = dpapi_unprotect(raw)
                if len(key) < 16:
                    raise ValueError("short key")
                return key
            except Exception as exc:  # noqa: BLE001
                raise IntegrityError("integrity key is corrupted or belongs to another user") from exc
        if not create:
            raise IntegrityError("integrity key is missing")
        key = os.urandom(32)
        self._atomic_write(path, base64.b64encode(dpapi_protect(key)))
        return key

    @staticmethod
    def _sign(data: Any, key: bytes) -> str:
        return hmac.new(key, canonical_json(data), hashlib.sha256).hexdigest()

    def _write_signed_json(self, name: str, data: Any) -> None:
        key = self._hmac_key(create=True)
        env = {"data": data, "sig": self._sign(data, key)}
        self._atomic_write(self._p(name), json.dumps(env, ensure_ascii=False, indent=2).encode("utf-8"))

    def _read_signed_json(self, name: str) -> Any:
        key = self._hmac_key(create=False)
        path = self._p(name)
        try:
            env = json.loads(path.read_text(encoding="utf-8"))
            data = env["data"]
            sig = env["sig"]
        except Exception as exc:  # noqa: BLE001
            raise IntegrityError(f"state file is corrupted: {name}") from exc
        if not isinstance(sig, str) or not hmac.compare_digest(sig, self._sign(data, key)):
            raise IntegrityError(f"signature mismatch: {name}")
        return data

    @staticmethod
    def _sort_trusted_processes(config: dict[str, Any]) -> dict[str, Any]:
        cfg = copy.deepcopy(config)
        mon = cfg.get("monitor") if isinstance(cfg, dict) else None
        if isinstance(mon, dict) and isinstance(mon.get("trusted_processes"), list):
            mon["trusted_processes"] = sorted({
                item.strip().lower()
                for item in mon["trusted_processes"]
                if isinstance(item, str) and item.strip()
            })
        return cfg

    def _write_config(self, config: dict[str, Any]) -> None:
        config = validate_config(self._sort_trusted_processes(config))
        key = self._hmac_key(create=True)
        self._atomic_write(self._p(self.CONFIG_FILE), dump_toml(config).encode("utf-8"))
        self._atomic_write(self._p(self.CONFIG_SIG), self._sign(config, key).encode("ascii"))

    def _read_config(self) -> tuple[dict[str, Any], bool]:
        """Read, verify and normalize config. Returns (config, migrated_from_legacy_cooldowns)."""
        key = self._hmac_key(create=False)
        path = self._p(self.CONFIG_FILE)
        try:
            text = path.read_text(encoding="utf-8")
            parsed = parse_toml(text)
            sig = self._p(self.CONFIG_SIG).read_text(encoding="ascii").strip()
        except ConfigError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise IntegrityError("configuration files are missing or corrupted") from exc
        if is_legacy_cooldown_config(parsed):
            # Verify the signature against the legacy normalized shape first,
            # then convert the four cooldown durations into the unified value.
            legacy_norm = validate_legacy_config(parsed)
            if not hmac.compare_digest(sig, self._sign(legacy_norm, key)):
                raise IntegrityError(f"signature mismatch: {self.CONFIG_FILE}")
            return migrate_legacy_cooldowns(parsed), True
        config = validate_config(parsed)
        if not hmac.compare_digest(sig, self._sign(config, key)):
            raise IntegrityError(f"signature mismatch: {self.CONFIG_FILE}")
        return config, False

    @staticmethod
    def _atomic_write(path: Path, data: bytes) -> None:
        tmp = path.with_name(path.name + f".tmp{os.getpid()}.{threading.get_ident()}")
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)

    @contextmanager
    def _file_lock(self) -> Iterator[None]:
        """Cross-process lock for read-modify-write of signed files (Windows)."""
        if msvcrt is None:
            yield
            return
        fd = os.open(self._p(self.LOCK_FILE), os.O_CREAT | os.O_RDWR)
        try:
            deadline = time.time() + 8.0
            while True:
                try:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.time() > deadline:
                        raise TimeoutError("state lock timeout")
                    time.sleep(0.05)
            try:
                yield
            finally:
                try:
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
        finally:
            os.close(fd)

    # ---------------------------------------------------------------- secrets
    def _encode_secret(self, value: str) -> bytes:
        return base64.b64encode(dpapi_protect(value.encode("utf-8")))

    def _decode_secret(self, raw: bytes) -> str:
        try:
            return dpapi_unprotect(base64.b64decode(raw.strip())).decode("utf-8")
        except Exception as exc:  # noqa: BLE001
            raise IntegrityError("secret cannot be decrypted (another user or corrupted data)") from exc

    # -------------------------------------------------------------- lifecycle
    def is_configured(self) -> bool:
        return _state_is_configured(self.data_dir)

    def has_any_config_file(self) -> bool:
        return any(self._p(n).exists() for n in (self.CONFIG_FILE, self.CONFIG_SIG, self.POLICY_FILE, self.RUNTIME_FILE, self.SECRETS_FILE))

    def ensure_token(self) -> str:
        path = self._p(self.TOKEN_FILE)
        if path.exists():
            tok = path.read_text(encoding="ascii").strip()
            if len(tok) >= 16:
                return tok
        tok = pysecrets.token_hex(24)
        self._atomic_write(path, tok.encode("ascii"))
        return tok

    def ipc_token(self) -> str:
        path = self._p(self.TOKEN_FILE)
        if path.exists():
            tok = path.read_text(encoding="ascii").strip()
            if tok:
                return tok
        return self.ensure_token()

    def _stat_mtimes(self) -> dict[str, float]:
        names = [self.CONFIG_FILE, self.CONFIG_SIG, self.POLICY_FILE, self.RUNTIME_FILE, self.PENDING_FILE]
        out: dict[str, float] = {}
        for n in names:
            try:
                out[n] = self._p(n).stat().st_mtime_ns
            except OSError:
                out[n] = 0.0
        return out

    def _validate_loaded(self, config: dict[str, Any], policy: dict[str, Any], runtime: dict[str, Any], pending: Any) -> None:
        validate_config(config)
        validate_policy_structure(policy)
        validate_runtime_structure(runtime)
        validate_pending_structure(pending)
        if pending is not None:
            for key in ("not_before_ts", "created_ts", "cooldown_hours"):
                if not isinstance(pending.get(key), (int, float)) or isinstance(pending.get(key), bool):
                    raise IntegrityError("invalid pending change timestamp")
            if not isinstance(pending.get("ops"), list) or not pending["ops"]:
                raise IntegrityError("invalid pending change ops")

    def load(self) -> bool:
        """Load and verify the signed state. Returns False for a fresh, unconfigured data dir."""
        with self.lock:
            if not self.has_any_config_file():
                return False
            if not self.is_configured():
                raise IntegrityError("configuration file set is incomplete")
            config, migrated_cooldowns = self._read_config()
            upgraded_trusted = upgrade_legacy_trusted_processes(config)
            upgraded_update_repo = upgrade_update_repo(config)
            policy = self._read_signed_json(self.POLICY_FILE)
            upgraded_categories = ensure_policy_categories(policy)
            runtime = self._read_signed_json(self.RUNTIME_FILE)
            pending = self._read_signed_json(self.PENDING_FILE) if self._p(self.PENDING_FILE).exists() else None
            api_key = self._decode_secret(self._p(self.SECRETS_FILE).read_bytes()).strip()
            if not api_key:
                raise IntegrityError("empty API key")
            self._validate_loaded(config, policy, runtime, pending)
            if upgraded_trusted or migrated_cooldowns or upgraded_update_repo:
                # Untouched legacy config: persist and re-sign the expanded
                # built-in trusted-process defaults and/or the unified cooldown.
                # Read-only contexts (e.g. unelevated CLI fallback) still use the
                # upgraded in-memory state; the elevated agent persists it on its
                # next load.
                try:
                    self._write_config(config)
                except OSError:
                    pass
            if upgraded_categories:
                # Legacy policy without categories: add the default editable
                # category list and matching allowance slots, then re-sign.
                try:
                    self._write_signed_json(self.POLICY_FILE, policy)
                except OSError:
                    pass
            self.state = State(config=config, policy=policy, runtime=runtime, pending=pending)
            self._api_key = api_key
            self._mtimes = self._stat_mtimes()
            self.ensure_token()
            return True

    def refresh_if_changed(self) -> State:
        """Reload state from disk if signed files changed externally (e.g. by installer/update tools)."""
        with self.lock:
            if self.state is None:
                raise ConfigStoreError("state is not loaded")
            try:
                cur = self._stat_mtimes()
            except Exception:  # noqa: BLE001
                cur = {}
            if cur != self._mtimes:
                self.load()
            assert self.state is not None
            return self.state.copy()

    def get_state(self) -> State:
        with self.lock:
            if self.state is None:
                raise ConfigStoreError("state is not loaded")
            return self.state.copy()

    def _write_all(self, state: State) -> None:
        config = validate_config(self._sort_trusted_processes(state.config))
        validate_policy_structure(state.policy)
        validate_runtime_structure(state.runtime)
        validate_pending_structure(state.pending)
        self._write_config(config)
        self._write_signed_json(self.POLICY_FILE, state.policy)
        self._write_signed_json(self.RUNTIME_FILE, state.runtime)
        self._write_signed_json(self.PENDING_FILE, state.pending)
        self.state = State(
            config=copy.deepcopy(config),
            policy=copy.deepcopy(state.policy),
            runtime=copy.deepcopy(state.runtime),
            pending=copy.deepcopy(state.pending),
        )
        self._mtimes = self._stat_mtimes()

    def set_state(self, state: State) -> None:
        """Persist a complete new state (config, policy, runtime, pending)."""
        with self.lock, self._file_lock():
            self._write_all(state)

    def save_setup(self, config: dict[str, Any], policy: dict[str, Any], runtime: dict[str, Any], api_key: str) -> None:
        api_key = (api_key or "").strip()
        if not api_key:
            raise ConfigError("empty_api_key")
        state = State(config=config, policy=policy, runtime=runtime, pending=None)
        with self.lock, self._file_lock():
            validate_config(config)
            validate_policy_structure(policy)
            validate_runtime_structure(runtime)
            validate_pending_structure(None)
            self._hmac_key(create=True)
            self._write_all(state)
            self._atomic_write(self._p(self.SECRETS_FILE), self._encode_secret(api_key))
            self._api_key = api_key
            self.ensure_token()

    def get_api_key(self) -> str:
        with self.lock:
            if not self._api_key:
                if self._p(self.SECRETS_FILE).exists():
                    self._api_key = self._decode_secret(self._p(self.SECRETS_FILE).read_bytes()).strip()
                else:
                    raise ConfigStoreError("API key is not configured")
            return self._api_key

    def set_api_key(self, api_key: str) -> None:
        api_key = (api_key or "").strip()
        if not api_key:
            raise ConfigError("empty_api_key")
        with self.lock:
            self._atomic_write(self._p(self.SECRETS_FILE), self._encode_secret(api_key))
            self._api_key = api_key

    # ------------------------------------------------------------------ cache
    def load_cache(self) -> list[dict[str, Any]]:
        path = self._p(self.CACHE_FILE)
        if not path.exists():
            return []
        try:
            data = self._read_signed_json(self.CACHE_FILE)
            entries = data.get("entries", []) if isinstance(data, dict) else []
            return entries if isinstance(entries, list) else []
        except Exception:  # noqa: BLE001
            return []

    def save_cache(self, entries: list[dict[str, Any]]) -> None:
        try:
            with self.lock, self._file_lock():
                self._write_signed_json(self.CACHE_FILE, {"entries": entries[-500:]})
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------- file text
    def read_config_text(self) -> str:
        return self._p(self.CONFIG_FILE).read_text(encoding="utf-8")

    def config_mtime_ns(self) -> int:
        try:
            return self._p(self.CONFIG_FILE).stat().st_mtime_ns
        except OSError:
            return 0
