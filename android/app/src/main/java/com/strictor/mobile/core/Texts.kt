package com.strictor.mobile.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject

/** Russian user-facing wording for structured core objects. */
object Texts {

    /** Kept in a separate object to make the demo UI match the desktop wording. */
    val CATEGORY_LABELS = mapOf(
        "work" to "Работа",
        "education" to "Образование",
        "gaming" to "Игры",
        "entertainment" to "Развлечения",
        "music" to "Музыка",
        "communication" to "Общение",
        "neutral" to "Нейтральное",
        "offline" to "Офлайн",
    )

    fun category(cat: String): String = CATEGORY_LABELS[cat] ?: cat

    fun category(policy: Policy, cat: String): String = Categories.label(policy, cat)

    fun describeAllowance(a: Allowance, cat: String, label: String = category(cat)): String {
        val parts = mutableListOf("${a.dailyMinutes} мин/день")
        a.weeklyMinutes?.let { parts.add("$it мин/7 дней") }
        a.sessionMinutes?.let { parts.add("сессия ≤ $it мин") }
        a.maxDaysPerWeek?.let { parts.add("не более $it дн/нед") }
        if ((a.restDaysBetween ?: 0) > 0) parts.add("дней отдыха между днями: ${a.restDaysBetween}")
        a.allowedDays?.let { parts.add("дни: " + it.sorted().joinToString(",") { d -> TimeUtil.dayLabel(d) }) }
        a.window?.let { parts.add("окно ${it.start}–${it.end}") }
        var text = "$label: " + parts.joinToString(", ")
        if (a.note.isNotBlank()) text += " («${a.note}»)"
        return text
    }

    fun describeDenyRule(rule: DenyRule): String {
        val bits = mutableListOf<String>()
        rule.days?.let { bits.add(TimeUtil.formatDays(it)) }
        rule.window?.let { bits.add("${it.start}–${it.end}") }
        val whenText = if (bits.isNotEmpty()) " · " + bits.joinToString(", ") else ""
        val hint = if (rule.contentHint.isNotBlank()) " [контент: ${rule.contentHint}]" else ""
        return "${rule.id}$whenText: «${rule.text}»$hint"
    }

    fun effectText(effect: Effect, categoryLabels: Map<String, String> = emptyMap()): String {
        val p = effect.params
        val cat = p.str("category") ?: ""
        val label = p.str("category_name") ?: categoryLabels[cat] ?: category(cat)
        return when (effect.code) {
            "allowance_absent_noop" -> "$label: и так не разрешены"
            "allowance_revoked" -> "$label: разрешение отозвано (полный запрет)"
            "allowance_granted" -> {
                val a = p["allowance"]?.let { runCatching { AppJson.decodeFromJsonElement(Allowance.serializer(), it) }.getOrNull() }
                val desc = a?.let { describeAllowance(it, cat, label).removePrefix("$label: ") }
                if (desc != null) "$label: разрешено ($desc)" else "$label: разрешено"
            }
            "allowance_unchanged" -> "$label: правило не изменилось"
            "allowance_tightened" -> {
                val a = p["allowance"]?.let { runCatching { AppJson.decodeFromJsonElement(Allowance.serializer(), it) }.getOrNull() }
                val desc = a?.let { describeAllowance(it, cat, label).removePrefix("$label: ") }
                if (desc != null) "$label: ужесточено ($desc)" else "$label: ужесточено"
            }
            "allowance_relaxed" -> {
                val a = p["allowance"]?.let { runCatching { AppJson.decodeFromJsonElement(Allowance.serializer(), it) }.getOrNull() }
                val looser = (p["looser"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.content }.orEmpty()
                    .joinToString(", ") { looserLabel(it) }
                val desc = a?.let { describeAllowance(it, cat, label).removePrefix("$label: ") }
                val tail = if (desc != null) "; новые условия: $desc" else ""
                "$label: ослаблено (${looser.ifEmpty { "параметры" }})$tail"
            }
            "category_added_allowed" -> "добавлена категория «${p.str("name") ?: ""}» — всегда разрешена"
            "category_added_leisure" -> "добавлена категория «${p.str("name") ?: ""}» — контролируемая"
            "category_removed_leisure" -> {
                val removed = (p["removed_deny_rules"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.content }.orEmpty()
                val tail = if (removed.isNotEmpty()) "; удалены запреты: ${removed.joinToString(", ")}" else ""
                "удалена категория «${p.str("name") ?: ""}» — контролируемая$tail"
            }
            "category_removed_allowed" -> "удалена категория «${p.str("name") ?: ""}» — всегда разрешена"
            "deny_added" -> "добавлен запрет ${p.str("id") ?: ""}: «${p.str("text") ?: ""}»"
            "deny_removed" -> "удалён запрет ${p.str("id") ?: ""}: «${p.str("text") ?: ""}»"
            "protected_hours_unchanged" -> "расписание защищённых часов не изменилось"
            "protected_hours_extended" -> "защищённые часы расширены"
            "protected_hours_relaxed" -> "защищённые часы сокращены или сдвинуты (контроль в это время ослабнет)"
            "mode_unchanged" -> if (p.str("mode") == "strict") "уже строгий режим" else "уже мягкий режим"
            "mode_tightened" -> "переход в строгий режим (сразу, без паузы)"
            "mode_relaxed" -> "возврат в мягкий режим (охлаждение ${TimeUtil.formatCooldownHours(effect.cooldownHours)}, затем подтверждение цитатой)"
            "control_off_noop" -> "контроль уже выключен"
            "control_off_relaxed" -> if (p.str("was_mode") == "strict") {
                "выключение контроля (охлаждение ${TimeUtil.formatCooldownHours(effect.cooldownHours)}, затем подтверждение цитатой; следующее включение — мягкий режим с прежними правилами)"
            } else "выключение контроля (сразу, мягкий режим)"
            "control_on" -> "контроль включён (мягкий режим с прежними правилами)"
            else -> {
                if (effect.code.startsWith("config_")) {
                    val key = p.str("key") ?: ""
                    val spec = ConfigSchema.byKey[key]
                    val clabel = spec?.label ?: key
                    val oldS = formatConfigValue(key, p["old"])
                    val newS = formatConfigValue(key, p["new"])
                    val prefix = "$clabel ($key): $oldS → $newS"
                    when (effect.code) {
                        "config_unchanged" -> "$prefix — без изменений"
                        "config_tightened" -> "$prefix — ужесточение"
                        "config_relaxed" -> {
                            val added = (p["added"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.content }.orEmpty()
                            val removed = (p["removed"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.content }.orEmpty()
                            val bits = mutableListOf<String>()
                            if (added.isNotEmpty()) bits.add("добавлены: " + added.joinToString(", "))
                            if (removed.isNotEmpty()) bits.add("удалены: " + removed.joinToString(", "))
                            if (bits.isNotEmpty()) "$prefix — послабление (${bits.joinToString("; ")})" else "$prefix — послабление"
                        }
                        "config_relaxed_cooldown" -> "$prefix — послабление; пауза по старому значению ${TimeUtil.formatCooldownHours(p.double("old_cooldown_hours") ?: 0.0)}"
                        "config_neutral" -> "$prefix — нейтрально"
                        else -> prefix
                    }
                } else effect.code
            }
        }
    }

    private fun looserLabel(code: String): String = when (code) {
        "daily_limit" -> "дневной лимит"
        "weekly_limit" -> "недельный лимит"
        "session_limit" -> "лимит сессии"
        "max_days" -> "дней в неделю"
        "rest_days" -> "дни отдыха"
        "available_time" -> "доступное время"
        "available_time_mixed" -> "окно/дни"
        else -> code
    }

    fun formatConfigValue(key: String, value: kotlinx.serialization.json.JsonElement?): String {
        if (value == null) return "—"
        return ConfigAccess.formatValue(key, value)
    }

    fun kindLabel(kind: String): String = when (kind) {
        "relax" -> "Послабление"
        "tighten" -> "Ужесточение"
        "neutral" -> "Нейтрально"
        else -> "Без изменений"
    }

    fun issueText(issue: Issue): String {
        val p = issue.params
        val idx = p.int("index")
        val op = p.str("op")
        val head = if (idx != null) "Операция #${idx + 1}" + (if (op != null) " ($op)" else "") + ": " else ""
        val body = when (issue.code) {
            "ops_not_list" -> "ops должен быть списком операций."
            "too_many_ops" -> "Слишком много операций за один раз (максимум ${p.int("max") ?: 20})."
            "op_not_object" -> "операция должна быть объектом."
            "invalid_allowance_category" -> "category должен быть идентификатором контролируемой категории из списка категорий"
            "invalid_daily_minutes" -> "daily_minutes должен быть целым 0..1440"
            "invalid_note" -> "note должен быть строкой"
            "invalid_weekly_minutes" -> "weekly_minutes должен быть null или целым 1..10080"
            "invalid_session_minutes" -> "session_minutes должен быть null или целым 1..1440"
            "invalid_max_days_per_week" -> "max_days_per_week должен быть null или целым 1..7"
            "invalid_rest_days_between" -> "rest_days_between должен быть null или целым 0..14"
            "invalid_allowed_days" -> "allowed_days: " + fieldReason(p)
            "invalid_window" -> "window: " + fieldReason(p)
            "invalid_deny_category" -> "category должен быть идентификатором контролируемой категории или 'any_leisure'"
            "invalid_category_name" -> "название категории должно быть непустой строкой до ${p.int("max") ?: 40} символов"
            "invalid_category_id" -> "некорректный идентификатор категории ${p.str("id") ?: "?"}"
            "invalid_category_kind" -> "kind категории должен быть 'leisure' (контролируемая) или 'allowed' (всегда разрешена)"
            "too_many_categories" -> "слишком много категорий (максимум ${p.int("max") ?: 30})"
            "category_exists" -> "категория ${p.str("name") ?: p.str("id") ?: "?"} уже существует"
            "category_not_found" -> "категория ${p.str("id") ?: "?"} не найдена"
            "category_protected" -> "категорию «Нейтральное» удалить нельзя"
            "invalid_deny_days" -> "days: " + fieldReason(p)
            "invalid_deny_window" -> "window: " + fieldReason(p)
            "invalid_content_hint" -> "content_hint должен быть строкой до 300 символов"
            "invalid_deny_text" -> "text должен быть строкой"
            "empty_deny_text" -> "text правила запрета не может быть пустым"
            "deny_rule_not_found" -> "правило запрета ${p.str("id") ?: ""} не найдено"
            "invalid_protected_schedule" -> "schedule: " + fieldReason(p)
            "unknown_config_key" -> "неизвестный параметр конфигурации ${p.str("key") ?: "?"}"
            "fixed_config_key" -> "параметр ${p.str("key") ?: "?"} зафиксирован и не может меняться"
            "invalid_config_value" -> "некорректное значение параметра ${p.str("key") ?: "?"}"
            "invalid_mode" -> "mode должен быть 'strict' или 'demo'"
            "unknown_op" -> "неизвестная операция ${p.str("op") ?: "?"}"
            else -> issue.code
        }
        return head + body
    }

    private fun fieldReason(p: JsonObject): String {
        val reason = p.obj("reason") ?: return "некорректное значение"
        return when (reason.str("code")) {
            "time_not_string" -> "время должно быть строкой"
            "time_bad_format" -> "неверный формат времени (ЧЧ:ММ)"
            "time_out_of_range" -> "время вне диапазона 00:00–23:59"
            "days_not_list" -> "нужен непустой список дней 0..6"
            "day_not_int" -> "день недели должен быть целым 0..6"
            "window_not_object" -> "окно должно быть объектом {start, end}"
            "window_equal_bounds" -> "начало и конец окна не могут совпадать"
            "interval_equal_bounds" -> "начало и конец интервала не могут совпадать"
            "schedule_not_list" -> "расписание должно быть списком"
            "interval_not_object" -> "интервал должен быть объектом"
            "too_many_intervals" -> "слишком много интервалов (максимум 21)"
            else -> reason.str("code") ?: "некорректное значение"
        }
    }

    fun blockReason(reason: String?): String = when (reason) {
        "daily_limit" -> "Дневной лимит исчерпан"
        "weekly_limit" -> "Недельный лимит исчерпан"
        "session_limit" -> "Лимит сессии"
        "protected_hours" -> "Защищённые часы"
        "no_allowance" -> "Нет разрешения"
        "deny_rule" -> "Запрещено правилом"
        "rest_day" -> "День отдыха"
        "outside_window" -> "Вне окна доступа"
        "day_not_allowed" -> "День не разрешён"
        "max_days_per_week" -> "Лимит дней в неделю"
        "offline_lock" -> "DeepSeek API недоступен"
        "low_confidence" -> "Недостаточно уверенности"
        else -> reason.orEmpty()
    }

    fun decisionReason(decision: Decision?, categoryName: String? = null): String {
        if (decision == null) return ""
        val p = decision.params
        val label = categoryName?.takeIf { it.isNotBlank() } ?: category(decision.category)
        return when (decision.reasonCode) {
            "deny_rule" -> "Запрещено правилом: «${p.str("rule_text") ?: p.str("rule_id") ?: ""}»."
            "allowed_non_leisure" -> label
            "low_confidence" -> "Недостаточно уверенности, чтобы блокировать."
            "protected_hours" -> "Сейчас защищённые часы: контролируемые категории запрещены."
            "no_allowance" -> "$label сейчас запрещены: для них нет разрешающего правила."
            "day_not_allowed" -> "$label не разрешены в этот день недели по вашему правилу."
            "outside_window" -> "$label разрешены только в окно ${p.str("start") ?: "?"}–${p.str("end") ?: "?"}."
            "rest_day" -> "День отдыха: $label уже были ${p.str("last_date") ?: "?"}, следующая возможность — ${p.str("next_date") ?: "?"}."
            "max_days_per_week" -> "Лимит дней: $label — не более ${p.int("max_days") ?: "?"} дн. за 7 дней."
            "daily_limit" -> "Дневной лимит «$label» исчерпан (${p.int("limit_minutes") ?: "?"} мин)."
            "weekly_limit" -> "Недельный лимит «$label» исчерпан (${p.int("limit_minutes") ?: "?"} мин за 7 дней)."
            "session_limit" -> "Сессия «$label» достигла предела (${p.int("limit_minutes") ?: "?"} мин). Сделайте перерыв."
            "allowed_allowance" -> "$label разрешены в пределах лимита."
            "offline_lock" -> "DeepSeek API недоступен ${p.int("outage_minutes") ?: 0} мин. Без проверки экрана контроль невозможен — восстановите подключение к интернету или проверьте ключ."
            "own_ui" -> "Собственный интерфейс не классифицируется."
            "grace" -> "Идёт повторная проверка…"
            "loading" -> "Страница загружается…"
            "below_threshold", "skipped_threshold" -> "Проверка пропущена."
            "config_error" -> "Ошибка конфигурации."
            else -> p.str("error") ?: ""
        }
    }

    fun statusLine(decision: String, category: String, reasonCode: String, params: JsonObject): String {
        val d = Decision(decision == "allow", reasonCode, category, params)
        return decisionReason(d)
    }

    fun pendingTitle(pending: PendingChange?): String = pending?.summary?.takeIf { it.isNotBlank() } ?: "Изменение"

    fun describeSchedule(schedule: List<ScheduleInterval>): String = TimeUtil.formatSchedule(schedule)

    fun describeMode(runtime: RuntimeState): String = when {
        !runtime.enabled -> "Контроль выключен"
        runtime.mode == "strict" -> "Строгий режим"
        else -> "Мягкий режим"
    }
}
