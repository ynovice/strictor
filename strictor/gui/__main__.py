"""Entry point: python -m strictor.gui (same as `python -m strictor` / Strictor.exe)."""
from __future__ import annotations

import sys

from .entry import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
