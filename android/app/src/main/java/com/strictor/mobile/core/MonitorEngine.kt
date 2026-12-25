package com.strictor.mobile.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

data class BlockRequest(
    val decision: Decision,
    val verdict: Verdict,
    val window: ForegroundInfo,
    val offline: Boolean,
    val quote: Quote,
    val lockSeconds: Int,
    val recheckDelaySeconds: Int,
    val graceSeconds: Int = 300,
    val categoryLabel: String = "",
    /** Block triggered by background/PiP media rather than the foreground app. */
    val backgroundMedia: Boolean = false,
)

val BROWSER_PACKAGES: Set<String> = setOf(
    "com.android.chrome", "org.mozilla.firefox", "com.microsoft.emmx", "com.yandex.browser",
    "com.brave.browser", "com.opera.browser", "com.opera.gx", "com.vivaldi.browser",
    "com.sec.android.app.sbrowser", "com.duckduckgo.mobile.android", "com.kiwibrowser.browser",
    "org.chromium.chrome", "com.android.browser",
)

/**
 * Deterministic monitoring loop: foreground app → trusted/cache/AI → policy → block.
 * Platform integration (AccessibilityService, screenshot, overlay) is injected, so
 * the engine is fully unit-testable on the JVM.
 */
class MonitorEngine(
    private val stateProvider: () -> AppState,
    private val stats: StatsSink,
    private val clock: () -> Double = { TimeUtil.epochNow() },
    private val ownPackage: String = STRICTOR_PACKAGE,
    private val classify: suspend (ForegroundInfo, AppState, Double) -> Verdict,
    private val onStatus: (MonitorSnapshot) -> Unit = {},
    private val cacheLoader: () -> List<CacheEntry> = { emptyList() },
    private val cacheSaver: (List<CacheEntry>) -> Unit = {},
    private val mediaProvider: () -> List<MediaPlaybackInfo> = { emptyList() },
    private val classifyMedia: suspend (MediaPlaybackInfo, AppState, Double) -> Verdict = { media, _, now ->
        Verdict(activity = media.displayTitle, category = "neutral", confidence = 0.0, reason = "media classifier unavailable", source = "local", ts = now)
    },
) {
    private val lock = Any()
    private val cache = LinkedHashMap<String, CacheEntry>()
    private var lastKey: String? = null
    private var lastTick: Double? = null
    private var lastBlockKey: String? = null
    private var graceKey: String? = null
    private var graceUntil: Double = 0.0
    /** Last key blocked and dismissed by the user: re-entering it gets a fresh minimum grace. */
    private var dismissedKey: String? = null
    /** Key seen on the previous tick, used to detect leaving and re-entering the blocked tab. */
    private var lastObservedKey: String? = null
    /** Rate limit for signature-triggered SPA reclassifications (per cache key). */
    private val lastSigRecheckAt = HashMap<String, Double>()
    /** First time a browser URL was seen with no readable page texts yet (loading gate). */
    private val firstSeenBlankAt = HashMap<String, Double>()
    /** Per-category session start (foreground and background/PiP media share the same session). */
    private val sessionStarts = HashMap<String, Double>()
    private val lastLeisureTs = HashMap<String, Double>()
    /** Category accrued by the foreground part of the current tick (media of that category is not counted twice). */
    private var foregroundAccruedCategory: String? = null
    /** Last moment each playing media stream was accounted, keyed by mediaKey(). */
    private val mediaLastTick = HashMap<String, Double>()
    private var outageStarted: Double? = null
    private var apiBackoffUntil: Double = 0.0
    private var apiFailCount = 0
    private var apiOk = true
    private var lastError: String? = null
    private var categoriesSig: String? = null
    private var status: MonitorSnapshot = MonitorSnapshot(state = "starting")
    private var lastNonTerminal: MonitorSnapshot? = null

    init {
        runCatching {
            cacheLoader().forEach { e ->
                if (e.key.isEmpty()) return@forEach
                val key = if (e.key[0] == MEDIA_KEY_PREFIX) e.key.joinToString("\u0001")
                else keyOf(e.key[0], e.key.getOrElse(1) { "" }, e.key.getOrElse(2) { "" })
                cache[key] = e
            }
        }
    }

    /**
     * Cache key. For browsers with a readable address it is package + page URL only
     * (the title can lag while a page loads and must not break the reopen-grace match).
     * Without an address fallback it is package + window title.
     */
    private fun keyOf(pkg: String, title: String, pageUrl: String = ""): String {
        val p = pkg.lowercase().trim()
        val pageKey = PageKeys.normalizeUrl(pageUrl)
        return if (pageKey.isNotEmpty()) p + "\u0001" + pageKey else p + "\u0001" + normalizeTitle(title)
    }

    private fun normalizeTitle(title: String): String =
        title.replace(Regex("^\\(\\d+\\)\\s+"), "").replace(Regex("\\s+"), " ").trim().take(220)

    private fun persistCache() {
        runCatching { cacheSaver(cache.values.toList()) }
    }

    fun snapshot(): MonitorSnapshot = synchronized(lock) { status }

    fun lastDecisionSnapshot(): MonitorSnapshot? = synchronized(lock) { lastNonTerminal }

    private fun setStatus(snap: MonitorSnapshot): MonitorSnapshot {
        val withApi = snap.copy(apiOk = apiOk, apiError = if (apiOk) null else lastError, updatedTs = clock())
        synchronized(lock) {
            status = withApi
            if ((withApi.state == "monitoring" || withApi.state == "blocked") && (withApi.decision == "allow" || withApi.decision == "block") && withApi.category.isNotEmpty() && withApi.process.isNotEmpty()) {
                lastNonTerminal = withApi
            }
        }
        runCatching { onStatus(withApi) }
        return withApi
    }

    private fun resetSession() {
        lastKey = null
        lastTick = null
        sessionStarts.clear()
        lastLeisureTs.clear()
        foregroundAccruedCategory = null
        mediaLastTick.clear()
    }

    private fun sessionElapsedFor(cat: String, now: Double): Double =
        sessionStarts[cat]?.let { maxOf(0.0, now - it) } ?: 0.0

    private fun mediaKey(info: MediaPlaybackInfo): String =
        MEDIA_KEY_PREFIX + "\u0001" + info.packageName.lowercase().trim() + "\u0001" +
            normalizeTitle(info.title).replace('\u0001', ' ') + "\u0001" +
            normalizeTitle(info.artist).replace('\u0001', ' ')

    private fun mediaWindow(info: MediaPlaybackInfo): ForegroundInfo = ForegroundInfo(
        packageName = info.packageName,
        appLabel = info.displayName,
        title = info.displayTitle,
        className = "media",
        pageUrl = "",
        contentSignature = "",
    )

    private fun computeTtl(verdict: Verdict, pkg: String, hasPageKey: Boolean, signatureBlank: Boolean, cfg: StrictorConfig, policy: Policy): Double {
        val mon = cfg.monitor
        val cat = verdict.category
        val p = pkg.lowercase()
        val leisure = Categories.isLeisure(policy, cat)
        if (leisure && verdict.confidence < LEISURE_BORDERLINE_CONFIDENCE) return mon.cacheTtlBrowserSeconds.toDouble()
        if (p in BROWSER_PACKAGES) {
            // A page-specific key already invalidates the entry on navigation. When the address bar is not
            // readable (e.g. fullscreen video) keep browser entries short so tab/page switches cannot reuse
            // a stale verdict from the previous page for minutes.
            if (!hasPageKey) return mon.cacheTtlBrowserSeconds.toDouble()
            // Low-confidence neutral in a browser is almost always a loading/blank/ambiguous page:
            // retry soon instead of caching it for minutes.
            if (cat == "neutral" && verdict.confidence < 0.6) return 3.0
            val base = when {
                cat == "gaming" -> mon.cacheTtlGamingSeconds.toDouble()
                leisure -> mon.cacheTtlEntertainmentSeconds.toDouble()
                cat == "work" || cat == "education" -> mon.cacheTtlWorkSeconds.toDouble()
                else -> mon.cacheTtlNeutralSeconds.toDouble()
            }
            // No meaningful page texts yet: likely a loading splash or a canvas page. Never cache it for minutes.
            return if (signatureBlank) minOf(base, 5.0) else base
        }
        if (cat == "gaming") return mon.cacheTtlGamingSeconds.toDouble()
        if (leisure) return mon.cacheTtlEntertainmentSeconds.toDouble()
        if (cat == "work" || cat == "education") return mon.cacheTtlWorkSeconds.toDouble()
        return mon.cacheTtlNeutralSeconds.toDouble()
    }

    private fun cachePut(key: String, verdict: Verdict, ttl: Double, now: Double, signature: String = "") {
        cache.remove(key)
        cache[key] = CacheEntry(key.split("\u0001"), verdict.copy(ts = now), now + ttl, ttl, signature.take(900))
        while (cache.size > 500) {
            val first = cache.keys.first()
            cache.remove(first)
        }
        persistCache()
    }

    private fun apiFailure(cfg: StrictorConfig, msg: String, now: Double) {
        if (outageStarted == null) outageStarted = now
        apiFailCount++
        val delay = minOf(cfg.failClosed.backoffMaxSeconds, cfg.failClosed.backoffInitialSeconds * Math.pow(2.0, minOf(apiFailCount - 1, 8).toDouble()))
        apiBackoffUntil = now + delay
        apiOk = false
        lastError = msg
    }

    private fun apiSuccess() {
        outageStarted = null
        apiBackoffUntil = 0.0
        apiFailCount = 0
        apiOk = true
        lastError = null
    }

    private sealed class AiResult {
        data class Ok(val verdict: Verdict, val source: String) : AiResult()
        data class Offline(val error: String) : AiResult()
    }

    private suspend fun resolveAi(cfg: StrictorConfig, win: ForegroundInfo, st: AppState, key: String, entry: CacheEntry?, now: Double): AiResult {
        val grace = outageStarted != null && (now - outageStarted!!) < cfg.failClosed.graceSeconds
        if (now < apiBackoffUntil) {
            if (grace && entry != null) return AiResult.Ok(entry.verdict.copy(source = "stale"), "stale")
            if (grace) return AiResult.Ok(Verdict(category = "neutral", source = "unverified", ts = now, confidence = 0.0), "unverified")
            return AiResult.Offline(lastError ?: "DeepSeek API недоступен")
        }
        return try {
            val verdict = classify(win, st, now)
            firstSeenBlankAt.remove(key)
            val ttl = computeTtl(verdict, win.packageName, win.pageUrl.isNotBlank(), win.contentSignature.isBlank(), cfg, st.policy)
            // short neutral loading retries handled in computeTtl; nothing else here
            cachePut(key, verdict, ttl, now, win.contentSignature)
            apiSuccess()
            AiResult.Ok(verdict.copy(source = "api"), "api")
        } catch (e: Exception) {
            val msg = (e as? DeepSeekException)?.userMessage() ?: e.message ?: "classification error"
            apiFailure(cfg, msg, now)
            val grace2 = (now - (outageStarted ?: now)) < cfg.failClosed.graceSeconds
            when {
                grace2 && entry != null -> AiResult.Ok(entry.verdict.copy(source = "stale"), "stale")
                grace2 -> AiResult.Ok(Verdict(category = "neutral", source = "unverified", ts = now, confidence = 0.0), "unverified")
                else -> AiResult.Offline(msg)
            }
        }
    }

    private suspend fun resolveMediaAi(cfg: StrictorConfig, media: MediaPlaybackInfo, st: AppState, key: String, entry: CacheEntry?, now: Double): AiResult {
        val grace = outageStarted != null && (now - outageStarted!!) < cfg.failClosed.graceSeconds
        if (now < apiBackoffUntil) {
            if (grace && entry != null) return AiResult.Ok(entry.verdict.copy(source = "stale"), "stale")
            if (grace) return AiResult.Ok(Verdict(category = "neutral", source = "unverified", ts = now, confidence = 0.0), "unverified")
            return AiResult.Offline(lastError ?: "DeepSeek API недоступен")
        }
        return try {
            val verdict = classifyMedia(media, st, now)
            val ttl = computeTtl(verdict, media.packageName, hasPageKey = false, signatureBlank = false, cfg, st.policy)
            cachePut(key, verdict, ttl, now)
            apiSuccess()
            AiResult.Ok(verdict.copy(source = "api"), "api")
        } catch (e: Exception) {
            val msg = (e as? DeepSeekException)?.userMessage() ?: e.message ?: "classification error"
            apiFailure(cfg, msg, now)
            val grace2 = (now - (outageStarted ?: now)) < cfg.failClosed.graceSeconds
            when {
                grace2 && entry != null -> AiResult.Ok(entry.verdict.copy(source = "stale"), "stale")
                grace2 -> AiResult.Ok(Verdict(category = "neutral", source = "unverified", ts = now, confidence = 0.0), "unverified")
                else -> AiResult.Offline(msg)
            }
        }
    }

    private fun buildBlockRequest(decision: Decision, verdict: Verdict, win: ForegroundInfo, st: AppState, backgroundMedia: Boolean = false): BlockRequest {
        val cfg = st.config
        val quote = Quotes.pick(cfg.confirmation.quoteMinChars, cfg.confirmation.quoteMaxChars)
        return BlockRequest(
            decision = decision, verdict = verdict, window = win, offline = verdict.category == "offline",
            quote = quote, lockSeconds = cfg.overlay.lockSeconds,
            recheckDelaySeconds = cfg.overlay.recheckDelaySeconds,
            graceSeconds = cfg.failClosed.graceSeconds,
            categoryLabel = Categories.label(st.policy, verdict.category),
            backgroundMedia = backgroundMedia,
        )
    }

    suspend fun tick(win: ForegroundInfo?, idleSeconds: Double = 0.0, locked: Boolean = false): BlockRequest? {
        val now = clock()
        val st = stateProvider()
        val cfg = st.config
        val policy = st.policy
        val catSig = policy.categories.joinToString("|") { "${it.id}:${it.name}:${it.kind}" }
        if (categoriesSig != null && catSig != categoriesSig) {
            // Categories changed: cached verdicts may reference removed/renamed categories.
            cache.clear()
            persistCache()
            resetSession()
        }
        categoriesSig = catSig
        if (!st.runtime.enabled) {
            resetSession()
            setStatus(MonitorSnapshot(state = "off", updatedTs = now))
            return null
        }
        foregroundAccruedCategory = null
        val fgRequest = tickForeground(win, idleSeconds, locked, now, st)
        if (fgRequest != null) return fgRequest
        // Background music and PiP video keep counting even when the foreground app is trusted,
        // Strictor itself, the lock screen or another unrelated app.
        return tickMedia(now, st)
    }

    private suspend fun tickForeground(win: ForegroundInfo?, idleSeconds: Double, locked: Boolean, now: Double, st: AppState): BlockRequest? {
        val cfg = st.config
        val policy = st.policy
        if (win == null || win.packageName.isBlank()) {
            // Keep per-category sessions/media ticks: background playback may continue with no active window.
            lastKey = null
            lastTick = null
            setStatus(MonitorSnapshot(state = "idle", updatedTs = now))
            return null
        }
        if (locked) {
            lastTick = null
            setStatus(MonitorSnapshot(state = "idle", process = win.displayName, title = win.title))
            return null
        }
        val pkgL = win.packageName.trim().lowercase()
        val key = keyOf(pkgL, win.title, win.pageUrl)
        if (pkgL == ownPackage.trim().lowercase() || isLauncherPackage(pkgL)) {
            // Strictor's own UI and the system launcher (e.g. Pixel Launcher) are ignored:
            // keep the previous real check result instead of displaying them, and remember that
            // we left the previous app so re-entering a blocked app still gets the reopen grace.
            lastObservedKey = key
            lastKey = null
            lastTick = null
            return null
        }
        if (idleSeconds >= cfg.monitor.idleThresholdSeconds) {
            lastTick = null
            setStatus(MonitorSnapshot(state = "idle", detailCode = "inactive", process = win.displayName, title = win.title))
            return null
        }

        // Leaving and re-entering the same blocked app/tab: guarantee at least 5 seconds inside it
        // before closing/blocking again, so the user has time to close the problematic tab.
        val previousObserved = lastObservedKey
        lastObservedKey = key
        if (key == dismissedKey && previousObserved != key) {
            graceKey = key
            val reopenUntil = now + MIN_REOPEN_GRACE_SECONDS
            if (reopenUntil > graceUntil) graceUntil = reopenUntil
        }

        // Grace period after minimize/reopen: re-check this window after recheck_delay_seconds
        // (and never earlier than MIN_REOPEN_GRACE_SECONDS after the user re-entered it).
        if (graceKey == key) {
            if (now < graceUntil) {
                lastTick = null
                setStatus(MonitorSnapshot(
                    state = "grace", detailCode = "recheck", process = win.displayName, title = win.title,
                    reasonCode = "grace", recheckSeconds = maxOf(0, Math.round(graceUntil - now).toInt()),
                ))
                return null
            }
            graceKey = null
        }

        val trustedSet = cfg.monitor.trustedPackages.map { it.trim().lowercase() }.toSet()
        val verdict: Verdict
        val source: String
        if (pkgL in trustedSet) {
            verdict = Classifier.trustedVerdict(now)
            source = "trusted"
        } else {
            var entry = cache[key]
            if (entry != null) {
                // touch LRU
                cache.remove(key); cache[key] = entry
            }
            // Browser loading gate: the address bar may appear while the page still shows a splash/blank.
            // Wait briefly for readable page content instead of caching a wrong "loading" verdict.
            if (entry == null && pkgL in BROWSER_PACKAGES && PageKeys.isThinSignature(win.contentSignature)) {
                val first = firstSeenBlankAt.getOrPut(key) { now }
                if (now - first < BROWSER_LOADING_WAIT_SECONDS) {
                    lastTick = null
                    setStatus(MonitorSnapshot(
                        state = "monitoring", process = win.displayName, title = win.title,
                        decision = "allow", reasonCode = "loading", source = "local", confidence = 0.0,
                    ))
                    return null
                }
            }
            // SPA support: same URL, but the visible page texts changed substantially (inner navigation
            // without reload). Invalidate the cached verdict immediately and classify the new content.
            if (entry != null && entry.expiresAt > now && PageKeys.isMajorContentChange(entry.sig, win.contentSignature)) {
                val lastRecheck = lastSigRecheckAt[key] ?: 0.0
                if (now - lastRecheck >= SIGNATURE_RECHECK_COOLDOWN_SECONDS) {
                    lastSigRecheckAt[key] = now
                    cache.remove(key)
                    persistCache()
                    entry = null
                }
            }
            if (entry != null && entry.expiresAt > now) {
                verdict = entry.verdict.copy(source = "cache")
                source = "cache"
            } else {
                when (val ai = resolveAi(cfg, win, st, key, entry, now)) {
                    is AiResult.Offline -> {
                        resetSession()
                        val outageMin = (((now - (outageStarted ?: now)) / 60.0).toInt()).coerceAtLeast(0)
                        val params = buildJsonObject { put("outage_minutes", outageMin); put("error", lastError ?: "") }
                        val decision = Decision(false, "offline_lock", "offline", params)
                        val v = Verdict(category = "offline", confidence = 0.0, reason = ai.error, source = "offline", ts = now)
                        setStatus(MonitorSnapshot(
                            state = "blocked", process = win.displayName, title = win.title, activity = "", category = "offline",
                            confidence = 0.0, verdictReason = v.reason, source = "offline", decision = "block",
                            reasonCode = "offline_lock", reasonParams = params,
                        ))
                        synchronized(lock) { lastBlockKey = key }
                        stats.logEvent("offline_block", category = "offline", reason = "offline_lock", app = win.packageName, title = win.title, details = v.reason, ts = now)
                        return buildBlockRequest(decision, v, win, st)
                    }
                    is AiResult.Ok -> {
                        verdict = ai.verdict
                        source = ai.source
                    }
                }
            }
        }

        val cat = verdict.category
        val sessionElapsed = sessionElapsedFor(cat, now)
        var decision = PolicyEngine.evaluateDecision(cfg, policy, verdict, now, stats, sessionElapsed, cat)
        var accruing = false
        if (Categories.isLeisure(policy, cat) && decision.reasonCode != "low_confidence") {
            if (decision.allow) {
                var dt = 0.0
                if (lastKey == key && lastTick != null) dt = minOf(maxOf(0.0, now - lastTick!!), 2.5)
                if (dt > 0) {
                    stats.addUsage(cat, dt, now)
                    foregroundAccruedCategory = cat
                    val gap = cfg.monitor.sessionGapSeconds.toDouble()
                    val last = lastLeisureTs[cat]
                    if (last == null || (now - last) > gap) sessionStarts[cat] = now
                    lastLeisureTs[cat] = now
                    val se = maxOf(0.0, now - (sessionStarts[cat] ?: now))
                    decision = PolicyEngine.evaluateDecision(cfg, policy, verdict, now, stats, se, cat)
                } else {
                    val gap = cfg.monitor.sessionGapSeconds.toDouble()
                    val last = lastLeisureTs[cat]
                    if (last == null || (now - last) > gap) {
                        sessionStarts[cat] = now
                        lastLeisureTs[cat] = now
                        decision = PolicyEngine.evaluateDecision(cfg, policy, verdict, now, stats, 0.0, cat)
                    }
                }
                accruing = decision.allow
            }
            if (!decision.allow) {
                resetSession()
                setStatus(MonitorSnapshot(
                    state = "blocked", process = win.displayName, title = win.title, activity = verdict.activity,
                    category = cat, confidence = verdict.confidence, verdictReason = verdict.reason, source = source,
                    decision = "block", reasonCode = decision.reasonCode, reasonParams = decision.params,
                    remainingSeconds = decision.remainingSeconds,
                ))
                synchronized(lock) { lastBlockKey = key }
                stats.logEvent("blocked", category = cat, activity = verdict.activity, reason = decision.reasonCode, app = win.packageName, title = win.title, details = verdict.reason, ts = now)
                return buildBlockRequest(decision, verdict, win, st)
            }
        }
        if (!accruing) lastTick = null
        lastKey = key
        if (accruing) lastTick = now
        setStatus(MonitorSnapshot(
            state = "monitoring", process = win.displayName, title = win.title, activity = verdict.activity,
            category = cat, confidence = verdict.confidence, verdictReason = verdict.reason, source = source,
            decision = if (decision.allow) "allow" else "block", reasonCode = decision.reasonCode,
            reasonParams = decision.params, remainingSeconds = decision.remainingSeconds,
        ))
        return null
    }

    /**
     * Accounts for currently playing media sessions (background music, PiP video) independently of
     * the foreground app. Each leisure category accrues wall-clock playback time and is evaluated by
     * the same policy engine; a violation returns a background-media BlockRequest so the service can
     * pause the player and show the guard overlay.
     */
    private suspend fun tickMedia(now: Double, st: AppState): BlockRequest? {
        val cfg = st.config
        val policy = st.policy
        val all = runCatching { mediaProvider() }.getOrDefault(emptyList())
        val own = ownPackage.lowercase()
        // Media is always classified regardless of the app it was launched from:
        // trusted packages are trusted for foreground work, not for playing leisure media.
        val active = all.filter {
            val p = it.packageName.trim().lowercase()
            p.isNotEmpty() && p != own
        }
        if (active.isEmpty()) {
            mediaLastTick.clear()
            return null
        }
        val activeKeys = active.map { mediaKey(it) }.toSet()
        mediaLastTick.keys.retainAll(activeKeys)
        val handled = mutableSetOf<String>()
        foregroundAccruedCategory?.let { handled.add(it) }

        for (media in active) {
            val mkey = mediaKey(media)
            var entry = cache[mkey]
            if (entry != null) {
                // touch LRU
                cache.remove(mkey); cache[mkey] = entry
            }
            val verdict: Verdict
            val source: String
            if (entry != null && entry.expiresAt > now) {
                verdict = entry.verdict.copy(source = "cache")
                source = "cache"
            } else {
                when (val ai = resolveMediaAi(cfg, media, st, mkey, entry, now)) {
                    is AiResult.Offline -> {
                        resetSession()
                        val outageMin = (((now - (outageStarted ?: now)) / 60.0).toInt()).coerceAtLeast(0)
                        val params = buildJsonObject { put("outage_minutes", outageMin); put("error", lastError ?: "") }
                        val decision = Decision(false, "offline_lock", "offline", params)
                        val v = Verdict(category = "offline", confidence = 0.0, reason = ai.error, source = "offline", ts = now)
                        setStatus(MonitorSnapshot(
                            state = "blocked", process = media.displayName, title = media.displayTitle, activity = "", category = "offline",
                            confidence = 0.0, verdictReason = v.reason, source = "offline", decision = "block",
                            reasonCode = "offline_lock", reasonParams = params,
                        ))
                        synchronized(lock) { lastBlockKey = mkey }
                        stats.logEvent("offline_block", category = "offline", reason = "offline_lock", app = media.packageName, title = media.displayTitle, details = v.reason, ts = now)
                        return buildBlockRequest(decision, v, mediaWindow(media), st, backgroundMedia = true)
                    }
                    is AiResult.Ok -> {
                        verdict = ai.verdict
                        source = ai.source
                    }
                }
            }

            val cat = verdict.category
            val mwin = mediaWindow(media)
            val leisure = Categories.isLeisure(policy, cat)
            val sessionElapsed = sessionElapsedFor(cat, now)
            var decision = PolicyEngine.evaluateDecision(cfg, policy, verdict, now, stats, sessionElapsed, cat)
            if (leisure && decision.reasonCode != "low_confidence") {
                if (decision.allow) {
                    if (cat !in handled) {
                        val lastSeen = mediaLastTick[mkey]
                        val dt = if (lastSeen != null) minOf(maxOf(0.0, now - lastSeen), 2.5) else 0.0
                        if (dt > 0) {
                            stats.addUsage(cat, dt, now)
                            handled.add(cat)
                            val gap = cfg.monitor.sessionGapSeconds.toDouble()
                            val last = lastLeisureTs[cat]
                            if (last == null || (now - last) > gap) sessionStarts[cat] = now
                            lastLeisureTs[cat] = now
                            val se = maxOf(0.0, now - (sessionStarts[cat] ?: now))
                            decision = PolicyEngine.evaluateDecision(cfg, policy, verdict, now, stats, se, cat)
                        } else {
                            val gap = cfg.monitor.sessionGapSeconds.toDouble()
                            val last = lastLeisureTs[cat]
                            if (last == null || (now - last) > gap) {
                                sessionStarts[cat] = now
                                lastLeisureTs[cat] = now
                                decision = PolicyEngine.evaluateDecision(cfg, policy, verdict, now, stats, 0.0, cat)
                            }
                        }
                    }
                    // Remember the tick even when the foreground already counted this category, so leaving
                    // the foreground app continues accumulating the background playback seamlessly.
                    mediaLastTick[mkey] = now
                }
                if (!decision.allow) {
                    resetSession()
                    setStatus(MonitorSnapshot(
                        state = "blocked", process = media.displayName, title = media.displayTitle, activity = verdict.activity,
                        category = cat, confidence = verdict.confidence, verdictReason = verdict.reason, source = source,
                        decision = "block", reasonCode = decision.reasonCode, reasonParams = decision.params,
                        remainingSeconds = decision.remainingSeconds,
                    ))
                    synchronized(lock) { lastBlockKey = mkey }
                    stats.logEvent("blocked", category = cat, activity = verdict.activity, reason = decision.reasonCode, app = media.packageName, title = media.displayTitle, details = verdict.reason, ts = now)
                    return buildBlockRequest(decision, verdict, mwin, st, backgroundMedia = true)
                }
            }
            setStatus(MonitorSnapshot(
                state = "monitoring", process = media.displayName, title = media.displayTitle, activity = verdict.activity,
                category = cat, confidence = verdict.confidence, verdictReason = verdict.reason, source = source,
                decision = if (decision.allow) "allow" else "block", reasonCode = decision.reasonCode,
                reasonParams = decision.params, remainingSeconds = decision.remainingSeconds,
            ))
        }
        return null
    }

    fun overlayClosed(action: String) {
        resetSession()
        val now = clock()
        if (action == "minimize" && lastBlockKey != null) {
            graceKey = lastBlockKey
            dismissedKey = lastBlockKey
            lastObservedKey = null
            val delay = runCatching { stateProvider().config.overlay.recheckDelaySeconds.toDouble() }.getOrDefault(10.0)
            graceUntil = now + delay
            setStatus(MonitorSnapshot(state = "grace", detailCode = "recheck", reasonCode = "grace", recheckSeconds = delay.toInt()))
        } else {
            if (action == "kill" && graceKey == lastBlockKey) graceKey = null
            setStatus(MonitorSnapshot(state = "monitoring", reasonCode = ""))
        }
    }

    companion object {
        /** Minimum time the user gets inside a re-opened blocked app/tab before it is closed again. */
        const val MIN_REOPEN_GRACE_SECONDS = 5.0
        /** Minimum interval between SPA-signature driven reclassifications of the same URL. */
        const val SIGNATURE_RECHECK_COOLDOWN_SECONDS = 2.0
        /** How long a freshly opened browser URL with no readable page texts waits for the page to render. */
        const val BROWSER_LOADING_WAIT_SECONDS = 2.0
        /** Cache-key prefix for media playback verdicts (distinguishes them from foreground windows). */
        const val MEDIA_KEY_PREFIX = "@media"
    }
}
