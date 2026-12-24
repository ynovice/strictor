"""Minimal DeepSeek API client (stdlib HTTP, OpenAI-compatible endpoint).

Uses `deepseek-flash` in non-thinking JSON mode.  Every successful call records
token usage so statistics can show spend for the day.  Errors carry a
machine-readable code/status; user-facing wording is produced by presentation
layers.
"""

from __future__ import annotations

import json
import re
import socket
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any

DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-flash"

# deepseek-flash list prices, USD per 1M tokens (off-peak); peak doubles them.
# Peak: 01:00-04:00 and 06:00-10:00 UTC, Monday-Friday.
_PRICE_OFFPEAK = {"hit": 0.003, "miss": 0.15, "out": 0.6}


def is_peak_utc(ts: float) -> bool:
    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    if dt.weekday() >= 5:
        return False
    return 1 <= dt.hour < 4 or 6 <= dt.hour < 10


def estimate_cost_usd(prompt_tokens: int, completion_tokens: int, cache_hit: int, cache_miss: int, ts: float | None = None) -> float:
    ts = time.time() if ts is None else ts
    mult = 2.0 if is_peak_utc(ts) else 1.0
    hit = max(0, int(cache_hit))
    miss = max(0, int(cache_miss))
    if hit == 0 and miss == 0:
        miss = max(0, int(prompt_tokens))
    return mult * (hit * _PRICE_OFFPEAK["hit"] + miss * _PRICE_OFFPEAK["miss"] + max(0, int(completion_tokens)) * _PRICE_OFFPEAK["out"]) / 1_000_000.0


class DeepSeekError(Exception):
    def __init__(
        self, message: str, status: int | None = None, code: str | None = None,
        *, detail: str | None = None, params: dict[str, Any] | None = None,
    ):
        self.message = message
        self.status = status
        self.code = code
        self.detail = detail
        self.params = dict(params or {})
        super().__init__(message)

    def to_dict(self) -> dict[str, Any]:
        return {
            "message": self.message, "status": self.status, "code": self.code,
            "detail": self.detail, "params": self.params,
        }


def _http_error_detail(raw: str) -> str:
    try:
        data = json.loads(raw)
        err = data.get("error", data) if isinstance(data, dict) else data
        if isinstance(err, dict):
            return str(err.get("message") or err.get("code") or "")
        if isinstance(err, str):
            return err
    except Exception:  # noqa: BLE001
        pass
    return raw[:300].strip()


def extract_json_object(text: str) -> dict[str, Any]:
    if not text:
        raise DeepSeekError("empty model response", code="empty_response")
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    try:
        val = json.loads(t)
        if isinstance(val, dict):
            return val
    except Exception:  # noqa: BLE001
        pass
    start, end = t.find("{"), t.rfind("}")
    if start != -1 and end > start:
        try:
            val = json.loads(t[start : end + 1])
            if isinstance(val, dict):
                return val
        except Exception:  # noqa: BLE001
            pass
    raise DeepSeekError("model response is not valid JSON", code="invalid_json")


class DeepSeekClient:
    def __init__(
        self, api_key: str, *, base_url: str = DEEPSEEK_BASE_URL, model: str = DEEPSEEK_MODEL,
        usage: Any = None, timeout: float = 45.0, max_retries: int = 1,
    ):
        self.api_key = (api_key or "").strip()
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.usage = usage
        self.timeout = timeout
        self.max_retries = max_retries

    def configure(self, *, api_key: str | None = None, timeout: float | None = None, max_retries: int | None = None,
                  base_url: str | None = None, model: str | None = None) -> None:
        if api_key is not None:
            self.api_key = api_key.strip()
        if timeout is not None:
            self.timeout = float(timeout)
        if max_retries is not None:
            self.max_retries = int(max_retries)
        if base_url is not None:
            self.base_url = base_url.rstrip("/")
        if model is not None:
            self.model = model

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None, timeout: float | None = None) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "StoicOverseer/1.0",
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read().decode("utf-8", "replace")
            except Exception:  # noqa: BLE001
                raw = ""
            detail = _http_error_detail(raw)
            raise DeepSeekError(f"HTTP {exc.code}: {detail}".strip(), status=exc.code, code="http_error", detail=detail) from exc
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise DeepSeekError(f"network error: {reason}", status=0, code="network", detail=str(reason)) from exc
        try:
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                raise ValueError("not an object")
            return parsed
        except Exception as exc:  # noqa: BLE001
            raise DeepSeekError("DeepSeek API returned invalid JSON", status=0, code="bad_json") from exc

    def _chat(self, messages: list[dict[str, Any]], *, kind: str, max_tokens: int, temperature: float, timeout: float | None) -> tuple[str, dict[str, Any]]:
        if not self.api_key:
            raise DeepSeekError("API key is not configured", status=401, code="no_api_key")
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "thinking": {"type": "disabled"},
            "response_format": {"type": "json_object"},
            "max_tokens": int(max_tokens),
            "temperature": float(temperature),
            "stream": False,
        }
        attempt = 0
        while True:
            try:
                try:
                    data = self._request("POST", "/chat/completions", payload, timeout=timeout)
                except DeepSeekError as exc:
                    if exc.status == 400 and "thinking" in (str(exc.detail or exc.message)).lower():
                        payload.pop("thinking", None)
                        data = self._request("POST", "/chat/completions", payload, timeout=timeout)
                    else:
                        raise
                break
            except DeepSeekError as exc:
                retryable = exc.status in (0, 408, 429) or (exc.status is not None and 500 <= exc.status < 600)
                if attempt < self.max_retries and retryable:
                    attempt += 1
                    time.sleep(1.2 * attempt)
                    continue
                self._log_api(kind, {}, ok=False)
                raise
        try:
            choices = data.get("choices") or []
            content = (choices[0].get("message") or {}).get("content") or ""
        except Exception as exc:  # noqa: BLE001
            raise DeepSeekError("unexpected DeepSeek API response structure", code="bad_response") from exc
        usage = data.get("usage") or {}
        self._log_api(kind, usage, ok=True)
        return content, usage

    def _log_api(self, kind: str, usage: dict[str, Any], ok: bool) -> None:
        if self.usage is None:
            return
        try:
            prompt = int(usage.get("prompt_tokens") or 0)
            completion = int(usage.get("completion_tokens") or 0)
            hit = int(usage.get("prompt_cache_hit_tokens") or 0)
            miss = usage.get("prompt_cache_miss_tokens")
            miss = int(miss) if miss is not None else max(0, prompt - hit)
            cost = estimate_cost_usd(prompt, completion, hit, miss) if ok else 0.0
            self.usage.log_api(kind, self.model, prompt, completion, hit, miss, cost, ok=ok)
        except Exception:  # noqa: BLE001
            pass

    def chat_json(self, messages: list[dict[str, Any]], *, kind: str, max_tokens: int = 500, temperature: float = 0.2, timeout: float | None = None) -> dict[str, Any]:
        content, _usage = self._chat(messages, kind=kind, max_tokens=max_tokens, temperature=temperature, timeout=timeout)
        return extract_json_object(content)

    def check_key(self, timeout: float = 15.0) -> dict[str, Any]:
        """Free key validation via GET /user/balance."""
        if not self.api_key:
            raise DeepSeekError("API key is not configured", status=401, code="no_api_key")
        data = self._request("GET", "/user/balance", timeout=timeout)
        infos = data.get("balance_infos") or []
        balances: list[dict[str, str]] = []
        for info in infos if isinstance(infos, list) else []:
            if not isinstance(info, dict):
                continue
            balances.append({
                "currency": str(info.get("currency", "")),
                "total_balance": str(info.get("total_balance", "—")),
                "granted_balance": str(info.get("granted_balance", "")),
                "topped_up_balance": str(info.get("topped_up_balance", "")),
            })
        chosen = next((b for b in balances if _balance_nonzero(b)), balances[0] if balances else {})
        return {
            "ok": True,
            "is_available": bool(data.get("is_available", True)),
            "balance": str(chosen.get("total_balance", "—")),
            "currency": str(chosen.get("currency", "")),
            "balances": balances,
        }


def _balance_nonzero(entry: dict[str, Any]) -> bool:
    try:
        return abs(float(str(entry.get("total_balance", "")).replace(",", "."))) > 1e-12
    except (TypeError, ValueError):
        return True  # non-numeric value — show it as is
