package com.strictor.mobile.core

import com.strictor.mobile.data.IntegrityException
import com.strictor.mobile.data.StateStore
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.util.concurrent.CopyOnWriteArrayList

data class ActionResult(
    val ok: Boolean,
    val outcome: String, // applied | pending | rejected | noop | error
    val message: String = "",
    val plan: ChangePlan? = null,
    val pending: PendingChange? = null,
    val state: AppState? = null,
    val issues: List<Issue> = emptyList(),
)

/**
 * Core application service: single owner of state mutations, AI rule chat,
 * Guardian review, pending changes and confirmations. UI and monitor share one
 * instance via AppGraph.
 */
class StrictorCore(
    private val store: StateStore,
    val usage: StatsSink,
    private val clientFactory: ((String, StrictorConfig, StatsSink) -> AiClient)? = null,
    private val clock: () -> Double = { TimeUtil.epochNow() },
) {
    private val lock = Any()
    private val listeners = CopyOnWriteArrayList<(AppState) -> Unit>()

    @Volatile
    private var cachedState: AppState? = null

    val isConfigured: Boolean get() = store.isConfigured()

    fun loadIfConfigured(): Boolean = synchronized(lock) {
        if (!store.isConfigured()) return false
        try {
            if (store.load()) {
                cachedState = store.getState()
                return true
            }
        } catch (e: IntegrityException) {
            throw e
        }
        false
    }

    fun state(): AppState {
        cachedState?.let { return it }
        return store.getState()
    }

    fun addListener(listener: (AppState) -> Unit): () -> Unit {
        listeners.add(listener)
        return { listeners.remove(listener) }
    }

    private fun commit(newState: AppState) {
        store.setState(newState)
        cachedState = newState
        listeners.forEach { runCatching { it(newState) } }
    }

    fun setup(apiKey: String, config: StrictorConfig = StrictorConfig(), policy: Policy = Policy(), runtime: RuntimeState = RuntimeState(createdAt = nowIso())) {
        synchronized(lock) {
            store.initialize(config, policy, runtime, apiKey)
            val st = store.getState()
            cachedState = st
            usage.logEvent("setup", details = "android", ts = clock())
            listeners.forEach { runCatching { it(st) } }
        }
    }

    fun apiKey(): String = store.getApiKey()

    fun saveApiKey(key: String) = store.setApiKey(key)

    fun client(keyOverride: String? = null): AiClient {
        val cfg = state().config
        val factory = clientFactory ?: { k, c, u -> DeepSeekClient({ k }, { c }, u) }
        val key = keyOverride ?: apiKey()
        return factory(key, cfg, usage)
    }

    suspend fun checkKey(apiKeyOverride: String? = null): KeyCheckResult =
        if (apiKeyOverride != null) {
            val cfg = state().config
            val factory = clientFactory ?: { k, c, u -> DeepSeekClient({ k }, { c }, u) }
            factory(apiKeyOverride, cfg, usage).checkKey()
        } else client().checkKey()

    private fun effectsJson(effects: List<Effect>): String = JsonArray(effects.map { AppJson.encodeToJsonElement(Effect.serializer(), it) }).toString()

    private fun summarize(plan: ChangePlan): String =
        plan.effects.filter { it.kind != "noop" }.joinToString("; ") { Texts.effectText(it) }.take(400)

    // ------------------------------------------------------------------ direct rule/config edits
    fun applyOps(ops: List<JsonObject>, source: String = "ui"): ActionResult {
        val st = state()
        val now = clock()
        val plan = PolicyEngine.validateOps(st.config, st.policy, st.runtime, ops, now)
        if (!plan.valid) return ActionResult(false, "rejected", plan.issues.joinToString("; ") { Texts.issueText(it) }, plan = plan, issues = plan.issues)
        if (!plan.hasChanges) return ActionResult(true, "noop", "Изменения не требуются", plan = plan)
        val summary = summarize(plan)
        return synchronized(lock) {
            val st2 = state()
            if (st2.runtime.mode == "strict" && plan.requiresCooling) {
                if (st2.pending != null) {
                    return ActionResult(false, "pending_exists", "Уже есть отложенное изменение: ${st2.pending.summary}", plan = plan, pending = st2.pending)
                }
                val pending = PolicyEngine.makePending(plan, now, userRequest = summary, source = source, summary = summary)
                val ns = PolicyEngine.attachPending(st2, pending, now, summary, source)
                commit(ns)
                usage.logEvent("policy_pending", reason = summary, details = effectsJson(plan.effects), ts = now)
                return ActionResult(true, "pending", "Послабление отложено на ${TimeUtil.formatCooldownHours(plan.cooldownHours)}", plan = plan, pending = pending, state = ns)
            }
            val demo = st2.runtime.mode == "demo"
            val ns = PolicyEngine.applyPlan(st2, plan, now, if (demo) "demo_applied" else "applied", summary, source)
            commit(ns)
            usage.logEvent(if (demo) "policy_applied_demo" else "policy_applied", reason = summary, details = effectsJson(plan.effects), ts = now)
            ActionResult(true, "applied", if (demo) "Применено сразу (мягкий режим)" else "Применено", plan = plan, state = ns)
        }
    }

    fun opsForConfigChanges(changes: Map<String, JsonElement>): List<JsonObject> =
        changes.map { (key, value) -> buildJsonObject { put("op", "set_config"); put("key", key); put("value", value) } }

    // ------------------------------------------------------------------ mode & control
    fun controlOff(): ActionResult {
        val st = state()
        val now = clock()
        if (!st.runtime.enabled) return ActionResult(false, "error", "Контроль уже выключен")
        return synchronized(lock) {
            val cur = state()
            if (cur.runtime.mode == "demo") {
                val ns = cur.copy(runtime = cur.runtime.copy(enabled = false))
                commit(ns)
                usage.logEvent("control_off", details = "demo", ts = now)
                return ActionResult(true, "applied", "Контроль выключен", state = ns)
            }
            cur.pending?.let { return ActionResult(false, "pending_exists", "Уже есть отложенное изменение: ${it.summary}", pending = it) }
            val plan = PolicyEngine.validateOps(cur.config, cur.policy, cur.runtime, listOf(buildJsonObject { put("op", "control_off") }), now)
            if (!plan.valid) return ActionResult(false, "rejected", plan.issues.joinToString("; ") { Texts.issueText(it) }, plan = plan, issues = plan.issues)
            val summary = "Выключение контроля"
            val pending = PolicyEngine.makePending(plan, now, userRequest = "control_off", source = "ui", summary = summary)
            val ns = PolicyEngine.attachPending(cur, pending, now, summary, "ui")
            commit(ns)
            usage.logEvent("policy_pending", reason = summary, details = effectsJson(plan.effects), ts = now)
            ActionResult(true, "pending", "Выключение отложено на ${TimeUtil.formatCooldownHours(plan.cooldownHours)}", plan = plan, pending = pending, state = ns)
        }
    }

    fun controlOn(): ActionResult = synchronized(lock) {
        val cur = state()
        if (cur.runtime.enabled) return ActionResult(false, "error", "Контроль уже включён")
        val ns = cur.copy(runtime = cur.runtime.copy(enabled = true, mode = "demo"))
        commit(ns)
        usage.logEvent("control_on", details = "demo", ts = clock())
        ActionResult(true, "applied", "Контроль включён в мягком режиме", state = ns)
    }

    fun setMode(mode: String): ActionResult {
        val now = clock()
        return synchronized(lock) {
            val cur = state()
            if (mode == "strict") {
                if (cur.runtime.mode == "strict" && cur.runtime.enabled) return ActionResult(false, "error", "Уже строгий режим")
                val ns = cur.copy(runtime = cur.runtime.copy(mode = "strict", enabled = true))
                commit(ns)
                usage.logEvent("mode_changed", details = "strict", ts = now)
                return ActionResult(true, "applied", "Строгий режим включён", state = ns)
            }
            if (mode != "demo") return ActionResult(false, "error", "Неизвестный режим")
            if (cur.runtime.mode == "demo") return ActionResult(false, "error", "Уже мягкий режим")
            cur.pending?.let { return ActionResult(false, "pending_exists", "Уже есть отложенное изменение: ${it.summary}", pending = it) }
            val plan = PolicyEngine.validateOps(cur.config, cur.policy, cur.runtime, listOf(buildJsonObject { put("op", "set_mode"); put("mode", "demo") }), now)
            if (!plan.valid) return ActionResult(false, "rejected", plan.issues.joinToString("; ") { Texts.issueText(it) }, plan = plan, issues = plan.issues)
            val summary = "Возврат в мягкий режим"
            val pending = PolicyEngine.makePending(plan, now, userRequest = "set_mode demo", source = "ui", summary = summary)
            val ns = PolicyEngine.attachPending(cur, pending, now, summary, "ui")
            commit(ns)
            usage.logEvent("policy_pending", reason = summary, details = effectsJson(plan.effects), ts = now)
            ActionResult(true, "pending", "Возврат в мягкий режим отложен на ${TimeUtil.formatCooldownHours(plan.cooldownHours)}", plan = plan, pending = pending, state = ns)
        }
    }

    // ------------------------------------------------------------------ pending
    fun cancelPending(): ActionResult = synchronized(lock) {
        val cur = state()
        val pending = cur.pending ?: return ActionResult(false, "error", "Отложенных изменений нет")
        val ns = PolicyEngine.cancelPendingData(cur, clock()) ?: return ActionResult(false, "error", "Отложенных изменений нет")
        commit(ns)
        usage.logEvent("pending_cancelled", reason = pending.summary, ts = clock())
        ActionResult(true, "applied", "Изменение отменено", pending = pending, state = ns)
    }

    fun confirmPending(): ActionResult = synchronized(lock) {
        val cur = state()
        val pending = cur.pending ?: return ActionResult(false, "error", "Отложенных изменений нет")
        val now = clock()
        return try {
            val res = PolicyEngine.confirmPendingData(cur, now)
            commit(res.state)
            usage.logEvent("pending_confirmed", reason = pending.summary, details = effectsJson(res.plan.effects), ts = now)
            ActionResult(true, "applied", "Изменение применено", plan = res.plan, pending = pending, state = res.state)
        } catch (e: PolicyException) {
            when (e.code) {
                "cooldown_active" -> ActionResult(false, "cooldown", "Пауза ещё не закончилась", pending = pending)
                "pending_invalid" -> ActionResult(false, "rejected", "Отложенное изменение больше недействительно", pending = pending, plan = null)
                else -> ActionResult(false, "error", e.code, pending = pending)
            }
        }
    }

    // ------------------------------------------------------------------ chat & AI
    suspend fun chat(text: String, history: List<Pair<String, String>> = emptyList()): ChatResult {
        val raw = text.trim()
        if (raw.isEmpty()) return ChatResult(reply = "", statusCode = "empty_message", statusKind = "error", usedAi = false)
        if (raw.startsWith("/")) handleLocalCommand(raw)?.let { return it }
        val st = state()
        val cfg = st.config
        val now = clock()
        val stateSummary = RulesAI.buildStateSummary(st, usage, now)
        val messages = mutableListOf<JsonObject>()
        messages.add(textMessage("system", RulesAI.POLICY_SYSTEM_PROMPT))
        val limit = cfg.api.chatHistoryMessages
        if (limit > 0) {
            history.takeLast(limit).forEach { (role, content) ->
                val c = content.trim()
                if ((role == "user" || role == "assistant") && c.isNotEmpty()) messages.add(textMessage(role, c.take(2000)))
            }
        }
        messages.add(textMessage("user", "СОСТОЯНИЕ СИСТЕМЫ:\n$stateSummary\n\nСООБЩЕНИЕ ПОЛЬЗОВАТЕЛЯ:\n$raw"))
        val payload = try {
            client().chatJson(messages, kind = "chat", maxTokens = cfg.api.chatMaxTokens, temperature = 0.3)
        } catch (e: DeepSeekException) {
            return ChatResult(reply = "", statusCode = "ai_error", statusKind = "error", error = e.userMessage())
        } catch (e: Exception) {
            return ChatResult(reply = "", statusCode = "ai_error", statusKind = "error", error = e.message ?: "Ошибка ИИ")
        }
        val reply = payload.str("reply")?.trim()?.ifEmpty { "…" } ?: "…"
        val ops = (payload["ops"] as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
        val summary = payload.str("summary")?.trim()?.take(400) ?: ""
        if (ops.isEmpty()) return ChatResult(reply = reply, statusCode = "no_ops", statusKind = "ok")

        val plan = PolicyEngine.validateOps(st.config, st.policy, st.runtime, ops, now)
        if (!plan.valid) {
            usage.logEvent("change_rejected", reason = "validation", details = JsonArray(plan.issues.map { AppJson.encodeToJsonElement(Issue.serializer(), it) }).toString(), ts = now)
            return ChatResult(reply = reply, statusCode = "validation_rejected", statusKind = "reject", issues = plan.issues, ops = ops)
        }
        if (!plan.hasChanges) return ChatResult(reply = reply, statusCode = "no_changes", statusKind = "ok", ops = plan.cleanedOps)
        val summaryText = summary.ifBlank { summarize(plan) }

        if (st.runtime.mode == "demo") {
            return synchronized(lock) {
                val st2 = state()
                if (st2.runtime.mode != "demo" || st2.pending != null) return@synchronized ChatResult(reply = reply, statusCode = "state_changed", statusKind = "reject", ops = ops)
                val plan2 = PolicyEngine.validateOps(st2.config, st2.policy, st2.runtime, ops, now)
                if (!plan2.valid) return@synchronized ChatResult(reply = reply, statusCode = "validation_rejected", statusKind = "reject", issues = plan2.issues, ops = ops)
                if (!plan2.hasChanges) return@synchronized ChatResult(reply = reply, statusCode = "no_changes", statusKind = "ok", ops = plan2.cleanedOps)
                val ns = PolicyEngine.applyPlan(st2, plan2, now, "demo_applied", summaryText, "chat")
                commit(ns)
                usage.logEvent("policy_applied_demo", reason = summaryText, details = effectsJson(plan2.effects), ts = now)
                ChatResult(
                    reply = reply, statusCode = "applied_demo", statusKind = "ok", effects = plan2.effects,
                    ops = plan2.cleanedOps, summary = summaryText, policyChanged = true, stateChanged = true,
                )
            }
        }
        // Strict mode: the Guardian reviews proposed changes first.
        val guardianMessages = listOf(
            textMessage("system", RulesAI.GUARDIAN_SYSTEM_PROMPT),
            textMessage("user", RulesAI.guardianContext(st, raw, plan).toString()),
        )
        val g = try {
            client().chatJson(guardianMessages, kind = "guardian", maxTokens = cfg.api.guardianMaxTokens, temperature = 0.0)
        } catch (e: DeepSeekException) {
            return ChatResult(reply = reply, statusCode = "guardian_unavailable", statusKind = "reject", error = e.userMessage(), ops = ops)
        } catch (e: Exception) {
            return ChatResult(reply = reply, statusCode = "guardian_unavailable", statusKind = "reject", error = e.message ?: "Страж недоступен", ops = ops)
        }
        val approve = g.bool("approve") == true
        val gReason = g.str("reason")?.trim()?.take(300) ?: ""
        if (!approve) {
            usage.logEvent("change_rejected", reason = "guardian", details = gReason, ts = now)
            return ChatResult(reply = reply, statusCode = "guardian_rejected", statusKind = "reject", guardianReason = gReason, ops = ops)
        }
        return synchronized(lock) {
            val st2 = state()
            if (st2.runtime.mode != "strict") return@synchronized ChatResult(reply = reply, statusCode = "state_changed", statusKind = "reject", ops = ops)
            val plan2 = PolicyEngine.validateOps(st2.config, st2.policy, st2.runtime, ops, now)
            if (!plan2.valid) return@synchronized ChatResult(reply = reply, statusCode = "validation_rejected", statusKind = "reject", issues = plan2.issues, ops = ops)
            if (!plan2.hasChanges) return@synchronized ChatResult(reply = reply, statusCode = "no_changes", statusKind = "ok", ops = plan2.cleanedOps)
            if (plan2.requiresCooling) {
                st2.pending?.let { return@synchronized ChatResult(reply = reply, statusCode = "pending_exists", statusKind = "reject", pending = it, ops = plan2.cleanedOps) }
                val pending = PolicyEngine.makePending(plan2, now, userRequest = raw, source = "chat", guardianNote = gReason, summary = summaryText)
                val ns = PolicyEngine.attachPending(st2, pending, now, summaryText, "chat")
                commit(ns)
                usage.logEvent("policy_pending", reason = summaryText, details = effectsJson(plan2.effects), ts = now)
                ChatResult(
                    reply = reply, statusCode = "pending_created", statusKind = "pending", effects = plan2.effects,
                    ops = plan2.cleanedOps, summary = summaryText, pending = pending, guardianReason = gReason,
                    policyChanged = true, stateChanged = true,
                )
            } else {
                val ns = PolicyEngine.applyPlan(st2, plan2, now, "applied", summaryText, "chat")
                commit(ns)
                usage.logEvent("policy_applied", reason = summaryText, details = effectsJson(plan2.effects), ts = now)
                ChatResult(
                    reply = reply, statusCode = "applied", statusKind = "ok", effects = plan2.effects,
                    ops = plan2.cleanedOps, summary = summaryText, guardianReason = gReason,
                    policyChanged = true, stateChanged = true,
                )
            }
        }
    }

    private fun handleLocalCommand(raw: String): ChatResult? {
        val cmd = raw.trim().lowercase()
        val st = state()
        val now = clock()
        return when {
            cmd == "/pending" -> {
                val p = st.pending
                if (p == null) ChatResult("Отложенных изменений нет.", "local_pending", "ok", usedAi = false)
                else ChatResult(
                    "Отложенное изменение: ${p.summary}. Пауза охлаждения ${TimeUtil.formatCooldownHours(p.cooldownHours)}; осталось ${TimeUtil.formatRemaining(p.notBeforeTs - now)} (до ${TimeUtil.formatTs(p.notBeforeTs)}).",
                    "local_pending", "ok", pending = p, usedAi = false,
                )
            }
            cmd == "/cancel" -> {
                val res = cancelPending()
                ChatResult(if (res.ok) "Отложенное изменение отменено. Правила остались прежними." else res.message, "local_cancel", if (res.ok) "ok" else "reject", usedAi = false)
            }
            cmd == "/confirm" -> {
                val p = st.pending
                when {
                    p == null -> ChatResult("Отложенных изменений нет.", "local_confirm", "reject", usedAi = false)
                    now < p.notBeforeTs -> ChatResult("Пауза ещё не закончилась. Осталось ${TimeUtil.formatRemaining(p.notBeforeTs - now)}. Подтвердить можно после ${TimeUtil.formatTs(p.notBeforeTs)}.", "local_confirm", "reject", pending = p, usedAi = false)
                    else -> ChatResult("Пауза истекла. Откройте экран подтверждения и перепечатайте стоическую цитату.", "local_confirm", "pending", pending = p, usedAi = false)
                }
            }
            cmd == "/mode" -> ChatResult(
                "${Texts.describeMode(st.runtime)}; контроль ${if (st.runtime.enabled) "включён" else "выключен"}." + (st.pending?.let { " Ожидает подтверждения: ${it.summary}." } ?: ""),
                "local_mode", "ok", usedAi = false,
            )
            else -> ChatResult("Неизвестная локальная команда. Доступны: /pending, /confirm, /cancel, /mode.", "local_unknown", "reject", usedAi = false)
        }
    }
}
