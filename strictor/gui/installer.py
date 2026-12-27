"""Per-user Windows installer for Strictor Desktop.

The downloaded ``Strictor.exe`` installs itself into
``%LOCALAPPDATA%\\Programs\\Strictor`` without administrator rights:

* copies the executable;
* creates the Start menu shortcut (only «Strictor»; a legacy «Удалить Strictor»
  shortcut from older versions is removed) and the autostart shortcut in the
  user's Startup folder;
* writes one per-user registry key,
  ``HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Strictor``,
  so Windows lists Strictor in «Installed apps». The key has no
  ``UninstallString``/``QuietUninstallString``, so Windows has no command to
  remove the app and offers no uninstall button;
* uninstall removes shortcuts and the registry key, stops the background agent
  and deletes the program files (optionally the user's data directory as well).
"""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from .. import APP_NAME, __version__
from ..guardian import clear_maintenance, install_watchdog_binary, write_maintenance
from ..locations import (
    EXE_NAME,
    appdata as _locations_appdata,
    default_data_dir,
    install_dir,
    installed_exe,
    is_running_from_install_dir,
    localappdata as _locations_localappdata,
)

UNINSTALL_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Strictor"
UNINSTALL_COMMAND_VALUES = ("UninstallString", "QuietUninstallString")
PUBLISHER_NAME = "ynovice"
_SHORTCUT_PS = r"""
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
$sc = $shell.CreateShortcut($env:STRICTOR_LNK_PATH)
$sc.TargetPath = $env:STRICTOR_LNK_TARGET
if ($env:STRICTOR_LNK_ARGS) { $sc.Arguments = $env:STRICTOR_LNK_ARGS }
if ($env:STRICTOR_LNK_WD) { $sc.WorkingDirectory = $env:STRICTOR_LNK_WD }
if ($env:STRICTOR_LNK_DESC) { $sc.Description = $env:STRICTOR_LNK_DESC }
if ($env:STRICTOR_LNK_ICON) { $sc.IconLocation = $env:STRICTOR_LNK_ICON }
$sc.Save()
"""
_MB_YESNO = 0x00000004
_MB_ICONERROR = 0x00000010
_MB_ICONQUESTION = 0x00000020
_MB_ICONINFORMATION = 0x00000040
_MB_DEFBUTTON2 = 0x00000100
_IDYES = 6
_MB_ICONWARNING = 0x00000030


def _localappdata() -> Path:
    return _locations_localappdata()


def _appdata() -> Path:
    return _locations_appdata()


def start_menu_folder() -> Path:
    return _appdata() / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Strictor"


def start_menu_shortcut() -> Path:
    return start_menu_folder() / "Strictor.lnk"


def legacy_uninstall_shortcut() -> Path:
    """Shortcut created by older versions; no longer created in the Start menu."""
    return start_menu_folder() / "Удалить Strictor.lnk"


def startup_shortcut() -> Path:
    return _appdata() / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Strictor.lnk"


def _hidden_flags() -> int:
    return int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))


def _running_exe() -> Path:
    return Path(sys.executable).resolve()


def is_installed() -> bool:
    try:
        return installed_exe().is_file()
    except Exception:  # noqa: BLE001
        return False


def autostart_enabled() -> bool:
    try:
        return startup_shortcut().is_file()
    except Exception:  # noqa: BLE001
        return False


def _create_shortcut(lnk: Path, target: Path, args: str = "", desc: str = "", icon: str = "") -> None:
    lnk.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update({
        "STRICTOR_LNK_PATH": str(lnk),
        "STRICTOR_LNK_TARGET": str(target),
        "STRICTOR_LNK_ARGS": args,
        "STRICTOR_LNK_WD": str(Path(target).parent),
        "STRICTOR_LNK_DESC": desc,
        "STRICTOR_LNK_ICON": icon or f"{target},0",
    })
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _SHORTCUT_PS],
        capture_output=True, timeout=30, env=env, creationflags=_hidden_flags(),
    )
    if proc.returncode != 0 or not lnk.exists():
        err = (proc.stderr or b"").decode("utf-8", "replace").strip()
        raise RuntimeError("Не удалось создать ярлык: " + (err[:200] or "PowerShell завершился с ошибкой"))


def _remove_legacy_uninstall_shortcut() -> None:
    try:
        lnk = legacy_uninstall_shortcut()
        if lnk.exists():
            lnk.unlink()
    except OSError:
        pass


def create_shortcuts(autostart: bool = True) -> dict[str, Any]:
    exe = installed_exe()
    if not exe.is_file():
        raise RuntimeError("Strictor.exe не найден в каталоге установки.")
    folder = start_menu_folder()
    folder.mkdir(parents=True, exist_ok=True)
    _create_shortcut(start_menu_shortcut(), exe, "", "Strictor — Страж дисциплины", f"{exe},0")
    _remove_legacy_uninstall_shortcut()
    auto = set_autostart(autostart)
    return {"start_menu": str(start_menu_shortcut()), "autostart": auto}


def set_autostart(enabled: bool) -> bool:
    """Create or remove the Startup-folder shortcut. Returns True when applied."""
    try:
        lnk = startup_shortcut()
        if enabled:
            exe = installed_exe()
            if not exe.is_file():
                return False
            _create_shortcut(lnk, exe, "--autostart", "Strictor — автозапуск", f"{exe},0")
            return True
        if lnk.exists():
            lnk.unlink()
        return True
    except Exception:  # noqa: BLE001
        return False


def _wow64_flag() -> int:
    import winreg

    return getattr(winreg, "KEY_WOW64_64KEY", 0)


def _read_reg_value(name: str, path: str = UNINSTALL_REG_KEY) -> Any:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ | _wow64_flag()) as key:
            return winreg.QueryValueEx(key, name)[0]
    except (ImportError, OSError):
        return None


def _write_reg_values(path: str, values: dict[str, Any], remove: tuple[str, ...] = ()) -> None:
    import winreg

    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE | _wow64_flag()) as key:
        for name, value in values.items():
            kind = winreg.REG_DWORD if isinstance(value, int) else winreg.REG_SZ
            winreg.SetValueEx(key, name, 0, kind, value)
        for name in remove:
            try:
                winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass


def _delete_reg_key(path: str = UNINSTALL_REG_KEY) -> None:
    import winreg

    winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, path, _wow64_flag(), 0)


def _install_dir_size_kb(directory: Path) -> int:
    total = 0
    try:
        for entry in directory.iterdir():
            try:
                if entry.is_file():
                    total += entry.stat().st_size
            except OSError:
                continue
    except OSError:
        pass
    return max(1, (total + 1023) // 1024) if total else 0


def uninstall_entry_values(
    install: Path | None = None, *, version: str | None = None, install_date: str | None = None
) -> dict[str, Any]:
    """Registry values for the Windows «Installed apps» entry of the current install.

    There is deliberately no UninstallString/QuietUninstallString: Windows knows
    the program is installed, but has no command to remove it from the UI.
    """
    inst = Path(install) if install else install_dir()
    exe = inst / EXE_NAME
    if install_date is None:
        existing = _read_reg_value("InstallDate")
        if isinstance(existing, str) and len(existing) == 8 and existing.isdigit():
            install_date = existing
        else:
            install_date = time.strftime("%Y%m%d")
    return {
        "DisplayName": APP_NAME,
        "DisplayVersion": version or __version__,
        "Publisher": PUBLISHER_NAME,
        "DisplayIcon": f"{exe},0",
        "InstallLocation": str(inst),
        "EstimatedSize": _install_dir_size_kb(inst),
        "InstallDate": install_date,
        "NoModify": 1,
        "NoRemove": 1,
    }


def register_installed_app(install: Path | None = None, *, version: str | None = None) -> bool:
    """Create or refresh the per-user «Installed apps» entry; never raises."""
    try:
        values = uninstall_entry_values(install, version=version)
        _write_reg_values(UNINSTALL_REG_KEY, values, remove=UNINSTALL_COMMAND_VALUES)
        return True
    except Exception:  # noqa: BLE001
        return False


def unregister_installed_app() -> bool:
    """Remove the «Installed apps» entry; never raises."""
    try:
        _delete_reg_key()
        return True
    except FileNotFoundError:
        return True
    except Exception:  # noqa: BLE001
        return False


def _kill_installed_processes(inst: Path, data: Path) -> None:
    try:
        import psutil
    except Exception:  # noqa: BLE001
        return
    me = os.getpid()
    inst_l = str(inst).lower()
    data_l = str(data).lower()
    for proc in psutil.process_iter(["pid", "name", "exe", "cmdline"]):
        try:
            if proc.info["pid"] == me:
                continue
            exe = str(proc.info.get("exe") or "").lower()
            args = " ".join(proc.info.get("cmdline") or []).lower()
            is_agent = "--agent" in args and data_l in args
            if exe.startswith(inst_l) or is_agent:
                proc.kill()
        except Exception:  # noqa: BLE001
            pass


def _stop_agent(data: Path) -> None:
    try:
        from ..client import CoreClient

        CoreClient(data).shutdown(timeout=2.0)
    except Exception:  # noqa: BLE001
        pass


def install_from_running_exe(autostart: bool = True) -> dict[str, Any]:
    """Install (or update) the running frozen Strictor.exe for the current user."""
    if not getattr(sys, "frozen", False):
        raise RuntimeError("Установка доступна только из собранного Strictor.exe.")
    src = _running_exe()
    dst = installed_exe()
    inst = dst.parent
    if src != dst.resolve():
        _stop_agent(default_data_dir())
        _kill_installed_processes(inst, default_data_dir())
        time.sleep(0.4)
        inst.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(EXE_NAME + ".new")
        try:
            shutil.copy2(src, tmp)
            os.replace(tmp, dst)
        except PermissionError as exc:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise RuntimeError("Не удалось заменить Strictor.exe: закройте запущенный Strictor и повторите установку.") from exc
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
    install_watchdog_binary(inst)
    links = create_shortcuts(autostart=autostart)
    register_installed_app(inst)
    return {
        "install_dir": str(inst),
        "exe": str(dst),
        "data_dir": str(default_data_dir()),
        "autostart": bool(links.get("autostart")),
        "start_menu": links.get("start_menu"),
    }


def launch_installed(extra_args: tuple[str, ...] = ()) -> bool:
    exe = installed_exe()
    if not exe.is_file():
        return False
    try:
        subprocess.Popen(
            [str(exe), *extra_args], cwd=str(exe.parent), close_fds=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return True
    except Exception:  # noqa: BLE001
        return False


def _message_box(text: str, *, icon: int = _MB_ICONINFORMATION, yesno: bool = False, default_no: bool = True) -> int:
    if os.name != "nt":
        return 0
    flags = icon | (_MB_YESNO if yesno else 0) | (_MB_DEFBUTTON2 if (yesno and default_no) else 0)
    try:
        return int(ctypes.windll.user32.MessageBoxW(None, text, "Strictor", flags))
    except Exception:  # noqa: BLE001
        return 0


def _wait_for_pid_exit(pid: int, timeout: float = 25.0) -> None:
    if pid <= 0:
        return
    deadline = time.time() + timeout
    try:
        import psutil

        proc = psutil.Process(pid)
        proc.wait(timeout=timeout)
        return
    except Exception:  # noqa: BLE001
        pass
    while time.time() < deadline:
        try:
            import psutil

            if not psutil.pid_exists(pid):
                return
        except Exception:  # noqa: BLE001
            return
        time.sleep(0.2)


def uninstall(purge: bool = False, data_dir: Path | None = None, install: Path | None = None) -> dict[str, Any]:
    """Remove shortcuts, stop the agent/watchdog and delete the install dir (and data if purge)."""
    inst = Path(install) if install else install_dir()
    data = Path(data_dir) if data_dir else default_data_dir()
    write_maintenance(data, "uninstall")
    try:
        _stop_agent(data)
        _kill_installed_processes(inst, data)
        time.sleep(0.5)
        unregister_installed_app()
        try:
            shutil.rmtree(start_menu_folder(), ignore_errors=True)
        except Exception:  # noqa: BLE001
            pass
        for lnk in (startup_shortcut(),):
            try:
                if lnk.exists():
                    lnk.unlink()
            except Exception:  # noqa: BLE001
                pass
        # legacy CLI shim from earlier versions
        try:
            legacy = _localappdata() / "Microsoft" / "WindowsApps" / "strictor.cmd"
            if legacy.exists():
                legacy.unlink()
        except Exception:  # noqa: BLE001
            pass
        for _ in range(14):
            shutil.rmtree(inst, ignore_errors=True)
            if not inst.exists():
                break
            _kill_installed_processes(inst, data)
            time.sleep(0.3)
        purged = False
        if purge:
            _stop_agent(data)
            for _ in range(10):
                shutil.rmtree(data, ignore_errors=True)
                if not data.exists():
                    break
                _kill_installed_processes(inst, data)
                time.sleep(0.25)
            purged = not data.exists()
        return {"ok": not inst.exists(), "install_dir_removed": not inst.exists(), "purged": purged, "data_dir": str(data)}
    finally:
        clear_maintenance(data)


def _clean_install_dir(inst: Path, keep: str = EXE_NAME) -> None:
    """Remove stale files left in the app-owned install directory by older versions."""
    try:
        if not inst.is_dir():
            return
        for entry in inst.iterdir():
            if entry.name == keep:
                continue
            try:
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink()
            except OSError:
                pass
    except Exception:  # noqa: BLE001
        pass


def replace_installed_exe(source_exe: Path, install: Path | None = None, *, attempts: int = 40, delay: float = 0.25) -> Path:
    """Replace the installed Strictor.exe with source_exe; retry while Windows releases file locks."""
    inst = Path(install) if install else install_dir()
    src = Path(source_exe).resolve()
    dst = (inst / EXE_NAME).resolve()
    inst.mkdir(parents=True, exist_ok=True)
    if src == dst:
        _clean_install_dir(inst)
        return dst
    tmp = dst.with_name(EXE_NAME + ".new")
    last_exc: Exception | None = None
    for _ in range(max(1, int(attempts))):
        try:
            if tmp.exists():
                tmp.unlink()
            shutil.copy2(src, tmp)
            os.replace(tmp, dst)
            _clean_install_dir(inst)
            return dst
        except PermissionError as exc:
            last_exc = exc
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
            time.sleep(max(0.05, float(delay)))
        except OSError as exc:
            last_exc = exc
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
            time.sleep(max(0.05, float(delay)))
    try:
        if tmp.exists():
            tmp.unlink()
    except OSError:
        pass
    raise RuntimeError("Не удалось заменить Strictor.exe: файл занят другим процессом.") from last_exc


def cleanup_update_temp_dirs(keep: Path | None = None) -> None:
    """Delete leftover strictor-update-* staging folders from %TEMP%."""
    try:
        base = Path(tempfile.gettempdir())
        keep_res = keep.resolve() if keep is not None else None
        for entry in base.glob("strictor-update-*"):
            try:
                if not entry.is_dir():
                    continue
                if keep_res is not None and entry.resolve() == keep_res:
                    continue
                shutil.rmtree(entry, ignore_errors=True)
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass


def _schedule_dir_delete(directory: Path, delay_seconds: int = 4) -> None:
    try:
        base = Path(tempfile.gettempdir()).resolve()
        target = directory.resolve()
        if target.parent != base or not target.name.lower().startswith("strictor-update-"):
            return
    except Exception:  # noqa: BLE001
        return
    try:
        cmd = f'cmd.exe /c ping 127.0.0.1 -n {max(2, int(delay_seconds))} >nul & rmdir /s /q "{directory}"'
        subprocess.Popen(
            cmd, close_fds=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=_hidden_flags(),
        )
    except Exception:  # noqa: BLE001
        pass


def run_update_worker(data_dir: Path | None = None, install: Path | None = None, *, wait_pid: int = 0, source_exe: Path | None = None) -> int:
    """Hidden update step: wait for the old app, swap Strictor.exe, clean old files and start the new version.

    The downloaded new Strictor.exe launches itself with ``--update-worker``.
    We cannot overwrite the running installed exe from inside it, so this worker
    waits for the old GUI/agent to exit, replaces the installed exe, removes
    stale app files and temporary download folders, restores shortcuts and
    starts the newly installed version.
    """
    try:
        os.chdir(str(Path(tempfile.gettempdir())))
    except Exception:  # noqa: BLE001
        pass
    data = Path(data_dir) if data_dir else default_data_dir()
    inst = Path(install) if install else install_dir()
    src = Path(source_exe) if source_exe else _running_exe()
    update_dir = src.parent if src.parent.name.lower().startswith("strictor-update-") else None
    write_maintenance(data, "update")
    try:
        _wait_for_pid_exit(int(wait_pid or 0), timeout=20.0)
        _stop_agent(data)
        # Wait briefly for the old GUI, then stop any remaining installed processes/agent/watchdog.
        _kill_installed_processes(inst, data)
        time.sleep(0.35)
        _kill_installed_processes(inst, data)
        autostart = autostart_enabled()
        replace_installed_exe(src, inst)
        cleanup_update_temp_dirs(keep=update_dir)
        try:
            create_shortcuts(autostart=autostart)
        except Exception:  # noqa: BLE001
            # The shortcuts point to the same installed path, so they stay valid even if re-create fails.
            pass
        register_installed_app(inst)
        if not launch_installed():
            raise RuntimeError("Новый Strictor установлен, но не удалось его запустить. Откройте Strictor из меню «Пуск».")
        return 0
    except Exception as exc:  # noqa: BLE001
        try:
            _message_box(f"Не удалось обновить Strictor: {exc}", icon=_MB_ICONERROR)
        except Exception:  # noqa: BLE001
            pass
        return 1
    finally:
        clear_maintenance(data)
        if update_dir is not None:
            _schedule_dir_delete(update_dir)


def spawn_update_worker(downloaded_exe: Path, data_dir: Path, *, wait_pid: int | None = None, install: Path | None = None) -> int:
    """Start the downloaded (new) Strictor.exe as a hidden update worker."""
    src = Path(downloaded_exe).resolve()
    if not src.is_file():
        raise RuntimeError("Скачанный файл обновления не найден.")
    inst = Path(install) if install else install_dir()
    cmd = [
        str(src), "--update-worker", "--data-dir", str(data_dir), "--install-dir", str(inst),
        "--wait-pid", str(os.getpid() if wait_pid is None else int(wait_pid)),
    ]
    try:
        proc = subprocess.Popen(
            cmd, cwd=str(src.parent), close_fds=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=_hidden_flags(),
        )
        return int(proc.pid)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Не удалось запустить установку обновления: {exc}") from exc


def _schedule_self_delete(exe: Path) -> None:
    try:
        cmd = f'cmd.exe /c ping 127.0.0.1 -n 3 >nul & del /f /q "{exe}"'
        subprocess.Popen(
            cmd, close_fds=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_hidden_flags(),
        )
    except Exception:  # noqa: BLE001
        pass


def run_uninstall_worker(data_dir: Path, install: Path | None, *, purge: bool = False, wait_pid: int = 0) -> int:
    """Internal worker (runs from a temp copy of Strictor.exe after the app exits)."""
    # Never keep the install directory as the current directory: Windows cannot delete a process's cwd.
    try:
        os.chdir(str(Path(tempfile.gettempdir())))
    except Exception:  # noqa: BLE001
        pass
    write_maintenance(data_dir, "uninstall")
    try:
        _wait_for_pid_exit(int(wait_pid or 0))
        try:
            res = uninstall(purge=bool(purge), data_dir=data_dir, install=install)
        except Exception as exc:  # noqa: BLE001
            _message_box(f"Не удалось удалить Strictor: {exc}", icon=_MB_ICONERROR)
            return 1
        try:
            if getattr(sys, "frozen", False):
                _schedule_self_delete(_running_exe())
        except Exception:  # noqa: BLE001
            pass
        if res.get("ok"):
            extra = " Данные и API-ключ удалены." if (purge and res.get("purged")) else (" Правила, статистика и ключ сохранены." if not purge else " Данные удалить не удалось — удалите каталог вручную.")
            _message_box("Strictor удалён с компьютера." + extra, icon=_MB_ICONINFORMATION)
            return 0
        _message_box("Файлы программы удалить не полностью — возможно, Strictor ещё запущен. Закройте его и повторите попытку.", icon=_MB_ICONWARNING)
        return 1
    finally:
        clear_maintenance(data_dir)


def spawn_uninstall_worker(purge: bool, data_dir: Path, install: Path | None = None) -> bool:
    """Copy the running exe to TEMP and launch the uninstall worker."""
    if not getattr(sys, "frozen", False):
        return False
    inst = Path(install) if install else install_dir()
    tmp_dir = Path(tempfile.gettempdir()) / "strictor-uninstall"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_exe = tmp_dir / "StrictorUninstall.exe"
    src = _running_exe()
    try:
        if src != tmp_exe.resolve():
            try:
                if tmp_exe.exists():
                    tmp_exe.unlink()
            except OSError:
                pass
            shutil.copy2(src, tmp_exe)
    except Exception:  # noqa: BLE001
        tmp_exe = tmp_dir / f"StrictorUninstall-{os.getpid()}.exe"
        shutil.copy2(src, tmp_exe)
    cmd = [
        str(tmp_exe), "--uninstall-worker", "--data-dir", str(data_dir),
        "--install-dir", str(inst), "--wait-pid", str(os.getpid()),
    ]
    if purge:
        cmd.append("--purge")
    try:
        subprocess.Popen(
            cmd, cwd=str(tmp_dir), close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, creationflags=_hidden_flags(),
        )
        return True
    except Exception:  # noqa: BLE001
        return False


def run_uninstall_interactive(data_dir: Path | None = None) -> int:
    """Entry for the internal `Strictor.exe --uninstall` flag: native confirm dialogs."""
    if not getattr(sys, "frozen", False):
        _message_box("Удаление доступно в установленной версии Strictor.", icon=_MB_ICONERROR)
        return 1
    data = Path(data_dir) if data_dir else default_data_dir()
    if _message_box(
        "Удалить Strictor с этого компьютера?\n\nЯрлыки в меню «Пуск», автозапуск, запись в списке установленных программ и файлы программы будут удалены.",
        icon=_MB_ICONQUESTION, yesno=True,
    ) != _IDYES:
        return 0
    purge = _message_box(
        "Также удалить правила, статистику и сохранённый API-ключ?\n\n«Нет» — данные останутся и будут доступны после повторной установки.",
        icon=_MB_ICONQUESTION, yesno=True,
    ) == _IDYES
    if not spawn_uninstall_worker(purge, data):
        _message_box("Не удалось запустить удаление. Попробуйте ещё раз.", icon=_MB_ICONERROR)
        return 1
    return 0
