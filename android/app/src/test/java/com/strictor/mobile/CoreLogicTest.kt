package com.strictor.mobile

import com.strictor.mobile.core.*
import com.strictor.mobile.data.StateStore
import com.strictor.mobile.data.TransparentCrypto
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.time.LocalDate

class CoreLogicTest {

    @get:Rule
    val tmp = TemporaryFolder()

    // ------------------------------------------------------------ fakes
    private class FakeUsage : StatsSink {
        val buckets = mutableListOf<Triple<Double, String, Double>>()
        val events = mutableListOf<UsageEvent>()
        val api = mutableListOf<Double>()
        override fun addUsage(category: String, seconds: Double, ts: Double) {
            buckets.add(Triple(ts, category, seconds))
        }
        override fun secondsBetween(categories: List<String>, startTs: Double, endTs: Double): Double =
            buckets.filter { it.second in categories && it.first >= startTs && it.first < endTs }.sumOf { it.third }
        override fun datesWithCategory(category: String, startTs: Double, endTs: Double): Set<LocalDate> =
            buckets.filter { it.second == category && it.first >= startTs && it.first < endTs && it.third > 0.5 }.map { TimeUtil.todayAt(it.first) }.toSet()
        override fun lastDateBefore(category: String, day: LocalDate): LocalDate? =
            buckets.filter { it.second == category && it.third > 0.5 && it.first < TimeUtil.dayStartOf(day) }.maxByOrNull { it.first }?.let { TimeUtil.todayAt(it.first) }
        override fun logEvent(kind: String, category: String?, activity: String?, reason: String?, app: String?, title: String?, details: String?, ts: Double) {
            events.add(UsageEvent(events.size + 1L, ts, kind, category, activity, reason, app, title, details))
        }
        override fun recentEvents(limit: Int, kinds: List<String>?, sinceTs: Double): List<UsageEvent> =
            events.filter { it.ts >= sinceTs && (kinds == null || it.kind in kinds) }.sortedByDescending { it.ts }.take(limit)
        override fun countEvents(kind: String, sinceTs: Double): Int = events.count { it.kind == kind && it.ts >= sinceTs }
        override fun apiSummary(startTs: Double): ApiSummary = ApiSummary(calls = api.size)
        override fun logApi(kind: String, model: String, promptTokens: Int, completionTokens: Int, cacheHit: Int, cacheMiss: Int, costUsd: Double, ok: Boolean) {
            api.add(costUsd)
        }
    }

    private class FakeAiClient(var chat: (List<JsonObject>, String) -> JsonObject = { _, _ -> buildJsonObject { put("reply", "ok") } }) : AiClient {
        val calls = mutableListOf<String>()
        override suspend fun chatJson(messages: List<JsonObject>, kind: String, maxTokens: Int, temperature: Double, timeoutSec: Long?): JsonObject {
            calls.add(kind)
            return chat(messages, kind)
        }
        override suspend fun checkKey(timeoutSec: Long): KeyCheckResult = KeyCheckResult(ok = true, available = true, balance = "30.60", currency = "CNY")
    }

    private fun ts(y: Int, m: Int, d: Int, hh: Int = 0, mm: Int = 0): Double =
        java.time.ZonedDateTime.of(y, m, d, hh, mm, 0, 0, java.time.ZoneId.systemDefault()).toInstant().toEpochMilli() / 1000.0

    private fun cfgWithGaming(daily: Int = 60, weekly: Int? = null, session: Int? = null, maxDays: Int? = null, rest: Int? = null, window: WindowInterval? = null): Allowance =
        Allowance(daily, weekly, session, maxDays, rest, null, window, "")

    // ------------------------------------------------------------ config & schema
    @Test fun `default config includes android system trusted packages`() {
        val cfg = StrictorConfig()
        assertTrue(cfg.monitor.trustedPackages.contains("com.android.systemui"))
        assertTrue(cfg.monitor.trustedPackages.contains("com.android.settings"))
        assertEquals(cfg.monitor.trustedPackages, cfg.monitor.trustedPackages.sortedBy { it.lowercase() })
        assertFalse(cfg.monitor.trustedPackages.contains("com.android.chrome"))
        // Launchers (Pixel Launcher) and Strictor itself are ignored by the monitor, not trusted packages.
        assertFalse(cfg.monitor.trustedPackages.contains("com.google.android.apps.nexuslauncher"))
        assertFalse(cfg.monitor.trustedPackages.contains("com.android.launcher3"))
        assertFalse(cfg.monitor.trustedPackages.contains("com.strictor.mobile"))
        assertTrue(isLauncherPackage("com.google.android.apps.nexuslauncher"))
        assertTrue(isIgnoredTrustedPackage("com.strictor.mobile"))
        assertTrue(isIgnoredTrustedPackage("com.google.android.apps.nexuslauncher"))
        assertFalse(isIgnoredTrustedPackage("com.android.systemui"))
        assertEquals(24, cfg.cooldowns.hours)
        assertEquals(300, cfg.failClosed.graceSeconds)
    }

    @Test fun `config normalization and directions`() {
        val st = AppState()
        val p1 = PolicyEngine.validateOps(st.config, st.policy, st.runtime, listOf(op("set_config", "key" to JsonPrimitive("monitor.poll_interval_seconds"), "value" to JsonPrimitive(0.5))), 1000.0)
        assertTrue(p1.valid)
        assertEquals("tighten", p1.effects[0].kind)
        assertFalse(p1.requiresCooling)
        val p2 = PolicyEngine.validateOps(st.config, st.policy, st.runtime, listOf(op("set_config", "key" to JsonPrimitive("monitor.poll_interval_seconds"), "value" to JsonPrimitive(1.5))), 1000.0)
        assertEquals("relax", p2.effects[0].kind)
        assertTrue(p2.requiresCooling)
        assertEquals(24.0, p2.cooldownHours, 0.001)
        val p3 = PolicyEngine.validateOps(st.config, st.policy, st.runtime, listOf(op("set_config", "key" to JsonPrimitive("cooldowns.hours"), "value" to JsonPrimitive(12))), 1000.0)
        assertEquals("relax", p3.effects[0].kind)
        assertEquals(24.0, p3.cooldownHours, 0.001) // pause equals the OLD value
        val p4 = PolicyEngine.validateOps(st.config, st.policy, st.runtime, listOf(op("set_config", "key" to JsonPrimitive("cooldowns.hours"), "value" to JsonPrimitive(48))), 1000.0)
        assertEquals("tighten", p4.effects[0].kind)
        val legacy = PolicyEngine.validateOps(st.config, st.policy, st.runtime, listOf(op("set_config", "key" to JsonPrimitive("cooldowns.relax_hours"), "value" to JsonPrimitive(12))), 1000.0)
        assertFalse(legacy.valid)
        assertEquals("unknown_config_key", legacy.issues[0].code)
        val p5 = PolicyEngine.validateOps(st.config, st.policy, st.runtime, listOf(op("set_config", "key" to JsonPrimitive("api.model"), "value" to JsonPrimitive("other"))), 1000.0)
        assertFalse(p5.valid)
        assertEquals("fixed_config_key", p5.issues[0].code)
    }

    private fun op(kind: String, vararg fields: Pair<String, JsonElement>): JsonObject = buildJsonObject {
        put("op", kind)
        fields.forEach { (k, v) -> put(k, v) }
    }

    // ------------------------------------------------------------ policy ops
    @Test fun `allowance grant is relaxation with cooldown and removal is tightening`() {
        val st = AppState()
        val grant = op(
            "set_allowance", "category" to JsonPrimitive("gaming"), "daily_minutes" to JsonPrimitive(120),
            "weekly_minutes" to JsonPrimitive(480), "session_minutes" to JsonPrimitive(120),
            "max_days_per_week" to JsonPrimitive(4), "rest_days_between" to JsonPrimitive(1), "note" to JsonPrimitive("2 часа раз в два дня"),
        )
        val plan = PolicyEngine.validateOps(st.config, st.policy, st.runtime, listOf(grant), 1000.0)
        assertTrue(plan.issues.toString(), plan.valid)
        assertEquals("relax", plan.effects[0].kind)
        assertEquals("allowance_granted", plan.effects[0].code)
        assertTrue(plan.requiresCooling)
        assertEquals(24.0, plan.cooldownHours, 0.001)
        val s2 = PolicyEngine.applyPlan(st, plan, 1000.0, "test", "games", "test")
        assertEquals(120, s2.policy.allowances.gaming!!.dailyMinutes)
        assertEquals(2, s2.policy.version)

        val tighten = PolicyEngine.validateOps(s2.config, s2.policy, s2.runtime, listOf(op(
            "set_allowance", "category" to JsonPrimitive("gaming"), "daily_minutes" to JsonPrimitive(60),
            "weekly_minutes" to JsonPrimitive(480), "session_minutes" to JsonPrimitive(120),
            "max_days_per_week" to JsonPrimitive(4), "rest_days_between" to JsonPrimitive(1),
        )), 1000.0)
        assertEquals("tighten", tighten.effects[0].kind)
        assertFalse(tighten.requiresCooling)

        val relax = PolicyEngine.validateOps(s2.config, s2.policy, s2.runtime, listOf(op(
            "set_allowance", "category" to JsonPrimitive("gaming"), "daily_minutes" to JsonPrimitive(240),
            "weekly_minutes" to JsonPrimitive(480), "session_minutes" to JsonPrimitive(120),
            "max_days_per_week" to JsonPrimitive(4), "rest_days_between" to JsonPrimitive(1),
        )), 1000.0)
        assertEquals("relax", relax.effects[0].kind)
        assertEquals("allowance_relaxed", relax.effects[0].code)

        val revoke = PolicyEngine.validateOps(s2.config, s2.policy, s2.runtime, listOf(op("remove_allowance", "category" to JsonPrimitive("gaming"))), 1000.0)
        assertEquals("tighten", revoke.effects[0].kind)
        assertEquals("allowance_revoked", revoke.effects[0].code)
    }

    @Test fun `mode and control ops classify correctly`() {
        val st = AppState()
        val strict = PolicyEngine.validateOps(st.config, st.policy, st.runtime, listOf(op("set_mode", "mode" to JsonPrimitive("strict"))), 1000.0)
        assertEquals("tighten", strict.effects[0].kind)
        assertTrue(strict.newRuntime!!.mode == "strict" && strict.newRuntime!!.enabled)
        val s2 = PolicyEngine.applyPlan(st, strict, 1000.0, "test", "strict", "test")
        val demo = PolicyEngine.validateOps(s2.config, s2.policy, s2.runtime, listOf(op("set_mode", "mode" to JsonPrimitive("demo"))), 1000.0)
        assertEquals("relax", demo.effects[0].kind)
        assertEquals(24.0, demo.cooldownHours, 0.001)
        val off = PolicyEngine.validateOps(s2.config, s2.policy, s2.runtime, listOf(op("control_off")), 1000.0)
        assertEquals("relax", off.effects[0].kind)
        assertEquals("control_off_relaxed", off.effects[0].code)
        assertEquals(24.0, off.cooldownHours, 0.001)
        assertFalse(off.newRuntime!!.enabled)
        assertEquals("demo", off.newRuntime!!.mode)
    }

    @Test fun `protected hours extension tightens, shrink relaxes with unified cooldown`() {
        val st = AppState()
        val extended = ScheduleInterval(listOf(0, 1, 2, 3, 4, 5), "09:00", "18:00")
        val p1 = PolicyEngine.validateOps(st.config, st.policy, st.runtime, listOf(buildJsonObject {
            put("op", "set_protected_hours")
            put("schedule", AppJson.encodeToJsonElement(kotlinx.serialization.builtins.ListSerializer(ScheduleInterval.serializer()), listOf(extended)))
        }), 1000.0)
        assertEquals("tighten", p1.effects[0].kind)
        assertEquals("protected_hours_extended", p1.effects[0].code)
        val shrunk = ScheduleInterval(listOf(0, 1, 2, 3, 4), "10:00", "18:00")
        val p2 = PolicyEngine.validateOps(st.config, st.policy, st.runtime, listOf(buildJsonObject {
            put("op", "set_protected_hours")
            put("schedule", AppJson.encodeToJsonElement(kotlinx.serialization.builtins.ListSerializer(ScheduleInterval.serializer()), listOf(shrunk)))
        }), 1000.0)
        assertEquals("relax", p2.effects[0].kind)
        assertEquals(24.0, p2.cooldownHours, 0.001)
    }

    // ------------------------------------------------------------ evaluateDecision
    @Test fun `decision engine enforces core rules`() {
        val usage = FakeUsage()
        val cfg = StrictorConfig()
        val pol = Policy(protectedHours = listOf(ScheduleInterval(listOf(0, 1, 2, 3, 4), "09:00", "18:00")))
        val noonTuesday = ts(2026, 12, 22, 12, 0) // Tuesday 12:00 → protected
        val eveningTuesday = ts(2026, 12, 22, 20, 0)
        val ent = Verdict(category = "entertainment", confidence = 0.95)
        assertEquals("no_allowance", PolicyEngine.evaluateDecision(cfg, pol, ent, eveningTuesday, usage).reasonCode)
        assertEquals("protected_hours", PolicyEngine.evaluateDecision(cfg, pol, ent, noonTuesday, usage).reasonCode)
        assertTrue(PolicyEngine.evaluateDecision(cfg, pol, Verdict(category = "education", confidence = 0.9), noonTuesday, usage).allow)
        assertTrue(PolicyEngine.evaluateDecision(cfg, pol, Verdict(category = "entertainment", confidence = 0.4), eveningTuesday, usage).allow)

        val pol2 = pol.copy(allowances = Allowances(gaming = cfgWithGaming(60)))
        val gaming = Verdict(category = "gaming", confidence = 0.95)
        assertTrue(PolicyEngine.evaluateDecision(cfg, pol2, gaming, eveningTuesday, usage).allow)
        usage.addUsage("gaming", 3600.0, eveningTuesday)
        val blocked = PolicyEngine.evaluateDecision(cfg, pol2, gaming, eveningTuesday + 5, usage)
        assertFalse(blocked.allow)
        assertEquals("daily_limit", blocked.reasonCode)
        assertEquals(60, blocked.params.int("limit_minutes"))

        val windowed = pol.copy(allowances = Allowances(gaming = cfgWithGaming(60, window = WindowInterval("18:00", "23:00"))))
        assertEquals("outside_window", PolicyEngine.evaluateDecision(cfg, windowed, gaming, ts(2026, 12, 22, 23, 30), FakeUsage()).reasonCode)
        assertTrue(PolicyEngine.evaluateDecision(cfg, windowed, gaming, ts(2026, 12, 22, 19, 0), FakeUsage()).allow)
    }

    @Test fun `rest day and deny rule logic`() {
        val usage = FakeUsage()
        val cfg = StrictorConfig()
        val mondayEvening = ts(2026, 12, 21, 20, 0)
        val tuesdayEvening = ts(2026, 12, 22, 20, 0)
        val policy = Policy(allowances = Allowances(gaming = cfgWithGaming(60, rest = 1)))
        val gaming = Verdict(category = "gaming", confidence = 0.95)
        usage.addUsage("gaming", 600.0, mondayEvening)
        val d = PolicyEngine.evaluateDecision(cfg, policy, gaming, tuesdayEvening, usage)
        assertFalse(d.allow)
        assertEquals("rest_day", d.reasonCode)
        assertEquals("2026-12-23", d.params.str("next_date"))
        assertTrue(PolicyEngine.evaluateDecision(cfg, policy, gaming, ts(2026, 12, 23, 20, 0), usage).allow)

        val deny = DenyRule("d1", "any_leisure", days = null, window = WindowInterval("09:00", "12:00"), text = "Shorts по утрам")
        val polDeny = Policy(protectedHours = emptyList(), denyRules = listOf(deny), allowances = Allowances(entertainment = cfgWithGaming(120)))
        val morning = ts(2026, 12, 22, 10, 0)
        assertEquals("deny_rule", PolicyEngine.evaluateDecision(cfg, polDeny, Verdict(category = "entertainment", confidence = 0.95), morning, FakeUsage()).reasonCode)
        assertTrue(PolicyEngine.evaluateDecision(cfg, polDeny, Verdict(category = "entertainment", confidence = 0.95), ts(2026, 12, 22, 13, 0), FakeUsage()).allow)
    }

    // ------------------------------------------------------------ quotes
    @Test fun `quote confirmation ignores case punctuation and yo`() {
        val q = Quotes.all.first()
        val typed = "  у тебя есть власть над своим умом а не над внешними событиями осознай это и обретешь силу!!! "
        assertTrue(Quotes.matches(typed, q))
        assertFalse(Quotes.matches("Не та цитата", q))
        assertEquals(Quotes.normalize("Всё, что — «важно»!"), Quotes.normalize("все что важно"))
    }

    // ------------------------------------------------------------ core + AI flows
    private fun newCore(fake: FakeAiClient? = null, now: () -> Double = { 100000.0 }): Triple<StrictorCore, FakeUsage, FakeAiClient> {
        val dir = tmp.newFolder()
        val usage = FakeUsage()
        val ai = fake ?: FakeAiClient()
        val store = StateStore(dir, TransparentCrypto())
        val core = StrictorCore(store, usage, clientFactory = { _, _, _ -> ai }, clock = now)
        core.setup("sk-test")
        return Triple(core, usage, ai)
    }

    @Test fun `demo chat applies rule immediately without guardian`() = runBlocking {
        val (core, usage, ai) = newCore()
        ai.chat = { _, kind ->
            assertEquals("chat", kind)
            buildJsonObject {
                put("reply", "Разрешаю игры.")
                put("summary", "Игры 2 часа раз в два дня")
                put("ops", JsonArray(listOf(op(
                    "set_allowance", "category" to JsonPrimitive("gaming"), "daily_minutes" to JsonPrimitive(120),
                    "weekly_minutes" to JsonPrimitive(480), "session_minutes" to JsonPrimitive(120),
                    "max_days_per_week" to JsonPrimitive(4), "rest_days_between" to JsonPrimitive(1),
                ))))
            }
        }
        val res = core.chat("Разреши игры 2 часа раз в два дня")
        assertEquals("applied_demo", res.statusCode)
        assertEquals(120, core.state().policy.allowances.gaming!!.dailyMinutes)
        assertTrue(usage.events.any { it.kind == "policy_applied_demo" })
    }

    @Test fun `strict chat parks relaxation after guardian approval and guardian may reject`() = runBlocking {
        var now = 100000.0
        val (core, usage, ai) = newCore(now = { now })
        core.setMode("strict")
        ai.chat = { _, kind ->
            when (kind) {
                "chat" -> buildJsonObject {
                    put("reply", "Предлагаю 2 часа.")
                    put("summary", "Игры 120 мин/день")
                    put("ops", JsonArray(listOf(op("set_allowance", "category" to JsonPrimitive("gaming"), "daily_minutes" to JsonPrimitive(120)))))
                }
                "guardian" -> buildJsonObject { put("approve", true); put("reason", "Умеренно и конкретно.") }
                else -> buildJsonObject { }
            }
        }
        val res = core.chat("Разреши час игр")
        assertEquals("pending_created", res.statusCode)
        val pending = core.state().pending!!
        assertNull(core.state().policy.allowances.gaming)
        assertEquals(now + 24 * 3600, pending.notBeforeTs, 0.001)
        assertTrue(usage.events.any { it.kind == "policy_pending" })

        // Before cooldown expiry the confirmation is rejected.
        now += 100
        assertFalse(core.confirmPending().ok)
        // After cooldown expiry it applies.
        now = pending.notBeforeTs + 1
        val ok = core.confirmPending()
        assertTrue(ok.ok)
        assertEquals(120, core.state().policy.allowances.gaming!!.dailyMinutes)
        assertNull(core.state().pending)

        // Guardian rejection creates no pending.
        ai.chat = { _, kind ->
            when (kind) {
                "chat" -> buildJsonObject {
                    put("reply", "Ок.")
                    put("ops", JsonArray(listOf(op("set_allowance", "category" to JsonPrimitive("entertainment"), "daily_minutes" to JsonPrimitive(1380)))))
                }
                "guardian" -> buildJsonObject { put("approve", false); put("reason", "Абсурдное всеобъемлющее разрешение.") }
                else -> buildJsonObject { }
            }
        }
        val rej = core.chat("Разреши YouTube 23 часа")
        assertEquals("guardian_rejected", rej.statusCode)
        assertNull(core.state().pending)
        assertEquals("Абсурдное всеобъемлющее разрешение.", rej.guardianReason)
    }

    @Test fun `strict tightening applies immediately after guardian approval`() = runBlocking {
        val (core, _, ai) = newCore()
        core.setMode("strict")
        ai.chat = { _, kind ->
            when (kind) {
                "chat" -> buildJsonObject {
                    put("reply", "Ужесточаю.")
                    put("summary", "Охлаждение 48 ч")
                    put("ops", JsonArray(listOf(op("set_config", "key" to JsonPrimitive("cooldowns.hours"), "value" to JsonPrimitive(48)))))
                }
                "guardian" -> buildJsonObject { put("approve", true); put("reason", "Ужесточение.") }
                else -> buildJsonObject { }
            }
        }
        val res = core.chat("Увеличь охлаждение до 48 ч")
        assertEquals("applied", res.statusCode)
        assertEquals(48, core.state().config.cooldowns.hours)
        assertNull(core.state().pending)
    }

    @Test fun `local commands and cancel work`() = runBlocking {
        val (core, _, ai) = newCore()
        val pendingRes = core.chat("/pending")
        assertEquals("local_pending", pendingRes.statusCode)
        assertFalse(pendingRes.usedAi)
        val cancel = core.chat("/cancel")
        assertEquals("local_cancel", cancel.statusCode)
        // strict control off creates pending, /cancel removes it
        core.setMode("strict")
        val off = core.controlOff()
        assertEquals("pending", off.outcome)
        assertNotNull(core.state().pending)
        assertTrue(core.cancelPending().ok)
        assertNull(core.state().pending)
        assertTrue(core.state().runtime.enabled)
    }

    @Test fun `legacy four-field cooldown config migrates from relax_hours`() {
        val legacy = """{"cooldowns":{"relax_hours":12,"schedule_hours":48,"config_relax_hours":24,"strict_exit_hours":48}}"""
        val migrated = migrateLegacyCooldownsJson(AppJson.parseToJsonElement(legacy))
        val cfg = AppJson.decodeFromJsonElement(StrictorConfig.serializer(), migrated)
        assertEquals(12, cfg.cooldowns.hours)
        val encoded = AppJson.encodeToString(CooldownsConfig.serializer(), cfg.cooldowns)
        assertTrue(encoded.contains("\"hours\":12"))
        assertFalse(encoded.contains("relax_hours"))
        // Missing relax_hours falls back to the unified default; existing hours are untouched.
        val noRelax = migrateLegacyCooldownsJson(AppJson.parseToJsonElement("""{"cooldowns":{"schedule_hours":48}}"""))
        assertEquals(24, AppJson.decodeFromJsonElement(StrictorConfig.serializer(), noRelax).cooldowns.hours)
        val current = AppJson.parseToJsonElement("""{"cooldowns":{"hours":7}}""")
        assertEquals(current, migrateLegacyCooldownsJson(current))
    }

    @Test fun `all relaxation kinds use the single cooldown value`() {
        val st = AppState(config = StrictorConfig(cooldowns = CooldownsConfig(hours = 5)), policy = Policy(protectedHours = defaultProtectedHours()))
        val rt = RuntimeState(mode = "strict", enabled = true)
        val pAllow = PolicyEngine.validateOps(st.config, st.policy, rt, listOf(op("set_allowance", "category" to JsonPrimitive("gaming"), "daily_minutes" to JsonPrimitive(60))), 1000.0)
        assertEquals(5.0, pAllow.cooldownHours, 0.001)
        val pCfg = PolicyEngine.validateOps(st.config, st.policy, rt, listOf(op("set_config", "key" to JsonPrimitive("monitor.poll_interval_seconds"), "value" to JsonPrimitive(1.5))), 1000.0)
        assertEquals(5.0, pCfg.cooldownHours, 0.001)
        val pDemo = PolicyEngine.validateOps(st.config, st.policy, rt, listOf(op("set_mode", "mode" to JsonPrimitive("demo"))), 1000.0)
        assertEquals(5.0, pDemo.cooldownHours, 0.001)
        val pOff = PolicyEngine.validateOps(st.config, st.policy, rt, listOf(op("control_off")), 1000.0)
        assertEquals(5.0, pOff.cooldownHours, 0.001)
        val pShrink = PolicyEngine.validateOps(st.config, st.policy, rt, listOf(buildJsonObject {
            put("op", "set_protected_hours")
            put("schedule", AppJson.encodeToJsonElement(kotlinx.serialization.builtins.ListSerializer(ScheduleInterval.serializer()), emptyList<ScheduleInterval>()))
        }), 1000.0)
        assertEquals(5.0, pShrink.cooldownHours, 0.001)
    }

    @Test fun `default categories include communication as allowed and neutral fixed`() {
        val pol = Policy()
        assertEquals(
            listOf("gaming", "entertainment", "music", "education", "work", "communication", "neutral"),
            pol.categories.map { it.id },
        )
        assertEquals(
            listOf("Игры", "Развлечения", "Музыка", "Образование", "Работа", "Общение", "Вне категорий"),
            pol.categories.map { it.name },
        )
        assertEquals(
            listOf("leisure", "leisure", "leisure", "allowed", "allowed", "allowed", "allowed"),
            pol.categories.map { it.kind },
        )
        assertNull(pol.allowances.get("music"))
        assertNull(pol.allowances.get("communication"))
        val cfg = StrictorConfig()
        val usage = FakeUsage()
        val communication = Verdict(category = "communication", confidence = 0.95)
        val noon = ts(2026, 12, 14, 12, 0)
        assertTrue(PolicyEngine.evaluateDecision(cfg, pol, communication, noon, usage).allow)
        val music = Verdict(category = "music", confidence = 0.95)
        // Monday noon is protected; evening has no allowance; with an allowance it is allowed.
        val evening = ts(2026, 12, 14, 20, 0)
        assertEquals("protected_hours", PolicyEngine.evaluateDecision(cfg, pol, music, noon, usage).reasonCode)
        assertEquals("no_allowance", PolicyEngine.evaluateDecision(cfg, pol, music, evening, usage).reasonCode)
        val withAllowance = pol.copy(allowances = pol.allowances.with("music", cfgWithGaming(60)))
        assertEquals("allowed_allowance", PolicyEngine.evaluateDecision(cfg, withAllowance, music, evening, usage).reasonCode)
    }

    @Test fun `add and remove category operations classify and clean up`() {
        val st = AppState()
        val now = 1_800_000_000.0
        val pLeisure = PolicyEngine.validateOps(st.config, st.policy, st.runtime, listOf(op("add_category", "name" to JsonPrimitive("  Спорт "), "kind" to JsonPrimitive("leisure"))), now)
        assertTrue(pLeisure.valid)
        assertEquals("tighten", pLeisure.effects[0].kind)
        assertEquals("category_added_leisure", pLeisure.effects[0].code)
        assertEquals("custom_1", pLeisure.effects[0].params.str("id"))
        assertEquals("Спорт", pLeisure.effects[0].params.str("name"))
        assertEquals("custom_1", pLeisure.newPolicy!!.categories.last().id)
        assertNull(pLeisure.newPolicy!!.allowances.get("custom_1"))
        assertTrue(pLeisure.cleanedOps[0].str("id") == "custom_1")

        val pAllowed = PolicyEngine.validateOps(st.config, pLeisure.newPolicy!!, st.runtime, listOf(op("add_category", "name" to JsonPrimitive("Новости"), "kind" to JsonPrimitive("allowed"))), now)
        assertTrue(pAllowed.valid)
        assertEquals("relax", pAllowed.effects[0].kind)
        assertEquals("category_added_allowed", pAllowed.effects[0].code)
        assertEquals(24.0, pAllowed.cooldownHours, 0.001)
        assertEquals("custom_2", pAllowed.effects[0].params.str("id"))
        assertNull(pAllowed.newPolicy!!.allowances.get("custom_2"))

        for ((opJson, code) in listOf(
            op("remove_category", "id" to JsonPrimitive("neutral")) to "category_protected",
            op("remove_category", "id" to JsonPrimitive("Вне категорий")) to "category_protected",
            op("remove_category", "id" to JsonPrimitive("missing")) to "category_not_found",
            op("add_category", "name" to JsonPrimitive("игры"), "kind" to JsonPrimitive("leisure")) to "category_exists",
            op("add_category", "name" to JsonPrimitive("Вне категорий"), "kind" to JsonPrimitive("allowed")) to "category_exists",
            op("add_category", "name" to JsonPrimitive("   "), "kind" to JsonPrimitive("leisure")) to "invalid_category_name",
            op("add_category", "name" to JsonPrimitive("x".repeat(41)), "kind" to JsonPrimitive("leisure")) to "invalid_category_name",
            op("add_category", "name" to JsonPrimitive("Тест"), "kind" to JsonPrimitive("other")) to "invalid_category_kind",
        )) {
            val p = PolicyEngine.validateOps(st.config, st.policy, st.runtime, listOf(opJson), now)
            assertFalse(p.valid)
            assertEquals(code, p.issues[0].code)
        }

        val polMusic = st.policy.copy(
            allowances = st.policy.allowances.with("music", cfgWithGaming(60)),
            denyRules = listOf(DenyRule("d1", "music", text = "Без музыки")),
        )
        val pRemove = PolicyEngine.validateOps(st.config, polMusic, st.runtime, listOf(op("remove_category", "id" to JsonPrimitive("Музыка"))), now)
        assertTrue(pRemove.valid)
        assertEquals("relax", pRemove.effects[0].kind)
        assertEquals("category_removed_leisure", pRemove.effects[0].code)
        assertEquals(24.0, pRemove.cooldownHours, 0.001)
        assertFalse(pRemove.newPolicy!!.categories.any { it.id == "music" })
        assertNull(pRemove.newPolicy!!.allowances.get("music"))
        assertTrue(pRemove.newPolicy!!.denyRules.isEmpty())
        val pEdu = PolicyEngine.validateOps(st.config, st.policy, st.runtime, listOf(op("remove_category", "id" to JsonPrimitive("education"))), now)
        assertTrue(pEdu.valid)
        assertEquals("tighten", pEdu.effects[0].kind)
        assertEquals("category_removed_allowed", pEdu.effects[0].code)
        assertFalse(pEdu.requiresCooling)
    }

    @Test fun `custom controlled categories work with allowances deny rules and quotas`() {
        val st = AppState()
        val now = 1_800_000_000.0
        val pAdd = PolicyEngine.validateOps(st.config, st.policy, st.runtime, listOf(op("add_category", "name" to JsonPrimitive("Спорт"), "kind" to JsonPrimitive("leisure"))), now)
        val pol = pAdd.newPolicy!!
        val plan = PolicyEngine.validateOps(st.config, pol, st.runtime, listOf(
            op("set_allowance", "category" to JsonPrimitive("custom_1"), "daily_minutes" to JsonPrimitive(45)),
            op("add_deny", "category" to JsonPrimitive("custom_1"), "window" to buildJsonObject { put("start", "09:00"); put("end", "12:00") }, "text" to JsonPrimitive("Без спорта утром")),
        ), now)
        assertTrue(plan.valid)
        val pol2 = plan.newPolicy!!
        val usage = FakeUsage()
        val verdict = Verdict(category = "custom_1", confidence = 0.95)
        val evening = ts(2026, 12, 14, 20, 0)
        val morning = ts(2026, 12, 15, 10, 0)
        assertEquals("allowed_allowance", PolicyEngine.evaluateDecision(st.config, pol2, verdict, evening, usage).reasonCode)
        assertEquals("deny_rule", PolicyEngine.evaluateDecision(st.config, pol2, verdict, morning, usage).reasonCode)
        val pAny = PolicyEngine.validateOps(st.config, pol2, st.runtime, listOf(op("add_deny", "category" to JsonPrimitive("any_leisure"), "text" to JsonPrimitive("Без досуга"))), now)
        assertEquals("deny_rule", PolicyEngine.evaluateDecision(st.config, pAny.newPolicy!!, verdict, evening, usage).reasonCode)
        assertFalse(PolicyEngine.validateOps(st.config, pol2, st.runtime, listOf(op("set_allowance", "category" to JsonPrimitive("neutral"), "daily_minutes" to JsonPrimitive(10))), now).valid)
        assertFalse(PolicyEngine.validateOps(st.config, pol2, st.runtime, listOf(op("set_allowance", "category" to JsonPrimitive("nope"), "daily_minutes" to JsonPrimitive(10))), now).valid)
        assertFalse(PolicyEngine.validateOps(st.config, pol2, st.runtime, listOf(op("add_deny", "category" to JsonPrimitive("education"), "text" to JsonPrimitive("x"))), now).valid)
        val snap = PolicyEngine.quotaSnapshot(st.config, pol2, usage, evening)
        assertTrue(snap.categories.containsKey("custom_1"))
    }

    @Test fun `classifier prompt and parser restrict categories to active list`() {
        val defaultPrompt = Classifier.buildSystemPrompt(Policy())
        assertTrue(defaultPrompt.contains("- \"communication\" (Общение)"))
        val pol = Policy(
            categories = Categories.defaultCategories().filter { it.id != "music" && it.id != "communication" } + CategoryDef("custom_1", "Спорт", "leisure"),
            allowances = Allowances().with("custom_1", null),
        )
        val prompt = Classifier.buildSystemPrompt(pol)
        assertTrue(prompt.contains("\"custom_1\" (Спорт)"))
        assertFalse(prompt.contains("- \"music\""))
        assertFalse(prompt.contains("|music"))
        assertFalse(prompt.contains("- \"communication\""))
        assertFalse(prompt.contains("|communication"))
        assertTrue(prompt.contains("|custom_1"))
        val messages = Classifier.buildMessages(ForegroundInfo("com.test", "App", "Title"), "", pol, 1000.0)
        assertEquals(prompt, messages[0].str("content"))
        val userContent = messages[1]["content"] as JsonArray
        val userText = userContent.first().jsonObject.str("text")!!
        assertTrue(userText.contains("custom_1"))
        assertFalse(userText.contains("music"))
        assertFalse(userText.contains("communication"))
        val ok = Classifier.parseVerdict(buildJsonObject { put("category", "custom_1"); put("confidence", 0.9) }, 1000.0, pol.categories)
        assertEquals("custom_1", ok.category)
        assertEquals(0.9, ok.confidence, 0.001)
        val badMusic = Classifier.parseVerdict(buildJsonObject { put("category", "music"); put("confidence", 0.95) }, 1000.0, pol.categories)
        assertEquals("neutral", badMusic.category)
        assertTrue(badMusic.confidence <= 0.3)
        val badOther = Classifier.parseVerdict(buildJsonObject { put("category", "communication"); put("confidence", 0.9) }, 1000.0, pol.categories)
        assertEquals("neutral", badOther.category)
        assertTrue(badOther.confidence <= 0.3)
    }

    @Test fun `media classifier prompt uses active categories only and includes metadata`() {
        val pol = Policy(
            categories = Categories.defaultCategories().filter { it.id != "communication" },
        )
        val media = MediaPlaybackInfo("org.telegram.messenger", "Telegram", "Видео", mimeType = "video/*")
        val messages = Classifier.buildMediaMessages(media, pol, 1000.0)
        val system = messages[0].str("content")!!
        assertTrue(system.contains("- \"music\" (Музыка)"))
        assertFalse(system.contains("- \"communication\""))
        assertFalse(system.contains("|communication"))
        val user = messages[1].str("content")!!
        assertTrue(user.contains("org.telegram.messenger"))
        assertTrue(user.contains("Telegram"))
        assertTrue(user.contains("video/*"))
        assertTrue(user.contains("available_categories"))
        assertFalse(user.contains("communication"))
    }

    @Test fun `media classifier treats borderline leisure verdict on active playback as actionable`() = runBlocking {
        val ai = FakeAiClient { _, _ ->
            buildJsonObject {
                put("activity", "VK Video: видео в фоне")
                put("category", "entertainment")
                put("confidence", 0.5)
                put("reason", "Видео без метаданных")
            }
        }
        val v = Classifier.classifyMedia(
            ai, MediaPlaybackInfo("com.vk.vkvideo", "VK Video"), Policy(), StrictorConfig(), 1000.0,
        )
        assertEquals("entertainment", v.category)
        assertEquals(0.6, v.confidence, 0.001)
        val neutral = FakeAiClient { _, _ ->
            buildJsonObject { put("category", "entertainment"); put("confidence", 0.2) }
        }
        assertEquals(
            0.2,
            Classifier.classifyMedia(
                neutral, MediaPlaybackInfo("com.vk.vkvideo", "VK Video"), Policy(), StrictorConfig(), 1000.0,
            ).confidence,
            0.001,
        )
    }

    @Test fun `legacy policy json migrates categories and music allowance slot`() {
        val legacy = """{"version":1,"updated_at":"","protected_hours":[],"allowances":{"gaming":null,"entertainment":null},"deny_rules":[],"history":[]}"""
        val migrated = migrateLegacyPolicyJson(AppJson.parseToJsonElement(legacy))
        val pol = AppJson.decodeFromJsonElement(Policy.serializer(), migrated)
        assertEquals(
            listOf("gaming", "entertainment", "music", "education", "work", "communication", "neutral"),
            pol.categories.map { it.id },
        )
        assertNull(pol.allowances.get("music"))
        assertNull(pol.allowances.get("gaming"))
        assertNull(pol.allowances.get("entertainment"))
        val raw = migrated.jsonObject
        assertTrue(raw.containsKey("categories"))
        assertTrue(raw["allowances"]!!.jsonObject.containsKey("music"))
        // State store rewrites and re-signs a legacy policy on load.
        val dir: File = tmp.newFolder()
        val store = StateStore(dir, TransparentCrypto())
        store.initialize(StrictorConfig(), Policy(), RuntimeState(), "sk-secret")
        val polFile = File(store.dataDirectory(), "policy.json")
        val env = AppJson.parseToJsonElement(polFile.readText()).jsonObject
        val dataMap = env["data"]!!.jsonObject.toMutableMap()
        dataMap.remove("categories")
        dataMap["allowances"] = buildJsonObject { put("gaming", JsonNull); put("entertainment", JsonNull) }
        val legacyData = JsonObject(dataMap)
        polFile.writeText(buildJsonObject { put("data", legacyData); put("sig", JsonPrimitive(store.signForTest(legacyData))) }.toString())
        val store2 = StateStore(dir, TransparentCrypto())
        assertTrue(store2.load())
        assertEquals(7, store2.getState().policy.categories.size)
        assertNull(store2.getState().policy.allowances.get("music"))
        val rewritten = AppJson.parseToJsonElement(polFile.readText()).jsonObject["data"]!!.jsonObject
        assertTrue(rewritten.containsKey("categories"))
        assertTrue(rewritten["allowances"]!!.jsonObject.containsKey("music"))
        assertTrue(StateStore(dir, TransparentCrypto()).load())
    }

    @Test fun `untouched six default categories gain communication but custom list stays`() {
        val oldDefaults = Policy(categories = Categories.defaultCategories().filter { it.id != "communication" })
        val migrated = migrateLegacyPolicyJson(AppJson.encodeToJsonElement(Policy.serializer(), oldDefaults)).jsonObject
        val pol = AppJson.decodeFromJsonElement(Policy.serializer(), migrated)
        assertEquals(
            listOf("gaming", "entertainment", "music", "education", "work", "communication", "neutral"),
            pol.categories.map { it.id },
        )
        assertEquals("Общение", pol.categories.first { it.id == "communication" }.name)
        assertEquals("Вне категорий", pol.categories.first { it.id == "neutral" }.name)

        val renamed = Policy(categories = Categories.defaultCategories().map {
            if (it.id == "neutral") it.copy(name = "Нейтральное") else it
        })
        val renamedMigrated = migrateLegacyPolicyJson(AppJson.encodeToJsonElement(Policy.serializer(), renamed)).jsonObject
        val renamedPol = AppJson.decodeFromJsonElement(Policy.serializer(), renamedMigrated)
        assertEquals("Вне категорий", renamedPol.categories.first { it.id == "neutral" }.name)

        assertNull(pol.allowances.get("communication"))

        val custom = Policy(
            categories = Categories.defaultCategories().filter { it.id != "communication" && it.id != "music" } +
                CategoryDef("custom_1", "Спорт", "allowed"),
        )
        val customJson = AppJson.encodeToJsonElement(Policy.serializer(), custom)
        val migratedCustom = migrateLegacyPolicyJson(customJson)
        val customAfter = AppJson.decodeFromJsonElement(Policy.serializer(), migratedCustom)
        // Customized category lists are not given the new default category.
        assertEquals(
            listOf("gaming", "entertainment", "education", "work", "neutral", "custom_1"),
            customAfter.categories.map { it.id },
        )
    }

    @Test fun `state store roundtrip detects tampering`() {
        val dir: File = tmp.newFolder()
        val store = StateStore(dir, TransparentCrypto())
        assertFalse(store.load())
        store.initialize(StrictorConfig(), Policy(), RuntimeState(), "sk-secret")
        val store2 = StateStore(dir, TransparentCrypto())
        assertTrue(store2.load())
        assertEquals("sk-secret", store2.getApiKey())
        assertEquals("demo", store2.getState().runtime.mode)
        // Tamper with config file
        val cfgFile = File(store2.dataDirectory(), "config.json")
        val original = cfgFile.readText()
        val tampered = original.replace("\"demo\"", "\"strict\"").replace("\"hours\":24", "\"hours\":25")
        cfgFile.writeText(tampered)
        val store3 = StateStore(dir, TransparentCrypto())
        try {
            store3.load()
            fail("expected IntegrityException")
        } catch (e: com.strictor.mobile.data.IntegrityException) {
            // ok
        }
    }
}
