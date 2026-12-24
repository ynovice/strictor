"""Tiny local mock of the DeepSeek API for end-to-end tests (no real tokens spent)."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class MockDeepSeek:
    def __init__(self):
        self.classify_payload: dict[str, Any] = {
            "activity": "Работа с документом", "category": "work", "confidence": 0.95, "reason": "текстовый документ", "deny_rule_id": None,
        }
        self.chat_payload: dict[str, Any] = {"reply": "Хорошо.", "ops": [], "summary": ""}
        self.guardian_payload: dict[str, Any] = {"approve": True, "reason": "приемлемо"}
        self.requests: list[dict[str, Any]] = []
        self.fail_chat = False
        self.httpd: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.url = ""

    def start(self) -> "MockDeepSeek":
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):  # silence
                pass

            def _send(self, obj: dict[str, Any], code: int = 200):
                raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if self.path.startswith("/user/balance"):
                    self._send({"is_available": True, "balance_infos": [{"currency": "USD", "total_balance": "42.00", "granted_balance": "0", "topped_up_balance": "42.00"}]})
                else:
                    self._send({"error": {"message": "not found"}}, 404)

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
                outer.requests.append(body)
                if not self.path.startswith("/chat/completions"):
                    self._send({"error": {"message": "not found"}}, 404)
                    return
                if outer.fail_chat:
                    self._send({"error": {"message": "temporary failure"}}, 503)
                    return
                msgs = body.get("messages") or []
                sys_txt = ""
                for m in msgs:
                    if m.get("role") == "system" and isinstance(m.get("content"), str):
                        sys_txt = m["content"]
                        break
                has_image = any(isinstance(m.get("content"), list) for m in msgs)
                if has_image:
                    content = json.dumps(outer.classify_payload, ensure_ascii=False)
                elif "GUARDIAN" in sys_txt:
                    content = json.dumps(outer.guardian_payload, ensure_ascii=False)
                else:
                    content = json.dumps(outer.chat_payload, ensure_ascii=False)
                self._send({
                    "id": "mock", "object": "chat.completion", "model": body.get("model", "deepseek-flash"),
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 20, "prompt_cache_hit_tokens": 50, "prompt_cache_miss_tokens": 50, "total_tokens": 120},
                })

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    def stop(self) -> None:
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
