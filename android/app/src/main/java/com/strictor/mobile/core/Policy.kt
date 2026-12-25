package com.strictor.mobile.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.encodeToJsonElement
import kotlinx.serialization.json.jsonObject
import java.time.LocalDate
import java.time.temporal.ChronoUnit
import java.util.UUID

class PolicyException(val code: String, val params: JsonObject = JsonObject(emptyMap())) : Exception(code)

interface UsageQuery {
    fun secondsBetween(categories: List<String>, startTs: Double, endTs: Double): Double
    fun datesWithCategory(category: String, startTs: Double, endTs: Double): Set<LocalDate>
    fun lastDateBefore(category: String, day: LocalDate): LocalDate?
}

private class OpAbort(val code: String, val params: JsonObject = JsonObject(emptyMap())) : Exception(code)

private fun abort(code: String, vararg params: Pair<String, JsonElement?>): Nothing = throw OpAbort(code, jsonObjectOf(*params))

private fun JsonObject.strictInt(key: String): Int? {
    val p = this[key] as? JsonPrimitive ?: return null
    if (p is JsonNull || p.isString) return null
    return p.content.toIntOrNull()
}

private fun dayErrorParams(exc: FieldError): JsonObject = jsonObjectOf(
    "reason" to jsonObjectOf(
        "code" to JsonPrimitive(exc.code),
        "params" to JsonObject(exc.params.mapValues { (_, v) -> JsonPrimitive(v) }),
    )
)

data class QuotaCategory(
    val allowance: Allowance?,
    val dailyUsedSec: Double,
    val dailyLimitSec: Double,
    val weeklyUsedSec: Double,
    val weeklyLimitSec: Double?,
    val sessionLimitSec: Double?,
    val daysUsed7d: Int,
    val lastDate: LocalDate?,
    val sessionElapsedSec: Double,
)

data class QuotaSnapshot(
    val categories: Map<String, QuotaCategory>,
    val protectedNow: Boolean,
    val sessionCategory: String?,
)

object PolicyEngine {

    fun allowanceMask(a: Allowance): BooleanArray {
        val allowed = a.allowedDays?.toSet() ?: (0..6).toSet()
        val mask = BooleanArray(7 * 1440)
        for (d in 0..6) {
            if (d !in allowed) continue
            for (m in 0..1439) {
                if (TimeUtil.minuteInWindow(m, a.window)) mask[d * 1440 + m] = true
            }
        }
        return mask
    }

    fun classifyAllowanceDiff(old: Allowance, new: Allowance): Triple<String, List<String>, List<String>> {
        val stricter = mutableListOf<String>()
        val looser = mutableListOf<String>()
        fun cmpNum(code: String, ov: Int, nv: Int, stricterIsLower: Boolean = true) {
            if (ov == nv) return
            if (stricterIsLower) {
                if (nv > ov) looser.add(code) else stricter.add(code)
            } else {
                if (nv < ov) looser.add(code) else stricter.add(code)
            }
        }
        cmpNum("daily_limit", old.dailyMinutes, new.dailyMinutes)
        cmpNum("rest_days", old.restDaysBetween ?: 0, new.restDaysBetween ?: 0, stricterIsLower = false)
        cmpNum("max_days", old.maxDaysPerWeek ?: 7, new.maxDaysPerWeek ?: 7)
        for ((code, pair) in listOf("weekly_limit" to (old.weeklyMinutes to new.weeklyMinutes), "session_limit" to (old.sessionMinutes to new.sessionMinutes))) {
            val (ov, nv) = pair
            if (ov == null && nv == null) continue
            if (ov == null && nv != null) stricter.add(code)
            else if (ov != null && nv == null) looser.add(code)
            else if (nv != ov) {
                if (nv!! > ov!!) looser.add(code) else stricter.add(code)
            }
        }
        val om = allowanceMask(old)
        val nm = allowanceMask(new)
        if (!nm.contentEquals(om)) {
            if (TimeUtil.maskSubset(nm, om)) stricter.add("available_time")
            else if (TimeUtil.maskSubset(om, nm)) looser.add("available_time")
            else looser.add("available_time_mixed")
        }
        return when {
            looser.isNotEmpty() -> Triple("relax", stricter, looser)
            stricter.isNotEmpty() -> Triple("tighten", stricter, looser)
            else -> Triple("noop", stricter, looser)
        }
    }

    private data class ConfigEffect(val kind: String, val cooldown: Double, val code: String, val params: JsonObject)

    private fun classifyConfigEffect(workConfig: StrictorConfig, key: String, old: JsonElement, new: JsonElement): ConfigEffect {
        val spec = ConfigSchema.byKey[key]!!
        val cfgRelax = workConfig.cooldowns.hours.toDouble()
        val params = jsonObjectOf("key" to JsonPrimitive(key), "old" to old, "new" to new)
        if (old == new) return ConfigEffect("noop", 0.0, "config_unchanged", params)
        val oldD = old.asDoubleOrNull() ?: 0.0
        val newD = new.asDoubleOrNull() ?: 0.0
        return when (spec.direction) {
            Direction.COOLDOWN -> {
                if (newD > oldD) ConfigEffect("tighten", 0.0, "config_tightened", params)
                else ConfigEffect("relax", oldD, "config_relaxed_cooldown", jsonObjectOf("key" to JsonPrimitive(key), "old" to old, "new" to new, "old_cooldown_hours" to JsonPrimitive(oldD)))
            }
            Direction.UP_TIGHT -> if (newD > oldD) ConfigEffect("tighten", 0.0, "config_tightened", params) else ConfigEffect("relax", cfgRelax, "config_relaxed", params)
            Direction.DOWN_TIGHT -> if (newD < oldD) ConfigEffect("tighten", 0.0, "config_tightened", params) else ConfigEffect("relax", cfgRelax, "config_relaxed", params)
            Direction.BOOL_TRUE_TIGHT -> if (new.asBoolOrNull() == true) ConfigEffect("tighten", 0.0, "config_tightened", params) else ConfigEffect("relax", cfgRelax, "config_relaxed", params)
            Direction.TRUSTED -> {
                val oldSet = (old as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.content }?.toSet() ?: emptySet()
                val newSet = (new as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.content }?.toSet() ?: emptySet()
                val added = (newSet - oldSet).sorted()
                val removed = (oldSet - newSet).sorted()
                val p = jsonObjectOf(
                    "key" to JsonPrimitive(key), "old" to old, "new" to new,
                    "added" to JsonArray(added.map { JsonPrimitive(it) }),
                    "removed" to JsonArray(removed.map { JsonPrimitive(it) }),
                )
                when {
                    added.isNotEmpty() -> ConfigEffect("relax", cfgRelax, "config_relaxed", p)
                    removed.isNotEmpty() -> ConfigEffect("tighten", 0.0, "config_tightened", p)
                    else -> ConfigEffect("noop", 0.0, "config_unchanged", p)
                }
            }
            Direction.NEUTRAL -> ConfigEffect("neutral", 0.0, "config_neutral", params)
            Direction.FIXED -> ConfigEffect("noop", 0.0, "config_unchanged", params)
        }
    }

    private fun nextDenyId(policy: Policy): String {
        var mx = 0
        for (r in policy.denyRules) {
            val m = Regex("^d(\\d+)$").find(r.id)
            if (m != null) mx = maxOf(mx, m.groupValues[1].toInt())
        }
        return "d${mx + 1}"
    }

    private fun allowanceJson(a: Allowance): JsonObject = AppJson.encodeToJsonElement(Allowance.serializer(), a).jsonObject

    fun validateOps(config: StrictorConfig, policy: Policy, runtime: RuntimeState, ops: List<JsonObject>, nowTs: Double): ChangePlan {
        if (ops.size > 20) return ChangePlan(false, issues = listOf(Issue("too_many_ops", jsonObjectOf("max" to JsonPrimitive(20)))))
        val issues = mutableListOf<Issue>()
        val effects = mutableListOf<Effect>()
        val cleaned = mutableListOf<JsonObject>()
        var wc = config
        var wp = policy
        var wr = runtime

        fun cooldownHours() = wc.cooldowns.hours.toDouble()

        fun opIndexParams(idx: Int, op: String?, extra: JsonObject? = null): JsonObject {
            val map = mutableMapOf<String, JsonElement>("index" to JsonPrimitive(idx), "op" to jsonPrimitive(op))
            if (extra != null) map.putAll(extra)
            return JsonObject(map)
        }

        fun catParams(cat: String, vararg extra: Pair<String, JsonElement?>): JsonObject {
            val pairs = mutableListOf<Pair<String, JsonElement?>>(
                "category" to JsonPrimitive(cat),
                "category_name" to JsonPrimitive(Categories.label(wp, cat)),
            )
            pairs.addAll(extra)
            return jsonObjectOf(*pairs.toTypedArray())
        }

        for ((idx, op) in ops.withIndex()) {
            val kindOp = op.str("op")
            try {
                when (kindOp) {
                    "set_allowance" -> {
                        val cat = op.str("category")
                        if (cat == null || !Categories.isLeisure(wp, cat)) abort("invalid_allowance_category")
                        val daily = op.strictInt("daily_minutes") ?: abort("invalid_daily_minutes", "min" to JsonPrimitive(0), "max" to JsonPrimitive(PHYSICAL_DAILY_MAX))
                        if (daily !in 0..PHYSICAL_DAILY_MAX) abort("invalid_daily_minutes", "min" to JsonPrimitive(0), "max" to JsonPrimitive(PHYSICAL_DAILY_MAX))
                        val noteRaw = op["note"]
                        val note = when (noteRaw) {
                            null, is JsonNull -> ""
                            is JsonPrimitive -> if (noteRaw.isString) noteRaw.content else abort("invalid_note")
                            else -> abort("invalid_note")
                        }.trim().take(200)
                        val old = wp.allowances.get(cat)
                        if (daily == 0) {
                            cleaned.add(jsonObjectOf("op" to JsonPrimitive("set_allowance"), "category" to JsonPrimitive(cat), "daily_minutes" to JsonPrimitive(0), "note" to JsonPrimitive(note)))
                            if (old == null) effects.add(Effect(idx, "set_allowance", "noop", "allowance_absent_noop", catParams(cat)))
                            else {
                                wp = wp.copy(allowances = wp.allowances.with(cat, null))
                                effects.add(Effect(idx, "set_allowance", "tighten", "allowance_revoked", catParams(cat)))
                            }
                            continue
                        }
                        val weekly = if (op["weekly_minutes"] == null || op["weekly_minutes"] is JsonNull) null else op.strictInt("weekly_minutes")
                        if (op["weekly_minutes"] != null && op["weekly_minutes"] !is JsonNull && (weekly == null || weekly !in 1..PHYSICAL_WEEKLY_MAX)) abort("invalid_weekly_minutes", "max" to JsonPrimitive(PHYSICAL_WEEKLY_MAX))
                        val session = if (op["session_minutes"] == null || op["session_minutes"] is JsonNull) null else op.strictInt("session_minutes")
                        if (op["session_minutes"] != null && op["session_minutes"] !is JsonNull && (session == null || session !in 1..PHYSICAL_SESSION_MAX)) abort("invalid_session_minutes", "max" to JsonPrimitive(PHYSICAL_SESSION_MAX))
                        val maxDays = if (op["max_days_per_week"] == null || op["max_days_per_week"] is JsonNull) null else op.strictInt("max_days_per_week")
                        if (op["max_days_per_week"] != null && op["max_days_per_week"] !is JsonNull && (maxDays == null || maxDays !in 1..7)) abort("invalid_max_days_per_week", "min" to JsonPrimitive(1), "max" to JsonPrimitive(7))
                        val rest = if (op["rest_days_between"] == null || op["rest_days_between"] is JsonNull) null else op.strictInt("rest_days_between")
                        if (op["rest_days_between"] != null && op["rest_days_between"] !is JsonNull && (rest == null || rest !in 0..14)) abort("invalid_rest_days_between", "min" to JsonPrimitive(0), "max" to JsonPrimitive(14))
                        val daysEl = op["allowed_days"]
                        val days: List<Int>? = if (daysEl == null || daysEl is JsonNull) null else {
                            val arr = daysEl as? JsonArray ?: abort("invalid_allowed_days", "reason" to jsonObjectOf("code" to JsonPrimitive("days_not_list")))
                            try {
                                val raw = arr.map { p -> (p as? JsonPrimitive)?.takeIf { !it.isString }?.content?.toIntOrNull() ?: throw FieldError("day_not_int") }
                                TimeUtil.validDays(raw)
                            } catch (e: FieldError) {
                                abort("invalid_allowed_days", "reason" to jsonObjectOf("code" to JsonPrimitive(e.code)))
                            }
                        }
                        val winEl = op["window"]
                        val win: WindowInterval? = if (winEl == null || winEl is JsonNull) null else {
                            try {
                                TimeUtil.validateWindowJson(winEl as? JsonObject)
                            } catch (e: FieldError) {
                                abort("invalid_window", "reason" to jsonObjectOf("code" to JsonPrimitive(e.code)))
                            }
                        }
                        val newA = Allowance(
                            dailyMinutes = daily, weeklyMinutes = weekly, sessionMinutes = session,
                            maxDaysPerWeek = maxDays, restDaysBetween = rest, allowedDays = days, window = win,
                            note = note, createdAt = old?.createdAt?.takeIf { it.isNotEmpty() } ?: nowIso(nowTs), updatedAt = nowIso(nowTs),
                        )
                        val base = mutableMapOf<String, JsonElement>(
                            "op" to JsonPrimitive("set_allowance"), "category" to JsonPrimitive(cat),
                            "daily_minutes" to JsonPrimitive(daily), "note" to JsonPrimitive(note),
                            "weekly_minutes" to (weekly?.let { JsonPrimitive(it) } ?: JsonNull),
                            "session_minutes" to (session?.let { JsonPrimitive(it) } ?: JsonNull),
                            "max_days_per_week" to (maxDays?.let { JsonPrimitive(it) } ?: JsonNull),
                            "rest_days_between" to (rest?.let { JsonPrimitive(it) } ?: JsonNull),
                            "allowed_days" to (days?.let { JsonArray(it.map { d -> JsonPrimitive(d) }) } ?: JsonNull),
                            "window" to (win?.let { AppJson.encodeToJsonElement(WindowInterval.serializer(), it) } ?: JsonNull),
                        )
                        cleaned.add(JsonObject(base))
                        wp = wp.copy(allowances = wp.allowances.with(cat, newA))
                        if (old == null) {
                            effects.add(Effect(idx, "set_allowance", "relax", "allowance_granted", catParams(cat, "allowance" to allowanceJson(newA)), cooldownHours()))
                        } else {
                            val (kind, _, looser) = classifyAllowanceDiff(old, newA)
                            when (kind) {
                                "noop" -> effects.add(Effect(idx, "set_allowance", "noop", "allowance_unchanged", catParams(cat)))
                                "tighten" -> effects.add(Effect(idx, "set_allowance", "tighten", "allowance_tightened", catParams(cat, "allowance" to allowanceJson(newA))))
                                else -> effects.add(Effect(idx, "set_allowance", "relax", "allowance_relaxed", catParams(
                                    cat, "allowance" to allowanceJson(newA),
                                    "looser" to JsonArray(looser.map { JsonPrimitive(it) }),
                                ), cooldownHours()))
                            }
                        }
                    }
                    "remove_allowance" -> {
                        val cat = op.str("category")
                        if (cat == null || !Categories.isLeisure(wp, cat)) abort("invalid_allowance_category")
                        cleaned.add(jsonObjectOf("op" to JsonPrimitive("remove_allowance"), "category" to JsonPrimitive(cat)))
                        if (wp.allowances.get(cat) == null) effects.add(Effect(idx, "remove_allowance", "noop", "allowance_absent_noop", catParams(cat)))
                        else {
                            wp = wp.copy(allowances = wp.allowances.with(cat, null))
                            effects.add(Effect(idx, "remove_allowance", "tighten", "allowance_revoked", catParams(cat)))
                        }
                    }
                    "add_deny" -> {
                        val cat = op.str("category")
                        if (cat == null || (cat != "any_leisure" && !Categories.isLeisure(wp, cat))) abort("invalid_deny_category")
                        val daysEl = op["days"]
                        val days: List<Int>? = if (daysEl == null || daysEl is JsonNull) null else {
                            val arr = daysEl as? JsonArray ?: abort("invalid_deny_days", "reason" to jsonObjectOf("code" to JsonPrimitive("days_not_list")))
                            try {
                                TimeUtil.validDays(arr.map { p -> (p as? JsonPrimitive)?.takeIf { !it.isString }?.content?.toIntOrNull() ?: throw FieldError("day_not_int") })
                            } catch (e: FieldError) { abort("invalid_deny_days", "reason" to jsonObjectOf("code" to JsonPrimitive(e.code))) }
                        }
                        val winEl = op["window"]
                        val win: WindowInterval? = if (winEl == null || winEl is JsonNull) null else {
                            try { TimeUtil.validateWindowJson(winEl as? JsonObject) } catch (e: FieldError) { abort("invalid_deny_window", "reason" to jsonObjectOf("code" to JsonPrimitive(e.code))) }
                        }
                        val hintRaw = op["content_hint"]
                        val hint = when (hintRaw) {
                            null, is JsonNull -> ""
                            is JsonPrimitive -> if (hintRaw.isString) hintRaw.content else abort("invalid_content_hint")
                            else -> abort("invalid_content_hint")
                        }
                        if (hint.length > 300) abort("invalid_content_hint")
                        val textRaw = op["text"]
                        val text = (textRaw as? JsonPrimitive)?.takeIf { it.isString }?.content ?: abort("invalid_deny_text")
                        val trimmed = text.trim().take(300)
                        if (trimmed.isEmpty()) abort("empty_deny_text")
                        val existingIds = wp.denyRules.map { it.id }.toSet()
                        var rid = op.str("id")
                        if (rid.isNullOrEmpty() || rid in existingIds) rid = nextDenyId(wp)
                        val rule = DenyRule(rid, cat, days, win, hint.trim(), trimmed, nowIso(nowTs))
                        wp = wp.copy(denyRules = wp.denyRules + rule)
                        cleaned.add(jsonObjectOf(
                            "op" to JsonPrimitive("add_deny"), "id" to JsonPrimitive(rid), "category" to JsonPrimitive(cat),
                            "days" to (days?.let { JsonArray(it.map { d -> JsonPrimitive(d) }) } ?: JsonNull),
                            "window" to (win?.let { AppJson.encodeToJsonElement(WindowInterval.serializer(), it) } ?: JsonNull),
                            "content_hint" to JsonPrimitive(hint.trim()), "text" to JsonPrimitive(trimmed),
                        ))
                        effects.add(Effect(idx, "add_deny", "tighten", "deny_added", jsonObjectOf("id" to JsonPrimitive(rid), "text" to JsonPrimitive(trimmed))))
                    }
                    "remove_deny" -> {
                        val rid = op.str("id")
                        val match = wp.denyRules.firstOrNull { it.id == rid } ?: abort("deny_rule_not_found", "id" to jsonPrimitive(rid))
                        wp = wp.copy(denyRules = wp.denyRules.filter { it.id != rid })
                        cleaned.add(jsonObjectOf("op" to JsonPrimitive("remove_deny"), "id" to JsonPrimitive(rid)))
                        effects.add(Effect(idx, "remove_deny", "relax", "deny_removed", jsonObjectOf("id" to JsonPrimitive(rid), "text" to JsonPrimitive(match.text)), cooldownHours()))
                    }
                    "add_category" -> {
                        val rawName = op.str("name")
                        if (rawName == null) abort("invalid_category_name", "max" to JsonPrimitive(Categories.MAX_NAME_LENGTH))
                        val name = rawName.trim().replace(Regex("\\s+"), " ")
                        if (name.isEmpty() || name.length > Categories.MAX_NAME_LENGTH || name.any { it.code < 32 }) {
                            abort("invalid_category_name", "max" to JsonPrimitive(Categories.MAX_NAME_LENGTH))
                        }
                        val kind = op.str("kind") ?: Categories.KIND_LEISURE
                        if (kind !in Categories.KINDS) abort("invalid_category_kind")
                        if (wp.categories.size >= Categories.MAX_CATEGORIES) {
                            abort("too_many_categories", "max" to JsonPrimitive(Categories.MAX_CATEGORIES))
                        }
                        if (wp.categories.any { it.name.trim().lowercase() == name.lowercase() }) {
                            abort("category_exists", "name" to JsonPrimitive(name))
                        }
                        val providedId = op.str("id")
                        val cid: String
                        if (providedId != null) {
                            if (!Categories.validId(providedId)) abort("invalid_category_id", "id" to JsonPrimitive(providedId))
                            if (wp.categories.any { it.id == providedId }) abort("category_exists", "id" to JsonPrimitive(providedId))
                            cid = providedId
                        } else {
                            cid = Categories.nextCustomId(wp.categories)
                        }
                        val def = CategoryDef(cid, name, kind)
                        wp = wp.copy(
                            categories = wp.categories + def,
                            allowances = if (kind == Categories.KIND_LEISURE) wp.allowances.with(cid, null) else wp.allowances,
                        )
                        cleaned.add(jsonObjectOf(
                            "op" to JsonPrimitive("add_category"), "id" to JsonPrimitive(cid),
                            "name" to JsonPrimitive(name), "kind" to JsonPrimitive(kind),
                        ))
                        val params = jsonObjectOf(
                            "id" to JsonPrimitive(cid), "name" to JsonPrimitive(name), "kind" to JsonPrimitive(kind),
                        )
                        if (kind == Categories.KIND_ALLOWED) {
                            effects.add(Effect(idx, "add_category", "relax", "category_added_allowed", params, cooldownHours()))
                        } else {
                            effects.add(Effect(idx, "add_category", "tighten", "category_added_leisure", params))
                        }
                    }
                    "remove_category" -> {
                        val raw = op.str("id") ?: op.str("category") ?: op.str("name")
                        val match = Categories.resolve(wp, raw)
                        if (match == null) abort("category_not_found", "id" to jsonPrimitive(raw))
                        if (Categories.isFixed(match)) abort("category_protected", "id" to JsonPrimitive(match.id))
                        val removedRules = wp.denyRules.filter { it.category == match.id }.map { it.id }
                        wp = wp.copy(
                            categories = wp.categories.filter { it.id != match.id },
                            allowances = wp.allowances.without(match.id),
                            denyRules = wp.denyRules.filter { it.category != match.id },
                        )
                        cleaned.add(jsonObjectOf("op" to JsonPrimitive("remove_category"), "id" to JsonPrimitive(match.id)))
                        val params = jsonObjectOf(
                            "id" to JsonPrimitive(match.id), "name" to JsonPrimitive(match.name),
                            "kind" to JsonPrimitive(match.kind),
                            "removed_deny_rules" to JsonArray(removedRules.map { JsonPrimitive(it) }),
                        )
                        if (match.kind == Categories.KIND_LEISURE) {
                            effects.add(Effect(idx, "remove_category", "relax", "category_removed_leisure", params, cooldownHours()))
                        } else {
                            effects.add(Effect(idx, "remove_category", "tighten", "category_removed_allowed", params))
                        }
                    }
                    "set_protected_hours" -> {
                        val newSched = try { TimeUtil.validateScheduleJson(op.arr("schedule")) } catch (e: FieldError) {
                            abort("invalid_protected_schedule", "reason" to jsonObjectOf("code" to JsonPrimitive(e.code)))
                        }
                        val oldMask = TimeUtil.scheduleMask(wp.protectedHours)
                        val newMask = TimeUtil.scheduleMask(newSched)
                        cleaned.add(jsonObjectOf("op" to JsonPrimitive("set_protected_hours"), "schedule" to JsonArray(newSched.map { AppJson.encodeToJsonElement(ScheduleInterval.serializer(), it) })))
                        when {
                            oldMask.contentEquals(newMask) -> effects.add(Effect(idx, "set_protected_hours", "noop", "protected_hours_unchanged"))
                            TimeUtil.maskSubset(oldMask, newMask) -> {
                                wp = wp.copy(protectedHours = newSched)
                                effects.add(Effect(idx, "set_protected_hours", "tighten", "protected_hours_extended"))
                            }
                            else -> {
                                wp = wp.copy(protectedHours = newSched)
                                effects.add(Effect(idx, "set_protected_hours", "relax", "protected_hours_relaxed", JsonObject(emptyMap()), cooldownHours()))
                            }
                        }
                    }
                    "set_config" -> {
                        val key = op.str("key")
                        val spec = key?.let { ConfigSchema.byKey[it] } ?: abort("unknown_config_key", "key" to jsonPrimitive(key))
                        if (!spec.editable) abort("fixed_config_key", "key" to JsonPrimitive(key))
                        val newVal = try { ConfigAccess.normalize(key, op["value"]) } catch (e: ConfigValidationException) {
                            abort("invalid_config_value", "key" to JsonPrimitive(key), "issues" to JsonArray(e.issues.map { AppJson.encodeToJsonElement(Issue.serializer(), it) }))
                        }
                        val oldVal = ConfigAccess.get(wc, key)
                        cleaned.add(jsonObjectOf("op" to JsonPrimitive("set_config"), "key" to JsonPrimitive(key), "value" to newVal))
                        val eff = classifyConfigEffect(wc, key, oldVal, newVal)
                        wc = ConfigAccess.set(wc, key, newVal)
                        effects.add(Effect(idx, "set_config", eff.kind, eff.code, eff.params, eff.cooldown))
                    }
                    "set_mode" -> {
                        val target = op.str("mode")
                        if (target == null || target !in listOf("strict", "demo")) abort("invalid_mode")
                        cleaned.add(jsonObjectOf("op" to JsonPrimitive("set_mode"), "mode" to JsonPrimitive(target)))
                        if (target == "strict") {
                            if (wr.mode == "strict") effects.add(Effect(idx, "set_mode", "noop", "mode_unchanged", jsonObjectOf("mode" to JsonPrimitive("strict"))))
                            else {
                                wr = wr.copy(mode = "strict", enabled = true)
                                effects.add(Effect(idx, "set_mode", "tighten", "mode_tightened", jsonObjectOf("mode" to JsonPrimitive("strict"))))
                            }
                        } else {
                            if (wr.mode == "demo") effects.add(Effect(idx, "set_mode", "noop", "mode_unchanged", jsonObjectOf("mode" to JsonPrimitive("demo"))))
                            else {
                                wr = wr.copy(mode = "demo")
                                effects.add(Effect(idx, "set_mode", "relax", "mode_relaxed", jsonObjectOf("mode" to JsonPrimitive("demo")), cooldownHours()))
                            }
                        }
                    }
                    "control_off" -> {
                        cleaned.add(jsonObjectOf("op" to JsonPrimitive("control_off")))
                        if (!wr.enabled) effects.add(Effect(idx, "control_off", "noop", "control_off_noop"))
                        else {
                            val wasMode = wr.mode
                            wr = wr.copy(mode = "demo", enabled = false)
                            effects.add(Effect(idx, "control_off", "relax", "control_off_relaxed", jsonObjectOf("was_mode" to JsonPrimitive(wasMode)), cooldownHours()))
                        }
                    }
                    else -> abort("unknown_op", "op" to jsonPrimitive(kindOp))
                }
            } catch (e: OpAbort) {
                issues.add(Issue(e.code, opIndexParams(idx, kindOp, e.params)))
            }
        }
        val valid = issues.isEmpty()
        val requiresCd = valid && effects.any { it.kind == "relax" }
        val cdHours = if (valid) effects.filter { it.kind == "relax" }.maxOfOrNull { it.cooldownHours } ?: 0.0 else 0.0
        return ChangePlan(
            valid = valid, issues = issues, effects = effects, cleanedOps = if (valid) cleaned else emptyList(),
            newConfig = if (valid) wc else null, newPolicy = if (valid) wp else null, newRuntime = if (valid) wr else null,
            requiresCooling = requiresCd, cooldownHours = cdHours,
        )
    }

    private fun appendHistory(policy: Policy, kind: String, summary: String, ops: List<JsonObject>, nowTs: Double, source: String): Policy {
        val h = HistoryEntry(nowIso(nowTs), nowTs, kind, summary, ops, source)
        return policy.copy(history = (policy.history + h).takeLast(50))
    }

    fun applyPlan(state: AppState, plan: ChangePlan, nowTs: Double, historyKind: String, summary: String, source: String): AppState {
        require(plan.valid && plan.newConfig != null && plan.newPolicy != null && plan.newRuntime != null)
        var policy = plan.newPolicy!!.copy(version = plan.newPolicy.version + 1, updatedAt = nowIso(nowTs))
        policy = appendHistory(policy, historyKind, summary, plan.cleanedOps, nowTs, source)
        return AppState(config = plan.newConfig, policy = policy, runtime = plan.newRuntime, pending = state.pending)
    }

    fun makePending(plan: ChangePlan, nowTs: Double, userRequest: String = "", source: String = "chat", guardianNote: String = "", summary: String? = null): PendingChange {
        val cd = plan.cooldownHours
        val notBefore = nowTs + cd * 3600.0
        return PendingChange(
            id = "p-" + UUID.randomUUID().toString().replace("-", "").take(10),
            createdAt = nowIso(nowTs), createdTs = nowTs, notBeforeTs = notBefore, notBefore = nowIso(notBefore),
            cooldownHours = cd, ops = plan.cleanedOps, summary = (summary ?: "").take(500), effects = plan.effects,
            userRequest = userRequest.take(1500), source = source, guardianNote = guardianNote.take(500),
        )
    }

    fun attachPending(state: AppState, pending: PendingChange, nowTs: Double, summary: String, source: String): AppState {
        var policy = appendHistory(state.policy, "pending", summary, pending.ops, nowTs, source)
        policy = policy.copy(version = policy.version + 1, updatedAt = nowIso(nowTs))
        return state.copy(policy = policy, pending = pending)
    }

    data class ConfirmResult(val state: AppState, val pending: PendingChange, val plan: ChangePlan)

    fun confirmPendingData(state: AppState, nowTs: Double): ConfirmResult {
        val pending = state.pending ?: throw PolicyException("no_pending")
        if (nowTs < pending.notBeforeTs) {
            throw PolicyException("cooldown_active", jsonObjectOf(
                "not_before_ts" to JsonPrimitive(pending.notBeforeTs),
                "remaining_seconds" to JsonPrimitive((pending.notBeforeTs - nowTs).coerceAtLeast(0.0)),
            ))
        }
        val plan = validateOps(state.config, state.policy, state.runtime, pending.ops, nowTs)
        if (!plan.valid) throw PolicyException("pending_invalid", jsonObjectOf("issues" to JsonArray(plan.issues.map { AppJson.encodeToJsonElement(Issue.serializer(), it) })))
        var newState = state.copy(pending = null)
        newState = if (plan.hasChanges) {
            applyPlan(newState, plan, nowTs, "confirmed", pending.summary, pending.source).copy(pending = null)
        } else {
            val p = appendHistory(newState.policy, "confirmed_noop", pending.summary, plan.cleanedOps, nowTs, pending.source).copy(updatedAt = nowIso(nowTs))
            newState.copy(policy = p, pending = null)
        }
        return ConfirmResult(newState.copy(pending = null), pending, plan)
    }

    fun cancelPendingData(state: AppState, nowTs: Double): AppState? {
        val pending = state.pending ?: return null
        var policy = appendHistory(state.policy, "cancelled", pending.summary, pending.ops, nowTs, pending.source)
        policy = policy.copy(version = policy.version + 1, updatedAt = nowIso(nowTs))
        return state.copy(policy = policy, pending = null)
    }

    fun isProtectedNow(policy: Policy, nowTs: Double): Boolean {
        val d = TimeUtil.localDt(nowTs)
        val mask = TimeUtil.scheduleMask(policy.protectedHours)
        return mask[(d.dayOfWeek.value - 1) * 1440 + d.hour * 60 + d.minute]
    }

    fun denyRuleActive(rule: DenyRule, nowTs: Double): Boolean {
        val d = TimeUtil.localDt(nowTs)
        val weekday = d.dayOfWeek.value - 1
        if (rule.days != null && weekday !in rule.days) return false
        return TimeUtil.minuteInWindow(d.hour * 60 + d.minute, rule.window)
    }

    private fun denyParams(rule: DenyRule): JsonObject = jsonObjectOf(
        "rule_id" to JsonPrimitive(rule.id),
        "rule_text" to JsonPrimitive(rule.text.ifBlank { rule.contentHint.ifBlank { rule.id } }),
    )

    fun evaluateDecision(
        config: StrictorConfig, policy: Policy, verdict: Verdict, nowTs: Double, usage: UsageQuery,
        sessionElapsed: Double = 0.0, sessionCategory: String? = null,
    ): Decision {
        val activeIds = policy.categories.map { it.id }.toSet()
        val cat = if (verdict.category in activeIds) verdict.category else "neutral"
        val confidence = verdict.confidence
        if (!verdict.denyRuleId.isNullOrEmpty()) {
            val rule = policy.denyRules.firstOrNull { it.id == verdict.denyRuleId }
            if (rule != null && denyRuleActive(rule, nowTs)) return Decision(false, "deny_rule", cat, denyParams(rule), ruleId = rule.id)
        }
        if (!Categories.isLeisure(policy, cat)) return Decision(true, "allowed_non_leisure", cat)
        if (confidence < 0.6) return Decision(true, "low_confidence", cat)

        val d = TimeUtil.localDt(nowTs)
        val minute = d.hour * 60 + d.minute
        val weekday = d.dayOfWeek.value - 1

        for (rule in policy.denyRules) {
            if (!denyRuleActive(rule, nowTs)) continue
            if (rule.category == cat || rule.category == "any_leisure") return Decision(false, "deny_rule", cat, denyParams(rule), ruleId = rule.id)
        }
        val mask = TimeUtil.scheduleMask(policy.protectedHours)
        if (mask[weekday * 1440 + minute]) return Decision(false, "protected_hours", cat)

        val a = policy.allowances.get(cat)
        if (a == null || a.dailyMinutes <= 0) return Decision(false, "no_allowance", cat)
        if (a.allowedDays != null && weekday !in a.allowedDays) return Decision(false, "day_not_allowed", cat)
        if (a.window != null && !TimeUtil.minuteInWindow(minute, a.window)) {
            return Decision(false, "outside_window", cat, jsonObjectOf("start" to JsonPrimitive(a.window.start), "end" to JsonPrimitive(a.window.end)))
        }
        val todayStart = TimeUtil.dayStartTs(nowTs)
        val weekStart = TimeUtil.weekStartTs(nowTs)
        val tomorrowStart = TimeUtil.tomorrowStartTs(nowTs)
        val today = TimeUtil.todayAt(nowTs)
        val usedToday = usage.secondsBetween(listOf(cat), todayStart, tomorrowStart)
        val daysUsed = usage.datesWithCategory(cat, weekStart, tomorrowStart)
        val isDayToday = usedToday >= 1.0 || today in daysUsed
        val rest = a.restDaysBetween ?: 0
        if (rest > 0 && !isDayToday) {
            val last = usage.lastDateBefore(cat, today)
            if (last != null) {
                val gap = ChronoUnit.DAYS.between(last, today)
                if (gap <= rest) {
                    val next = last.plusDays((rest + 1).toLong())
                    return Decision(false, "rest_day", cat, jsonObjectOf("last_date" to JsonPrimitive(last.toString()), "next_date" to JsonPrimitive(next.toString())))
                }
            }
        }
        a.maxDaysPerWeek?.let { maxDays ->
            if (!isDayToday && daysUsed.size >= maxDays) return Decision(false, "max_days_per_week", cat, jsonObjectOf("max_days" to JsonPrimitive(maxDays)))
        }
        val dailyLimit = a.dailyMinutes
        val weeklyLimit = a.weeklyMinutes
        val sessionLimit = a.sessionMinutes
        val usedCatDay = usage.secondsBetween(listOf(cat), todayStart, tomorrowStart)
        val usedCatWeek = usage.secondsBetween(listOf(cat), weekStart, tomorrowStart)
        val sess = if (sessionCategory == cat) sessionElapsed else 0.0
        if (usedCatDay >= dailyLimit * 60) {
            return Decision(false, "daily_limit", cat, jsonObjectOf("limit_minutes" to JsonPrimitive(dailyLimit)), remainingSeconds = 0.0, limitSeconds = dailyLimit * 60.0, usedSeconds = usedCatDay)
        }
        if (weeklyLimit != null && usedCatWeek >= weeklyLimit * 60) {
            return Decision(false, "weekly_limit", cat, jsonObjectOf("limit_minutes" to JsonPrimitive(weeklyLimit)), remainingSeconds = 0.0, limitSeconds = weeklyLimit * 60.0, usedSeconds = usedCatWeek)
        }
        if (sessionLimit != null && sess >= sessionLimit * 60) {
            return Decision(false, "session_limit", cat, jsonObjectOf("limit_minutes" to JsonPrimitive(sessionLimit)), remainingSeconds = 0.0, limitSeconds = sessionLimit * 60.0, usedSeconds = sess)
        }
        val rems = mutableListOf(dailyLimit * 60.0 - usedCatDay)
        if (weeklyLimit != null) rems.add(weeklyLimit * 60.0 - usedCatWeek)
        if (sessionLimit != null) rems.add(sessionLimit * 60.0 - sess)
        return Decision(true, "allowed_allowance", cat, remainingSeconds = rems.min().coerceAtLeast(0.0), limitSeconds = dailyLimit * 60.0, usedSeconds = usedCatDay)
    }

    fun quotaSnapshot(config: StrictorConfig, policy: Policy, usage: UsageQuery, nowTs: Double, sessionElapsed: Double = 0.0, sessionCategory: String? = null): QuotaSnapshot {
        val todayStart = TimeUtil.dayStartTs(nowTs)
        val tomorrowStart = TimeUtil.tomorrowStartTs(nowTs)
        val weekStart = TimeUtil.weekStartTs(nowTs)
        val today = TimeUtil.todayAt(nowTs)
        val cats = LinkedHashMap<String, QuotaCategory>()
        for (cat in Categories.leisure(policy).map { it.id }) {
            val a = policy.allowances.get(cat)
            cats[cat] = QuotaCategory(
                allowance = a,
                dailyUsedSec = usage.secondsBetween(listOf(cat), todayStart, tomorrowStart),
                dailyLimitSec = (a?.dailyMinutes ?: 0) * 60.0,
                weeklyUsedSec = usage.secondsBetween(listOf(cat), weekStart, tomorrowStart),
                weeklyLimitSec = a?.weeklyMinutes?.times(60.0),
                sessionLimitSec = a?.sessionMinutes?.times(60.0),
                daysUsed7d = usage.datesWithCategory(cat, weekStart, tomorrowStart).size,
                lastDate = usage.lastDateBefore(cat, today),
                sessionElapsedSec = if (sessionCategory == cat) sessionElapsed else 0.0,
            )
        }
        return QuotaSnapshot(cats, isProtectedNow(policy, nowTs), sessionCategory)
    }

    /** True when a plan's only effects are no-op / unchanged. */
    fun planIsEmpty(plan: ChangePlan): Boolean = !plan.hasChanges

    /** Build a single-op plan from a list of ops (helper for direct edits). */
    fun singleOpPlan(state: AppState, op: JsonObject, nowTs: Double): ChangePlan =
        validateOps(state.config, state.policy, state.runtime, listOf(op), nowTs)
}
