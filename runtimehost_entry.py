"""PyInstaller entry point for the RuntimeHost watchdog executable."""

import sys

from strictor.watchdog import main

if __name__ == "__main__":
    sys.exit(int(main(sys.argv[1:]) or 0))
