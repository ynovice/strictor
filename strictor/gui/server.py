"""Tiny local static server for the desktop GUI (assets only, bound to 127.0.0.1)."""
from __future__ import annotations

import functools
import mimetypes
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WEB_DIR = Path(__file__).resolve().parent / "web"

mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("font/ttf", ".ttf")
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")


class _Handler(SimpleHTTPRequestHandler):
    def end_headers(self) -> None:  # no-store for local dev assets
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def log_message(self, fmt: str, *args: object) -> None:  # silence access logs
        return


def start_static_server() -> tuple[ThreadingHTTPServer, str]:
    handler = functools.partial(_Handler, directory=str(WEB_DIR))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    srv.daemon_threads = True
    th = threading.Thread(target=srv.serve_forever, name="strictor-gui-http", daemon=True)
    th.start()
    host, port = srv.server_address[0], srv.server_address[1]
    return srv, f"http://{host}:{port}/index.html"
