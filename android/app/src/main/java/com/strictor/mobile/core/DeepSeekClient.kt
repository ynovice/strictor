package com.strictor.mobile.core

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.time.Instant
import java.time.ZoneOffset
import java.util.concurrent.TimeUnit

class DeepSeekException(
    override val message: String,
    val status: Int? = null,
    val code: String? = null,
    val detail: String? = null,
) : Exception(message) {
    fun userMessage(): String = when {
        status == 401 -> "Неверный API-ключ DeepSeek (401)."
        status == 402 -> "Недостаточно средств на балансе DeepSeek API (402)."
        status == 429 -> "Слишком много запросов к DeepSeek API (429)."
        status == 500 || status == 503 || status == 504 -> "Сервер DeepSeek временно недоступен ($status)."
        code == "no_api_key" -> "API-ключ не задан."
        code == "network" -> "Нет соединения с DeepSeek API: " + (detail ?: message)
        code == "invalid_json" || code == "empty_response" -> "Модель вернула некорректный ответ."
        status != null && status != 0 -> "Ошибка DeepSeek API ($status): ${detail ?: message}"
        else -> message
    }
}

interface AiClient {
    suspend fun chatJson(
        messages: List<JsonObject>,
        kind: String,
        maxTokens: Int = 500,
        temperature: Double = 0.2,
        timeoutSec: Long? = null,
    ): JsonObject

    suspend fun checkKey(timeoutSec: Long = 15): KeyCheckResult
}

/** Sink for token usage; implemented by UsageStore on Android, fake in unit tests. */
fun interface ApiUsageSink {
    fun logApi(kind: String, model: String, promptTokens: Int, completionTokens: Int, cacheHit: Int, cacheMiss: Int, costUsd: Double, ok: Boolean)
}

object Pricing {
    private const val HIT = 0.003
    private const val MISS = 0.15
    private const val OUT = 0.6

    fun isPeakUtc(ts: Double): Boolean {
        val dt = Instant.ofEpochMilli((ts * 1000).toLong()).atZone(ZoneOffset.UTC)
        val dow = dt.dayOfWeek.value // 1=Mon..7=Sun
        if (dow >= 6) return false
        return dt.hour in 1..3 || dt.hour in 6..9
    }

    fun estimateCostUsd(promptTokens: Int, completionTokens: Int, cacheHit: Int, cacheMissIn: Int, ts: Double = TimeUtil.epochNow()): Double {
        val mult = if (isPeakUtc(ts)) 2.0 else 1.0
        val hit = cacheHit.coerceAtLeast(0)
        var miss = cacheMissIn.coerceAtLeast(0)
        if (hit == 0 && miss == 0) miss = promptTokens.coerceAtLeast(0)
        return mult * (hit * HIT + miss * MISS + completionTokens.coerceAtLeast(0) * OUT) / 1_000_000.0
    }
}

class DeepSeekClient(
    private val apiKeyProvider: () -> String,
    private val configProvider: () -> StrictorConfig,
    private val usageSink: ApiUsageSink? = null,
    private val http: OkHttpClient = OkHttpClient.Builder().connectTimeout(20, TimeUnit.SECONDS).readTimeout(60, TimeUnit.SECONDS).build(),
) : AiClient {

    private val jsonMedia = "application/json; charset=utf-8".toMediaType()

    private fun extractJsonObject(text: String): JsonObject {
        if (text.isBlank()) throw DeepSeekException("empty model response", code = "empty_response")
        var t = text.trim()
        if (t.startsWith("```")) {
            t = t.replace(Regex("^```(?:json)?\\s*"), "").replace(Regex("\\s*```$"), "")
        }
        runCatching { AppJson.parseToJsonElement(t) as? JsonObject }.getOrNull()?.let { return it }
        val start = t.indexOf('{')
        val end = t.lastIndexOf('}')
        if (start != -1 && end > start) {
            runCatching { AppJson.parseToJsonElement(t.substring(start, end + 1)) as? JsonObject }.getOrNull()?.let { return it }
        }
        throw DeepSeekException("model response is not valid JSON", code = "invalid_json")
    }

    private fun httpErrorDetail(raw: String): String {
        runCatching {
            val data = AppJson.parseToJsonElement(raw) as? JsonObject
            val err = data?.get("error") ?: data
            if (err is JsonObject) return err.str("message") ?: err.str("code") ?: ""
            if (err is JsonPrimitive) return err.content
        }
        return raw.take(300).trim()
    }

    private fun execute(method: String, url: String, body: String?, timeoutSec: Long): JsonObject {
        val key = apiKeyProvider().trim()
        if (key.isEmpty()) throw DeepSeekException("API key is not configured", status = 401, code = "no_api_key")
        val builder = Request.Builder().url(url)
            .header("Authorization", "Bearer $key")
            .header("Accept", "application/json")
            .header("User-Agent", "Strictor-Android/1.0")
        if (method == "POST") {
            builder.post((body ?: "{}").toRequestBody(jsonMedia))
        } else builder.get()
        val client = http.newBuilder().callTimeout(timeoutSec, TimeUnit.SECONDS).readTimeout(timeoutSec, TimeUnit.SECONDS).build()
        try {
            client.newCall(builder.build()).execute().use { resp ->
                val raw = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    val detail = httpErrorDetail(raw)
                    throw DeepSeekException("HTTP ${resp.code}: $detail".trim(), status = resp.code, code = "http_error", detail = detail)
                }
                return runCatching { AppJson.parseToJsonElement(raw) as? JsonObject }.getOrNull()
                    ?: throw DeepSeekException("DeepSeek API returned invalid JSON", status = 0, code = "bad_json")
            }
        } catch (e: DeepSeekException) {
            throw e
        } catch (e: IOException) {
            throw DeepSeekException("network error: ${e.message ?: e.javaClass.simpleName}", status = 0, code = "network", detail = e.message ?: "")
        }
    }

    override suspend fun chatJson(messages: List<JsonObject>, kind: String, maxTokens: Int, temperature: Double, timeoutSec: Long?): JsonObject = withContext(Dispatchers.IO) {
        val cfg = configProvider()
        val timeout = timeoutSec ?: cfg.api.timeoutSeconds.toLong()
        var payload = buildJsonObject {
            put("model", cfg.api.model)
            put("messages", JsonArray(messages))
            put("thinking", buildJsonObject { put("type", "disabled") })
            put("response_format", buildJsonObject { put("type", "json_object") })
            put("max_tokens", maxTokens)
            put("temperature", temperature)
            put("stream", false)
        }
        var attempt = 0
        var data: JsonObject? = null
        while (true) {
            try {
                val body = payload.toString()
                data = try {
                    execute("POST", "${cfg.api.baseUrl.trimEnd('/')}/chat/completions", body, timeout)
                } catch (e: DeepSeekException) {
                    val text = (e.detail ?: e.message).lowercase()
                    if (e.status == 400 && text.contains("thinking")) {
                        val without = JsonObject(payload.toMutableMap().also { it.remove("thinking") })
                        execute("POST", "${cfg.api.baseUrl.trimEnd('/')}/chat/completions", without.toString(), timeout)
                    } else throw e
                }
                break
            } catch (e: DeepSeekException) {
                val retryable = e.status == 0 || e.status == 408 || e.status == 429 || (e.status != null && e.status in 500..599)
                if (attempt < cfg.api.maxRetries && retryable) {
                    attempt++
                    delay(1200L * attempt)
                    continue
                }
                usageSink?.logApi(kind, cfg.api.model, 0, 0, 0, 0, 0.0, false)
                throw e
            }
        }
        val resp = data ?: throw DeepSeekException("empty DeepSeek response", code = "bad_response")
        val choices = resp["choices"] as? JsonArray
        val content = (((choices?.firstOrNull() as? JsonObject)?.get("message") as? JsonObject)?.str("content")) ?: ""
        val usage = resp["usage"] as? JsonObject
        if (usage != null) {
            val prompt = usage.int("prompt_tokens") ?: 0
            val completion = usage.int("completion_tokens") ?: 0
            val hit = usage.int("prompt_cache_hit_tokens") ?: 0
            val miss = usage.int("prompt_cache_miss_tokens") ?: (prompt - hit).coerceAtLeast(0)
            val cost = Pricing.estimateCostUsd(prompt, completion, hit, miss)
            usageSink?.logApi(kind, cfg.api.model, prompt, completion, hit, miss, cost, true)
        } else {
            usageSink?.logApi(kind, cfg.api.model, 0, 0, 0, 0, 0.0, true)
        }
        extractJsonObject(content)
    }

    override suspend fun checkKey(timeoutSec: Long): KeyCheckResult = withContext(Dispatchers.IO) {
        try {
            val cfg = configProvider()
            val data = execute("GET", "${cfg.api.baseUrl.trimEnd('/')}/user/balance", null, timeoutSec)
            val infos = (data["balance_infos"] as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
            val balances = infos.map {
                Triple(it.str("currency") ?: "", it.str("total_balance") ?: "—", it.str("granted_balance") ?: "")
            }
            val chosen = balances.firstOrNull { b ->
                val num = b.second.replace(",", ".").toDoubleOrNull()
                num == null || kotlin.math.abs(num) > 1e-12
            } ?: balances.firstOrNull()
            KeyCheckResult(
                ok = true,
                available = data.bool("is_available") ?: true,
                balance = chosen?.second ?: "—",
                currency = chosen?.first ?: "",
            )
        } catch (e: DeepSeekException) {
            KeyCheckResult(ok = false, available = false, error = e.userMessage())
        } catch (e: Exception) {
            KeyCheckResult(ok = false, available = false, error = e.message ?: "Ошибка проверки ключа")
        }
    }
}

fun textMessage(role: String, content: String): JsonObject = buildJsonObject {
    put("role", role)
    put("content", content)
}

fun userJsonObject(payload: JsonElement): JsonObject = buildJsonObject {
    put("role", "user")
    put("content", payload)
}

fun imageContentPart(base64Jpeg: String): JsonObject = buildJsonObject {
    put("type", "image_url")
    put("image_url", buildJsonObject { put("url", "data:image/jpeg;base64,$base64Jpeg") })
}
