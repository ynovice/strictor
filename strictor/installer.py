"""Single-exe install / manual update / uninstall and Windows Task Scheduler helpers."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

import psutil

from . import INSTALL_DIR_NAME, DATA_DIR_NAME, TASK_AGENT, TASK_WATCHDOG, __version__
from .client import CoreClient, ping
from .confirm import quote_confirm_local
from .core import is_configured, load_state_snapshot
from .sysops import current_user, hidden_subprocess_flags, is_admin, run_as_admin, run_schtasks

LAUNCH_VBS = "launch_agent.vbs"


def default_install_dir() -> Path:
    pf = os.environ.get("ProgramFiles") or r"C:\Program Files"
    return Path(pf) / INSTALL_DIR_NAME


def default_prod_data_dir() -> Path:
    pd = os.environ.get("ProgramData") or r"C:\ProgramData"
    return Path(pd) / DATA_DIR_NAME


def shim_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "Microsoft" / "WindowsApps" / "overseer.cmd"


def vbs_content(exe_path: Path, data_dir: Path) -> str:
    exe = str(exe_path)
    data = str(data_dir)
    return (
        'Set sh = CreateObject("WScript.Shell")\r\n'
        f'sh.Run """{exe}"" --data-dir ""{data}"" _agent", 0, False\r\n'
    )


def shim_content(exe_path: Path) -> str:
    return f'@echo off\r\n"{exe_path}" %*\r\n'


def _schtasks_ok(args: list[str]) -> bool:
    try:
        r = run_schtasks(args)
        return r.returncode == 0
    except Exception:
        return False


def register_tasks(install_dir: Path, exe_path: Path, data_dir: Path) -> list[str]:
    logs: list[str] = []
    vbs = install_dir / LAUNCH_VBS
    vbs.write_text(vbs_content(exe_path, data_dir), encoding="ascii", errors="ignore")
    user = current_user()
    tr_agent = f'wscript.exe //B //NoLogo "{vbs}"'
    ok = _schtasks_ok([
        "/Create", "/TN", TASK_AGENT, "/TR", tr_agent, "/SC", "ONLOGON", "/RU", user, "/RL", "HIGHEST", "/IT", "/F",
    ])
    logs.append(("Задача агента зарегистрирована." if ok else "Не удалось зарегистрировать задачу агента."))
    tr_watch = f'"{exe_path}" --data-dir "{data_dir}" _watchdog'
    ok2 = _schtasks_ok([
        "/Create", "/TN", TASK_WATCHDOG, "/TR", tr_watch, "/SC", "MINUTE", "/MO", "1", "/RU", "SYSTEM", "/RL", "HIGHEST", "/F",
    ])
    logs.append(("Задача-сторож зарегистрирована." if ok2 else "Не удалось зарегистрировать задачу-сторож."))
    try:
        sh = shim_path()
        sh.parent.mkdir(parents=True, exist_ok=True)
        sh.write_text(shim_content(exe_path), encoding="utf-8")
        logs.append(f"Команда overseer установлена: {sh}")
    except Exception as exc:  # noqa: BLE001
        logs.append(f"Не удалось создать overseer.cmd: {exc}")
    return logs


def delete_tasks() -> None:
    run_schtasks(["/Delete", "/TN", TASK_AGENT, "/F"])
    run_schtasks(["/Delete", "/TN", TASK_WATCHDOG, "/F"])
    try:
        sh = shim_path()
        if sh.exists():
            sh.unlink()
    except Exception:
        pass


def start_agent_task() -> bool:
    return _schtasks_ok(["/Run", "/TN", TASK_AGENT])


def stop_tasks_and_agents(data_dir: Path, install_dir: Path) -> None:
    """Temporarily stop watchdog + agent for an update/uninstall. Requires admin."""
    _schtasks_ok(["/Change", "/TN", TASK_WATCHDOG, "/DISABLE"])
    try:
        CoreClient(data_dir).shutdown(timeout=2.0)
    except Exception:
        pass
    _schtasks_ok(["/End", "/TN", TASK_AGENT])
    time.sleep(0.4)
    me = os.getpid()
    needles = [str(data_dir).lower(), str(install_dir).lower()]
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            if proc.info["pid"] == me:
                continue
            cmd = " ".join(proc.info.get("cmdline") or []).lower()
            if "_agent" in cmd and any(n in cmd for n in needles):
                proc.terminate()
        except Exception:
            pass
    time.sleep(0.5)


def _copy_exe_atomic(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".new")
    shutil.copy2(src, tmp)
    os.replace(tmp, dst)


def _install_shim_and_acl(install_dir: Path, data_dir: Path, exe_path: Path) -> list[str]:
    data_dir.mkdir(parents=True, exist_ok=True)
    logs: list[str] = []
    try:
        # Administrators + SYSTEM full control; other users read/execute only.
        subprocess.run(
            ["icacls.exe", str(data_dir), "/inheritance:r", "/grant:r", "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F", "*S-1-5-32-545:(OI)(CI)RX"],
            capture_output=True, timeout=20, creationflags=hidden_subprocess_flags(),
        )
        logs.append("Права на каталог данных настроены.")
    except Exception as exc:  # noqa: BLE001
        logs.append(f"Не удалось настроить ACL: {exc}")
    return logs


def _health_check(data_dir: Path, expected_version: str = __version__, timeout: float = 12.0) -> bool:
    deadline = time.time() + timeout
    client = CoreClient(data_dir)
    while time.time() < deadline:
        try:
            if client.version(timeout=1.5) == expected_version:
                return True
        except Exception:
            pass
        time.sleep(0.4)
    return False


def apply_exe_update(new_exe: Path, data_dir: Path, install_dir: Path, *, print_fn: Callable[[str], None] = print, need_confirm: bool = False) -> bool:
    """Replace install_dir/overseer.exe with new_exe, preserving data; rollback on failure. Elevated."""
    target = install_dir / "overseer.exe"
    try:
        if Path(new_exe).resolve() == target.resolve():
            print_fn("Источник и цель обновления совпадают; замена не требуется.")
            return False
    except Exception:
        pass
    state = None
    try:
        state = load_state_snapshot(data_dir)
    except Exception:
        state = None
    if need_confirm and state is not None:
        print_fn("")
        if not quote_confirm_local("Для обновления перепечатайте цитату:", state.config, print_fn=print_fn):
            print_fn("Обновление отменено. Установленная версия не изменена.")
            return False
    backup_dir = data_dir / "updates"
    backup = backup_dir / "overseer-old.exe"
    backup_dir.mkdir(parents=True, exist_ok=True)
    print_fn("Остановка сторожа и агента...")
    stop_tasks_and_agents(data_dir, install_dir)
    had_old = target.exists()
    if had_old:
        try:
            if backup.exists():
                backup.unlink()
            shutil.copy2(target, backup)
            print_fn("Резервная копия текущей версии... OK")
        except Exception as exc:  # noqa: BLE001
            print_fn(f"Не удалось создать резервную копию: {exc}. Обновление отменено.")
            register_tasks(install_dir, target, data_dir)
            _schtasks_ok(["/Run", "/TN", TASK_AGENT])
            return False
    try:
        _copy_exe_atomic(new_exe, target)
        print_fn("Новый overseer.exe установлен... OK")
    except Exception as exc:  # noqa: BLE001
        print_fn(f"Не удалось заменить overseer.exe: {exc}")
        if had_old and backup.exists():
            try:
                _copy_exe_atomic(backup, target)
            except Exception:
                pass
        register_tasks(install_dir, target, data_dir)
        _schtasks_ok(["/Run", "/TN", TASK_AGENT])
        return False
    for line in register_tasks(install_dir, target, data_dir):
        print_fn(line)
    _schtasks_ok(["/Run", "/TN", TASK_WATCHDOG])
    start_agent_task()
    print_fn("Запуск агента и проверка...")
    if _health_check(data_dir, __version__):
        try:
            backup.unlink()
        except OSError:
            pass
        print_fn("Проверка агента... OK")
        print_fn("")
        print_fn(f"Обновление завершено: установлена версия {__version__}.")
        print_fn("Режим, правила, настройки и статистика сохранены.")
        return True
    print_fn("Агент новой версии не запустился. Выполняю откат...")
    stop_tasks_and_agents(data_dir, install_dir)
    if had_old and backup.exists():
        try:
            _copy_exe_atomic(backup, target)
            register_tasks(install_dir, target, data_dir)
            _schtasks_ok(["/Run", "/TN", TASK_WATCHDOG])
            start_agent_task()
            print_fn("Откат выполнен, восстановлена предыдущая версия.")
        except Exception as exc:  # noqa: BLE001
            print_fn(f"ОШИБКА отката: {exc}. Установите предыдущий релиз вручную.")
    else:
        print_fn("Предыдущей версии не было; установка не завершена.")
    return False


def run_install(install_dir: Path, data_dir: Path, *, elevated: bool = False, input_fn: Callable[[str], str] = input, print_fn: Callable[[str], None] = print, prompt_api_key: bool = True, edit_advanced: bool = False, getpass_fn: Any = None) -> int:
    """Entry for `overseer install` (fresh install or manual update of an existing installation)."""
    from . import setup_wizard

    frozen = bool(getattr(sys, "frozen", False))
    if not frozen:
        print_fn("Команда install предназначена для собранного overseer.exe.")
        print_fn("Для запуска из исходников используйте: python -m stoic_overseer setup --data-dir <каталог>")
        return 1
    if not is_admin() and not elevated:
        print_fn("Для установки нужны права администратора. Запрашиваю повышение прав (UAC)...")
        exe = sys.executable
        params = f'--data-dir "{data_dir}" install --elevated --install-dir "{install_dir}"'
        if not run_as_admin(exe, params):
            print_fn("Повышение прав отклонено. Установка не выполнена.")
            return 1
        print_fn("Открыто окно установки с правами администратора. Следуйте инструкциям в нём.")
        return 0
    target = install_dir / "overseer.exe"
    existing = target.exists() and is_configured(data_dir)
    if existing:
        try:
            if Path(sys.executable).resolve() == target.resolve():
                print_fn("Вы запустили уже установленную копию overseer.exe.")
                print_fn("Для ручного обновления скачайте новый overseer.exe из GitHub Releases и запустите его: .\\overseer.exe install")
                print_fn("Либо используйте: overseer update")
                return 1
        except Exception:
            pass
        try:
            old_ver_raw = subprocess.run([str(target), "--version"], capture_output=True, text=True, timeout=15, creationflags=hidden_subprocess_flags()).stdout.strip()
            old_ver = old_ver_raw.split()[-1] if old_ver_raw else "?"
        except Exception:
            old_ver = "?"
        print_fn(f"Обнаружена установленная версия Stoic Overseer: {old_ver}")
        print_fn(f"В устанавливаемом файле: {__version__}")
        if old_ver == __version__:
            print_fn("Версии совпадают — выполняется переустановка текущей версии.")
        return 0 if apply_exe_update(Path(sys.executable), data_dir, install_dir, print_fn=print_fn, need_confirm=True) else 1

    # Fresh install
    print_fn(f"Установка Stoic Overseer {__version__} в {install_dir} ...")
    install_dir.mkdir(parents=True, exist_ok=True)
    for line in _install_shim_and_acl(install_dir, data_dir, target):
        print_fn(line)
    try:
        _copy_exe_atomic(Path(sys.executable), target)
        print_fn("Файлы установлены... OK")
    except Exception as exc:  # noqa: BLE001
        print_fn(f"Не удалось скопировать overseer.exe: {exc}")
        return 1
    try:
        sh = shim_path()
        sh.parent.mkdir(parents=True, exist_ok=True)
        sh.write_text(shim_content(target), encoding="utf-8")
        print_fn(f"Команда overseer установлена: {sh}")
    except Exception as exc:  # noqa: BLE001
        print_fn(f"Не удалось создать overseer.cmd: {exc}")
    if is_configured(data_dir):
        print_fn("Существующая конфигурация найдена — мастер setup пропущен, правила и настройки сохранены.")
        ok = True
    else:
        kwargs: dict[str, Any] = dict(input_fn=input_fn, print_fn=print_fn, prompt_api_key=prompt_api_key, edit_advanced=edit_advanced)
        if getpass_fn is not None:
            kwargs["getpass_fn"] = getpass_fn
        ok = setup_wizard.run_setup(data_dir, **kwargs)
        if not ok:
            print_fn("Настройка не завершена. Задачи автозапуска не зарегистрированы. Запустите setup позже: overseer setup")
            return 1
    for line in register_tasks(install_dir, target, data_dir):
        print_fn(line)
    _schtasks_ok(["/Run", "/TN", TASK_WATCHDOG])
    start_agent_task()
    print_fn("Запуск агента...")
    if _health_check(data_dir):
        print_fn("Агент запущен и отвечает. Установка завершена.")
        print_fn("Откройте новый терминал и проверьте: overseer status")
        return 0
    print_fn("Агент не ответил после запуска. Проверьте: overseer doctor (или перезагрузитесь).")
    return 1


def run_uninstall(data_dir: Path, install_dir: Path, *, elevated: bool = False, purge: bool = False, input_fn: Callable[[str], str] = input, print_fn: Callable[[str], None] = print) -> int:
    """Uninstall: copy self to temp, elevate, stop tasks, remove install dir; optional data purge."""
    if not getattr(sys, "frozen", False):
        print_fn("Команда uninstall предназначена для собранного overseer.exe.")
        return 1
    current = Path(sys.executable).resolve()
    tmp_dir = Path(tempfile.gettempdir()) / "stoic-overseer-uninstall"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_exe = tmp_dir / "overseer-uninstall.exe"
    is_temp = current == tmp_exe.resolve()
    if not is_temp:
        shutil.copy2(current, tmp_exe)
    if not is_admin() and not elevated:
        print_fn("Для удаления нужны права администратора. Запрашиваю повышение прав (UAC)...")
        params = f'--data-dir "{data_dir}" _apply-uninstall --elevated --install-dir "{install_dir}"' + (" --purge" if purge else "")
        if not run_as_admin(str(tmp_exe), params):
            print_fn("Повышение прав отклонено. Удаление отменено.")
            return 1
        print_fn("Открыто окно удаления с правами администратора.")
        return 0
    if is_admin() and not is_temp:
        # Already elevated but running from the install dir: hand over to the temp copy so the exe can be deleted.
        params = ["--data-dir", str(data_dir), "_apply-uninstall", "--elevated", "--install-dir", str(install_dir)]
        if purge:
            params.append("--purge")
        return subprocess.call([str(tmp_exe), *params])
    state = None
    try:
        state = load_state_snapshot(data_dir)
    except Exception:
        state = None
    cfg = state.config if state is not None else None
    if cfg is not None:
        print_fn("")
        if not quote_confirm_local("Для удаления Stoic Overseer перепечатайте цитату:", cfg, input_fn=input_fn, print_fn=print_fn):
            print_fn("Удаление отменено.")
            return 1
    print_fn("Остановка и удаление задач планировщика...")
    stop_tasks_and_agents(data_dir, install_dir)
    delete_tasks()
    try:
        if install_dir.exists():
            shutil.rmtree(install_dir, ignore_errors=True)
        print_fn("Каталог установки удалён.")
    except Exception as exc:  # noqa: BLE001
        print_fn(f"Не удалось удалить каталог установки: {exc}")
    if purge and cfg is not None:
        print_fn("")
        if quote_confirm_local("Для удаления данных (правила, настройки, статистика, ключ) перепечатайте цитату:", cfg, input_fn=input_fn, print_fn=print_fn):
            try:
                shutil.rmtree(data_dir, ignore_errors=True)
                print_fn("Данные удалены.")
            except Exception as exc:  # noqa: BLE001
                print_fn(f"Не удалось удалить данные: {exc}")
        else:
            print_fn("Данные сохранены.")
    else:
        print_fn(f"Данные сохранены в {data_dir}. Для удаления данных: overseer uninstall --purge")
    print_fn("Stoic Overseer удалён.")
    return 0
