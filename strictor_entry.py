"""PyInstaller entry point for the single-file strictor.exe."""

import sys

from strictor.cli import main

if __name__ == "__main__":
    sys.exit(int(main(sys.argv[1:]) or 0))
