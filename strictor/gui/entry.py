"""Single entry point for Strictor Desktop.

* ``Strictor.exe`` (installed or downloaded) or ``python -m strictor`` opens the
  desktop window; when a downloaded exe is started from outside the install
  directory, the same window shows the installer screen first.
* ``--agent`` runs the hidden background monitoring daemon (spawned by the UI).
* ``--uninstall`` shows the native uninstall confirmation; ``--uninstall-worker``
  is the internal cleanup step executed from a temporary copy of the exe.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def default_data_dir() -> Path:
    from .installer import default_data_dir as _default

    return _default()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="Strictor", add_help=True)
    parser.add_argument("--data-dir", default=None, help="каталог данных (по умолчанию %%LOCALAPPDATA%%\\Strictor)")
    parser.add_argument("--agent", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--autostart", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--uninstall", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--uninstall-worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--update-worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--install-dir", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--purge", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--wait-pid", type=int, default=0, help=argparse.SUPPRESS)
    parser.add_argument("--no-agent", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--no-tray", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--width", type=int, default=0, help=argparse.SUPPRESS)
    parser.add_argument("--height", type=int, default=0, help=argparse.SUPPRESS)
    parser.add_argument("--debug-ui", action="store_true", help=argparse.SUPPRESS)
    args, _unknown = parser.parse_known_args(argv)
    data_dir = Path(args.data_dir).expanduser().resolve() if args.data_dir else default_data_dir()

    if args.agent:
        from ..agent import run_agent_process
        from ..logging_setup import setup_logging

        try:
            data_dir.mkdir(parents=True, exist_ok=True)
        except Exception:  # noqa: BLE001
            pass
        setup_logging(data_dir, False)
        return int(run_agent_process(data_dir, False) or 0)

    if args.uninstall_worker:
        from .installer import run_uninstall_worker

        install = Path(args.install_dir) if args.install_dir else None
        return int(run_uninstall_worker(data_dir, install, purge=bool(args.purge), wait_pid=int(args.wait_pid or 0)) or 0)

    if args.update_worker:
        from .installer import run_update_worker

        install = Path(args.install_dir) if args.install_dir else None
        return int(run_update_worker(data_dir, install, wait_pid=int(args.wait_pid or 0)) or 0)

    if args.uninstall:
        from .installer import run_uninstall_interactive

        return int(run_uninstall_interactive(data_dir) or 0)

    frozen = bool(getattr(sys, "frozen", False))
    install_mode = False
    if frozen:
        from .installer import is_running_from_install_dir

        install_mode = not is_running_from_install_dir()

    from .app import run_gui

    width = int(args.width or (1000 if install_mode else 1440))
    height = int(args.height or (700 if install_mode else 900))
    return int(run_gui(
        data_dir,
        allow_agent=not args.no_agent,
        allow_tray=not args.no_tray and not install_mode,
        width=width,
        height=height,
        debug=bool(args.debug_ui),
        install_mode=install_mode,
        start_minimized=bool(args.autostart) and not install_mode,
    ) or 0)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
