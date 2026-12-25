package com.strictor.mobile.core

data class UsageEvent(
    val id: Long = 0,
    val ts: Double = 0.0,
    val kind: String = "",
    val category: String? = null,
    val activity: String? = null,
    val reason: String? = null,
    val app: String? = null,
    val title: String? = null,
    val details: String? = null,
)

data class ApiSummary(
    val calls: Int = 0,
    val promptTokens: Int = 0,
    val completionTokens: Int = 0,
    val cacheHitTokens: Int = 0,
    val costUsd: Double = 0.0,
) {
    val totalTokens: Int get() = promptTokens + completionTokens
    val cachePercent: Int get() = if (totalTokens > 0) (cacheHitTokens * 100.0 / totalTokens).toInt() else 0
}

/** Storage contract for the core: history buckets, events and API spend. */
interface StatsSink : UsageQuery, ApiUsageSink {
    fun addUsage(category: String, seconds: Double, ts: Double = TimeUtil.epochNow())
    fun logEvent(
        kind: String, category: String? = null, activity: String? = null, reason: String? = null,
        app: String? = null, title: String? = null, details: String? = null, ts: Double = TimeUtil.epochNow(),
    )
    fun recentEvents(limit: Int = 30, kinds: List<String>? = null, sinceTs: Double = 0.0): List<UsageEvent>
    fun countEvents(kind: String, sinceTs: Double = 0.0): Int
    fun apiSummary(startTs: Double): ApiSummary
}
