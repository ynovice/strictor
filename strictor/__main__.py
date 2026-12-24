"""Entry point: `python -m strictor` / `strictor.exe`."""

from __future__ import annotations

import sys


def _run() -> int:
    from .cli import main

    return int(main(sys.argv[1:]) or 0)


if __name__ == "__main__":
    sys.exit(_run())
