package com.strictor.mobile.core

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.builtins.MapSerializer
import kotlinx.serialization.builtins.nullable
import kotlinx.serialization.builtins.serializer
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/** Global JSON codec: tolerant to unknown keys, snappy, nulls omitted unless explicit. */
val AppJson: Json = Json {
    ignoreUnknownKeys = true
    encodeDefaults = true
    explicitNulls = false
    isLenient = true
}

@Serializable
data class CategoryDef(
    val id: String,
    val name: String,
    val kind: String = "allowed", // leisure | allowed
)

object Categories {
    const val KIND_LEISURE = "leisure"
    const val KIND_ALLOWED = "allowed"
    const val FIXED_ID = "neutral"
    const val MAX_CATEGORIES = 30
    const val MAX_NAME_LENGTH = 40
    val OLD_NEUTRAL_NAMES: Set<String> = setOf("Нейтральное", "Нейтральная")
    val KINDS: List<String> = listOf(KIND_LEISURE, KIND_ALLOWED)
    private val ID_RE = Regex("^[a-z][a-z0-9_]{0,31}$")

    fun defaultCategories(): List<CategoryDef> = listOf(
        CategoryDef("gaming", "Игры", KIND_LEISURE),
        CategoryDef("entertainment", "Развлечения", KIND_LEISURE),
        CategoryDef("music", "Музыка", KIND_LEISURE),
        CategoryDef("education", "Образование", KIND_ALLOWED),
        CategoryDef("work", "Работа", KIND_ALLOWED),
        CategoryDef("communication", "Общение", KIND_ALLOWED),
        CategoryDef("neutral", "Вне категорий", KIND_ALLOWED),
    )

    /** Shipped default ids before communication was added; untouched policies with this list are upgraded once. */
    val LEGACY_DEFAULT_IDS: List<String> = listOf("gaming", "entertainment", "music", "education", "work", "neutral")

    val ALL: List<String> get() = defaultCategories().map { it.id }
    val LEISURE: List<String> = listOf("gaming", "entertainment", "music")
    val ALLOWANCE: List<String> = LEISURE
    val DENY: List<String> = LEISURE + "any_leisure"

    fun label(category: String): String = when (category) {
        "work" -> "Работа"
        "education" -> "Образование"
        "gaming" -> "Игры"
        "entertainment" -> "Развлечения"
        "music" -> "Музыка"
        "communication" -> "Общение"
        "neutral" -> "Вне категорий"
        "offline" -> "Офлайн"
        else -> category
    }

    fun label(policy: Policy, category: String): String =
        policy.categories.firstOrNull { it.id == category }?.name?.takeIf { it.isNotBlank() } ?: label(category)

    fun byId(policy: Policy, category: String): CategoryDef? = policy.categories.firstOrNull { it.id == category }

    fun isLeisure(policy: Policy, category: String): Boolean = byId(policy, category)?.kind == KIND_LEISURE

    fun leisure(policy: Policy): List<CategoryDef> = policy.categories.filter { it.kind == KIND_LEISURE }

    fun resolve(policy: Policy, raw: String?): CategoryDef? {
        val needle = raw?.trim().orEmpty()
        if (needle.isEmpty()) return null
        policy.categories.firstOrNull { it.id == needle }?.let { return it }
        val low = needle.lowercase()
        return policy.categories.firstOrNull { it.name.trim().lowercase() == low }
    }

    fun nextCustomId(categories: List<CategoryDef>): String {
        val used = categories.map { it.id }.toSet()
        var n = 1
        while ("custom_$n" in used) n++
        return "custom_$n"
    }

    fun isFixed(category: CategoryDef?): Boolean = category?.id == FIXED_ID

    fun validId(id: String): Boolean = ID_RE.matches(id)
}

@Serializable(with = AllowancesSerializer::class)
data class Allowances(
    val gaming: Allowance? = null,
    val entertainment: Allowance? = null,
    val music: Allowance? = null,
    val extra: Map<String, Allowance?> = emptyMap(),
) {
    fun get(category: String): Allowance? = when (category) {
        "gaming" -> gaming
        "entertainment" -> entertainment
        "music" -> music
        else -> extra[category]
    }

    fun with(category: String, value: Allowance?): Allowances = when (category) {
        "gaming" -> copy(gaming = value)
        "entertainment" -> copy(entertainment = value)
        "music" -> copy(music = value)
        else -> copy(extra = extra + (category to value))
    }

    fun without(category: String): Allowances = when (category) {
        "gaming" -> copy(gaming = null)
        "entertainment" -> copy(entertainment = null)
        "music" -> copy(music = null)
        else -> copy(extra = extra - category)
    }

    fun all(): Map<String, Allowance?> {
        val out = LinkedHashMap<String, Allowance?>()
        out["gaming"] = gaming
        out["entertainment"] = entertainment
        out["music"] = music
        out.putAll(extra)
        return out
    }

    companion object {
        fun fromMap(map: Map<String, Allowance?>): Allowances = Allowances(
            gaming = map["gaming"],
            entertainment = map["entertainment"],
            music = map["music"],
            extra = map.filterKeys { it !in setOf("gaming", "entertainment", "music") },
        )
    }
}

object AllowancesSerializer : kotlinx.serialization.KSerializer<Allowances> {
    private val delegate = MapSerializer(String.serializer(), Allowance.serializer().nullable)
    override val descriptor: kotlinx.serialization.descriptors.SerialDescriptor = delegate.descriptor
    override fun serialize(encoder: kotlinx.serialization.encoding.Encoder, value: Allowances) {
        delegate.serialize(encoder, value.all())
    }
    override fun deserialize(decoder: kotlinx.serialization.encoding.Decoder): Allowances =
        Allowances.fromMap(delegate.deserialize(decoder))
}

/**
 * Upgrades a legacy signed policy (no editable category list) to the current
 * defaults: adds the shipped categories and allowance slots for every
 * controlled category. Untouched policies with the previous six-category
 * default list receive "communication" once. Current/custom policies are
 * returned unchanged.
 */
fun migrateLegacyPolicyJson(element: JsonElement): JsonElement {
    val root = element as? JsonObject ?: return element
    var changed = false
    val catsSerializer = ListSerializer(CategoryDef.serializer())
    var cats: List<CategoryDef> = try {
        val raw = root["categories"]
        if (raw is JsonArray && raw.isNotEmpty()) AppJson.decodeFromJsonElement(catsSerializer, raw) else Categories.defaultCategories()
    } catch (_: Exception) {
        return element
    }
    if (root["categories"] !is JsonArray || (root["categories"] as JsonArray).isEmpty()) changed = true
    if (cats.map { it.id } == Categories.LEGACY_DEFAULT_IDS) {
        val communication = Categories.defaultCategories().first { it.id == "communication" }
        val neutralIdx = cats.indexOfFirst { it.id == Categories.FIXED_ID }
        cats = cats.toMutableList().also { it.add(neutralIdx, communication) }
        changed = true
    }
    if (cats.none { it.id == Categories.FIXED_ID }) {
        cats = cats + Categories.defaultCategories().first { it.id == Categories.FIXED_ID }
        changed = true
    }
    val renamedNeutral = cats.map {
        if (it.id == Categories.FIXED_ID && it.name.trim() in Categories.OLD_NEUTRAL_NAMES) it.copy(name = "Вне категорий") else it
    }
    if (renamedNeutral != cats) {
        cats = renamedNeutral
        changed = true
    }
    val leisureIds = cats.filter { it.kind == Categories.KIND_LEISURE }.map { it.id }.toSet()
    val oldAl = root["allowances"] as? JsonObject ?: JsonObject(emptyMap())
    val newAl = LinkedHashMap<String, JsonElement>()
    for ((k, v) in oldAl) {
        if (k in leisureIds) newAl[k] = v else changed = true
    }
    for (id in leisureIds) {
        if (id !in newAl) {
            newAl[id] = JsonNull
            changed = true
        }
    }
    if (root["allowances"] !is JsonObject) changed = true
    if (!changed) return element
    val updated = root.toMutableMap()
    updated["categories"] = AppJson.encodeToJsonElement(catsSerializer, cats)
    updated["allowances"] = JsonObject(newAl)
    return JsonObject(updated)
}

const val PHYSICAL_DAILY_MAX = 1440
const val PHYSICAL_WEEKLY_MAX = 10080
const val PHYSICAL_SESSION_MAX = 1440
const val LEISURE_BORDERLINE_CONFIDENCE = 0.75

val WEEKDAY_SHORT = listOf("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")

@Serializable
data class WindowInterval(val start: String, val end: String)

@Serializable
data class ScheduleInterval(val days: List<Int>, val start: String, val end: String)

@Serializable
data class Allowance(
    @SerialName("daily_minutes") val dailyMinutes: Int,
    @SerialName("weekly_minutes") val weeklyMinutes: Int? = null,
    @SerialName("session_minutes") val sessionMinutes: Int? = null,
    @SerialName("max_days_per_week") val maxDaysPerWeek: Int? = null,
    @SerialName("rest_days_between") val restDaysBetween: Int? = null,
    @SerialName("allowed_days") val allowedDays: List<Int>? = null,
    val window: WindowInterval? = null,
    val note: String = "",
    @SerialName("created_at") val createdAt: String = "",
    @SerialName("updated_at") val updatedAt: String = "",
)

@Serializable
data class DenyRule(
    val id: String,
    val category: String,
    val days: List<Int>? = null,
    val window: WindowInterval? = null,
    @SerialName("content_hint") val contentHint: String = "",
    val text: String,
    @SerialName("created_at") val createdAt: String = "",
)

@Serializable
data class HistoryEntry(
    val ts: String = "",
    @SerialName("ts_unix") val tsUnix: Double = 0.0,
    val kind: String = "",
    val summary: String = "",
    val ops: List<JsonObject> = emptyList(),
    val source: String = "",
)

@Serializable
data class Policy(
    val version: Int = 1,
    @SerialName("updated_at") val updatedAt: String = "",
    @SerialName("protected_hours") val protectedHours: List<ScheduleInterval> = defaultProtectedHours(),
    val categories: List<CategoryDef> = Categories.defaultCategories(),
    val allowances: Allowances = Allowances(),
    @SerialName("deny_rules") val denyRules: List<DenyRule> = emptyList(),
    val history: List<HistoryEntry> = emptyList(),
)

@Serializable
data class RuntimeState(
    val mode: String = "demo",
    val enabled: Boolean = true,
    @SerialName("created_at") val createdAt: String = "",
)

@Serializable
data class Effect(
    val index: Int = 0,
    val op: String = "",
    val kind: String = "noop",
    val code: String = "",
    val params: JsonObject = JsonObject(emptyMap()),
    @SerialName("cooldown_hours") val cooldownHours: Double = 0.0,
)

@Serializable
data class Issue(
    val code: String,
    val params: JsonObject = JsonObject(emptyMap()),
)

@Serializable
data class PendingChange(
    val id: String = "",
    @SerialName("created_at") val createdAt: String = "",
    @SerialName("created_ts") val createdTs: Double = 0.0,
    @SerialName("not_before_ts") val notBeforeTs: Double = 0.0,
    @SerialName("not_before") val notBefore: String = "",
    @SerialName("cooldown_hours") val cooldownHours: Double = 0.0,
    val ops: List<JsonObject> = emptyList(),
    val summary: String = "",
    val effects: List<Effect> = emptyList(),
    @SerialName("user_request") val userRequest: String = "",
    val source: String = "chat",
    @SerialName("guardian_note") val guardianNote: String = "",
)

@Serializable
data class StrictorConfig(
    val api: ApiConfig = ApiConfig(),
    val vision: VisionConfig = VisionConfig(),
    val monitor: MonitorConfig = MonitorConfig(),
    val overlay: OverlayConfig = OverlayConfig(),
    @SerialName("fail_closed") val failClosed: FailClosedConfig = FailClosedConfig(),
    val confirmation: ConfirmationConfig = ConfirmationConfig(),
    val cooldowns: CooldownsConfig = CooldownsConfig(),
    val updates: UpdatesConfig = UpdatesConfig(),
)

@Serializable
data class ApiConfig(
    @SerialName("base_url") val baseUrl: String = "https://api.deepseek.com",
    val model: String = "deepseek-flash",
    @SerialName("timeout_seconds") val timeoutSeconds: Double = 45.0,
    @SerialName("max_retries") val maxRetries: Int = 1,
    @SerialName("classifier_max_tokens") val classifierMaxTokens: Int = 180,
    @SerialName("chat_max_tokens") val chatMaxTokens: Int = 1000,
    @SerialName("guardian_max_tokens") val guardianMaxTokens: Int = 180,
    @SerialName("chat_history_messages") val chatHistoryMessages: Int = 8,
)

@Serializable
data class VisionConfig(
    @SerialName("screenshot_max_width") val screenshotMaxWidth: Int = 960,
    @SerialName("screenshot_jpeg_quality") val screenshotJpegQuality: Int = 70,
)

@Serializable
data class MonitorConfig(
    @SerialName("poll_interval_seconds") val pollIntervalSeconds: Double = 0.7,
    @SerialName("idle_threshold_seconds") val idleThresholdSeconds: Int = 90,
    @SerialName("session_gap_seconds") val sessionGapSeconds: Int = 300,
    @SerialName("cache_ttl_gaming_seconds") val cacheTtlGamingSeconds: Int = 1800,
    @SerialName("cache_ttl_entertainment_seconds") val cacheTtlEntertainmentSeconds: Int = 600,
    @SerialName("cache_ttl_browser_seconds") val cacheTtlBrowserSeconds: Int = 75,
    @SerialName("cache_ttl_work_seconds") val cacheTtlWorkSeconds: Int = 300,
    @SerialName("cache_ttl_neutral_seconds") val cacheTtlNeutralSeconds: Int = 240,
    @SerialName("cache_ttl_trusted_seconds") val cacheTtlTrustedSeconds: Int = 600,
    @SerialName("trusted_packages") val trustedPackages: List<String> = DEFAULT_TRUSTED_PACKAGES,
)

@Serializable
data class OverlayConfig(
    @SerialName("lock_seconds") val lockSeconds: Int = 5,
    @SerialName("terminate_by_default") val terminateByDefault: Boolean = true,
    @SerialName("recheck_delay_seconds") val recheckDelaySeconds: Int = 10,
)

@Serializable
data class FailClosedConfig(
    @SerialName("grace_seconds") val graceSeconds: Int = 300,
    @SerialName("backoff_initial_seconds") val backoffInitialSeconds: Double = 5.0,
    @SerialName("backoff_max_seconds") val backoffMaxSeconds: Double = 60.0,
)

@Serializable
data class ConfirmationConfig(
    @SerialName("max_attempts") val maxAttempts: Int = 5,
    @SerialName("quote_min_chars") val quoteMinChars: Int = 30,
    @SerialName("quote_max_chars") val quoteMaxChars: Int = 180,
)

@Serializable
data class CooldownsConfig(
    /** Single cooldown duration (hours) for every kind of relaxation. */
    val hours: Int = 24,
)

@Serializable
data class UpdatesConfig(val repo: String = "your-github-username/strictor")

@Serializable
data class AppState(
    val config: StrictorConfig = StrictorConfig(),
    val policy: Policy = Policy(),
    val runtime: RuntimeState = RuntimeState(),
    val pending: PendingChange? = null,
) {
    val isStrict: Boolean get() = runtime.mode == "strict"
    val isEnabled: Boolean get() = runtime.enabled
}

/** One active media playback reported by Android MediaSession (or the PiP fallback). */
data class MediaPlaybackInfo(
    val packageName: String = "",
    val appLabel: String = "",
    val title: String = "",
    val artist: String = "",
    val album: String = "",
    val mimeType: String = "",
) {
    val displayName: String get() = appLabel.ifBlank { packageName }
    val displayTitle: String
        get() = listOf(title.trim(), artist.trim()).filter { it.isNotEmpty() }.joinToString(" — ")
            .ifBlank { displayName }
}

@Serializable
data class Verdict(
    val activity: String = "",
    val category: String = "neutral",
    val confidence: Double = 1.0,
    val reason: String = "",
    @SerialName("deny_rule_id") val denyRuleId: String? = null,
    val source: String = "api",
    val ts: Double = 0.0,
)

@Serializable
data class Decision(
    val allow: Boolean,
    @SerialName("reason_code") val reasonCode: String,
    val category: String,
    val params: JsonObject = JsonObject(emptyMap()),
    @SerialName("remaining_seconds") val remainingSeconds: Double? = null,
    @SerialName("limit_seconds") val limitSeconds: Double? = null,
    @SerialName("used_seconds") val usedSeconds: Double? = null,
    @SerialName("rule_id") val ruleId: String? = null,
)

data class ChangePlan(
    val valid: Boolean,
    val issues: List<Issue> = emptyList(),
    val effects: List<Effect> = emptyList(),
    val cleanedOps: List<JsonObject> = emptyList(),
    val newConfig: StrictorConfig? = null,
    val newPolicy: Policy? = null,
    val newRuntime: RuntimeState? = null,
    val requiresCooling: Boolean = false,
    val cooldownHours: Double = 0.0,
) {
    val hasChanges: Boolean get() = effects.any { it.kind != "noop" }
    val hasRelaxation: Boolean get() = effects.any { it.kind == "relax" }
    fun kinds(): List<String> = effects.map { it.kind }.distinct().sorted()
}

@Serializable
data class CacheEntry(
    val key: List<String>,
    val verdict: Verdict,
    @SerialName("expires_at") val expiresAt: Double,
    val ttl: Double,
    /** Lightweight fingerprint of the visible page texts; lets SPA content changes invalidate the entry. */
    val sig: String = "",
)

@Serializable
data class MonitorSnapshot(
    val state: String = "off",
    val detailCode: String? = null,
    val process: String = "",
    val title: String = "",
    val activity: String = "",
    val category: String = "",
    val confidence: Double = 0.0,
    val verdictReason: String = "",
    val source: String = "",
    val decision: String = "",
    val reasonCode: String = "",
    val reasonParams: JsonObject = JsonObject(emptyMap()),
    val remainingSeconds: Double? = null,
    val updatedTs: Double = 0.0,
    val lastNonTerminal: MonitorSnapshot? = null,
    val apiOk: Boolean = true,
    val apiError: String? = null,
    val recheckSeconds: Int? = null,
)

@Serializable
data class Quote(val text: String, val author: String)

@Serializable
data class KeyCheckResult(
    val ok: Boolean = false,
    val available: Boolean = false,
    val balance: String = "—",
    val currency: String = "",
    val error: String? = null,
)

class FieldError(val code: String, val params: Map<String, String> = emptyMap()) : Exception(code)

fun defaultProtectedHours(): List<ScheduleInterval> = listOf(ScheduleInterval(listOf(0, 1, 2, 3, 4), "09:00", "18:00"))

fun nowIso(ts: Double = Instant.now().toEpochMilli() / 1000.0): String =
    DateTimeFormatter.ISO_OFFSET_DATE_TIME.format(Instant.ofEpochMilli((ts * 1000).toLong()).atZone(ZoneId.systemDefault())).substringBefore("[")

/** Strictor's own Android package. */
const val STRICTOR_PACKAGE: String = "com.strictor.mobile"

/**
 * Home-screen launcher packages. The launcher (e.g. Pixel Launcher) is an ignored
 * foreground window: it is never classified, never replaces the last check result
 * and is not listed among trusted system packages.
 */
val LAUNCHER_PACKAGES: Set<String> = setOf(
    "com.android.launcher",
    "com.android.launcher2",
    "com.android.launcher3",
    "com.google.android.apps.nexuslauncher",
    "com.sec.android.app.launcher",
    "com.huawei.android.launcher",
    "com.honor.launcher",
    "com.miui.home",
    "com.oppo.launcher",
    "com.coloros.launcher",
    "com.vivo.launcher",
    "com.oneplus.launcher",
    "com.transsion.hilauncher",
    "com.zui.launcher",
)

fun isLauncherPackage(packageName: String): Boolean =
    packageName.trim().lowercase() in LAUNCHER_PACKAGES

/** Packages that are ignored by the monitor and therefore never shown in the trusted list. */
fun isIgnoredTrustedPackage(packageName: String): Boolean {
    val pkg = packageName.trim().lowercase()
    return pkg == STRICTOR_PACKAGE || pkg in LAUNCHER_PACKAGES
}

/** Default package names that belong to Android system UI and must never be classified. */
val DEFAULT_TRUSTED_PACKAGES: List<String> = listOf(
    "android",
    "com.android.calendar",
    "com.android.camera2",
    "com.android.contacts",
    "com.android.deskclock",
    "com.android.dialer",
    "com.android.documentsui",
    "com.android.inputmethod.latin",
    "com.android.intentresolver",
    "com.android.mms",
    "com.android.packageinstaller",
    "com.android.permissioncontroller",
    "com.android.phone",
    "com.android.providers.downloads.ui",
    "com.android.server.telecom",
    "com.android.settings",
    "com.android.settings.intelligence",
    "com.android.systemui",
    "com.google.android.apps.messaging",
    "com.google.android.calendar",
    "com.google.android.contacts",
    "com.google.android.deskclock",
    "com.google.android.dialer",
    "com.google.android.documentsui",
    "com.google.android.gms",
    "com.google.android.GoogleCamera",
    "com.google.android.inputmethod.latin",
    "com.google.android.intentresolver",
    "com.google.android.packageinstaller",
    "com.google.android.permissioncontroller",
)
