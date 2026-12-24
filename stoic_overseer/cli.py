"""Command-line interface for Stoic Overseer.

The CLI is a thin client/adaptor over the typed core API:
- reads and mutations go through `CoreClient` (daemon IPC) or, for read-only
  fallbacks, through the same `CoreService` in-process;
- presentation lives in `presentation.py`;
- quote confirmation/challenge verification is performed here on the client;
- installation/update/service supervision are CLI/ops concerns.
"""

from __future__ import annotations

import argparse
import getpass
import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

from . import APP_NAME, CLI_NAME, DATA_DIR_NAME, INSTALL_DIR_NAME, TASK_AGENT, TASK_WATCHDOG, __version__
from . import confirm as confirm_mod
from .client import CoreClient, ping
from .contract import APIError, ChangeResult, ChatResultView, PendingView, StatusView
from .core import CONFIG_SCHEMA, CoreService, get_cfg, is_configured, load_state_snapshot
from .ipc import IPCFailure
from .logging_setup import setup_logging
from .presentation import (
    FIGMA_AMBER,
    FIGMA_GREEN,
    FIGMA_RED,
    FIGMA_TEXT_MUTED,
    api_key_check_text,
    api_key_saved_text,
    api_key_status_parts,
    chat_reply_and_status,
    colors_enabled,
    compact_status_text,
    config_key_range_and_direction,
    deepseek_error_text,
    doctor_line,
    effect_kind_line,
    effect_text,
    enable_vt_processing,
    format_config_value,
    format_cooldown_hours,
    format_local_ts,
    format_remaining,
    issue_text,
    last_decision_text,
    mode_text,
    pending_message,
    pending_summary,
    render_api_error,
    render_pending,
    render_styled_line,
    rules_text,
    stats_text,
    styled_text,
    summary_from_effects,
)
from .setup_wizard import _edit_in_editor, run_setup
from .sysops import hidden_subprocess_flags, is_admin, run_as_admin, run_schtasks

log = logging.getLogger("stoic_overseer.cli")

# ---------------------------------------------------------------------------
# Paths, logging, client/service helpers, agent bootstrap
# ---------------------------------------------------------------------------


def default_data_dir() -> Path:
    env = os.environ.get("STOIC_OVERSEER_DATA_DIR")
    if env:
        return Path(env)
    if getattr(sys, "frozen", False):
        pd = os.environ.get("ProgramData") or r"C:\ProgramData"
        return Path(pd) / DATA_DIR_NAME
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / DATA_DIR_NAME


def _make_client(data_dir: Path) -> CoreClient:
    return CoreClient(data_dir)


def _offline_service(data_dir: Path) -> CoreService:
    """In-process core service used for read-only queries when the daemon is down."""
    return CoreService(data_dir)


def _close_quietly(svc: CoreService | None) -> None:
    if svc is not None:
        try:
            svc.close()
        except Exception:  # noqa: BLE001
            pass


def _error(text: Any) -> str:
    """Error text in red (plain when the console does not support colors)."""
    return styled_text(str(text), FIGMA_RED, color=_colors_enabled())


def ensure_agent(data_dir: Path, timeout: float = 9.0) -> bool:
    if ping(data_dir):
        return True
    try:
        if not is_configured(data_dir):
            return False
    except Exception:  # noqa: BLE001
        return False
    if getattr(sys, "frozen", False):
        try:
            run_schtasks(["/Run", "/TN", TASK_AGENT], timeout=8)
        except Exception:  # noqa: BLE001
            pass
        deadline = time.time() + 2.5
        while time.time() < deadline:
            if ping(data_dir):
                return True
            time.sleep(0.25)
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--data-dir", str(data_dir), "_agent"]
    else:
        cmd = [sys.executable, "-m", "stoic_overseer", "--data-dir", str(data_dir), "_agent"]
    try:
        spawn_kwargs: dict[str, Any] = dict(
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=hidden_subprocess_flags(), close_fds=True,
            cwd=str(Path(__file__).resolve().parent.parent),
        )
        if not getattr(sys, "frozen", False):
            env = dict(os.environ)
            root = str(Path(__file__).resolve().parent.parent)
            env["PYTHONPATH"] = root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
            spawn_kwargs["env"] = env
        subprocess.Popen(cmd, **spawn_kwargs)
    except Exception as exc:  # noqa: BLE001
        log.warning("Failed to spawn agent: %s", exc)
        return False
    deadline = time.time() + timeout
    while time.time() < deadline:
        if ping(data_dir):
            return True
        time.sleep(0.3)
    return False


def _need_agent(data_dir: Path) -> bool:
    if ensure_agent(data_dir):
        return True
    print(_error("Агент Stoic Overseer не запущен и не смог стартовать."))
    print("Проверьте: overseer doctor · настройка: overseer setup · установка: overseer install")
    return False



# ---------------------------------------------------------------------------
# Quote confirmation (client-side challenge and verification)
# ---------------------------------------------------------------------------


def run_agent_confirm(
    data_dir: Path,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
    client: CoreClient | None = None,
) -> bool:
    """Confirm the pending change with a retyped stoic quote.

    Quote selection and verification are intentionally client-side; the core
    only checks that cooling-off elapsed and applies the pending ops.
    """
    client = client or _make_client(data_dir)
    color = _colors_enabled()
    try:
        view = client.pending()
    except IPCFailure as exc:
        print_fn(_error(f"Ошибка связи с агентом: {exc}"))
        return False
    except APIError as exc:
        print_fn(_error(f"⚠️ {render_api_error(exc)}"))
        return False
    pending = view.pending
    if not pending:
        print_fn(styled_text("Сейчас нет изменений, ожидающих подтверждения.", FIGMA_TEXT_MUTED, color=color))
        return False
    if not view.can_confirm:
        not_before = float(pending["not_before_ts"])
        print_fn(styled_text(
            f"Пауза ещё не закончилась. Подтвердить можно после {format_local_ts(not_before)} "
            f"(осталось {format_remaining(float(view.remaining_seconds))}).",
            FIGMA_AMBER, color=color,
        ))
        return False
    conf = view.confirmation or {}
    max_attempts = int(conf.get("max_attempts") or 5)
    quote = confirm_mod.quote_from_config({"confirmation": conf})
    title = f"Ожидает подтверждения: {pending_summary(pending)}"
    effects = summary_from_effects(pending.get("effects") or [])
    if effects:
        title += f"\nЭффекты: {effects}"
    title += "\n\nДля подтверждения перепечатайте цитату:"
    print_fn(confirm_mod.format_quote_prompt(title, quote))
    for attempt in range(1, max_attempts + 1):
        try:
            typed = input_fn("Введите цитату: ")
        except (EOFError, KeyboardInterrupt):
            print_fn(styled_text("\nПодтверждение отменено.", FIGMA_AMBER, color=color))
            return False
        if confirm_mod.quote_matches(quote["text"], typed):
            try:
                result = client.confirm_pending(str(pending.get("id") or ""))
            except IPCFailure as exc:
                print_fn(_error(f"Ошибка связи с агентом: {exc}"))
                return False
            except APIError as exc:
                print_fn(_error(f"⚠️ {render_api_error(exc)}"))
                return False
            summary = result.summary or pending_summary(pending)
            print_fn(styled_text(f"✅ Цитата совпала. Изменение применено: {summary}.", FIGMA_GREEN, color=color))
            runtime = result.runtime or {}
            before_mode = (result.details or {}).get("mode_before")
            if not runtime.get("enabled", True):
                print_fn(styled_text(
                    "Контроль выключен. При следующем включении (overseer on) запустится демо-режим с прежними правилами и настройками.",
                    FIGMA_AMBER, color=color,
                ))
            elif runtime.get("mode") == "demo" and before_mode == "strict":
                print_fn(styled_text("Режим переключён на демо.", FIGMA_AMBER, color=color))
            return True
        left = max_attempts - attempt
        if left > 0:
            print_fn(styled_text(
                f"Цитата не совпала. Попробуйте ещё раз (попытка {attempt + 1} из {max_attempts}): ",
                FIGMA_RED, color=color,
            ))
        else:
            print_fn(styled_text("Попытки исчерпаны. Подтверждение отменено.", FIGMA_RED, color=color))
    return False


# ---------------------------------------------------------------------------
# Chat REPL & history (client-side session state)
# ---------------------------------------------------------------------------


def _history_path(data_dir: Path) -> Path:
    return data_dir / "chat_history.json"


def _load_history(data_dir: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(_history_path(data_dir).read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:  # noqa: BLE001
        return []


def _save_history(data_dir: Path, history: list[dict[str, Any]]) -> None:
    try:
        _history_path(data_dir).write_text(json.dumps(history[-60:], ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def _print_chat_result(result: ChatResultView, color: bool = False) -> None:
    reply, status = chat_reply_and_status(result, color=color)
    if reply:
        print(reply)
    if status:
        print("")
        print(status)


def _send_chat(
    data_dir: Path,
    text: str,
    history: list[dict[str, Any]],
    client: CoreClient | None = None,
    color: bool | None = None,
) -> bool:
    client = client or _make_client(data_dir)
    color = _colors_enabled() if color is None else color
    try:
        result = client.chat(text, history[-16:])
    except IPCFailure as exc:
        print(_error(f"Ошибка связи с агентом: {exc}"))
        return False
    except APIError as exc:
        print(_error(render_api_error(exc)))
        return False
    _print_chat_result(result, color=color)
    history.append({"role": "user", "content": text})
    history.append({"role": "assistant", "content": result.reply})
    return True


def cmd_chat(data_dir: Path, text: str | None) -> int:
    if not _need_agent(data_dir):
        return 1
    client = _make_client(data_dir)
    history = _load_history(data_dir)
    if text:
        ok = _send_chat(data_dir, text, history, client)
        _save_history(data_dir, history)
        return 0 if ok else 1
    color = _colors_enabled()
    try:
        st = client.status()
    except (IPCFailure, APIError) as exc:
        print(_error(exc if isinstance(exc, IPCFailure) else render_api_error(exc)))
        return 1
    mode_label = "строгий" if st.mode == "strict" else "демо"
    print(render_styled_line(
        [("STOIC OVERSEER · чат правил и настроек · режим: ", None),
         (mode_label, FIGMA_GREEN if st.mode == "strict" else FIGMA_AMBER)],
        color=color,
    ))
    print("Опишите изменение словами. /pending — ожидающее, /confirm — подтвердить цитатой, /cancel — отменить, /exit — выход.")
    while True:
        try:
            line = input("Вы › ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        low = line.lower()
        if low in ("/exit", "/quit", "exit", "quit"):
            break
        if low in ("/help", "help"):
            print("Локальные команды: /pending, /confirm, /cancel, /exit. Всё остальное уходит ИИ-помощнику.")
            continue
        if low == "/pending":
            try:
                view = client.pending()
                print(render_pending(view.pending, view.now_ts, color=color))
            except (IPCFailure, APIError) as exc:
                print(_error(exc if isinstance(exc, IPCFailure) else render_api_error(exc)))
            continue
        if low == "/confirm":
            run_agent_confirm(data_dir, client=client)
            continue
        if low == "/cancel":
            try:
                client.cancel_pending()
                print(render_styled_line(
                    [("Отложенное изменение ", None), ("отменено", FIGMA_AMBER), (". Правила остались прежними.", None)],
                    color=color,
                ))
            except (IPCFailure, APIError) as exc:
                print(_error(exc if isinstance(exc, IPCFailure) else render_api_error(exc)))
            continue
        _send_chat(data_dir, line, history, client)
        _save_history(data_dir, history)
        print("")
    _save_history(data_dir, history)
    return 0


# ---------------------------------------------------------------------------
# Reconfigure (client edits text; core previews and applies as the sole writer)
# ---------------------------------------------------------------------------


def _relaunch_elevated(data_dir: Path, subcommand: str) -> int:
    args_tail = f'--data-dir "{data_dir}" {subcommand} --elevated'
    if getattr(sys, "frozen", False):
        exe, params = sys.executable, args_tail
    else:
        exe, params = sys.executable, f'-m stoic_overseer {args_tail}'
    print("Для этой команды нужны права администратора. Запрашиваю повышение прав (UAC)...")
    if not run_as_admin(exe, params):
        print(_error("Повышение прав отклонено. Действие отменено."))
        return 1
    print("Открыто окно с правами администратора. Продолжайте в нём.")
    return 0


def _do_reconfigure(
    data_dir: Path,
    *,
    client: CoreClient | None = None,
    print_fn: Callable[[str], None] = print,
) -> int:
    client = client or _make_client(data_dir)
    color = _colors_enabled()
    try:
        state = client.status()
    except IPCFailure as exc:
        print_fn(_error(f"Ошибка связи с агентом: {exc}"))
        return 1
    except APIError as exc:
        print_fn(_error(render_api_error(exc)))
        return 1

    print_fn("")
    print_fn("STOIC OVERSEER · реконфигурация статического конфига")
    mode_value = "строгий" if state.mode == "strict" else "демо"
    print_fn(render_styled_line(
        [("Режим: ", None), (mode_value, FIGMA_GREEN if state.mode == "strict" else FIGMA_AMBER)],
        color=color,
    ))
    print_fn(f"Файл:  {data_dir / 'overseer.toml'}")
    print_fn("")
    print_fn("Редактируемые параметры (с допустимыми диапазонами):")
    for key, spec in CONFIG_SCHEMA.items():
        if not spec.get("editable"):
            continue
        cur = get_cfg(state.config, key)
        rng, direction = config_key_range_and_direction(key, spec)
        print_fn(f"  {key} = {format_config_value(key, cur)}  ({rng}; {direction})")
    print_fn("")
    print_fn("Зафиксировано (не редактируется): api.base_url, api.model, updates.repo.")
    print_fn("Правила, разрешения, защищённые часы и режим меняются через чат; охлаждения — здесь или через чат.")
    print_fn("")
    if state.pending is not None:
        print_fn(styled_text("Есть отложенное изменение — сначала подтвердите или отмените его:", FIGMA_AMBER, color=color))
        print_fn(render_pending(state.pending, state.now_ts, color=color))
        return 1

    draft = data_dir / "overseer.reconfigure-draft.toml"
    try:
        current_text = client.get_config_text().text
    except (IPCFailure, APIError) as exc:
        print_fn(_error(exc if isinstance(exc, IPCFailure) else render_api_error(exc)))
        return 1
    draft.write_text(current_text, encoding="utf-8")
    print_fn(f"Открываю {draft} в редакторе. Сохраните файл и закройте редактор...")
    new_text = ""
    preview = None
    while True:
        _edit_in_editor(draft)
        try:
            new_text = draft.read_text(encoding="utf-8")
        except OSError as exc:
            print_fn(_error(f"Не удалось прочитать файл: {exc}"))
            new_text = ""
        try:
            preview = client.preview_config(new_text)
        except IPCFailure as exc:
            print_fn(_error(f"Ошибка связи с агентом: {exc}"))
            return 1
        except APIError as exc:
            print_fn(_error(render_api_error(exc)))
            return 1
        if preview.valid:
            break
        if any(i.get("code") == "fixed_key" for i in preview.issues):
            print_fn(styled_text("Ошибка в overseer.toml:", FIGMA_RED, color=color))
            for i in preview.issues:
                print_fn(styled_text("  " + issue_text(i), FIGMA_RED, color=color))
            print_fn(styled_text("Изменения не применены. Конфигурация не изменена.", FIGMA_AMBER, color=color))
            return 1
        print_fn(render_styled_line(
            [("Проверка изменений... ", None), ("ОШИБКА:", FIGMA_RED)], color=color,
        ))
        for i in preview.issues:
            print_fn(styled_text("  " + issue_text(i), FIGMA_RED, color=color))
        try:
            ans = input("Открыть редактор ещё раз? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            ans = "n"
        if ans not in ("y", "yes", "д", "да"):
            print_fn(styled_text("Изменения не применены. Конфигурация не изменена.", FIGMA_AMBER, color=color))
            return 1
    print_fn(render_styled_line(
        [("Проверка изменений... ", None), ("OK", FIGMA_GREEN)], color=color,
    ))
    if not preview.has_changes:
        print_fn(styled_text("Изменений нет. Конфигурация не изменена.", FIGMA_AMBER, color=color))
        try:
            draft.unlink()
        except OSError:
            pass
        return 0
    print_fn("")
    print_fn("Изменения:")
    for eff in preview.effects:
        if eff.get("kind") != "noop":
            print_fn(effect_kind_line(f"  {effect_text(eff)}", str(eff.get("kind", "")), color=color))
    print_fn("")
    summary = summary_from_effects(preview.effects) or "Реконфигурация"

    def _unlink_draft() -> None:
        try:
            draft.unlink()
        except OSError:
            pass

    if state.mode == "demo":
        try:
            result = client.apply_config(new_text, confirmed=False, summary=summary)
        except IPCFailure as exc:
            print_fn(_error(f"Ошибка связи с агентом: {exc}"))
            return 1
        except APIError as exc:
            print_fn(_error(render_api_error(exc)))
            return 1
        print_fn(styled_text("✅ Применено сразу (демо-режим).", FIGMA_GREEN, color=color))
        effects = result.effects or preview.effects
        relax_effects = [e for e in effects if e.get("kind") == "relax"]
        if relax_effects:
            cd = max(float(e.get("cooldown_hours") or 0) for e in relax_effects)
            print_fn(styled_text(
                f"ℹ В строгом режиме это послабление ожидало бы охлаждения {format_cooldown_hours(cd)}, "
                "проверки порядка подтверждения и перепечатки цитаты.",
                FIGMA_TEXT_MUTED, color=color,
            ))
        else:
            print_fn(styled_text(
                "ℹ В строгом режиме ужесточение применилось бы сразу после подтверждения цитатой, без паузы.",
                FIGMA_TEXT_MUTED, color=color,
            ))
        print_fn(styled_text("Конфигурация обновлена и применена.", FIGMA_GREEN, color=color))
        _unlink_draft()
        return 0

    # strict mode
    if preview.requires_cooling:
        try:
            result = client.apply_config(new_text, confirmed=False, summary=summary)
        except IPCFailure as exc:
            print_fn(_error(f"Ошибка связи с агентом: {exc}"))
            return 1
        except APIError as exc:
            print_fn(_error(render_api_error(exc)))
            return 1
        if result.outcome == "pending" and result.pending:
            pending = result.pending
            print_fn("\n".join([
                styled_text(
                    "Обнаружено послабление контроля. Изменение целиком отложено до "
                    f"{format_local_ts(float(pending['not_before_ts']))} "
                    f"(пауза охлаждения {format_cooldown_hours(float(pending['cooldown_hours']))}).",
                    FIGMA_AMBER, color=color,
                ),
                "Текущая конфигурация не изменена.",
                "",
                "Проверить:            overseer pending",
                "Подтвердить (после паузы, с цитатой): overseer confirm",
                "Отменить:             overseer cancel",
            ]))
            _unlink_draft()
            return 0
        print_fn(_error(render_api_error(APIError("internal_error", "unexpected reconfigure outcome"))))
        return 1

    print_fn(styled_text("Пауза охлаждения не требуется: послаблений нет.", FIGMA_GREEN, color=color))
    if not confirm_mod.quote_confirm_local(
        "Чтобы применить и подписать изменения, перепечатайте цитату:",
        {"confirmation": state.confirmation},
    ):
        print_fn(styled_text("Изменения не применены. Конфигурация не изменена.", FIGMA_AMBER, color=color))
        return 1
    try:
        result = client.apply_config(new_text, confirmed=True, summary=summary)
    except IPCFailure as exc:
        print_fn(_error(f"Ошибка связи с агентом: {exc}"))
        return 1
    except APIError as exc:
        print_fn(_error(render_api_error(exc)))
        return 1
    if result.outcome == "applied":
        print_fn(styled_text("Конфигурация обновлена и подписана. Изменения применены.", FIGMA_GREEN, color=color))
    elif result.outcome == "pending" and result.pending:
        print_fn(pending_message(result.pending, "Обнаружено послабление контроля.", color=color))
    else:
        print_fn(styled_text("Изменений нет. Конфигурация не изменена.", FIGMA_AMBER, color=color))
    _unlink_draft()
    return 0


def cmd_reconfigure(data_dir: Path, elevated: bool) -> int:
    if not is_admin() and not elevated:
        return _relaunch_elevated(data_dir, "reconfigure")
    if not _need_agent(data_dir):
        return 1
    return _do_reconfigure(data_dir)


# ---------------------------------------------------------------------------
# Watchdog (ops)
# ---------------------------------------------------------------------------


def watchdog_tick(data_dir: Path) -> None:
    """SYSTEM watchdog: restart the agent unless control is off in demo mode.

    Reads the unsigned envelope field `data.mode/enabled` directly because the
    SYSTEM account cannot decrypt the per-user DPAPI-protected signed files.
    """
    try:
        env = json.loads((data_dir / "runtime.json").read_text(encoding="utf-8"))
        data = env.get("data", {}) if isinstance(env, dict) else {}
        if data.get("mode") == "demo" and data.get("enabled") is False:
            return
    except Exception:  # noqa: BLE001
        pass  # unknown state -> fail-safe: keep the agent alive
    import psutil

    needle = str(data_dir).lower()
    me = os.getpid()
    for proc in psutil.process_iter(["pid", "cmdline"]):
        try:
            if proc.info["pid"] == me:
                continue
            cmd = " ".join(proc.info.get("cmdline") or []).lower()
            if "_agent" in cmd and needle in cmd:
                return
        except Exception:  # noqa: BLE001
            pass
    logs = data_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    with open(logs / "watchdog.log", "a", encoding="utf-8") as fh:
        fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} agent not found; restarting task\n")
    try:
        run_schtasks(["/Run", "/TN", TASK_AGENT], timeout=10)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# Command handlers
# ---------------------------------------------------------------------------


def cmd_setup(data_dir: Path, args: argparse.Namespace) -> int:
    setup_logging(data_dir, args.debug)
    ok = run_setup(data_dir, edit_advanced=bool(getattr(args, "advanced", False)))
    if ok:
        color = _colors_enabled()
        print("Запуск агента...")
        if ensure_agent(data_dir):
            print(render_styled_line(
                [("Агент запущен. Режим: ", None), ("демо", FIGMA_AMBER), (".", None)], color=color,
            ))
        else:
            print(_error("Не удалось запустить агента. Проверьте: overseer doctor"))
            return 1
    return 0 if ok else 1


def _status_with_agent_info(data_dir: Path) -> tuple[StatusView | None, bool, str | None]:
    """Return (status, agent_alive, error_text)."""
    client = _make_client(data_dir)
    try:
        return client.status(), True, None
    except IPCFailure:
        pass
    except APIError as exc:
        return None, True, render_api_error(exc)
    svc: CoreService | None = None
    try:
        svc = _offline_service(data_dir)
        return svc.status(), False, None
    except APIError as exc:
        return None, False, render_api_error(exc)
    except Exception as exc:  # noqa: BLE001
        return None, False, f"Ошибка конфигурации: {exc}"
    finally:
        _close_quietly(svc)


def _fetch_balance(conn: Any) -> dict[str, Any] | None:
    """Best-effort balance lookup for the compact `status` template."""
    try:
        return conn.check_api_key().balance
    except Exception:  # noqa: BLE001
        return None


def _enable_vt_processing(stream: Any) -> bool:
    """Enable ANSI/VT sequences on a Windows console stream (see presentation)."""
    return enable_vt_processing(stream)


def _colors_enabled(stream: Any = None) -> bool:
    """Whether ANSI colors should be written to *stream* (default: stdout)."""
    return colors_enabled(stream)


def _compact_status_output(data_dir: Path) -> tuple[bool, str]:
    client = _make_client(data_dir)
    try:
        view = client.status()
        return True, compact_status_text(view, _fetch_balance(client), _colors_enabled())
    except IPCFailure:
        pass
    except APIError as exc:
        return False, render_api_error(exc)
    svc: CoreService | None = None
    try:
        svc = _offline_service(data_dir)
        view = svc.status()
        return True, compact_status_text(view, _fetch_balance(svc), _colors_enabled())
    except APIError as exc:
        return False, render_api_error(exc)
    except Exception as exc:  # noqa: BLE001
        return False, f"Ошибка конфигурации: {exc}"
    finally:
        _close_quietly(svc)


def cmd_status(data_dir: Path, args: argparse.Namespace) -> int:
    ok, text = _compact_status_output(data_dir)
    print(text if ok else _error(text))
    if ok:
        return 0
    return 0 if "не настроен" in text else 1


def cmd_decision(data_dir: Path, args: argparse.Namespace) -> int:
    view, alive, err = _status_with_agent_info(data_dir)
    if view is None:
        print(_error(err or "Не удалось получить последнее решение."))
        return 0 if err and "не настроен" in err else 1
    text = last_decision_text(view, color=_colors_enabled())
    if text is not None:
        print(text)
        return 0
    if not alive:
        print(_error("Агент Stoic Overseer не запущен: последнее решение недоступно."))
        return 1
    print("No decisions yet.")
    return 0


def cmd_rules(data_dir: Path, args: argparse.Namespace) -> int:
    color = _colors_enabled()
    client = _make_client(data_dir)
    try:
        print(rules_text(client.rules(), color=color))
        return 0
    except IPCFailure:
        pass
    except APIError as exc:
        print(_error(render_api_error(exc)))
        return 1
    svc: CoreService | None = None
    try:
        svc = _offline_service(data_dir)
        print(rules_text(svc.rules_view(), color=color))
        return 0
    except APIError as exc:
        print(_error("Stoic Overseer не настроен." if exc.code == "not_configured" else render_api_error(exc)))
        return 1
    except Exception as exc:  # noqa: BLE001
        print(_error(f"Ошибка конфигурации: {exc}"))
        return 1
    finally:
        _close_quietly(svc)


def cmd_stats(data_dir: Path, args: argparse.Namespace) -> int:
    period = "today"
    if getattr(args, "week", False):
        period = "7d"
    elif getattr(args, "all", False):
        period = "all"
    color = _colors_enabled()
    client = _make_client(data_dir)
    try:
        print(stats_text(client.stats(period), color=color))
        return 0
    except IPCFailure:
        pass
    except APIError as exc:
        print(_error(render_api_error(exc)))
        return 1
    svc: CoreService | None = None
    try:
        svc = _offline_service(data_dir)
        print(stats_text(svc.stats(period), color=color))
        return 0
    except APIError as exc:
        print(_error("Stoic Overseer не настроен." if exc.code == "not_configured" else render_api_error(exc)))
        return 1
    except Exception as exc:  # noqa: BLE001
        print(_error(f"Ошибка: {exc}"))
        return 1
    finally:
        _close_quietly(svc)


def _print_pending_view(view: PendingView) -> None:
    print(render_pending(view.pending, view.now_ts, color=_colors_enabled()))


def cmd_pending(data_dir: Path, args: argparse.Namespace) -> int:
    client = _make_client(data_dir)
    try:
        _print_pending_view(client.pending())
        return 0
    except IPCFailure:
        pass
    except APIError as exc:
        print(_error(render_api_error(exc)))
        return 1
    svc: CoreService | None = None
    try:
        svc = _offline_service(data_dir)
        _print_pending_view(svc.pending_view())
        return 0
    except APIError as exc:
        print(_error("Stoic Overseer не настроен." if exc.code == "not_configured" else render_api_error(exc)))
        return 1
    except Exception as exc:  # noqa: BLE001
        print(_error(f"Ошибка: {exc}"))
        return 1
    finally:
        _close_quietly(svc)


def cmd_confirm(data_dir: Path, args: argparse.Namespace) -> int:
    return 0 if run_agent_confirm(data_dir) else 1


def _agent_mutation(data_dir: Path, fn: Callable[[CoreClient], Any]) -> tuple[bool, Any]:
    if not _need_agent(data_dir):
        return False, None
    client = _make_client(data_dir)
    try:
        return True, fn(client)
    except IPCFailure as exc:
        print(_error(f"Ошибка связи с агентом: {exc}"))
    except APIError as exc:
        print(_error(render_api_error(exc)))
    return False, None


def cmd_cancel(data_dir: Path, args: argparse.Namespace) -> int:
    ok, res = _agent_mutation(data_dir, lambda c: c.cancel_pending())
    if not ok:
        return 1
    print(render_styled_line(
        [("Отложенное изменение ", None), ("отменено", FIGMA_AMBER), (". Правила остались прежними.", None)],
        color=_colors_enabled(),
    ))
    return 0


def cmd_on(data_dir: Path, args: argparse.Namespace) -> int:
    ok, res = _agent_mutation(data_dir, lambda c: c.control_on())
    if not ok:
        return 1
    print(render_styled_line(
        [("Контроль ", None), ("включён", FIGMA_GREEN), (" в ", None), ("демо-режиме", FIGMA_AMBER),
         (". Правила и настройки сохранены.", None)],
        color=_colors_enabled(),
    ))
    return 0


def cmd_off(data_dir: Path, args: argparse.Namespace) -> int:
    ok, res = _agent_mutation(
        data_dir, lambda c: c.control_off("Выключение контроля (переход в демо, затем выключение)"),
    )
    if not ok:
        return 1
    assert isinstance(res, ChangeResult)
    color = _colors_enabled()
    if res.outcome == "pending" and res.pending:
        print(pending_message(
            res.pending, "Выключение в строгом режиме требует охлаждения. Пока контроль продолжает работать.", color=color,
        ))
        return 0
    print(render_styled_line(
        [("Контроль ", None), ("выключен", FIGMA_RED), (" (", None), ("демо-режим", FIGMA_AMBER),
         ("). Правила и настройки сохранены. Включить: overseer on.", None)],
        color=color,
    ))
    return 0


def cmd_mode(data_dir: Path, args: argparse.Namespace) -> int:
    target = getattr(args, "target", None)
    color = _colors_enabled()
    if not target:
        view, alive, err = _status_with_agent_info(data_dir)
        if view is None:
            print(_error(err or "Не удалось получить статус."))
            return 1
        print(mode_text(view, color=color))
        return 0
    summary = "Возврат в демо-режим" if target == "demo" else "Переход в строгий режим"
    ok, res = _agent_mutation(data_dir, lambda c: c.set_mode(target, summary))
    if not ok:
        return 1
    assert isinstance(res, ChangeResult)
    if res.outcome == "pending" and res.pending:
        print(pending_message(
            res.pending, "Возврат в демо-режим требует охлаждения. Пока контроль остаётся строгим.", color=color,
        ))
        return 0
    lines = [styled_text("Строгий режим включён.", FIGMA_GREEN, color=color)]
    if res.pending is not None:
        lines.append(styled_text("Осталось отложенное изменение — проверьте overseer pending.", FIGMA_AMBER, color=color))
    print("\n".join(lines))
    return 0


def cmd_config_show(data_dir: Path, args: argparse.Namespace) -> int:
    client = _make_client(data_dir)
    try:
        text = client.get_config_text().text
        print(text)
        print("# Зафиксировано: api.base_url, api.model, updates.repo. Остальное меняется через overseer reconfigure или чат.")
        return 0
    except IPCFailure:
        pass
    except APIError as exc:
        print(_error(render_api_error(exc)))
        return 1
    svc: CoreService | None = None
    try:
        svc = _offline_service(data_dir)
        text = svc.get_config_text().text
        print(text)
        print("# Зафиксировано: api.base_url, api.model, updates.repo. Остальное меняется через overseer reconfigure или чат.")
        return 0
    except APIError as exc:
        print(_error("Stoic Overseer не настроен." if exc.code == "not_configured" else render_api_error(exc)))
        return 1
    except Exception as exc:  # noqa: BLE001
        print(_error(f"Ошибка конфигурации: {exc}"))
        return 1
    finally:
        _close_quietly(svc)


def cmd_key_set(data_dir: Path, args: argparse.Namespace) -> int:
    try:
        k1 = getpass.getpass("Новый API-ключ DeepSeek (ввод скрыт) (q — отмена): ").strip()
        if k1.lower() == "q":
            print(_error("Отменено."))
            return 1
        if not k1:
            print(_error("Пустой API-ключ."))
            return 1
        k2 = getpass.getpass("Повторите ключ: ").strip()
    except (EOFError, KeyboardInterrupt):
        print(_error("\nОтменено."))
        return 1
    if k1 != k2:
        print(_error("Ключи не совпадают."))
        return 1
    ok, res = _agent_mutation(data_dir, lambda c: c.set_api_key(k1, timeout=40.0))
    if not ok:
        return 1
    print(api_key_saved_text(res, color=_colors_enabled()))
    return 0


def cmd_key_check(data_dir: Path, args: argparse.Namespace) -> int:
    ok, res = _agent_mutation(data_dir, lambda c: c.check_api_key(timeout=40.0))
    if not ok:
        return 1
    print(api_key_check_text(res, color=_colors_enabled()))
    return 0


def _task_registered(task: str) -> bool:
    """Whether a Task Scheduler task is registered (works without admin rights)."""
    try:
        r = run_schtasks(["/Query", "/TN", task], timeout=8)
        if r.returncode == 0:
            return True
    except Exception:  # noqa: BLE001
        pass
    task_file = Path(os.environ.get("SystemRoot") or r"C:\Windows") / "System32" / "Tasks" / task
    try:
        task_file.stat()
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return True  # файл есть, но чтение запрещено без прав администратора


def cmd_doctor(data_dir: Path, args: argparse.Namespace) -> int:
    color = _colors_enabled()
    print(f"STOIC OVERSEER doctor · v{__version__}")
    problems = 0
    state = None
    try:
        state = load_state_snapshot(data_dir)
        mode = str(state.runtime["mode"])
        control = "вкл" if state.runtime.get("enabled", True) else "выкл"
        print(doctor_line("OK", [
            ("Конфигурация и подписи действительны (режим: ", None),
            (mode, FIGMA_GREEN if mode == "strict" else FIGMA_AMBER),
            (", контроль: ", None),
            (control, FIGMA_GREEN if control == "вкл" else FIGMA_RED),
            (").", None),
        ], color))
    except APIError as exc:
        if exc.code == "not_configured":
            print(doctor_line("FAIL", "Конфигурация не найдена — выполните overseer setup / install.", color))
        else:
            print(doctor_line("FAIL", f"Целостность конфигурации: {exc.message}", color))
        problems += 1
        state = None
    except Exception as exc:  # noqa: BLE001
        print(doctor_line("FAIL", f"Целостность конфигурации: {exc}", color))
        problems += 1
        state = None
    client = _make_client(data_dir)
    alive = client.ping(timeout=1.0)
    agent_text = "Фоновый агент " + ("отвечает." if alive else "не отвечает (overseer on / перезагрузка / overseer doctor).")
    print(doctor_line("OK" if alive else "FAIL", agent_text, color))
    if not alive:
        problems += 1
        try:
            client.version(timeout=1.0)
        except IPCFailure as exc:
            print(styled_text(f"       Причина: {exc}", FIGMA_TEXT_MUTED, color=color))
        except APIError:
            pass
    for task in (TASK_AGENT, TASK_WATCHDOG):
        ok = _task_registered(task)
        task_text = f"Задача планировщика «{task}» " + ("зарегистрирована." if ok else "не найдена (нормально для запуска из исходников).")
        print(doctor_line("OK" if ok else "WARN", task_text, color))
    if alive:
        try:
            res = client.check_api_key(timeout=30)
            print(doctor_line("OK", api_key_status_parts(res), color))
        except IPCFailure as exc:
            print(doctor_line("WARN", f"Проверка API-ключа: {exc}", color))
        except APIError as exc:
            print(doctor_line("WARN", render_api_error(exc), color))
    elif state is not None:
        svc: CoreService | None = None
        try:
            svc = _offline_service(data_dir)
            res = svc.check_api_key()
            print(doctor_line("OK", api_key_status_parts(res), color))
        except APIError as exc:
            err = (exc.details or {}).get("error")
            print(doctor_line(
                "WARN",
                "Проверка API-ключа: " + (deepseek_error_text(err) if err is not None else render_api_error(exc)),
                color,
            ))
        except Exception as exc:  # noqa: BLE001
            print(doctor_line("WARN", f"Проверка API-ключа: {exc}", color))
        finally:
            _close_quietly(svc)
    if not getattr(sys, "frozen", False):
        print(doctor_line(
            "INFO",
            "Запуск из исходников: задачи автозапуска и одиночный exe появляются после сборки/установки exe.",
            color,
        ))
    return 0 if problems == 0 else 1


def cmd_update(data_dir: Path, args: argparse.Namespace) -> int:
    from .updater import run_update_cli

    return run_update_cli(data_dir, check_only=bool(getattr(args, "check", False)))


# ---------------------------------------------------------------------------
# Double-click launcher (no arguments, frozen exe)
# ---------------------------------------------------------------------------


def _pause_if_tty(prompt: str = "Нажмите Enter, чтобы закрыть окно...") -> None:
    try:
        if sys.stdin is not None and sys.stdin.isatty():
            input(prompt)
    except (EOFError, KeyboardInterrupt):
        pass


def cmd_launcher(data_dir: Path) -> int:
    """Interactive behaviour when overseer.exe is started from Windows UI (double-click)."""
    from .installer import default_install_dir, run_install

    print(f"STOIC OVERSEER {__version__}")
    print("=" * 40)
    current = Path(sys.executable).resolve()
    install_dir = default_install_dir()
    installed_exe = (install_dir / "overseer.exe").resolve()
    try:
        configured = is_configured(data_dir)
        if configured:
            load_state_snapshot(data_dir)
    except Exception as exc:  # noqa: BLE001
        print(_error(f"Ошибка целостности конфигурации: {exc}"))
        print("Восстановите установку или удалите повреждённые данные вручную (см. README).")
        _pause_if_tty()
        return 1

    if not configured:
        print("Stoic Overseer ещё не установлен на этом компьютере.")
        print("Будут установлены: программа в Program Files, автозапуск, сторож и мастер первой настройки.")
        try:
            ans = input("Установить и настроить сейчас? [Y/n]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return 1
        if ans in ("n", "no", "н", "нет"):
            print("Установка отменена. Из терминала: overseer.exe install")
            _pause_if_tty()
            return 0
        rc = run_install(install_dir, data_dir, elevated=False)
        _pause_if_tty()
        return rc

    if current != installed_exe:
        try:
            old_full = subprocess.run([str(installed_exe), "--version"], capture_output=True, text=True, timeout=15, creationflags=hidden_subprocess_flags()).stdout.strip() if installed_exe.exists() else ""
            old_ver = old_full.split()[-1] if old_full else "не установлена"
        except Exception:  # noqa: BLE001
            old_ver = "не определена"
        verb = "Обновить" if installed_exe.exists() else "Установить"
        default_yes = old_ver != __version__
        hint = "[Y/n]" if default_yes else "[y/N]"
        print(f"Установленная версия в Program Files: {old_ver}")
        print(f"Версия этого файла: {__version__}")
        try:
            ans = input(f"{verb} установленный Stoic Overseer до версии {__version__}? {hint}: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return 1
        if ans == "":
            proceed = default_yes
        else:
            proceed = ans in ("y", "yes", "д", "да")
        if proceed:
            rc = run_install(install_dir, data_dir, elevated=False)
            _pause_if_tty()
            return rc
        print("Действие отменено.")
        _pause_if_tty()
        return 0

    # The installed exe was started from Explorer: show the current state and a hint.
    try:
        ok, text = _compact_status_output(data_dir)
        print(text if ok else f"Не удалось получить статус: {text}")
    except Exception as exc:  # noqa: BLE001
        print(f"Не удалось получить статус: {exc}")
    print("")
    print("Для управления откройте терминал: overseer status | overseer chat | overseer rules | overseer off / on | overseer mode strict")
    print("Справка по командам: overseer --help")
    _pause_if_tty()
    return 0


# ---------------------------------------------------------------------------
# Agent process entry (internal; delegates to the daemon host)
# ---------------------------------------------------------------------------


def run_agent_process(data_dir: Path, debug: bool = False) -> int:
    from .agent import run_agent_process as _run

    return _run(data_dir, debug)


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=CLI_NAME, description=f"{APP_NAME} — CLI-страж дисциплины против цифровой прокрастинации.")
    p.add_argument("--data-dir", help="Каталог данных (по умолчанию ProgramData\\StoicOverseer для exe, LocalAppData для исходников)")
    p.add_argument("--version", action="version", version=f"Stoic Overseer {__version__}")
    p.add_argument("--debug", action="store_true", help=argparse.SUPPRESS)
    sub = p.add_subparsers(dest="cmd", metavar="КОМАНДА")

    s = sub.add_parser("setup", help="мастер первого запуска")
    s.add_argument("--advanced", action="store_true", help="открыть редактор расширенных параметров перед сохранением")
    s.add_argument("--elevated", action="store_true", help=argparse.SUPPRESS)

    s = sub.add_parser("install", help="установить/обновить из overseer.exe (UAC)")
    s.add_argument("--elevated", action="store_true", help=argparse.SUPPRESS)
    s.add_argument("--install-dir", default=None, help=argparse.SUPPRESS)

    s = sub.add_parser("uninstall", help="удалить Stoic Overseer (UAC + цитата)")
    s.add_argument("--purge", action="store_true", help="удалить также данные (вторая цитата)")
    s.add_argument("--elevated", action="store_true", help=argparse.SUPPRESS)

    sub.add_parser("status", help="состояние контроля, режим, баланс API и лимиты")
    sub.add_parser("decision", help="последнее решение монитора по окну")
    sub.add_parser("doctor", help="диагностика подписи, задач, агента и API")
    sub.add_parser("rules", help="правила, разрешения, защищённые часы, охлаждения")

    s = sub.add_parser("stats", help="статистика времени, блокировок и токенов")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--today", action="store_true", help="за сегодня (по умолчанию)")
    g.add_argument("--7d", dest="week", action="store_true", help="за 7 дней")
    g.add_argument("--all", action="store_true", help="за всё время")

    s = sub.add_parser("chat", help="чат с ИИ-помощником (правила, конфиг, режим, выключение)")
    s.add_argument("text", nargs="?", help="одно сообщение; без него — интерактивный режим")

    sub.add_parser("pending", help="показать отложенное изменение")
    sub.add_parser("confirm", help="подтвердить отложенное изменение (после паузы, перепечатка цитаты)")
    sub.add_parser("cancel", help="отменить отложенное изменение")
    sub.add_parser("on", help="включить контроль (после выключения — демо-режим)")
    sub.add_parser("off", help="выключить контроль (в строгом режиме — через охлаждение)")

    s = sub.add_parser("mode", help="режим контроля: без аргумента — показать; strict | demo")
    s.add_argument("target", nargs="?", choices=["strict", "demo"])

    s = sub.add_parser("config", help="статическая конфигурация")
    csub = s.add_subparsers(dest="config_cmd", metavar="ДЕЙСТВИЕ")
    csub.add_parser("show", help="показать overseer.toml")

    s = sub.add_parser("reconfigure", help="редактировать подписанный конфиг (UAC)")
    s.add_argument("--elevated", action="store_true", help=argparse.SUPPRESS)

    s = sub.add_parser("key", help="API-ключ DeepSeek")
    ksub = s.add_subparsers(dest="key_cmd", metavar="ДЕЙСТВИЕ")
    ksub.add_parser("set", help="задать/заменить ключ (скрытый ввод, проверка баланса)")
    ksub.add_parser("check", help="проверить ключ и показать баланс")

    s = sub.add_parser("update", help="проверить и установить обновление с GitHub Releases")
    s.add_argument("--check", action="store_true", help="только проверить наличие обновления")

    # internal hidden commands
    s = sub.add_parser("_agent", help=argparse.SUPPRESS)
    s = sub.add_parser("_watchdog", help=argparse.SUPPRESS)
    s = sub.add_parser("_apply-update", help=argparse.SUPPRESS)
    s.add_argument("--elevated", action="store_true")
    s.add_argument("--install-dir", default=None)
    s = sub.add_parser("_apply-uninstall", help=argparse.SUPPRESS)
    s.add_argument("--elevated", action="store_true")
    s.add_argument("--install-dir", default=None)
    s.add_argument("--purge", action="store_true")
    hidden = {"_agent", "_watchdog", "_apply-update", "_apply-uninstall"}
    try:
        sub._choices_actions = [a for a in sub._choices_actions if getattr(a, "dest", None) not in hidden]  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    data_dir = Path(args.data_dir).expanduser().resolve() if args.data_dir else default_data_dir()
    cmd = args.cmd
    if not cmd:
        if getattr(sys, "frozen", False):
            return cmd_launcher(data_dir)
        parser.print_help()
        return 0
    if cmd in ("_agent", "_watchdog", "_apply-update", "_apply-uninstall"):
        setup_logging(data_dir, getattr(args, "debug", False))
    if cmd == "setup":
        if getattr(sys, "frozen", False) and not is_admin() and not getattr(args, "elevated", False):
            return _relaunch_elevated(data_dir, "setup" + (" --advanced" if getattr(args, "advanced", False) else ""))
        return cmd_setup(data_dir, args)
    if cmd == "install":
        from .installer import default_install_dir, default_prod_data_dir, run_install

        install_dir = Path(args.install_dir) if args.install_dir else default_install_dir()
        if args.elevated and args.data_dir is None:
            data_dir = default_prod_data_dir()
        rc = run_install(install_dir, data_dir, elevated=bool(args.elevated))
        if args.elevated:
            _pause_if_tty()
        return rc
    if cmd == "uninstall":
        from .installer import default_install_dir, run_uninstall

        install_dir = Path(args.install_dir) if getattr(args, "install_dir", None) else default_install_dir()
        return run_uninstall(data_dir, install_dir, elevated=bool(getattr(args, "elevated", False)), purge=bool(getattr(args, "purge", False)))
    if cmd == "_apply-update":
        from .installer import apply_exe_update, default_install_dir

        install_dir = Path(args.install_dir) if args.install_dir else default_install_dir()
        print("STOIC OVERSEER · установка обновления")
        print(f"Новая версия: {__version__}")
        ok = apply_exe_update(Path(sys.executable), data_dir, install_dir, need_confirm=False)
        _pause_if_tty()
        return 0 if ok else 1
    if cmd == "_apply-uninstall":
        from .installer import default_install_dir, run_uninstall

        install_dir = Path(args.install_dir) if args.install_dir else default_install_dir()
        rc = run_uninstall(data_dir, install_dir, elevated=True, purge=bool(args.purge))
        _pause_if_tty()
        return rc
    if cmd == "_agent":
        return run_agent_process(data_dir, bool(getattr(args, "debug", False)))
    if cmd == "_watchdog":
        watchdog_tick(data_dir)
        return 0
    if cmd == "status":
        return cmd_status(data_dir, args)
    if cmd == "decision":
        return cmd_decision(data_dir, args)
    if cmd == "doctor":
        return cmd_doctor(data_dir, args)
    if cmd == "rules":
        return cmd_rules(data_dir, args)
    if cmd == "stats":
        return cmd_stats(data_dir, args)
    if cmd == "chat":
        return cmd_chat(data_dir, args.text)
    if cmd == "pending":
        return cmd_pending(data_dir, args)
    if cmd == "confirm":
        return cmd_confirm(data_dir, args)
    if cmd == "cancel":
        return cmd_cancel(data_dir, args)
    if cmd == "on":
        return cmd_on(data_dir, args)
    if cmd == "off":
        return cmd_off(data_dir, args)
    if cmd == "mode":
        return cmd_mode(data_dir, args)
    if cmd == "config":
        if getattr(args, "config_cmd", None) == "show":
            return cmd_config_show(data_dir, args)
        parser.parse_args(["config", "--help"])
        return 0
    if cmd == "reconfigure":
        return cmd_reconfigure(data_dir, bool(args.elevated))
    if cmd == "key":
        kc = getattr(args, "key_cmd", None)
        if kc == "set":
            return cmd_key_set(data_dir, args)
        if kc == "check":
            return cmd_key_check(data_dir, args)
        parser.parse_args(["key", "--help"])
        return 0
    if cmd == "update":
        return cmd_update(data_dir, args)
    parser.print_help()
    return 1
