"""Interactive first-run setup wizard (`overseer setup`)."""

from __future__ import annotations

import getpass
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from .core import (
    ConfigError,
    State,
    apply_plan,
    bootstrap_setup,
    default_config,
    default_policy,
    default_runtime,
    dump_toml,
    is_configured,
    normalize_config_value,
    now_iso,
    parse_toml,
    validate_api_key_direct,
    validate_config,
    validate_ops,
    validate_schedule,
)
from .core.setup import DeepSeekError
from .presentation import (
    FIGMA_AMBER,
    FIGMA_GREEN,
    FIGMA_RED,
    balance_is_zero,
    colors_enabled,
    config_issue_text,
    deepseek_error_text,
    describe_allowance,
    format_balance,
    format_schedule,
    issue_text,
    render_styled_line,
    styled_text,
)

_WEEKDAY_NAMES = {"пн": 0, "вт": 1, "ср": 2, "чт": 3, "пт": 4, "сб": 5, "вс": 6}


def parse_days_spec(text: str, default: list[int] | None = None) -> list[int]:
    t = (text or "").strip().lower().replace("ё", "е")
    if not t:
        return list(default if default is not None else [0, 1, 2, 3, 4])
    if t in ("0", "нет", "none", "-", "без", "без защиты"):
        return []
    if t in ("будни", "workdays"):
        return [0, 1, 2, 3, 4]
    if t in ("выходные", "weekend"):
        return [5, 6]
    if t in ("ежедневно", "каждый день", "all", "все"):
        return [0, 1, 2, 3, 4, 5, 6]
    out: set[int] = set()
    for part in re.split(r"[,;\s]+", t):
        if not part:
            continue
        if part in _WEEKDAY_NAMES:
            out.add(_WEEKDAY_NAMES[part])
            continue
        m = re.fullmatch(r"([1-7])-([1-7])", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a <= b:
                out.update(d - 1 for d in range(a, b + 1))
            else:
                out.update(d - 1 for d in list(range(a, 8)) + list(range(1, b + 1)))
            continue
        if re.fullmatch(r"[1-7]", part):
            out.add(int(part) - 1)
            continue
        raise ValueError(f"не понимаю день недели: {part!r} (используйте 1–7, 1-5, 1,3,5, пн-пт)")
    return sorted(out)


def _edit_in_editor(path: Path) -> None:
    editor = os.environ.get("STOIC_OVERSEER_EDITOR") or os.environ.get("EDITOR") or "notepad.exe"
    try:
        subprocess.call([editor, str(path)])
    except Exception:
        if editor != "notepad.exe":
            subprocess.call(["notepad.exe", str(path)])


def run_setup(
    data_dir: str | os.PathLike[str],
    *,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
    getpass_fn: Callable[[str], str] = getpass.getpass,
    prompt_api_key: bool = True,
    edit_advanced: bool = False,
) -> bool:
    data_dir = Path(data_dir)
    try:
        if is_configured(data_dir):
            print_fn("Stoic Overseer уже настроен. Для изменения параметров используйте overseer reconfigure или чат правил.")
            return False
    except Exception:  # noqa: BLE001
        pass

    print_fn("")
    print_fn("STOIC OVERSEER · первичная настройка")
    print_fn("=" * 42)
    print_fn("Мастер создаст подписанную конфигурацию и запустит демо-режим.")
    print_fn("")

    # 1. API key ---------------------------------------------------------------
    api_key = ""
    while prompt_api_key:
        try:
            api_key = getpass_fn("API-ключ DeepSeek (ввод скрыт; q — отмена): ").strip()
        except (EOFError, KeyboardInterrupt):
            print_fn("\nНастройка отменена.")
            return False
        if api_key.lower() == "q":
            print_fn("Настройка отменена.")
            return False
        if not api_key:
            print_fn("Ключ не может быть пустым. Получить ключ: https://platform.deepseek.com/api_keys")
            continue
        print_fn("Проверяю ключ через /user/balance...")
        color = colors_enabled()
        try:
            bal = validate_api_key_direct(api_key, timeout=15.0)
        except DeepSeekError as exc:
            print_fn(styled_text(f"Не удалось проверить ключ: {deepseek_error_text(exc.to_dict())}", FIGMA_RED, color=color))
            print_fn("Проверьте ключ и подключение к интернету и попробуйте снова.")
            continue
        cur = format_balance(bal) or "—"
        print_fn(render_styled_line(
            [("Ключ принят", FIGMA_GREEN), (". Баланс: ", None),
             (cur, FIGMA_RED if balance_is_zero(bal) else None), (".", None)],
            color=color,
        ))
        if not bal.get("is_available", True):
            print_fn(styled_text("Внимание: баланс недостаточен для запросов — пополните счёт DeepSeek.", FIGMA_AMBER, color=color))
        break
    if not prompt_api_key:
        api_key = "test-key"

    cfg = default_config()

    # 2. Protected hours -------------------------------------------------------
    print_fn("")
    print_fn("Защищённые часы — время, когда игры и развлечения запрещены полностью.")
    schedule: list[dict[str, Any]] = []
    while True:
        raw_days = input_fn("Дни (1-5 = Пн–Пт; 1,3,5; 6-7; 0 = без защищённых часов) [1-5]: ")
        try:
            days = parse_days_spec(raw_days, [0, 1, 2, 3, 4])
        except ValueError as exc:
            print_fn(f"Ошибка: {exc}")
            continue
        if not days:
            schedule = []
            print_fn("Защищённые часы не заданы (свободный график).")
            break
        start = input_fn("Начало [09:00]: ").strip() or "09:00"
        end = input_fn("Конец [18:00]: ").strip() or "18:00"
        try:
            iv = validate_schedule([{"days": days, "start": start, "end": end}])
        except ValueError as exc:
            print_fn(f"Ошибка: {exc}")
            continue
        schedule.extend(iv)
        more = input_fn("Добавить ещё интервал? [y/N]: ").strip().lower()
        if more not in ("y", "yes", "д", "да"):
            break
    policy = default_policy(schedule)

    # 3. Cooldowns -------------------------------------------------------------
    print_fn("")
    print_fn("Длительности охлаждения (часы, 0–720). Позже их можно менять через чат или reconfigure.")
    cd_prompts = [
        ("cooldowns.relax_hours", 24, "ослабление правил"),
        ("cooldowns.schedule_hours", 48, "сокращение/сдвиг защищённых часов"),
        ("cooldowns.config_relax_hours", 24, "ослабление конфига"),
        ("cooldowns.strict_exit_hours", 48, "выход из строгого режима (mode demo / off)"),
    ]
    cooldown_vals: dict[str, int] = {}
    for key, default, label in cd_prompts:
        while True:
            raw = input_fn(f"Охлаждение — {label} [{default}]: ").strip()
            if not raw:
                val = default
                break
            try:
                val = int(raw)
                normalize_config_value(key, val)
                break
            except Exception:
                print_fn("Ошибка: нужно целое число 0–720.")
        sec, leaf = key.split(".", 1)
        cfg[sec][leaf] = val
        cooldown_vals[key] = val

    # 4. Starting allowances ---------------------------------------------------
    print_fn("")
    print_fn("Стартовые разрешения (вне защищённых часов). По умолчанию игры и развлечения запрещены.")
    print_fn("Позже их можно менять через чат; в строгом режиме послабления требуют охлаждения.")
    for cat, label in (("gaming", "Игры"), ("entertainment", "Развлечения")):
        raw = input_fn(f"Настроить стартовое разрешение «{label}»? [y/N]: ").strip().lower()
        if raw not in ("y", "yes", "д", "да"):
            continue
        op: dict[str, Any] = {"op": "set_allowance", "category": cat}
        while True:
            try:
                d = input_fn(f"  {label}: минут в день [120]: ").strip()
                op["daily_minutes"] = int(d) if d else 120
                w = input_fn("  Минут за 7 дней (Enter — без недельного лимита): ").strip()
                op["weekly_minutes"] = int(w) if w else None
                s = input_fn("  Максимум минут за сессию (Enter — без лимита сессии): ").strip()
                op["session_minutes"] = int(s) if s else None
                md = input_fn("  Максимум дней за 7 дней (Enter — без ограничения): ").strip()
                op["max_days_per_week"] = int(md) if md else None
                r = input_fn("  Дней отдыха между днями (Enter — 0): ").strip()
                op["rest_days_between"] = int(r) if r else 0
                days_raw = input_fn("  Дни недели (1-5, 6-7, Enter — все): ").strip()
                ds = parse_days_spec(days_raw, list(range(7)))
                op["allowed_days"] = None if len(ds) == 7 else ds
                win_raw = input_fn("  Окно времени ЧЧ:ММ-ЧЧ:ММ (Enter — без окна): ").strip()
                if win_raw:
                    a, b = win_raw.replace("–", "-").split("-", 1)
                    op["window"] = {"start": a.strip(), "end": b.strip()}
                else:
                    op["window"] = None
                op["note"] = ""
                plan = validate_ops(cfg, policy, {"mode": "demo", "enabled": True}, [op], time.time())
                if not plan.valid:
                    print_fn("  Ошибка: " + "; ".join(issue_text(i.to_dict()) for i in plan.issues) + " Попробуйте ещё раз.")
                    continue
                policy = apply_plan(State(cfg, policy, {"mode": "demo", "enabled": True}, None), plan, time.time(), history_kind="setup", summary=f"Стартовое разрешение: {label}", source="setup").policy
                print_fn("  " + describe_allowance(policy["allowances"][cat], cat))
                break
            except (ValueError, KeyboardInterrupt):
                print_fn("  Ошибка ввода. Попробуйте ещё раз.")

    # 5. Advanced technical parameters (optional) -----------------------------
    if edit_advanced:
        draft = data_dir / "overseer.setup-draft.toml"
        draft.write_text(dump_toml(cfg), encoding="utf-8")
        print_fn("")
        print_fn(f"Открываю черновик конфигурации: {draft}")
        _edit_in_editor(draft)
        while True:
            try:
                cfg = validate_config(parse_toml(draft.read_text(encoding="utf-8")))
                break
            except Exception as exc:  # noqa: BLE001
                if isinstance(exc, ConfigError):
                    msg = "\n".join(config_issue_text(i.to_dict()) for i in exc.issues)
                else:
                    msg = str(exc)
                print_fn(f"Ошибка в конфигурации:\n{msg}")
                ans = input_fn("Открыть редактор ещё раз? [y/N]: ").strip().lower()
                if ans not in ("y", "yes", "д", "да"):
                    print_fn("Оставлены значения по умолчанию.")
                    cfg = default_config()
                    for key, val in cooldown_vals.items():
                        sec, leaf = key.split(".", 1)
                        cfg[sec][leaf] = val
                    break
                _edit_in_editor(draft)
        try:
            draft.unlink()
        except OSError:
            pass

    # 6. Save ------------------------------------------------------------------
    cfg = validate_config(cfg)
    runtime = default_runtime()
    runtime["created_at"] = now_iso()
    bootstrap_setup(data_dir, cfg, policy, runtime, api_key)

    print_fn("")
    print_fn("Готово. Конфигурация подписана и сохранена.")
    print_fn(f"  Режим: демо (контроль включён)")
    print_fn(f"  Защищённые часы: {format_schedule(policy['protected_hours'])}")
    for cat in ("gaming", "entertainment"):
        a = policy["allowances"].get(cat)
        print_fn(f"  {describe_allowance(a, cat) if a else ('Игры' if cat == 'gaming' else 'Развлечения') + ': не разрешены'}")
    cd = cfg["cooldowns"]
    print_fn(
        f"  Охлаждения: правила {cd['relax_hours']} ч, защищённые часы {cd['schedule_hours']} ч, "
        f"конфиг {cd['config_relax_hours']} ч, выход из строгого режима {cd['strict_exit_hours']} ч"
    )
    print_fn("")
    print_fn("Дальше:")
    print_fn("  overseer status          — состояние контроля")
    print_fn("  overseer chat            — правила и настройки через ИИ")
    print_fn("  overseer off / on        — мастер-выключатель в демо-режиме")
    print_fn("  overseer mode strict     — перейти к строгому контролю, когда всё проверено")
    print_fn("")
    return True
