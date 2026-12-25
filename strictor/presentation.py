"""Russian user-facing presentation for core results and monitor snapshots.

This module (together with CLI/overlay) is the only place that turns core codes,
effects, issues and DTOs into prose for the user.  The core and the typed API
contract contain no localized UI strings.
"""

from __future__ import annotations

import os
import sys
import time
from typing import Any

from .core.categories import (
    category_label as policy_category_label,
    leisure_categories,
    policy_categories,
)
from .contract import APIError, ChatResultView, KeyCheckResult, MonitorStatus, RulesView, StatsView, StatusView

CATEGORY_LABELS = {
    "work": "Работа",
    "education": "Образование",
    "gaming": "Игры",
    "entertainment": "Развлечения",
    "music": "Музыка",
    "communication": "Общение",
    "neutral": "Нейтральное",
    "offline": "Нет связи с ИИ",
}
WEEKDAYS_SHORT = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
LEISURE_CATEGORIES = ("gaming", "entertainment", "music")

CONFIG_LABELS = {
    "api.base_url": "Адрес DeepSeek API",
    "api.model": "Модель DeepSeek",
    "api.timeout_seconds": "Таймаут запроса к API, с",
    "api.max_retries": "Повторы при сбое API",
    "api.classifier_max_tokens": "Лимит токенов классификатора",
    "api.chat_max_tokens": "Лимит токенов чата",
    "api.guardian_max_tokens": "Лимит токенов Стража",
    "api.chat_history_messages": "Сообщений истории в контексте чата",
    "vision.screenshot_max_width": "Ширина изображения для проверки, px",
    "vision.screenshot_jpeg_quality": "Качество изображения для проверки, %",
    "monitor.poll_interval_seconds": "Интервал проверки, с",
    "monitor.idle_threshold_seconds": "Порог простоя, с",
    "monitor.min_cpu_percent": "Порог активности: загрузка процессора, %",
    "monitor.min_rss_mb": "Порог активности: память процесса, МБ",
    "monitor.session_gap_seconds": "Пауза, разрывающая сессию, с",
    "monitor.cache_ttl_gaming_seconds": "Повторная проверка: игры, с",
    "monitor.cache_ttl_entertainment_seconds": "Повторная проверка: развлечения, с",
    "monitor.cache_ttl_browser_seconds": "Повторная проверка: браузеры, с",
    "monitor.cache_ttl_work_seconds": "Повторная проверка: работа и обучение, с",
    "monitor.cache_ttl_neutral_seconds": "Повторная проверка: нейтрально, с",
    "monitor.cache_ttl_trusted_seconds": "Повторная проверка: доверенные процессы, с",
    "monitor.trusted_processes": "Доверенные процессы (работа и Windows)",
    "overlay.lock_seconds": "Блокировка кнопок оверлея, с",
    "overlay.terminate_by_default": "Завершать процесс по умолчанию",
    "overlay.recheck_delay_seconds": "Повторная проверка после сворачивания, с",
    "overlay.kill_timeout_seconds": "Таймаут завершения процесса, с",
    "fail_closed.grace_seconds": "Ожидание при недоступности API, с",
    "fail_closed.backoff_initial_seconds": "Повтор запроса к API: начальная пауза, с",
    "fail_closed.backoff_max_seconds": "Повтор запроса к API: максимальная пауза, с",
    "confirmation.max_attempts": "Попыток ввода цитаты",
    "confirmation.quote_min_chars": "Минимальная длина цитаты",
    "confirmation.quote_max_chars": "Максимальная длина цитаты",
    "cooldowns.hours": "Охлаждение, ч",
    "updates.repo": "GitHub-репозиторий обновлений (owner/name)",
}

_EFFECT_KIND_LABELS = {
    "tighten": "ужесточение",
    "relax": "послабление",
    "neutral": "нейтрально",
    "noop": "без изменений",
}

_LOOSER_LABELS = {
    "daily_limit": "дневной лимит",
    "rest_days": "дней отдыха",
    "max_days": "дней в неделю",
    "weekly_limit": "недельный лимит",
    "session_limit": "лимит сессии",
    "available_time": "доступное время",
    "available_time_mixed": "доступное время (смешанное изменение)",
}


# --------------------------------------------------------------------------- basics


def category_label(cat: str, label: str | None = None) -> str:
    return label or CATEGORY_LABELS.get(cat, cat)


def format_local_ts(ts: float) -> str:
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(float(ts)))


def format_remaining(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h} ч {m:02d} мин"
    if m:
        return f"{m} мин {s:02d} с"
    return f"{s} с"


def format_cooldown_hours(hours: float) -> str:
    h = float(hours)
    if h.is_integer():
        return f"{int(h)} ч"
    return f"{h:g} ч"


def format_days(days: list[int] | None) -> str:
    if days is None or len(days) == 7:
        return "ежедневно"
    if days == [0, 1, 2, 3, 4]:
        return "Пн–Пт"
    if days == [5, 6]:
        return "Сб–Вс"
    return ", ".join(WEEKDAYS_SHORT[d] for d in days)


def format_schedule(schedule: list[dict[str, Any]]) -> str:
    if not schedule:
        return "не заданы (свободный график)"
    return "; ".join(f"{format_days(iv['days'])} {iv['start']}–{iv['end']}" for iv in schedule)


def format_config_value(key: str, value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, list):
        return ", ".join(str(x) for x in value[:8]) + (" …" if len(value) > 8 else "") + f" ({len(value)})"
    return str(value)


def describe_allowance(a: dict[str, Any], cat: str, label: str | None = None) -> str:
    label = label or CATEGORY_LABELS.get(cat, cat)
    parts = [f"{a['daily_minutes']} мин/день"]
    if a.get("weekly_minutes") is not None:
        parts.append(f"{a['weekly_minutes']} мин/7 дней")
    if a.get("session_minutes") is not None:
        parts.append(f"сессия ≤ {a['session_minutes']} мин")
    if a.get("max_days_per_week") is not None:
        parts.append(f"не более {a['max_days_per_week']} дн/нед")
    if a.get("rest_days_between"):
        parts.append(f"дней отдыха между днями: {a['rest_days_between']}")
    if a.get("allowed_days") is not None:
        parts.append("дни: " + ",".join(WEEKDAYS_SHORT[d] for d in a["allowed_days"]))
    if a.get("window"):
        parts.append(f"окно {a['window']['start']}–{a['window']['end']}")
    text = f"{label}: " + ", ".join(parts)
    if a.get("note"):
        text += f" («{a['note']}»)"
    return text


def describe_deny_rule(rule: dict[str, Any]) -> str:
    bits = []
    if rule.get("days") is not None:
        bits.append(format_days(rule["days"]))
    if rule.get("window"):
        bits.append(f"{rule['window']['start']}–{rule['window']['end']}")
    when = (" · " + ", ".join(bits)) if bits else ""
    hint = f" [контент: {rule['content_hint']}]" if rule.get("content_hint") else ""
    return f"{rule['id']}{when}: «{rule.get('text', '')}»{hint}"


def config_key_range_and_direction(key: str, spec: dict[str, Any]) -> tuple[str, str]:
    if spec["type"] in ("int", "float"):
        rng = f"{spec['min']}–{spec['max']}"
    elif spec["type"] == "bool":
        rng = "true/false"
    elif spec["type"] == "list_str":
        rng = "список процессов"
    else:
        rng = "строка"
    direction = {
        "down_tight": "меньше — строже",
        "up_tight": "больше — строже",
        "bool_true_tight": "true строже",
        "trusted": "добавление — послабление",
        "cooldown": "уменьшение — послабление (пауза по старому значению)",
        "neutral": "нейтрально",
    }.get(spec["direction"], "")
    return rng, direction


# --------------------------------------------------------------------------- balance / API errors


def _balance_nonzero(entry: dict[str, Any]) -> bool:
    try:
        return abs(float(str(entry.get("total_balance", "")).replace(",", "."))) > 1e-12
    except (TypeError, ValueError):
        return True


def _balance_entries(bal: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(bal, dict):
        return []
    entries: list[dict[str, Any]] = []
    raw_list = bal.get("balances")
    if isinstance(raw_list, list):
        entries = [e for e in raw_list if isinstance(e, dict)]
    if not entries:
        if bal.get("balance") in (None, "", "—"):
            return []
        entries = [{"currency": bal.get("currency", ""), "total_balance": bal.get("balance")}]
    return entries


def balance_is_zero(bal: dict[str, Any] | None) -> bool:
    """True when the balance is known and its total is zero (or negative)."""
    entries = _balance_entries(bal)
    if not entries:
        return False
    total = 0.0
    for entry in entries:
        try:
            total += float(str(entry.get("total_balance", entry.get("balance", ""))).replace(",", "."))
        except (TypeError, ValueError):
            return False
    return total <= 1e-12


def format_balance(bal: dict[str, Any]) -> str:
    """Human-readable balance: only non-zero currencies (both if both are non-zero)."""
    entries = _balance_entries(bal)
    if not entries:
        return ""
    nonzero = [e for e in entries if _balance_nonzero(e)]
    chosen = nonzero or entries
    parts: list[str] = []
    for entry in chosen:
        amount = str(entry.get("total_balance", entry.get("balance", "—"))).strip()
        cur = str(entry.get("currency", "")).strip()
        text = f"{amount} {cur}".strip()
        if text:
            parts.append(text)
    return ", ".join(parts)


_HTTP_ERRORS = {
    401: "Неверный API-ключ DeepSeek (401).",
    402: "Недостаточно средств на балансе DeepSeek API (402).",
    429: "Слишком много запросов к DeepSeek API (429).",
    500: "Сервер DeepSeek временно недоступен (500).",
    503: "Сервер DeepSeek временно недоступен (503).",
    504: "Сервер DeepSeek временно недоступен (504).",
}


def deepseek_error_text(err: Any) -> str:
    if err is None:
        return "неизвестная ошибка"
    if isinstance(err, str):
        return err
    if not isinstance(err, dict):
        err = getattr(err, "to_dict", lambda: {"message": str(err)})()
    status = err.get("status")
    code = err.get("code")
    detail = str(err.get("detail") or "").strip()
    message = str(err.get("message") or "").strip()
    if code == "network":
        if message and not message.lower().startswith("network error") and not detail:
            return message
        return f"Нет соединения с DeepSeek API: {detail or message.removeprefix('network error: ')}".strip()
    if code == "no_api_key":
        return "API-ключ не задан."
    if code == "empty_response":
        return "Модель вернула пустой ответ."
    if code == "invalid_json":
        return "Модель вернула ответ не в формате JSON."
    if code == "bad_json":
        return "DeepSeek API вернул некорректный ответ."
    if code == "bad_response":
        return "Неожиданная структура ответа DeepSeek API."
    if status in _HTTP_ERRORS:
        base = _HTTP_ERRORS[status]
    elif status is not None and status != 0:
        base = f"Ошибка DeepSeek API ({status})."
    else:
        return message or code or "неизвестная ошибка"
    return f"{base} {detail}".strip()


def pending_summary(pending: dict[str, Any] | None) -> str:
    if not pending:
        return ""
    s = str(pending.get("summary") or "").strip()
    if s:
        return s
    return summary_from_effects(pending.get("effects") or []) or "Изменение"


def pending_exists_message(pending: dict[str, Any], color: bool = False) -> str:
    text = (
        f"Уже есть отложенное изменение до {format_local_ts(float(pending['not_before_ts']))}: "
        f"{pending_summary(pending)}. Сначала подтвердите его (strictor confirm) или отмените (strictor cancel)."
    )
    return styled_text(text, FIGMA_AMBER, color=color)


def pending_message(pending: dict[str, Any], lead: str, color: bool = False) -> str:
    lines = [
        render_styled_line([(lead, None)], color=color),
        render_styled_line(
            [(
                f"Отложено до {format_local_ts(float(pending['not_before_ts']))} "
                f"(охлаждение {format_cooldown_hours(float(pending['cooldown_hours']))}).",
                FIGMA_AMBER,
            )],
            color=color,
        ),
        render_styled_line([(f"Суть: {pending_summary(pending)}", None)], color=color),
        render_styled_line(
            [("Проверить: strictor pending · Подтвердить после паузы: strictor confirm (перепечатка цитаты) · Отменить: strictor cancel", None)],
            color=color,
        ),
    ]
    return "\n".join(lines)


def pending_created_message(pending: dict[str, Any], color: bool = False) -> str:
    head = (
        f"⏳ Послабление контроля отложено до {format_local_ts(float(pending['not_before_ts']))} "
        f"(охлаждение {format_cooldown_hours(float(pending['cooldown_hours']))})."
    )
    hint = "Проверить: strictor pending · Подтвердить после паузы: strictor confirm (перепечатка цитаты) · Отменить: strictor cancel"
    return "\n".join([
        render_styled_line([(head, FIGMA_AMBER), (" Правила пока не изменены.", None)], color=color),
        render_styled_line([(hint, None)], color=color),
    ])


def render_pending(pending: dict[str, Any] | None, now_ts: float | None = None, color: bool = False) -> str:
    if not pending:
        return styled_text("Отложенных изменений нет.", FIGMA_TEXT_MUTED, color=color)
    now_ts = time.time() if now_ts is None else now_ts
    not_before = float(pending["not_before_ts"])
    left = format_remaining(max(0.0, not_before - now_ts))
    lines: list[list[_StyledPart]] = [
        [("Отложенное изменение: ", None), (pending_summary(pending), FIGMA_AMBER)],
        [(f"Создано: {format_local_ts(float(pending.get('created_ts', now_ts)))} · источник: {pending.get('source', '—')}", None)],
        [("Пауза охлаждения: ", None), (format_cooldown_hours(float(pending.get('cooldown_hours', 0))), FIGMA_AMBER)],
    ]
    effects_text = summary_from_effects(pending.get("effects") or [])
    if effects_text:
        lines.append([(f"Эффекты: {effects_text}", None)])
    if now_ts < not_before:
        lines.append([(f"Подтвердить можно после {format_local_ts(not_before)} (осталось {left}).", FIGMA_AMBER)])
        lines.append([("Проверить: strictor pending · Подтвердить: strictor confirm (после паузы) · Отменить: strictor cancel", None)])
    else:
        lines.append([("Пауза истекла. Подтвердите изменение цитатой: strictor confirm · Отменить: strictor cancel", FIGMA_GREEN)])
    return _render_styled_lines(lines, base_fg=FIGMA_TEXT, bg=FIGMA_BG, color=color)


# --------------------------------------------------------------------------- effects


def effect_kind_label(kind: str) -> str:
    return _EFFECT_KIND_LABELS.get(kind, kind)


def effect_text(effect: dict[str, Any], category_labels: dict[str, str] | None = None) -> str:
    code = effect.get("code") or ""
    p = effect.get("params") or {}
    cat = str(p.get("category") or "")
    label = str(p.get("category_name") or (category_labels or {}).get(cat) or CATEGORY_LABELS.get(cat, cat))
    if code == "allowance_absent_noop":
        return f"{label}: и так не разрешены"
    if code == "allowance_revoked":
        return f"{label}: разрешение отозвано (полный запрет)"
    if code == "allowance_granted":
        return f"{label}: разрешено ({describe_allowance(p['allowance'], cat, label)})"
    if code == "allowance_unchanged":
        return f"{label}: правило не изменилось"
    if code == "allowance_tightened":
        return f"{label}: ужесточено ({describe_allowance(p['allowance'], cat, label)})"
    if code == "allowance_relaxed":
        looser = ", ".join(_LOOSER_LABELS.get(x, x) for x in (p.get("looser") or [])) or "параметры"
        return f"{label}: ослаблено ({looser}); новые условия: {describe_allowance(p['allowance'], cat, label)}"
    if code == "category_added_allowed":
        return f"добавлена категория «{p.get('name', '')}» — всегда разрешена"
    if code == "category_added_leisure":
        return f"добавлена категория «{p.get('name', '')}» — контролируемая"
    if code == "category_removed_leisure":
        tail = ""
        removed_rules = p.get("removed_deny_rules") or []
        if removed_rules:
            tail = f"; удалены запреты: {', '.join(str(x) for x in removed_rules)}"
        return f"удалена категория «{p.get('name', '')}» — контролируемая{tail}"
    if code == "category_removed_allowed":
        return f"удалена категория «{p.get('name', '')}» — всегда разрешена"
    if code == "deny_added":
        return f"добавлен запрет {p.get('id')}: «{p.get('text', '')}»"
    if code == "deny_removed":
        return f"удалён запрет {p.get('id')}: «{p.get('text', '')}»"
    if code == "protected_hours_unchanged":
        return "расписание защищённых часов не изменилось"
    if code == "protected_hours_extended":
        return "защищённые часы расширены"
    if code == "protected_hours_relaxed":
        return "защищённые часы сокращены или сдвинуты (контроль в это время ослабнет)"
    if code.startswith("config_"):
        key = str(p.get("key") or "")
        clabel = CONFIG_LABELS.get(key, key)
        old_s = format_config_value(key, p.get("old"))
        new_s = format_config_value(key, p.get("new"))
        prefix = f"{clabel} ({key}): {old_s} → {new_s}"
        if code == "config_unchanged":
            return f"{prefix} — без изменений"
        if code == "config_tightened":
            base = f"{prefix} — ужесточение"
            removed = p.get("removed") or []
            return f"{base} (удалены: {', '.join(removed)})" if removed else base
        if code == "config_relaxed":
            base = f"{prefix} — послабление"
            bits = []
            if p.get("added"):
                bits.append("добавлены: " + ", ".join(p["added"]))
            if p.get("removed"):
                bits.append("удалены: " + ", ".join(p["removed"]))
            return f"{base} ({'; '.join(bits)})" if bits else base
        if code == "config_relaxed_cooldown":
            return f"{prefix} — послабление; пауза по старому значению {format_cooldown_hours(float(p.get('old_cooldown_hours', 0)))}"
        if code == "config_neutral":
            return f"{prefix} — нейтрально"
        return prefix
    if code == "mode_unchanged":
        return "уже строгий режим" if p.get("mode") == "strict" else "уже мягкий режим"
    if code == "mode_tightened":
        return "переход в строгий режим (сразу, без паузы)"
    if code == "mode_relaxed":
        return (
            "возврат в мягкий режим (охлаждение "
            f"{format_cooldown_hours(float(effect.get('cooldown_hours', 0)))}, затем подтверждение цитатой)"
        )
    if code == "control_off_noop":
        return "контроль уже выключен"
    if code == "control_off_relaxed":
        cd = format_cooldown_hours(float(effect.get("cooldown_hours", 0)))
        if p.get("was_mode") == "strict":
            return (
                f"выключение контроля (охлаждение {cd}, затем подтверждение цитатой; "
                "следующее включение — мягкий режим с прежними правилами)"
            )
        return f"выключение контроля (в строгом режиме ожидало бы охлаждения {cd} и подтверждения цитатой)"
    return code or "изменение"


def effects_with_changes(effects: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    return [e for e in (effects or []) if e.get("kind") != "noop"]


def effect_lines(effects: list[dict[str, Any]] | None, *, include_noop: bool = True,
                 category_labels: dict[str, str] | None = None) -> list[str]:
    out: list[str] = []
    for eff in effects or []:
        if not include_noop and eff.get("kind") == "noop":
            continue
        out.append(effect_text(eff, category_labels))
    return out


def summary_from_effects(effects: Any, category_labels: dict[str, str] | None = None) -> str:
    # Older signed pending files stored effects as a pre-rendered string.
    if isinstance(effects, str):
        return effects
    if not isinstance(effects, list):
        return ""
    out = []
    for e in effects:
        if isinstance(e, dict) and e.get("kind") != "noop":
            out.append(effect_text(e, category_labels))
    return "; ".join(out)


def demo_strict_note(has_relaxation: bool, cooldown_hours: float, color: bool = False) -> str:
    if has_relaxation:
        text = (
            f"ℹ В строгом режиме это изменение ожидало бы охлаждения {format_cooldown_hours(cooldown_hours)}, "
            "проверки Стражем и подтверждения цитатой."
        )
    else:
        text = "ℹ В строгом режиме ужесточение применилось бы сразу (после проверки Стражем), без паузы."
    return styled_text(text, FIGMA_TEXT_MUTED, color=color)


# --------------------------------------------------------------------------- issues


def field_error_text(err: dict[str, Any] | None) -> str:
    err = err or {}
    code = err.get("code")
    p = err.get("params") or {}
    if code == "time_not_string":
        return "время должно быть строкой ЧЧ:ММ"
    if code == "time_bad_format":
        return f"неверный формат времени: {p.get('value')!r}"
    if code == "time_out_of_range":
        return f"неверное время: {p.get('value')!r}"
    if code == "days_not_list":
        return "нужен непустой список дней недели (0=Пн … 6=Вс)"
    if code == "day_not_int":
        return "день недели должен быть числом 0..6"
    if code == "window_not_object":
        return "окно времени должно быть объектом {start, end}"
    if code == "window_equal_bounds":
        return "начало и конец окна времени не могут совпадать"
    if code == "schedule_not_list":
        return "расписание должно быть списком интервалов"
    if code == "too_many_intervals":
        return f"слишком много интервалов в расписании"
    if code == "interval_not_object":
        return "интервал расписания должен быть объектом"
    if code == "interval_equal_bounds":
        return "начало и конец защищённого интервала не могут совпадать"
    return str(code or "некорректное значение")


def config_issue_text(issue: dict[str, Any]) -> str:
    code = issue.get("code") or ""
    p = issue.get("params") or {}
    key = p.get("key", "")
    if code == "expected_int":
        return f"{key}: ожидается целое число"
    if code == "int_range":
        return f"{key} = {p.get('value')}: допустимый диапазон {p.get('min')}–{p.get('max')}"
    if code == "expected_number":
        return f"{key}: ожидается число"
    if code == "number_range":
        return f"{key} = {float(p.get('value', 0)):g}: допустимый диапазон {p.get('min')}–{p.get('max')}"
    if code == "expected_bool":
        return f"{key}: ожидается true или false"
    if code == "expected_str":
        return f"{key}: ожидается строка"
    if code == "repo_format":
        return f"{key}: ожидается формат owner/repo"
    if code == "url_format":
        return f"{key}: ожидается http(s)-адрес"
    if code == "empty_string":
        return f"{key}: пустая строка"
    if code == "expected_str_list":
        return f"{key}: ожидается список строк"
    if code == "too_many_items":
        return f"{key}: слишком много элементов"
    if code == "unknown_type":
        return f"Неизвестный тип параметра {key}"
    if code == "not_table":
        return "Конфигурация должна быть таблицей."
    if code == "missing_section":
        return f"Отсутствует секция [{p.get('section')}]."
    if code == "unknown_param":
        return f"Неизвестный параметр [{p.get('section')}] {p.get('param')}."
    if code == "missing_param":
        return f"Отсутствует параметр {key}."
    if code == "model_unsupported":
        return f"api.model: поддерживается только deepseek-flash."
    if code == "quote_bounds":
        return "quote_min_chars должен быть меньше quote_max_chars."
    if code == "backoff_bounds":
        return "backoff_initial_seconds не может превышать backoff_max_seconds."
    if code == "unsupported_toml_type":
        return f"Неподдерживаемый тип значения в TOML: {p.get('type')}"
    if code == "toml_syntax":
        return f"Синтаксическая ошибка TOML: {p.get('detail', '')}"
    if code == "toml_read":
        return f"Не удалось прочитать {p.get('path')}: {p.get('detail', '')}"
    if code == "fixed_key":
        if "section" in p:
            return f"[{p['section']}] {p.get('leaf')} — этот параметр зафиксирован и не может меняться через reconfigure"
        return f"параметр {key} зафиксирован и не может меняться через правила/конфиг"
    if code == "empty_api_key":
        return "API-ключ не может быть пустым."
    if code == "config_error":
        return str(p.get("detail") or "ошибка конфигурации")
    return str(code or "ошибка конфигурации")


def issue_text(issue: dict[str, Any]) -> str:
    code = issue.get("code") or ""
    p = issue.get("params") or {}
    body: str
    if code == "ops_not_list":
        body = "ops должен быть списком операций."
    elif code == "too_many_ops":
        body = f"Слишком много операций за один раз (максимум {p.get('max', 20)})."
    elif code == "op_not_object":
        body = "должна быть объектом."
    elif code == "invalid_allowance_category":
        body = "category должен быть идентификатором контролируемой категории из списка категорий"
    elif code == "invalid_daily_minutes":
        body = f"daily_minutes должен быть целым {p.get('min', 0)}..{p.get('max', 1440)}"
    elif code == "invalid_note":
        body = "note должен быть строкой"
    elif code == "invalid_weekly_minutes":
        body = f"weekly_minutes должен быть null или целым 1..{p.get('max', 10080)}"
    elif code == "invalid_session_minutes":
        body = f"session_minutes должен быть null или целым 1..{p.get('max', 1440)}"
    elif code == "invalid_max_days_per_week":
        body = "max_days_per_week должен быть null или целым 1..7"
    elif code == "invalid_rest_days_between":
        body = "rest_days_between должен быть null или целым 0..14"
    elif code == "invalid_allowed_days":
        body = "allowed_days: " + field_error_text(p.get("reason"))
    elif code == "invalid_window":
        body = "window: " + field_error_text(p.get("reason"))
    elif code == "invalid_deny_category":
        body = "category должен быть идентификатором контролируемой категории или 'any_leisure'"
    elif code == "invalid_category_name":
        body = f"название категории должно быть непустой строкой до {p.get('max', 40)} символов"
    elif code == "invalid_category_id":
        body = f"некорректный идентификатор категории {p.get('id')!r}"
    elif code == "invalid_category_kind":
        body = "kind категории должен быть 'leisure' (контролируемая) или 'allowed' (всегда разрешена)"
    elif code == "too_many_categories":
        body = f"слишком много категорий (максимум {p.get('max', 30)})"
    elif code == "category_exists":
        body = f"категория {p.get('name') or p.get('id')!r} уже существует"
    elif code == "category_not_found":
        body = f"категория {p.get('id')!r} не найдена"
    elif code == "category_protected":
        body = "категорию «Нейтральное» удалить нельзя"
    elif code == "invalid_deny_days":
        body = "days: " + field_error_text(p.get("reason"))
    elif code == "invalid_deny_window":
        body = "window: " + field_error_text(p.get("reason"))
    elif code == "invalid_content_hint":
        body = "content_hint должен быть строкой до 300 символов"
    elif code == "invalid_deny_text":
        body = "text должен быть строкой"
    elif code == "empty_deny_text":
        body = "text правила запрета не может быть пустым"
    elif code == "deny_rule_not_found":
        body = f"правило запрета {p.get('id')!r} не найдено"
    elif code == "invalid_protected_schedule":
        body = "schedule: " + field_error_text(p.get("reason"))
    elif code == "unknown_config_key":
        body = f"неизвестный параметр конфигурации {p.get('key')!r}"
    elif code == "fixed_config_key":
        body = f"параметр {p.get('key')} зафиксирован и не может меняться через правила/конфиг"
    elif code == "invalid_config_value":
        body = "; ".join(config_issue_text(i) for i in (p.get("issues") or [])) or "некорректное значение"
    elif code == "invalid_mode":
        body = "mode должен быть 'strict' или 'demo'"
    elif code == "unknown_op":
        body = f"неизвестная операция {p.get('op')!r}"
    elif code == "fixed_key":
        body = config_issue_text(issue)
    else:
        body = config_issue_text(issue) if code not in ("", None) else "неизвестная ошибка"
    if "index" in p:
        idx = int(p["index"])
        op = p.get("op")
        head = f"Операция #{idx + 1}" + (f" ({op})" if op is not None else "") + ": "
        return head + body
    return body


# --------------------------------------------------------------------------- decisions & status


def decision_reason(decision: dict[str, Any] | None, category_name: str | None = None) -> str:
    decision = decision or {}
    code = decision.get("reason_code") or ""
    p = decision.get("params") or {}
    cat = str(decision.get("category") or "")
    label = category_label(cat, category_name)
    if code == "deny_rule":
        return f"Запрещено правилом: «{p.get('rule_text') or p.get('rule_id') or ''}»."
    if code == "allowed_non_leisure":
        return label
    if code == "low_confidence":
        return "Недостаточно уверенности, чтобы блокировать."
    if code == "protected_hours":
        return "Сейчас защищённые часы: контролируемые категории запрещены."
    if code == "no_allowance":
        return f"{label} сейчас запрещены: для них нет разрешающего правила."
    if code == "day_not_allowed":
        return f"{label} не разрешены в этот день недели по вашему правилу."
    if code == "outside_window":
        return f"{label} разрешены только в окно {p.get('start')}–{p.get('end')}."
    if code == "rest_day":
        last = str(p.get("last_date") or "")
        nxt = str(p.get("next_date") or "")
        try:
            last_s = time.strftime("%d.%m", time.strptime(last, "%Y-%m-%d"))
            next_s = time.strftime("%d.%m", time.strptime(nxt, "%Y-%m-%d"))
        except Exception:  # noqa: BLE001
            last_s, next_s = last, nxt
        return f"День отдыха: {label.lower()} уже были {last_s}, следующая возможность — {next_s}."
    if code == "max_days_per_week":
        return f"Лимит дней: {label.lower()} — не более {p.get('max_days')} дн. за 7 дней."
    if code == "daily_limit":
        return f"Дневной лимит «{label}» исчерпан ({p.get('limit_minutes')} мин)."
    if code == "weekly_limit":
        return f"Недельный лимит «{label}» исчерпан ({p.get('limit_minutes')} мин за 7 дней)."
    if code == "session_limit":
        return f"Сессия «{label}» достигла предела ({p.get('limit_minutes')} мин). Сделайте перерыв."
    if code == "allowed_allowance":
        return f"{label} разрешены в пределах лимита."
    if code == "offline_lock":
        return (
            f"DeepSeek API недоступен {p.get('outage_minutes', 0)} мин. Без проверки экрана контроль невозможен — "
            "восстановите подключение к интернету или проверьте ключ."
        )
    if code == "own_ui":
        return "Собственный интерфейс не классифицируется."
    return ""


_STATUS_LIMIT_LABELS = (("gaming", "Games"), ("entertainment", "Entertainment"), ("music", "Music"))
_STATUS_LIMIT_LABEL_MAP = dict(_STATUS_LIMIT_LABELS)
_VERDICT_LABELS = {"allow": "permitted", "block": "prohibited", "skipped": "skipped"}

# Figma palette for the CLI output templates (project "Strictor CLI").
# Frame background is #000000; `strictor status` uses white body text, while
# `strictor decision` uses #cccccc. Accents: red (#ff314e) for negative states,
# amber (#ffc107) for demo/skipped/pending, green (#03bb00) for positive states.
FIGMA_BG = "#000000"
FIGMA_TEXT = "#ffffff"
FIGMA_TEXT_MUTED = "#cccccc"
FIGMA_RED = "#ff314e"
FIGMA_AMBER = "#ffc107"
FIGMA_GREEN = "#03bb00"

_ANSI_RESET = "\x1b[0m"
_VERDICT_COLORS = {"allow": FIGMA_GREEN, "block": FIGMA_RED, "skipped": FIGMA_AMBER}
_EFFECT_KIND_COLORS = {"tighten": FIGMA_GREEN, "relax": FIGMA_AMBER, "neutral": FIGMA_TEXT_MUTED, "noop": FIGMA_TEXT_MUTED}

_StyledPart = tuple[str, str | None]


def _rgb(hex_color: str) -> tuple[int, int, int]:
    value = hex_color.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def ansi_fg(hex_color: str) -> str:
    """24-bit ANSI foreground SGR sequence for a `#rrggbb` color."""
    r, g, b = _rgb(hex_color)
    return f"\x1b[38;2;{r};{g};{b}m"


def ansi_bg(hex_color: str) -> str:
    """24-bit ANSI background SGR sequence for a `#rrggbb` color."""
    r, g, b = _rgb(hex_color)
    return f"\x1b[48;2;{r};{g};{b}m"


def ansi_style(text: str, fg: str, bg: str | None = None) -> str:
    prefix = (ansi_bg(bg) if bg else "") + ansi_fg(fg)
    return f"{prefix}{text}{_ANSI_RESET}"


_ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004


def enable_vt_processing(stream: Any) -> bool:
    """Enable ANSI/VT sequences on a Windows console stream.

    Returns False only when *stream* is a real Windows console that refuses VT
    processing.  Emulated terminals (pty, test doubles) are assumed to support
    ANSI; redirected streams never reach this function.
    """
    if os.name != "nt":
        return True
    try:
        fd = stream.fileno()
    except Exception:  # noqa: BLE001 - emulated stream without an OS handle
        return True
    try:
        import ctypes
        import msvcrt

        handle = msvcrt.get_osfhandle(int(fd))
    except Exception:  # noqa: BLE001
        return True
    if handle in (-1, 0):
        return True
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        get_mode = kernel32.GetConsoleMode
        get_mode.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        get_mode.restype = ctypes.c_int
        set_mode = kernel32.SetConsoleMode
        set_mode.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        set_mode.restype = ctypes.c_int
        mode = ctypes.c_uint32()
        if not get_mode(ctypes.c_void_p(handle), ctypes.byref(mode)):
            return True  # not a Windows console buffer (pty/emulated tty)
        if mode.value & _ENABLE_VIRTUAL_TERMINAL_PROCESSING:
            return True
        return bool(set_mode(ctypes.c_void_p(handle), mode.value | _ENABLE_VIRTUAL_TERMINAL_PROCESSING))
    except Exception:  # noqa: BLE001
        return True


def colors_enabled(stream: Any = None) -> bool:
    """Whether ANSI colors should be written to *stream* (default: stdout).

    Honours ``NO_COLOR``, ``FORCE_COLOR`` and ``TERM=dumb``; otherwise colors
    are used only for an interactive console (and VT mode is enabled on Windows).
    """
    stream = sys.stdout if stream is None else stream
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR", "") not in ("", "0"):
        return True
    if os.environ.get("TERM", "").lower() == "dumb":
        return False
    try:
        if stream is None or not stream.isatty():
            return False
    except Exception:  # noqa: BLE001
        return False
    return enable_vt_processing(stream)


def styled_text(text: str, fg: str, *, color: bool = False, bg: str | None = FIGMA_BG) -> str:
    """Highlight *text* with the *fg* accent on *bg*; plain *text* when ``color=False``."""
    if not color or not text:
        return text
    return ansi_style(text, fg, bg)


def render_styled_line(
    parts: list[_StyledPart],
    *,
    color: bool = False,
    base_fg: str = FIGMA_TEXT,
    bg: str = FIGMA_BG,
) -> str:
    """Render one line made of ``(text, fg)`` parts (``fg=None`` → *base_fg*)."""
    if not color:
        return "".join(text for text, _ in parts)
    return "".join(ansi_style(text, fg or base_fg, bg) for text, fg in parts if text)


def _render_styled_lines(lines: list[list[_StyledPart]], *, base_fg: str, bg: str, color: bool) -> str:
    return "\n".join(render_styled_line(parts, color=color, base_fg=base_fg, bg=bg) for parts in lines)


def _balance_status_parts(balance: dict[str, Any] | None) -> list[_StyledPart]:
    bal_text = format_balance(balance) if isinstance(balance, dict) else ""
    if not bal_text:
        return [("API balance: ", None), ("unavailable", FIGMA_AMBER), (".", None)]
    if balance_is_zero(balance):
        return [("API balance: ", None), (bal_text, FIGMA_RED), (".", None)]
    return [(f"API balance: {bal_text}.", None)]


def compact_status_text(
    view: StatusView,
    balance: dict[str, Any] | None = None,
    color: bool = False,
) -> str:
    """`strictor status` output (Figma: Strictor CLI / strictor status).

    With ``color=True`` the template is rendered with the Figma palette using
    24-bit ANSI sequences: white body text on black, the state/mode values and
    the daily usage counters highlighted (red when exhausted, amber for demo,
    green otherwise); zero balance is red and an unavailable balance is amber.
    """
    state = "on" if view.enabled else "off"
    state_fg = FIGMA_GREEN if view.enabled else FIGMA_RED
    mode_fg = FIGMA_AMBER if view.mode == "demo" else FIGMA_GREEN
    lines: list[list[_StyledPart]] = [
        [("State: ", None), (state, state_fg), (".", None)],
        [("Mode: ", None), (view.mode, mode_fg), (".", None)],
        _balance_status_parts(balance),
        [],
        [("Limits:", None)],
    ]
    cats = view.quotas.get("categories") or {}
    policy = view.policy if isinstance(getattr(view, "policy", None), dict) else {}
    active_leisure = [str(c.get("id")) for c in leisure_categories(policy)] if policy.get("categories") else list(cats.keys())
    order = [cat for cat in active_leisure if cat in cats] or list(cats.keys()) or [c for c, _ in _STATUS_LIMIT_LABELS]
    for cat in order:
        c = cats.get(cat) or {}
        label = _STATUS_LIMIT_LABEL_MAP.get(cat) or policy_category_label(policy, cat, CATEGORY_LABELS.get(cat, cat))
        used = int(float(c.get("daily_used_sec") or 0) // 60)
        limit = int(float(c.get("daily_limit_sec") or 0) // 60)
        usage_fg = FIGMA_RED if used >= limit else FIGMA_GREEN
        lines.append([(f"    | {label}:", None)])
        lines.append([("        | Today: ", None), (f"{used}/{limit} min", usage_fg), (".", None)])
    return _render_styled_lines(lines, base_fg=FIGMA_TEXT, bg=FIGMA_BG, color=color)


def last_decision_text(view: StatusView, color: bool = False) -> str | None:
    """`strictor decision` output (Figma: Strictor CLI / strictor decision).

    With ``color=True`` the template is rendered with the Figma palette using
    24-bit ANSI sequences: #cccccc body text on black and a colored verdict
    (green permitted, red prohibited, amber skipped).
    """
    ms = view.monitor
    if ms is None or not isinstance(ms.last_non_terminal, dict) or not ms.last_non_terminal:
        return None
    last = ms.last_non_terminal
    process = str(last.get("process") or "")
    title = str(last.get("title") or "")
    category = str(last.get("category") or "")
    confidence = float(last.get("confidence") or 0.0)
    source = str(last.get("source") or "")
    decision = str(last.get("decision") or "")
    verdict = _VERDICT_LABELS.get(decision, decision)
    verdict_fg = _VERDICT_COLORS.get(decision)
    verdict_parts: list[_StyledPart] = (
        [("    | Verdict: ", None), (verdict, verdict_fg)] if verdict_fg else [(f"    | Verdict: {verdict}", None)]
    )
    lines: list[list[_StyledPart]] = [
        [("Last decision:", None)],
        [(f"    | Process: {process}", None)],
        [(f"    | Content: «{title}»", None)],
        [(f"    | Category: {category}", None)],
        [(f"    | Confidence: {confidence:.2f}", None)],
        [(f"    | Source: {source}", None)],
        verdict_parts,
    ]
    return _render_styled_lines(lines, base_fg=FIGMA_TEXT_MUTED, bg=FIGMA_BG, color=color)


def mode_text(view: StatusView, color: bool = False) -> str:
    """`strictor mode` (no arguments): current mode/control state and pending change."""
    mode_value = "строгий" if view.mode == "strict" else "мягкий"
    control_value = "включён" if view.enabled else "выключен"
    lines: list[list[_StyledPart]] = [[
        ("Режим: ", None),
        (mode_value, FIGMA_GREEN if view.mode == "strict" else FIGMA_AMBER),
        ("; контроль: ", None),
        (control_value, FIGMA_GREEN if view.enabled else FIGMA_RED),
    ]]
    head = _render_styled_lines(lines, base_fg=FIGMA_TEXT, bg=FIGMA_BG, color=color)
    return head + "\n" + render_pending(view.pending, view.now_ts, color=color)


def rules_text(view: RulesView, color: bool = False) -> str:
    p = view.policy
    mode_value = "строгий" if view.mode == "strict" else "мягкий"
    lines: list[list[_StyledPart]] = [
        [("Режим: ", None), (mode_value, FIGMA_GREEN if view.mode == "strict" else FIGMA_AMBER)],
        [(f"Защищённые часы: {format_schedule(p['protected_hours'])}", None)],
        [("Категории:", None)],
    ]
    for c in policy_categories(p):
        cid = str(c.get("id"))
        kind = "контролируемая" if c.get("kind") == "leisure" else "всегда разрешена"
        tail = " · не удаляется" if cid == "neutral" else ""
        lines.append([(f"  - {c.get('name', cid)} ({cid}) — {kind}{tail}", None)])
    lines.append([("Разрешения:", None)])
    for c in leisure_categories(p):
        cat = str(c.get("id"))
        label = str(c.get("name") or CATEGORY_LABELS.get(cat, cat))
        a = p.get("allowances", {}).get(cat)
        if a is None:
            lines.append([(f"  - {label}: ", None), ("не разрешены (полный запрет)", FIGMA_RED)])
        else:
            desc = describe_allowance(a, cat, label)
            prefix = f"{label}: "
            rest = desc[len(prefix):] if desc.startswith(prefix) else desc
            lines.append([(f"  - {prefix}", None), (rest, FIGMA_GREEN)])
    rules = p.get("deny_rules", [])
    if rules:
        lines.append([("Правила запрета: ", None), ("; ".join(describe_deny_rule(r) for r in rules), FIGMA_RED)])
    else:
        lines.append([("Правила запрета: нет", None)])
    cd = view.cooldowns
    lines.append([(f"Охлаждение: {cd.get('hours', 24)} ч", None)])
    lines.append([])
    head = _render_styled_lines(lines, base_fg=FIGMA_TEXT, bg=FIGMA_BG, color=color)
    return head + "\n" + render_pending(view.pending, view.now_ts, color=color)


def stats_text(view: StatsView, color: bool = False) -> str:
    label = {"7d": "за 7 дней", "all": "за всё время"}.get(view.period, "за сегодня")
    lines: list[list[_StyledPart]] = [[(f"СТАТИСТИКА {label}:", None)]]
    labels = getattr(view, "category_labels", {}) or {}
    for cat, sec in view.categories.items():
        cat_label = labels.get(cat) or CATEGORY_LABELS.get(cat, cat)
        lines.append([(f"  {cat_label}: {int(float(sec) // 60)} мин", None)])
    lines.append([
        ("  Блокировок: ", None),
        (str(view.blocks), FIGMA_RED if view.blocks else None),
        (" (из них офлайн-блокировок: ", None),
        (str(view.offline_blocks), FIGMA_AMBER if view.offline_blocks else None),
        (")", None),
    ])
    api = view.api
    lines.append([(
        f"  API: вызовов {api['calls']}, токенов {api['total_tokens']} "
        f"(вход {api['prompt_tokens']}, выход {api['completion_tokens']}, кэш-хиты {api['cache_hit_tokens']}), ≈ ${api['cost_usd']:.4f}",
        None)])
    if view.events:
        lines.append([("  Последние события:", None)])
        for e in view.events:
            when = time.strftime("%d.%m %H:%M", time.localtime(float(e["ts"])))
            lines.append([(f"    {when}  {e['kind']}: {e.get('reason') or e.get('activity') or ''}"[:140], None)])
    return _render_styled_lines(lines, base_fg=FIGMA_TEXT, bg=FIGMA_BG, color=color)


def api_key_status_parts(res: KeyCheckResult) -> list[_StyledPart]:
    cur = format_balance(res.balance) or "—"
    avail = "доступен" if res.available else "НЕДОСТУПЕН (проверьте баланс)"
    return [
        ("API-ключ действителен", FIGMA_GREEN),
        (". Баланс: ", None),
        (cur, FIGMA_RED if balance_is_zero(res.balance) else None),
        (". API ", None),
        (avail, FIGMA_GREEN if res.available else FIGMA_RED),
        (".", None),
    ]


def api_key_check_text(res: KeyCheckResult, color: bool = False) -> str:
    """`strictor key check` line: valid key, balance (red when zero) and API availability."""
    return render_styled_line(api_key_status_parts(res), color=color)


def api_key_saved_text(res: KeyCheckResult, color: bool = False) -> str:
    """`strictor key set` confirmation line: saved key and balance (red when zero)."""
    bal_text = format_balance(res.balance)
    parts: list[_StyledPart] = [("API-ключ сохранён и проверен", FIGMA_GREEN)]
    if bal_text:
        parts += [(". Баланс: ", None), (bal_text, FIGMA_RED if balance_is_zero(res.balance) else None)]
    parts.append((".", None))
    return render_styled_line(parts, color=color)


_DOCTOR_TAGS = {
    "OK": ("[OK]   ", FIGMA_GREEN),
    "WARN": ("[WARN] ", FIGMA_AMBER),
    "FAIL": ("[FAIL] ", FIGMA_RED),
    "INFO": ("[INFO] ", FIGMA_TEXT_MUTED),
}


def doctor_line(tag: str, text: str, color: bool = False) -> str:
    """`strictor doctor` line (Figma: Strictor CLI / strictor doctor).

    Only the status tag (``[OK]``/``[WARN]``/``[FAIL]``/``[INFO]``) is
    highlighted; the text after the tag always stays neutral (unstyled).
    """
    tag_text, tag_fg = _DOCTOR_TAGS[tag]
    if not color:
        return tag_text + text
    return ansi_style(tag_text, tag_fg, FIGMA_BG) + text


def effect_kind_line(text: str, kind: str, color: bool = False) -> str:
    """Effect description with the ``[ужесточение/послабление/...]`` tag colored by kind."""
    label = effect_kind_label(kind)
    return render_styled_line(
        [(f"{text}   [", None), (label, _EFFECT_KIND_COLORS.get(kind)), ("]", None)],
        color=color,
    )


def status_summary(status_params: dict[str, Any], effects: list[dict[str, Any]] | None = None) -> str:
    s = str(status_params.get("summary") or "").strip()
    if s:
        return s
    return summary_from_effects(effects or status_params.get("effects") or []) or "Изменение"


def chat_reply_and_status(result: ChatResultView, color: bool = False) -> tuple[str, str | None]:
    reply = result.reply or ""
    code = result.status_code
    p = result.status_params or {}
    if code is None:
        return reply, None
    if code == "empty_message":
        return "Введите сообщение.", None
    if code == "ai_error":
        return (
            styled_text(f"Не удалось получить ответ от ИИ: {deepseek_error_text(p.get('error'))}", FIGMA_RED, color=color),
            styled_text("Изменения не применены.", FIGMA_RED, color=color),
        )
    if code == "validation_rejected":
        errs = "; ".join(issue_text(i) for i in result.issues)
        warn = f"⚠️ Система контроля отклонила изменение: {errs}"
        return reply + "\n\n" + styled_text(warn, FIGMA_RED, color=color), None
    if code == "no_changes":
        return reply, styled_text("Изменений не требуется.", FIGMA_TEXT_MUTED, color=color)
    if code == "guardian_rejected":
        reason = str(p.get("reason") or "").strip() or "ослабление контроля не одобрено."
        warn = f"🛡 Страж контроля отклонил изменение: {reason}"
        return reply + "\n\n" + styled_text(warn, FIGMA_RED, color=color), None
    if code == "guardian_unavailable":
        msg = f"Страж контроля недоступен ({deepseek_error_text(p.get('error'))}). Изменение не применено."
        return reply, styled_text(msg, FIGMA_AMBER, color=color)
    if code == "state_changed":
        warn = "⚠️ Состояние изменилось во время обработки запроса; повторите команду."
        return (
            reply + "\n\n" + styled_text(warn, FIGMA_AMBER, color=color),
            styled_text("Изменение не применено.", FIGMA_AMBER, color=color),
        )
    if code == "pending_exists":
        warn = "⚠️ " + pending_exists_message(p.get("pending") or {})
        return reply + "\n\n" + styled_text(warn, FIGMA_AMBER, color=color), None
    if code == "pending_created":
        pending = p.get("pending") or {}
        return reply, pending_created_message(pending, color=color)
    if code == "applied_demo":
        effects = p.get("effects") or result.effects or []
        summary = status_summary(p, effects)
        cooldown = float(p.get("cooldown_hours") or 0.0)
        has_relax = bool(p.get("has_relaxation"))
        lines = [
            styled_text(f"✅ Применено сразу (мягкий режим): {summary}", FIGMA_GREEN, color=color),
            demo_strict_note(has_relax, cooldown, color=color),
        ]
        runtime = p.get("runtime") or {}
        if runtime.get("mode") == "strict":
            lines.append(styled_text(
                "Режим переключён на строгий: теперь послабления требуют охлаждения и подтверждения цитатой.",
                FIGMA_GREEN, color=color,
            ))
        if runtime and runtime.get("enabled") is False:
            lines.append(styled_text("Контроль выключен. Включить снова: strictor on.", FIGMA_AMBER, color=color))
        return reply, "\n".join(lines)
    if code == "applied":
        return reply, styled_text(f"✅ Применено сразу: {status_summary(p)}", FIGMA_GREEN, color=color)
    return reply, None


def render_api_error(exc: APIError) -> str:
    code = exc.code
    d = exc.details or {}
    if code == "not_configured":
        return "Strictor не настроен. Выполните strictor install (exe) или strictor setup."
    if code == "no_pending":
        return "Сейчас нет изменений, ожидающих подтверждения."
    if code == "pending_mismatch":
        return "Отложенное изменение уже изменилось. Повторите strictor confirm."
    if code == "cooldown_active":
        nb = float(d.get("not_before_ts", 0))
        rem = float(d.get("remaining_seconds", 0))
        return f"Пауза ещё не закончилась. Подтвердить можно после {format_local_ts(nb)} (осталось {format_remaining(rem)})."
    if code == "pending_exists":
        return pending_exists_message(d.get("pending") or {})
    if code == "already_off":
        return "Контроль уже выключен. Включить: strictor on."
    if code == "already_on":
        return "Контроль уже включён."
    if code == "already_strict":
        return "Уже включён строгий режим."
    if code == "already_demo":
        return "Уже мягкий режим."
    if code == "invalid_mode":
        return "Использование: strictor mode [strict|demo]"
    if code == "empty_key":
        return "Пустой API-ключ."
    if code == "key_rejected":
        return f"Ключ не принят: {deepseek_error_text(d.get('error'))}"
    if code == "key_check_failed":
        return f"Проверка ключа не удалась: {deepseek_error_text(d.get('error'))}"
    if code in ("config_invalid", "validation_failed"):
        issues = d.get("issues") or []
        return "; ".join(issue_text(i) for i in issues) or "Некорректные данные."
    if code == "quote_required":
        return "Требуется подтверждение цитатой."
    if code == "invalid_period":
        return "Некорректный период статистики."
    if code == "internal_error":
        return f"Внутренняя ошибка ядра: {exc.message}"
    return exc.message or code
