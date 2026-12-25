package com.strictor.mobile.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import java.util.Locale

enum class ParamType { INT, FLOAT, BOOL, STRING, STR_LIST }

enum class Direction { UP_TIGHT, DOWN_TIGHT, BOOL_TRUE_TIGHT, NEUTRAL, TRUSTED, COOLDOWN, FIXED }

data class ConfigSpec(
    val key: String,
    val type: ParamType,
    val editable: Boolean = true,
    val direction: Direction = Direction.NEUTRAL,
    val min: Double? = null,
    val max: Double? = null,
    val label: String,
    val unit: String = "",
    val description: String = "",
)

class ConfigValidationException(val issues: List<Issue>) : Exception(issues.joinToString { it.code })

private val LEGACY_COOLDOWN_KEYS = listOf("relax_hours", "schedule_hours", "config_relax_hours", "strict_exit_hours")

/**
 * Converts the pre-unification `cooldowns` block with four durations into the
 * single `cooldowns.hours` value. The unified duration is taken from the old
 * general relaxation cooldown (`relax_hours`, default 24 h). Returns the input
 * unchanged for current configs. Mirrors desktop `migrate_legacy_cooldowns`.
 */
fun migrateLegacyCooldownsJson(element: JsonElement): JsonElement {
    val root = element as? JsonObject ?: return element
    val cooldowns = root["cooldowns"] as? JsonObject ?: return element
    if (cooldowns.containsKey("hours")) return element
    if (LEGACY_COOLDOWN_KEYS.none { cooldowns.containsKey(it) }) return element
    val relax = (cooldowns["relax_hours"] as? JsonPrimitive)?.content?.toIntOrNull() ?: 24
    val hours = relax.coerceIn(0, 720)
    val updated = root.toMutableMap()
    updated["cooldowns"] = JsonObject(mapOf("hours" to JsonPrimitive(hours)))
    return JsonObject(updated)
}

object ConfigSchema {
    val ordered: List<ConfigSpec> = listOf(
        ConfigSpec("api.base_url", ParamType.STRING, editable = false, direction = Direction.FIXED, label = "Базовый URL API"),
        ConfigSpec("api.model", ParamType.STRING, editable = false, direction = Direction.FIXED, label = "Модель"),
        ConfigSpec("api.timeout_seconds", ParamType.FLOAT, min = 10.0, max = 120.0, label = "Таймаут запроса", unit = "с"),
        ConfigSpec("api.max_retries", ParamType.INT, min = 0.0, max = 3.0, label = "Повторов запроса"),
        ConfigSpec("api.classifier_max_tokens", ParamType.INT, min = 60.0, max = 400.0, label = "Токенов классификатору"),
        ConfigSpec("api.chat_max_tokens", ParamType.INT, min = 300.0, max = 3000.0, label = "Токенов чату"),
        ConfigSpec("api.guardian_max_tokens", ParamType.INT, min = 80.0, max = 500.0, label = "Токенов Стражу"),
        ConfigSpec("api.chat_history_messages", ParamType.INT, min = 0.0, max = 20.0, label = "История чата, сообщений"),
        ConfigSpec("vision.screenshot_max_width", ParamType.INT, min = 480.0, max = 1280.0, direction = Direction.UP_TIGHT, label = "Ширина изображения для проверки", unit = "px"),
        ConfigSpec("vision.screenshot_jpeg_quality", ParamType.INT, min = 40.0, max = 90.0, direction = Direction.UP_TIGHT, label = "Качество изображения для проверки", unit = "%"),
        ConfigSpec("monitor.poll_interval_seconds", ParamType.FLOAT, min = 0.2, max = 2.0, direction = Direction.DOWN_TIGHT, label = "Интервал проверки", unit = "с"),
        ConfigSpec("monitor.idle_threshold_seconds", ParamType.INT, min = 30.0, max = 600.0, direction = Direction.DOWN_TIGHT, label = "Порог простоя", unit = "с"),
        ConfigSpec("monitor.session_gap_seconds", ParamType.INT, min = 60.0, max = 1800.0, label = "Пауза между сессиями", unit = "с"),
        ConfigSpec("monitor.cache_ttl_gaming_seconds", ParamType.INT, min = 60.0, max = 7200.0, direction = Direction.DOWN_TIGHT, label = "Повторная проверка: игры", unit = "с"),
        ConfigSpec("monitor.cache_ttl_entertainment_seconds", ParamType.INT, min = 60.0, max = 3600.0, direction = Direction.DOWN_TIGHT, label = "Повторная проверка: развлечения", unit = "с"),
        ConfigSpec("monitor.cache_ttl_browser_seconds", ParamType.INT, min = 30.0, max = 600.0, direction = Direction.DOWN_TIGHT, label = "Повторная проверка: браузеры", unit = "с"),
        ConfigSpec("monitor.cache_ttl_work_seconds", ParamType.INT, min = 30.0, max = 1800.0, direction = Direction.DOWN_TIGHT, label = "Повторная проверка: работа", unit = "с"),
        ConfigSpec("monitor.cache_ttl_neutral_seconds", ParamType.INT, min = 30.0, max = 1800.0, direction = Direction.DOWN_TIGHT, label = "Повторная проверка: вне категорий", unit = "с"),
        ConfigSpec("monitor.cache_ttl_trusted_seconds", ParamType.INT, min = 60.0, max = 3600.0, direction = Direction.DOWN_TIGHT, label = "Повторная проверка: доверенные", unit = "с"),
        ConfigSpec("monitor.trusted_packages", ParamType.STR_LIST, direction = Direction.TRUSTED, label = "Доверенные приложения", description = "Пакеты Android, которые не отправляются на классификацию"),
        ConfigSpec("overlay.lock_seconds", ParamType.INT, min = 3.0, max = 30.0, direction = Direction.UP_TIGHT, label = "Блокировка кнопок", unit = "с"),
        ConfigSpec("overlay.terminate_by_default", ParamType.BOOL, direction = Direction.BOOL_TRUE_TIGHT, label = "Закрывать приложение по умолчанию"),
        ConfigSpec("overlay.recheck_delay_seconds", ParamType.INT, min = 3.0, max = 60.0, direction = Direction.DOWN_TIGHT, label = "Повторная проверка", unit = "с"),
        ConfigSpec("fail_closed.grace_seconds", ParamType.INT, min = 60.0, max = 900.0, direction = Direction.DOWN_TIGHT, label = "Ожидание при недоступности API", unit = "с"),
        ConfigSpec("fail_closed.backoff_initial_seconds", ParamType.FLOAT, min = 1.0, max = 30.0, label = "Повтор запроса к API: начальная пауза", unit = "с"),
        ConfigSpec("fail_closed.backoff_max_seconds", ParamType.FLOAT, min = 5.0, max = 300.0, label = "Повтор запроса к API: максимальная пауза", unit = "с"),
        ConfigSpec("confirmation.max_attempts", ParamType.INT, min = 1.0, max = 10.0, label = "Попыток подтверждения"),
        ConfigSpec("confirmation.quote_min_chars", ParamType.INT, min = 20.0, max = 120.0, label = "Текст подтверждения: минимум символов"),
        ConfigSpec("confirmation.quote_max_chars", ParamType.INT, min = 60.0, max = 400.0, label = "Текст подтверждения: максимум символов"),
        ConfigSpec("cooldowns.hours", ParamType.INT, min = 0.0, max = 720.0, direction = Direction.COOLDOWN, label = "Охлаждение", unit = "ч", description = "Длительность паузы перед послаблением"),
        ConfigSpec("updates.repo", ParamType.STRING, editable = false, direction = Direction.FIXED, label = "Репозиторий обновлений"),
    )

    val byKey: Map<String, ConfigSpec> = ordered.associateBy { it.key }

    fun editableSpecs(): List<ConfigSpec> = ordered.filter { it.editable }
}

object ConfigAccess {

    fun get(cfg: StrictorConfig, key: String): JsonElement = when (key) {
        "api.base_url" -> JsonPrimitive(cfg.api.baseUrl)
        "api.model" -> JsonPrimitive(cfg.api.model)
        "api.timeout_seconds" -> JsonPrimitive(cfg.api.timeoutSeconds)
        "api.max_retries" -> JsonPrimitive(cfg.api.maxRetries)
        "api.classifier_max_tokens" -> JsonPrimitive(cfg.api.classifierMaxTokens)
        "api.chat_max_tokens" -> JsonPrimitive(cfg.api.chatMaxTokens)
        "api.guardian_max_tokens" -> JsonPrimitive(cfg.api.guardianMaxTokens)
        "api.chat_history_messages" -> JsonPrimitive(cfg.api.chatHistoryMessages)
        "vision.screenshot_max_width" -> JsonPrimitive(cfg.vision.screenshotMaxWidth)
        "vision.screenshot_jpeg_quality" -> JsonPrimitive(cfg.vision.screenshotJpegQuality)
        "monitor.poll_interval_seconds" -> JsonPrimitive(cfg.monitor.pollIntervalSeconds)
        "monitor.idle_threshold_seconds" -> JsonPrimitive(cfg.monitor.idleThresholdSeconds)
        "monitor.session_gap_seconds" -> JsonPrimitive(cfg.monitor.sessionGapSeconds)
        "monitor.cache_ttl_gaming_seconds" -> JsonPrimitive(cfg.monitor.cacheTtlGamingSeconds)
        "monitor.cache_ttl_entertainment_seconds" -> JsonPrimitive(cfg.monitor.cacheTtlEntertainmentSeconds)
        "monitor.cache_ttl_browser_seconds" -> JsonPrimitive(cfg.monitor.cacheTtlBrowserSeconds)
        "monitor.cache_ttl_work_seconds" -> JsonPrimitive(cfg.monitor.cacheTtlWorkSeconds)
        "monitor.cache_ttl_neutral_seconds" -> JsonPrimitive(cfg.monitor.cacheTtlNeutralSeconds)
        "monitor.cache_ttl_trusted_seconds" -> JsonPrimitive(cfg.monitor.cacheTtlTrustedSeconds)
        "monitor.trusted_packages" -> JsonArray(cfg.monitor.trustedPackages.map { JsonPrimitive(it) })
        "overlay.lock_seconds" -> JsonPrimitive(cfg.overlay.lockSeconds)
        "overlay.terminate_by_default" -> JsonPrimitive(cfg.overlay.terminateByDefault)
        "overlay.recheck_delay_seconds" -> JsonPrimitive(cfg.overlay.recheckDelaySeconds)
        "fail_closed.grace_seconds" -> JsonPrimitive(cfg.failClosed.graceSeconds)
        "fail_closed.backoff_initial_seconds" -> JsonPrimitive(cfg.failClosed.backoffInitialSeconds)
        "fail_closed.backoff_max_seconds" -> JsonPrimitive(cfg.failClosed.backoffMaxSeconds)
        "confirmation.max_attempts" -> JsonPrimitive(cfg.confirmation.maxAttempts)
        "confirmation.quote_min_chars" -> JsonPrimitive(cfg.confirmation.quoteMinChars)
        "confirmation.quote_max_chars" -> JsonPrimitive(cfg.confirmation.quoteMaxChars)
        "cooldowns.hours" -> JsonPrimitive(cfg.cooldowns.hours)
        "updates.repo" -> JsonPrimitive(cfg.updates.repo)
        else -> JsonNull
    }

    fun set(cfg: StrictorConfig, key: String, value: JsonElement): StrictorConfig = when (key) {
        "api.base_url" -> cfg.copy(api = cfg.api.copy(baseUrl = value.jsonStr(key)))
        "api.model" -> cfg.copy(api = cfg.api.copy(model = value.jsonStr(key)))
        "api.timeout_seconds" -> cfg.copy(api = cfg.api.copy(timeoutSeconds = value.jsonDouble(key)))
        "api.max_retries" -> cfg.copy(api = cfg.api.copy(maxRetries = value.jsonInt(key)))
        "api.classifier_max_tokens" -> cfg.copy(api = cfg.api.copy(classifierMaxTokens = value.jsonInt(key)))
        "api.chat_max_tokens" -> cfg.copy(api = cfg.api.copy(chatMaxTokens = value.jsonInt(key)))
        "api.guardian_max_tokens" -> cfg.copy(api = cfg.api.copy(guardianMaxTokens = value.jsonInt(key)))
        "api.chat_history_messages" -> cfg.copy(api = cfg.api.copy(chatHistoryMessages = value.jsonInt(key)))
        "vision.screenshot_max_width" -> cfg.copy(vision = cfg.vision.copy(screenshotMaxWidth = value.jsonInt(key)))
        "vision.screenshot_jpeg_quality" -> cfg.copy(vision = cfg.vision.copy(screenshotJpegQuality = value.jsonInt(key)))
        "monitor.poll_interval_seconds" -> cfg.copy(monitor = cfg.monitor.copy(pollIntervalSeconds = value.jsonDouble(key)))
        "monitor.idle_threshold_seconds" -> cfg.copy(monitor = cfg.monitor.copy(idleThresholdSeconds = value.jsonInt(key)))
        "monitor.session_gap_seconds" -> cfg.copy(monitor = cfg.monitor.copy(sessionGapSeconds = value.jsonInt(key)))
        "monitor.cache_ttl_gaming_seconds" -> cfg.copy(monitor = cfg.monitor.copy(cacheTtlGamingSeconds = value.jsonInt(key)))
        "monitor.cache_ttl_entertainment_seconds" -> cfg.copy(monitor = cfg.monitor.copy(cacheTtlEntertainmentSeconds = value.jsonInt(key)))
        "monitor.cache_ttl_browser_seconds" -> cfg.copy(monitor = cfg.monitor.copy(cacheTtlBrowserSeconds = value.jsonInt(key)))
        "monitor.cache_ttl_work_seconds" -> cfg.copy(monitor = cfg.monitor.copy(cacheTtlWorkSeconds = value.jsonInt(key)))
        "monitor.cache_ttl_neutral_seconds" -> cfg.copy(monitor = cfg.monitor.copy(cacheTtlNeutralSeconds = value.jsonInt(key)))
        "monitor.cache_ttl_trusted_seconds" -> cfg.copy(monitor = cfg.monitor.copy(cacheTtlTrustedSeconds = value.jsonInt(key)))
        "monitor.trusted_packages" -> cfg.copy(monitor = cfg.monitor.copy(trustedPackages = value.jsonStrList(key)))
        "overlay.lock_seconds" -> cfg.copy(overlay = cfg.overlay.copy(lockSeconds = value.jsonInt(key)))
        "overlay.terminate_by_default" -> cfg.copy(overlay = cfg.overlay.copy(terminateByDefault = value.jsonBool(key)))
        "overlay.recheck_delay_seconds" -> cfg.copy(overlay = cfg.overlay.copy(recheckDelaySeconds = value.jsonInt(key)))
        "fail_closed.grace_seconds" -> cfg.copy(failClosed = cfg.failClosed.copy(graceSeconds = value.jsonInt(key)))
        "fail_closed.backoff_initial_seconds" -> cfg.copy(failClosed = cfg.failClosed.copy(backoffInitialSeconds = value.jsonDouble(key)))
        "fail_closed.backoff_max_seconds" -> cfg.copy(failClosed = cfg.failClosed.copy(backoffMaxSeconds = value.jsonDouble(key)))
        "confirmation.max_attempts" -> cfg.copy(confirmation = cfg.confirmation.copy(maxAttempts = value.jsonInt(key)))
        "confirmation.quote_min_chars" -> cfg.copy(confirmation = cfg.confirmation.copy(quoteMinChars = value.jsonInt(key)))
        "confirmation.quote_max_chars" -> cfg.copy(confirmation = cfg.confirmation.copy(quoteMaxChars = value.jsonInt(key)))
        "cooldowns.hours" -> cfg.copy(cooldowns = cfg.cooldowns.copy(hours = value.jsonInt(key)))
        "updates.repo" -> cfg.copy(updates = cfg.updates.copy(repo = value.jsonStr(key)))
        else -> throw ConfigValidationException(listOf(Issue("unknown_config_key", jsonObjectOf("key" to JsonPrimitive(key)))))
    }

    /** Validate and normalize a raw JSON value for a known config key. */
    fun normalize(key: String, raw: JsonElement?): JsonElement {
        val spec = ConfigSchema.byKey[key]
            ?: throw ConfigValidationException(listOf(Issue("unknown_config_key", jsonObjectOf("key" to JsonPrimitive(key)))))
        fun fail(code: String, vararg extra: Pair<String, JsonElement?>): Nothing {
            val params = mutableMapOf<String, JsonElement>("key" to JsonPrimitive(key))
            extra.forEach { (k, v) -> if (v != null) params[k] = v }
            throw ConfigValidationException(listOf(Issue(code, JsonObject(params))))
        }
        return when (spec.type) {
            ParamType.INT -> {
                val v = (raw as? JsonPrimitive)?.takeIf { !it.isString }?.content?.toIntOrNull()
                    ?: fail("expected_int", "key" to JsonPrimitive(key))
                val min = spec.min?.toInt() ?: Int.MIN_VALUE
                val max = spec.max?.toInt() ?: Int.MAX_VALUE
                if (v !in min..max) fail("int_range", "value" to JsonPrimitive(v), "min" to JsonPrimitive(min), "max" to JsonPrimitive(max))
                JsonPrimitive(v)
            }
            ParamType.FLOAT -> {
                val p = raw as? JsonPrimitive
                val v = if (p != null && !p.isString) p.content.toDoubleOrNull() else null
                val d = v ?: fail("expected_number", "key" to JsonPrimitive(key))
                val min = spec.min ?: -Double.MAX_VALUE
                val max = spec.max ?: Double.MAX_VALUE
                if (d < min || d > max) fail("number_range", "value" to JsonPrimitive(d), "min" to JsonPrimitive(min), "max" to JsonPrimitive(max))
                JsonPrimitive(d)
            }
            ParamType.BOOL -> {
                val p = raw as? JsonPrimitive
                val b = if (p != null && p.isString && (p.content == "true" || p.content == "false")) p.content.toBoolean()
                else if (p != null && !p.isString) p.content.toBooleanStrictOrNull() else null
                JsonPrimitive(b ?: fail("expected_bool", "key" to JsonPrimitive(key)))
            }
            ParamType.STRING -> {
                val s = (raw as? JsonPrimitive)?.takeIf { it.isString }?.content?.trim()
                    ?: fail("expected_str", "key" to JsonPrimitive(key))
                if (s.isEmpty()) fail("empty_string", "key" to JsonPrimitive(key))
                if (key == "updates.repo" && !Regex("[\\w.-]+/[\\w.-]+").matches(s)) fail("repo_format", "key" to JsonPrimitive(key))
                if (key == "api.base_url" && !Regex("^https?://").containsMatchIn(s)) fail("url_format", "key" to JsonPrimitive(key))
                JsonPrimitive(s)
            }
            ParamType.STR_LIST -> {
                val arr = raw as? JsonArray ?: fail("expected_str_list", "key" to JsonPrimitive(key))
                val out = LinkedHashSet<String>()
                for (item in arr) {
                    val s = (item as? JsonPrimitive)?.takeIf { it.isString }?.content?.trim()?.lowercase(Locale.ROOT)
                        ?: fail("expected_str_list", "key" to JsonPrimitive(key))
                    if (s.isNotEmpty()) out.add(s)
                }
                if (out.size > 500) fail("too_many_items", "key" to JsonPrimitive(key), "max" to JsonPrimitive(500))
                val values = if (key == "monitor.trusted_packages") out.sorted() else out.toList()
                JsonArray(values.map { JsonPrimitive(it) })
            }
        }
    }

    /** Cross-field validation; returns issues (empty when valid). */
    fun crossValidate(cfg: StrictorConfig): List<Issue> {
        val issues = mutableListOf<Issue>()
        if (cfg.api.model != "deepseek-flash") issues.add(Issue("model_unsupported"))
        if (cfg.confirmation.quoteMinChars >= cfg.confirmation.quoteMaxChars) issues.add(Issue("quote_bounds"))
        if (cfg.failClosed.backoffInitialSeconds > cfg.failClosed.backoffMaxSeconds) issues.add(Issue("backoff_bounds"))
        return issues
    }

    fun formatValue(key: String, value: JsonElement): String {
        val spec = ConfigSchema.byKey[key]
        return when (spec?.type) {
            ParamType.BOOL -> if ((value as? JsonPrimitive)?.content?.toBoolean() == true) "true" else "false"
            ParamType.FLOAT -> {
                val d = (value as? JsonPrimitive)?.content?.toDoubleOrNull() ?: 0.0
                if (d == d.toLong().toDouble()) d.toLong().toString() else d.toString().trimEnd('0').trimEnd('.')
            }
            ParamType.STR_LIST -> {
                val list = (value as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.content } ?: emptyList()
                list.take(8).joinToString(", ") + (if (list.size > 8) " …" else "") + " (${list.size})"
            }
            else -> (value as? JsonPrimitive)?.content ?: ""
        }
    }

    fun displayValue(key: String, cfg: StrictorConfig): String {
        val spec = ConfigSchema.byKey[key] ?: return ""
        val value = formatValue(key, get(cfg, key))
        return if (spec.unit.isNotEmpty()) "$value ${spec.unit}" else value
    }

    /** Catalog of editable keys embedded into the AI system prompt. */
    fun catalogText(): String {
        val groups = LinkedHashMap<String, MutableList<String>>()
        for (spec in ConfigSchema.editableSpecs()) {
            val section = spec.key.substringBefore(".")
            val typeText = when (spec.type) {
                ParamType.INT, ParamType.FLOAT -> "${trimNum(spec.min)}–${trimNum(spec.max)}"
                ParamType.BOOL -> "true/false"
                ParamType.STR_LIST -> "список строк (пакеты Android)"
                ParamType.STRING -> "строка"
            }
            val note = when (spec.direction) {
                Direction.DOWN_TIGHT -> "меньше — строже, больше — слабее"
                Direction.UP_TIGHT -> "больше — строже, меньше — слабее"
                Direction.BOOL_TRUE_TIGHT -> "true строже, false слабее"
                Direction.TRUSTED -> "добавление пакета — послабление, удаление — ужесточение"
                Direction.COOLDOWN -> "больше — строже; меньше — послабление, пауза по старому значению"
                else -> "нейтрально"
            }
            groups.getOrPut(section) { mutableListOf() }.add("  ${spec.key} ($typeText; $note)")
        }
        return groups.entries.joinToString("\n") { (sec, lines) -> "[$sec]\n" + lines.joinToString("\n") }
    }

    fun currentValuesText(cfg: StrictorConfig): String {
        val groups = LinkedHashMap<String, MutableList<String>>()
        for (spec in ConfigSchema.editableSpecs()) {
            val section = spec.key.substringBefore(".")
            groups.getOrPut(section) { mutableListOf() }.add("${spec.key.substringAfter(".")}=${formatValue(spec.key, get(cfg, spec.key))}")
        }
        return groups.entries.joinToString("\n") { (sec, items) -> "[$sec] " + items.joinToString("; ") }
    }

    private fun trimNum(v: Double?): String {
        if (v == null) return "?"
        return if (v == v.toLong().toDouble()) v.toLong().toString() else v.toString()
    }
}

private fun JsonElement.jsonStr(key: String): String = (this as? JsonPrimitive)?.content ?: throw ConfigValidationException(listOf(Issue("expected_str", jsonObjectOf("key" to JsonPrimitive(key)))))
private fun JsonElement.jsonInt(key: String): Int = (this as? JsonPrimitive)?.content?.toIntOrNull() ?: throw ConfigValidationException(listOf(Issue("expected_int", jsonObjectOf("key" to JsonPrimitive(key)))))
private fun JsonElement.jsonDouble(key: String): Double = (this as? JsonPrimitive)?.content?.toDoubleOrNull() ?: throw ConfigValidationException(listOf(Issue("expected_number", jsonObjectOf("key" to JsonPrimitive(key)))))
private fun JsonElement.jsonBool(key: String): Boolean = (this as? JsonPrimitive)?.content?.toBooleanStrictOrNull() ?: throw ConfigValidationException(listOf(Issue("expected_bool", jsonObjectOf("key" to JsonPrimitive(key)))))
private fun JsonElement.jsonStrList(key: String): List<String> = (this as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.content } ?: throw ConfigValidationException(listOf(Issue("expected_str_list", jsonObjectOf("key" to JsonPrimitive(key)))))
