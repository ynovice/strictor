package com.strictor.mobile.ui

import android.app.Application
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.strictor.mobile.appGraph
import com.strictor.mobile.core.*
import com.strictor.mobile.data.StateStore
import com.strictor.mobile.monitor.AccessStatus
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject

enum class ChatCardKind { APPLIED, PENDING, REJECTED }

data class ChatCard(
    val kind: ChatCardKind,
    val summary: String = "",
    val effects: List<Effect> = emptyList(),
    val pending: PendingChange? = null,
    val guardianReason: String = "",
    val issues: List<Issue> = emptyList(),
    val note: String = "",
)

data class ChatMessage(
    val id: Long,
    val role: String, // user | assistant
    val text: String,
    val card: ChatCard? = null,
    val isError: Boolean = false,
)

data class StatsPeriodData(
    val period: String,
    val categories: Map<String, Double>,
    val blocks: Int,
    val offlineBlocks: Int,
    val api: ApiSummary,
    val events: List<UsageEvent>,
    val dailyTotals: List<Pair<String, Map<String, Double>>>, // day label, category id -> seconds
)

class MainViewModel(application: Application) : AndroidViewModel(application) {
    val graph = application.appGraph
    val core = graph.core
    val usage = graph.usage

    private val loadedCleanly = core.isConfigured && graph.integrityError == null
    var state by mutableStateOf(if (loadedCleanly) runCatching { core.state() }.getOrDefault(AppState()) else AppState())
        private set
    var configured by mutableStateOf(loadedCleanly)
        private set
    var integrityError by mutableStateOf(graph.integrityError)
        private set
    var messages by mutableStateOf<List<ChatMessage>>(emptyList())
        private set
    var chatBusy by mutableStateOf(false)
        private set
    var keyCheck by mutableStateOf<KeyCheckResult?>(null)
        private set
    var keyCheckBusy by mutableStateOf(false)
        private set
    var actionMessage by mutableStateOf<String?>(null)
    var access by mutableStateOf(AccessStatus())
    private var nextId = 1L

    init {
        if (configured) {
            core.addListener { newState -> state = newState }
            refreshKeyCheck()
        }
    }

    fun refreshAccess(context: android.content.Context) {
        access = com.strictor.mobile.monitor.Access.status(context)
    }

    fun dismissActionMessage() {
        actionMessage = null
    }

    fun applyState() {
        state = core.state()
        configured = core.isConfigured
        integrityError = graph.integrityError
    }

    // ------------------------------------------------------------------ onboarding & key
    suspend fun validateKeyForSetup(key: String): KeyCheckResult = withContext(Dispatchers.IO) {
        runCatching {
            DeepSeekClient({ key.trim() }, { StrictorConfig() }, usage).checkKey()
        }.getOrElse { KeyCheckResult(ok = false, error = it.message ?: "Ошибка проверки ключа") }
    }

    fun completeSetup(apiKey: String, config: StrictorConfig, policy: Policy): Boolean {
        return try {
            core.setup(apiKey, config, policy, RuntimeState(mode = "demo", enabled = true, createdAt = nowIso()))
            configured = true
            state = core.state()
            core.addListener { newState -> state = newState }
            graph.startMonitor(getApplication())
            refreshKeyCheck()
            true
        } catch (e: Exception) {
            actionMessage = e.message ?: "Не удалось сохранить настройки"
            false
        }
    }

    fun refreshKeyCheck() {
        if (!configured || keyCheckBusy) return
        keyCheckBusy = true
        viewModelScope.launch {
            val result = runCatching { core.checkKey() }.getOrElse { KeyCheckResult(ok = false, error = it.message) }
            keyCheck = result
            keyCheckBusy = false
        }
    }

    fun checkKeyNow(override: String? = null) {
        if (keyCheckBusy) return
        keyCheckBusy = true
        viewModelScope.launch {
            val result = runCatching { core.checkKey(override) }.getOrElse { KeyCheckResult(ok = false, error = it.message) }
            keyCheck = result
            keyCheckBusy = false
        }
    }

    fun replaceApiKey(newKey: String, onDone: (KeyCheckResult) -> Unit) {
        viewModelScope.launch {
            val result = runCatching { DeepSeekClient({ newKey.trim() }, { state.config }, usage).checkKey() }
                .getOrElse { KeyCheckResult(ok = false, error = it.message ?: "Ошибка проверки ключа") }
            if (result.ok) {
                core.saveApiKey(newKey.trim())
                keyCheck = result
                actionMessage = "API-ключ сохранён и проверен"
            } else {
                actionMessage = result.error ?: "Ключ не прошёл проверку"
            }
            onDone(result)
        }
    }

    // ------------------------------------------------------------------ actions
    fun applyOps(ops: List<JsonObject>, source: String = "ui"): ActionResult {
        val res = core.applyOps(ops, source)
        state = core.state()
        if (!res.ok) actionMessage = res.message
        return res
    }

    fun applyConfigChanges(changes: Map<String, JsonElement>): ActionResult =
        applyOps(core.opsForConfigChanges(changes), "ui")

    fun previewOps(ops: List<JsonObject>): ChangePlan {
        val st = core.state()
        return PolicyEngine.validateOps(st.config, st.policy, st.runtime, ops, TimeUtil.epochNow())
    }

    fun controlOff(): ActionResult {
        val res = core.controlOff()
        state = core.state()
        if (res.outcome != "pending") actionMessage = res.message
        return res
    }

    fun controlOn(): ActionResult {
        val res = core.controlOn()
        state = core.state()
        actionMessage = res.message
        graph.startMonitor(getApplication())
        return res
    }

    fun setMode(mode: String): ActionResult {
        val res = core.setMode(mode)
        state = core.state()
        if (res.outcome != "pending") actionMessage = res.message
        return res
    }

    fun cancelPending(): ActionResult {
        val res = core.cancelPending()
        state = core.state()
        actionMessage = res.message
        return res
    }

    fun confirmPending(): ActionResult {
        val res = core.confirmPending()
        state = core.state()
        return res
    }

    // ------------------------------------------------------------------ chat
    private fun add(message: ChatMessage) {
        messages = messages + message
    }

    fun addSystemNote(text: String) {
        add(ChatMessage(nextId++, "assistant", text))
    }

    fun clearChat() {
        if (!chatBusy) messages = emptyList()
    }

    fun sendChat(text: String) {
        val raw = text.trim()
        if (raw.isEmpty() || chatBusy) return
        // History is built from prior turns only (no cards, errors, system notes or local slash commands).
        val history = messages
            .filter { it.card == null && !it.isError && (it.role == "user" || it.role == "assistant") }
            .map { it.role to it.text }
            .filterNot {
                val t = it.second.trim()
                t.startsWith("/") || t.startsWith("Отложенное изменение") || t.startsWith("Отложенных изменений") ||
                    t.startsWith("Неизвестная локальная") || t.startsWith("Правила применены") || t.startsWith("Изменение отменено")
            }
            .takeLast(12)
        add(ChatMessage(nextId++, "user", raw))
        chatBusy = true
        viewModelScope.launch {
            val result = runCatching { core.chat(raw, history) }.getOrElse {
                ChatResult(reply = "", statusCode = "ai_error", statusKind = "error", error = it.message ?: "Ошибка ИИ")
            }
            state = core.state()
            chatBusy = false
            add(buildAssistantMessage(result))
            if (result.statusCode == "applied" || result.statusCode == "applied_demo" || result.statusCode == "pending_created") {
                graph.startMonitor(getApplication())
            }
        }
    }

    private fun buildAssistantMessage(res: ChatResult): ChatMessage {
        val id = nextId++
        if (res.statusKind == "error" || res.error != null) {
            return ChatMessage(id, "assistant", res.error ?: "Не удалось получить ответ ИИ", isError = true)
        }
        val text = res.reply.ifBlank { res.summary }
        return when (res.statusCode) {
            "applied", "applied_demo" -> ChatMessage(
                id, "assistant", text,
                card = ChatCard(ChatCardKind.APPLIED, summary = res.summary, effects = res.effects, note = if (res.statusCode == "applied_demo") "Применено сразу · мягкий режим" else "Страж одобрил · применено"),
            )
            "pending_created" -> ChatMessage(
                id, "assistant", text,
                card = ChatCard(ChatCardKind.PENDING, summary = res.summary, effects = res.effects, pending = res.pending, note = res.guardianReason),
            )
            "guardian_rejected" -> ChatMessage(
                id, "assistant", text,
                card = ChatCard(ChatCardKind.REJECTED, guardianReason = res.guardianReason.ifBlank { "Страж отклонил изменение." }, note = "Правила не изменены"),
            )
            "validation_rejected" -> ChatMessage(
                id, "assistant", text,
                card = ChatCard(ChatCardKind.REJECTED, issues = res.issues, note = "Изменение не прошло проверку"),
            )
            "pending_exists" -> ChatMessage(
                id, "assistant", text,
                card = ChatCard(ChatCardKind.REJECTED, pending = res.pending, guardianReason = "Уже есть отложенное изменение: ${res.pending?.summary ?: ""}"),
            )
            "guardian_unavailable" -> ChatMessage(id, "assistant", "Страж недоступен: ${res.error ?: "нет связи"}".trim(), isError = true)
            else -> ChatMessage(id, "assistant", text)
        }
    }

    // ------------------------------------------------------------------ stats & status
    fun quota(now: Double): QuotaSnapshot = PolicyEngine.quotaSnapshot(state.config, state.policy, usage, now)

    fun statsFor(period: String, now: Double = TimeUtil.epochNow()): StatsPeriodData {
        val start = when (period) {
            "7d" -> TimeUtil.weekStartTs(now)
            "all" -> 0.0
            else -> TimeUtil.dayStartTs(now)
        }
        val end = TimeUtil.tomorrowStartTs(now)
        val leisureIds = Categories.leisure(state.policy).map { it.id }
        val cats = leisureIds.associateWith { id -> usage.secondsBetween(listOf(id), start, end) }
        val blocks = usage.countEvents("blocked", start) + usage.countEvents("offline_block", start)
        val offline = usage.countEvents("offline_block", start)
        val api = usage.apiSummary(start)
        val events = usage.recentEvents(limit = 40, sinceTs = start)
        val daily = mutableListOf<Pair<String, Map<String, Double>>>()
        if (period == "7d" || period == "all") {
            val today = TimeUtil.todayAt(now)
            for (offset in 6 downTo 0) {
                val day = today.minusDays(offset.toLong())
                val ds = TimeUtil.dayStartOf(day)
                val de = TimeUtil.dayStartOf(day.plusDays(1))
                daily.add(WEEKDAY_SHORT[day.dayOfWeek.value - 1] to leisureIds.associateWith { id -> usage.secondsBetween(listOf(id), ds, de) })
            }
        }
        return StatsPeriodData(period, cats, blocks, offline, api, events, daily)
    }

    fun lastDecisionEvent(): UsageEvent? = usage.recentEvents(limit = 1, kinds = listOf("blocked", "offline_block")).firstOrNull()

    private val appLabels = HashMap<String, String>()

    fun appLabel(pkg: String?): String {
        val p = pkg?.trim().orEmpty()
        if (p.isEmpty()) return "—"
        appLabels[p]?.let { return it }
        val label = runCatching {
            val pm = getApplication<Application>().packageManager
            pm.getApplicationLabel(pm.getApplicationInfo(p, 0)).toString()
        }.getOrNull()?.takeIf { it.isNotBlank() } ?: p
        appLabels[p] = label
        return label
    }

    fun formatCost(cost: Double): String {
        val s = if (cost >= 0.1) "%.4f".format(java.util.Locale.US, cost) else "%.4f".format(java.util.Locale.US, cost)
        return "≈ $$s"
    }

    fun stateStoreDiagnostics(): Map<String, String> = mapOf(
        "data_dir" to graph.store.dataDirectory().absolutePath,
        "configured" to configured.toString(),
    )
}
