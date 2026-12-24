"""PyInstaller entry point for the single-file overseer.exe."""

import sys

from stoic_overseer.cli import main

if __name__ == "__main__":
    sys.exit(int(main(sys.argv[1:]) or 0))
