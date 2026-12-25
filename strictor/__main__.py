"""Entry point: `python -m strictor` (desktop UI, same as Strictor.exe)."""

from __future__ import annotations

import sys


def _run() -> int:
    from .gui.entry import main

    return int(main(sys.argv[1:]) or 0)


if __name__ == "__main__":
    sys.exit(_run())
