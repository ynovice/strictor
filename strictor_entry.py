"""PyInstaller entry point for the single-file Strictor.exe (windowed desktop app)."""

import sys

from strictor.gui.entry import main

if __name__ == "__main__":
    sys.exit(int(main(sys.argv[1:]) or 0))
