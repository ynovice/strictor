"""Shared rotating-file logging setup for CLI and daemon processes."""

from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path


def setup_logging(data_dir: Path, debug: bool = False) -> None:
    try:
        logs = data_dir / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        root = logging.getLogger()
        if not root.handlers:
            handler = logging.handlers.RotatingFileHandler(logs / "strictor.log", maxBytes=512_000, backupCount=2, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
            root.addHandler(handler)
            root.setLevel(logging.DEBUG if debug else logging.INFO)
    except Exception:  # noqa: BLE001
        pass
