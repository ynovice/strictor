package com.strictor.mobile

import com.strictor.mobile.core.*
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import java.time.LocalDate

class MonitorEngineTest {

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

    private class Clock(var now: Double) : () -> Double {
        override fun invoke(): Double = now
    }

    private fun ts(y: Int, m: Int, d: Int, hh: Int = 12, mm: Int = 0): Double =
        java.time.ZonedDateTime.of(y, m, d, hh, mm, 0, 0, java.time.ZoneId.systemDefault()).toInstant().toEpochMilli() / 1000.0

    private fun win(pkg: String, title: String = "", label: String = "App") = ForegroundInfo(pkg, label, title, "$pkg.MainActivity")

    private fun verdict(category: String, confidence: Double = 0.95, activity: String = "activity"): Verdict =
        Verdict(activity = activity, category = category, confidence = confidence, reason = "test", source = "api")

    private fun blockedState(allowance: Allowances = Allowances(), now: Double): AppState {
        val cfg = StrictorConfig(failClosed = FailClosedConfig(graceSeconds = 300, backoffInitialSeconds = 5.0, backoffMaxSeconds = 60.0))
        val policy = Policy(protectedHours = emptyList(), allowances = allowance)
        return AppState(config = cfg, policy = policy, runtime = RuntimeState(mode = "demo", enabled = true, createdAt = "2026-01-01T00:00:00Z"))
    }

    @Test fun `trusted package is allowed without AI call`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val clock = Clock(now)
        val usage = FakeUsage()
        val st = blockedState(now = now)
        var calls = 0
        val statuses = mutableListOf<MonitorSnapshot>()
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = clock,
            classify = { _, _, _ -> calls++; verdict("entertainment") },
            onStatus = { statuses.add(it) },
        )
        val req = engine.tick(win("Com.Android.SystemUI", "Notification shade"))
        assertNull(req)
        assertEquals(0, calls)
        assertEquals("monitoring", engine.snapshot().state)
        assertEquals("trusted", engine.snapshot().source)
        assertEquals("allow", engine.snapshot().decision)
        assertTrue(usage.events.isEmpty())
        assertTrue(statuses.isNotEmpty())
    }

    @Test fun `own package and null window do not classify`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val usage = FakeUsage()
        var calls = 0
        val engine = MonitorEngine(
            stateProvider = { blockedState(now = now) }, stats = usage, clock = { now },
            classify = { _, _, _ -> calls++; verdict("gaming") },
        )
        assertNull(engine.tick(win("com.strictor.mobile", "", "Strictor")))
        assertNotEquals("own_ui", engine.snapshot().state)
        assertEquals("", engine.snapshot().process)
        assertEquals("", engine.snapshot().title)
        assertNull(engine.tick(null))
        assertEquals("idle", engine.snapshot().state)
        assertNull(engine.tick(win("com.example.game"), idleSeconds = 500.0))
        assertEquals("idle", engine.snapshot().state)
        assertEquals("inactive", engine.snapshot().detailCode)
        assertNull(engine.tick(win("com.example.game"), locked = true))
        assertEquals("idle", engine.snapshot().state)
        assertEquals(0, calls)
    }

    @Test fun `own app and Pixel Launcher do not replace the last check result`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val usage = FakeUsage()
        var calls = 0
        val engine = MonitorEngine(
            stateProvider = { blockedState(now = now) }, stats = usage, clock = { now },
            classify = { _, _, _ -> calls++; verdict("work", activity = "Document") },
        )
        val docs = win("com.example.docs", "Docs", "Docs")
        assertNull(engine.tick(docs))
        val before = engine.snapshot()
        assertEquals("monitoring", before.state)
        assertEquals("Docs", before.process)
        assertEquals(1, calls)

        // Opening Strictor itself keeps the previous real check result and shows nothing about Strictor.
        assertNull(engine.tick(win(STRICTOR_PACKAGE, "Strictor", "Strictor")))
        assertEquals(before, engine.snapshot())
        assertNotEquals("Strictor", engine.snapshot().process)
        assertEquals(1, calls)

        // Going to the Pixel Launcher home screen also keeps the previous real check result.
        assertNull(engine.tick(win("com.google.android.apps.nexuslauncher", "Home", "Pixel Launcher")))
        assertEquals("Docs", engine.snapshot().process)
        assertEquals("Docs", engine.snapshot().title)
        assertEquals("monitoring", engine.snapshot().state)
        assertNotEquals("Pixel Launcher", engine.snapshot().process)
        assertEquals(1, calls)
        assertTrue(usage.events.isEmpty())
    }

    @Test fun `disallowed leisure app returns block request and logs event`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val usage = FakeUsage()
        val engine = MonitorEngine(
            stateProvider = { blockedState(now = now) }, stats = usage, clock = { now },
            classify = { _, _, _ -> verdict("entertainment", activity = "watching shorts") },
        )
        val req = engine.tick(win("com.zhiliaoapp.musically", "TikTok", "TikTok"))
        assertNotNull(req)
        req!!
        assertFalse(req.offline)
        assertEquals("no_allowance", req.decision.reasonCode)
        assertEquals("entertainment", req.decision.category)
        assertEquals("TikTok", req.window.appLabel)
        assertEquals("TikTok", req.window.title)
        assertEquals(5, req.lockSeconds)
        assertEquals(10, req.recheckDelaySeconds)
        assertEquals(300, req.graceSeconds)
        assertTrue(req.quote.text.length in 30..180)
        assertEquals("blocked", engine.snapshot().state)
        assertEquals("block", engine.snapshot().decision)
        assertEquals(1, usage.events.count { it.kind == "blocked" })
        assertEquals("no_allowance", usage.events.first().reason)
        assertTrue(usage.buckets.isEmpty())
    }

    @Test fun `allowed gaming accrues usage and blocks at daily limit`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val clock = Clock(now)
        val usage = FakeUsage()
        // seed 3594 seconds used today => 6 seconds remaining
        usage.buckets.add(Triple(now - 3600, "gaming", 3594.0))
        val st = blockedState(Allowances(gaming = Allowance(dailyMinutes = 60, sessionMinutes = 120)), now)
        var calls = 0
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = clock,
            classify = { _, _, _ -> calls++; verdict("gaming", activity = "playing") },
        )
        val w = win("com.example.game", "Game")
        assertNull(engine.tick(w)) // first tick: starts session, 0 dt, allow
        assertEquals("monitoring", engine.snapshot().state)
        assertEquals("allow", engine.snapshot().decision)
        assertEquals("allowed_allowance", engine.snapshot().reasonCode)

        clock.now = now + 2
        assertNull(engine.tick(w))
        clock.now = now + 4
        assertNull(engine.tick(w))
        clock.now = now + 6
        val req = engine.tick(w)
        assertNotNull(req)
        assertEquals("daily_limit", req!!.decision.reasonCode)
        assertEquals(1, calls) // verdict came from cache
        assertEquals("cache", engine.snapshot().source)
        val accrued = usage.buckets.drop(1).sumOf { it.third }
        assertEquals(6.0, accrued, 0.001)
        assertEquals(1, usage.events.count { it.kind == "blocked" })
        assertEquals("daily_limit", usage.events.first().reason)
    }

    @Test fun `cache is reused within ttl and refreshed after expiry`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val clock = Clock(now)
        val usage = FakeUsage()
        val st = blockedState(Allowances(entertainment = Allowance(120, sessionMinutes = 120)), now)
        var calls = 0
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = clock,
            classify = { _, _, _ -> calls++; verdict("entertainment", confidence = 0.95, activity = "video") },
        )
        val w = win("com.google.android.youtube", "Video")
        assertNull(engine.tick(w))
        assertEquals(1, calls)
        assertEquals("api", engine.snapshot().source)
        clock.now = now + 30
        assertNull(engine.tick(w))
        assertEquals(1, calls)
        assertEquals("cache", engine.snapshot().source)
        // entertainment TTL is 600s from the moment of classification
        clock.now = now + 601
        assertNull(engine.tick(w))
        assertEquals(2, calls)
        assertEquals("api", engine.snapshot().source)
    }

    @Test fun `outage within grace allows neutral or stale cache and then fail-closes`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val clock = Clock(now)
        val usage = FakeUsage()
        val st = blockedState(now = now) // no allowance for leisure
        var mode = "work"
        var calls = 0
        val expiredEntry = CacheEntry(
            key = listOf("com.example.cached", "Cached"),
            verdict = verdict("work").copy(ts = now - 1000),
            expiresAt = now - 1, ttl = 300.0,
        )
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = clock,
            classify = { _, _, _ ->
                calls++
                if (mode == "fail") throw DeepSeekException("network down", status = 0, code = "network")
                verdict(mode)
            },
            cacheLoader = { listOf(expiredEntry) },
        )
        val w = win("com.example.reader", "Reader")
        // work verdict cached with 300s TTL
        assertNull(engine.tick(w))
        assertEquals("monitoring", engine.snapshot().state)
        // advance past cache TTL, API is down: new package has no cache -> unverified neutral during grace
        clock.now = now + 400
        mode = "fail"
        val w2 = win("com.example.other", "Other")
        assertNull(engine.tick(w2))
        assertEquals("monitoring", engine.snapshot().state)
        assertEquals("unverified", engine.snapshot().source)
        assertFalse(engine.snapshot().apiOk)
        assertNotNull(engine.snapshot().apiError)

        // an expired cached work entry is served stale during grace
        val w3 = win("com.example.cached", "Cached")
        clock.now = now + 410
        assertNull(engine.tick(w3))
        assertEquals("monitoring", engine.snapshot().state)
        assertEquals("stale", engine.snapshot().source)

        // 320s after the outage began (grace = 300s) the stale entry no longer helps -> fail-closed
        clock.now = now + 720
        val req = engine.tick(w3)
        assertNotNull(req)
        req!!
        assertTrue(req.offline)
        assertEquals("offline_lock", req.decision.reasonCode)
        assertEquals("offline", req.decision.category)
        assertEquals("blocked", engine.snapshot().state)
        assertEquals("offline", engine.snapshot().category)
        assertTrue(usage.events.any { it.kind == "offline_block" })
        assertTrue(usage.events.any { it.kind == "blocked" } == false)
        // graceSeconds from config is carried to the overlay
        assertEquals(300, req.graceSeconds)
    }

    @Test fun `outage within grace serves stale cache entry instead of failing`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val clock = Clock(now)
        val usage = FakeUsage()
        val st = blockedState(now = now)
        var fail = false
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = clock,
            classify = { _, _, _ ->
                if (fail) throw DeepSeekException("network down", status = 0, code = "network")
                verdict("work")
            },
        )
        val w = win("com.example.docs", "Docs")
        assertNull(engine.tick(w))
        // work TTL = 300s; expire cache and fail the API on the same tick
        clock.now = now + 310
        fail = true
        assertNull(engine.tick(w))
        assertEquals("monitoring", engine.snapshot().state)
        assertEquals("stale", engine.snapshot().source)
        assertFalse(engine.snapshot().apiOk)
        assertTrue(usage.events.none { it.kind == "offline_block" })
    }

    @Test fun `browser cache is keyed by page url so a tutorial tab is reclassified`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val clock = Clock(now)
        val usage = FakeUsage()
        val st = blockedState(now = now) // entertainment is completely forbidden
        var calls = 0
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = clock,
            classify = { w, _, _ ->
                calls++
                if (w.pageUrl.contains("v=AAA")) verdict("entertainment", confidence = 0.62, activity = "video A")
                else verdict("education", confidence = 0.9, activity = "Python course")
            },
        )
        val videoA = ForegroundInfo(
            "org.mozilla.firefox", "Firefox", "Video A", "",
            "m.youtube.com/watch?v=AAA&t=40s", "T:Video A\nWar Thunder танки геймплей видео",
        )
        assertNotNull(engine.tick(videoA))
        assertEquals(1, calls)

        // Same page with other volatile params (t=...) must reuse the cached verdict, not call AI again.
        clock.now = now + 5
        assertNotNull(engine.tick(videoA.copy(pageUrl = "m.youtube.com/watch?v=AAA&t=99s&pp=xyz")))
        assertEquals(1, calls)

        // User switches the tab to an educational Python lesson: new URL => fresh classification, allowed.
        clock.now = now + 8
        val lesson = ForegroundInfo(
            "org.mozilla.firefox", "Firefox", "Python — полный курс", "",
            "m.youtube.com/watch?v=BBB", "T:Python — полный курс\nPython полный курс уроки программирования",
        )
        assertNull(engine.tick(lesson))
        assertEquals(2, calls)
        assertEquals("education", engine.snapshot().category)
        assertEquals("monitoring", engine.snapshot().state)

        // Staying on the lesson uses the cache for that page.
        clock.now = now + 12
        assertNull(engine.tick(lesson))
        assertEquals(2, calls)
        assertEquals("cache", engine.snapshot().source)
    }

    @Test fun `re-entering the same tab gives at least five seconds before blocking again`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val clock = Clock(now)
        val usage = FakeUsage()
        val base = blockedState(now = now)
        // recheck_delay_seconds = 0 isolates the 5-second re-entry guarantee.
        val st = base.copy(config = base.config.copy(overlay = OverlayConfig(lockSeconds = 5, recheckDelaySeconds = 0)))
        var calls = 0
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = clock,
            classify = { _, _, _ -> calls++; verdict("gaming", confidence = 0.95, activity = "War Thunder") },
        )
        val game = win("com.example.game", "Game")
        val launcher = ForegroundInfo("com.google.android.apps.nexuslauncher", "Pixel Launcher", "Home", "")

        // First opening: blocked immediately.
        val first = engine.tick(game)
        assertNotNull(first)
        assertEquals(1, calls)

        // "Свернуть": grace starts; HOME -> launcher is ignored and does not overwrite the status.
        engine.overlayClosed("minimize")
        clock.now = now + 1
        assertNull(engine.tick(launcher))
        assertEquals("grace", engine.snapshot().state)
        assertEquals("", engine.snapshot().process)
        assertNotEquals("Pixel Launcher", engine.snapshot().process)

        // User reopens the same app/tab 20 seconds later: must get a fresh 5-second grace.
        clock.now = now + 20
        assertNull(engine.tick(game))
        assertEquals("grace", engine.snapshot().state)
        val recheck = engine.snapshot().recheckSeconds ?: 0
        assertTrue("recheckSeconds=$recheck", recheck in 4..5)

        clock.now = now + 24.9
        assertNull(engine.tick(game))
        assertEquals("grace", engine.snapshot().state)

        // Once 5 seconds in the reopened tab have passed, the cached verdict blocks again without an AI call.
        clock.now = now + 25.1
        val second = engine.tick(game)
        assertNotNull(second)
        assertEquals(1, calls)
        assertEquals(2, usage.events.count { it.kind == "blocked" })
    }

    @Test fun `spa content change under the same url is reclassified`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val clock = Clock(now)
        val usage = FakeUsage()
        val st = blockedState(now = now) // leisure is fully forbidden
        var calls = 0
        val lessonSig = "T:Python — полный курс\nPython полный курс уроки программирования функции списки словари"
        val memeSig = "T:Смешные коты\nСмешные коты приколы мемы реакции стрим нарезка"
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = clock,
            classify = { w, _, _ ->
                calls++
                if (w.contentSignature.contains("Python")) verdict("education", confidence = 0.9, activity = "Python course")
                else verdict("entertainment", confidence = 0.9, activity = "Cats memes")
            },
        )
        val url = "react.app/feed"
        val pageA = ForegroundInfo("org.mozilla.firefox", "Firefox", "Python — полный курс", "", url, lessonSig)
        assertNull(engine.tick(pageA))
        assertEquals(1, calls)
        assertEquals("education", engine.snapshot().category)

        // Minor text change (a new like/comment label) keeps the cached verdict: no extra AI call.
        clock.now = now + 5
        assertNull(engine.tick(pageA.copy(contentSignature = lessonSig + " лайк")))
        assertEquals(1, calls)

        // Same URL and title, but the SPA swapped to completely different content: reclassify -> block.
        clock.now = now + 8
        val pageB = pageA.copy(contentSignature = memeSig)
        val req = engine.tick(pageB)
        assertNotNull(req)
        assertEquals(2, calls)
        assertEquals("entertainment", req!!.decision.category)
        assertEquals("no_allowance", req.decision.reasonCode)
        assertEquals(1, usage.events.count { it.kind == "blocked" })
    }

    @Test fun `browser loading splash is not cached as the final verdict`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val clock = Clock(now)
        val usage = FakeUsage()
        val st = blockedState(now = now) // entertainment is fully forbidden
        var calls = 0
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = clock,
            classify = { w, _, _ ->
                calls++
                if (w.contentSignature.isBlank()) verdict("neutral", confidence = 0.3, activity = "Firefox splash")
                else verdict("entertainment", confidence = 0.9, activity = "War Thunder gameplay")
            },
        )
        val loading = ForegroundInfo("org.mozilla.firefox", "Firefox", "Firefox", "", "m.youtube.com/watch?v=XXX", "")
        // While the page has no readable texts, wait briefly instead of classifying the splash screen.
        assertNull(engine.tick(loading))
        assertEquals(0, calls)
        assertEquals("loading", engine.snapshot().reasonCode)

        clock.now = now + 1.0
        assertNull(engine.tick(loading))
        assertEquals(0, calls)

        // Still no texts after the 2s wait window: classify anyway (e.g. canvas/fullscreen page).
        clock.now = now + 2.1
        assertNull(engine.tick(loading))
        assertEquals(1, calls)
        assertEquals("neutral", engine.snapshot().category)

        // Page content finally appears under the same URL: invalidate the loading verdict and block.
        clock.now = now + 2.9
        val loaded = loading.copy(title = "War Thunder", contentSignature = "T:War Thunder\nWar Thunder танки геймплей видео")
        val req = engine.tick(loaded)
        assertNotNull(req)
        assertEquals(2, calls)
        assertEquals("entertainment", req!!.decision.category)
        assertEquals("no_allowance", req.decision.reasonCode)
    }

    @Test fun `stub loading signature is retried quickly and reclassified when content grows`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val clock = Clock(now)
        val usage = FakeUsage()
        val st = blockedState(now = now) // leisure is fully forbidden
        var calls = 0
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = clock,
            classify = { w, _, _ ->
                calls++
                if (w.contentSignature.trim().length < 20) verdict("neutral", confidence = 0.3, activity = "YouTube loading")
                else verdict("entertainment", confidence = 0.9, activity = "Music video")
            },
        )
        // Loading screen exposes only the app name as text -> thin signature, classify returns neutral 0.3.
        val stub = ForegroundInfo("org.mozilla.firefox", "Firefox", "Firefox", "", "m.youtube.com/watch?v=RICK", "Firefox")
        clock.now = now
        assertNull(engine.tick(stub)) // loading gate first tick
        clock.now = now + 2.1
        assertNull(engine.tick(stub)) // after 2s wait: classified as neutral loading
        assertEquals(1, calls)
        assertEquals("neutral", engine.snapshot().category)

        // Real page renders (stub -> rich signature): must invalidate immediately, not wait 240s.
        clock.now = now + 2.8
        val page = stub.copy(title = "Rick Astley", contentSignature = "T:Rick Astley\nNever Gonna Give You Up music video official clip")
        val req = engine.tick(page)
        assertNotNull(req)
        assertEquals(2, calls)
        assertEquals("entertainment", req!!.decision.category)
    }

    @Test fun `minimize grace rechecks after configured delay`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val clock = Clock(now)
        val usage = FakeUsage()
        val st = blockedState(now = now)
        var calls = 0
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = clock,
            classify = { _, _, _ -> calls++; verdict("gaming") },
        )
        val w = win("com.example.game", "Game")
        val first = engine.tick(w)
        assertNotNull(first)
        assertEquals(1, calls)
        // user minimized -> recheck after overlay.recheckDelaySeconds (10s)
        engine.overlayClosed("minimize")
        clock.now = now + 3
        assertNull(engine.tick(w))
        assertEquals("grace", engine.snapshot().state)
        assertEquals("recheck", engine.snapshot().detailCode)
        assertEquals(1, calls)
        clock.now = now + 11
        val second = engine.tick(w)
        assertNotNull(second)
        // second attempt uses the cached verdict, so AI is not called again
        assertEquals(1, calls)
    }

    @Test fun `background music keeps accruing after leaving the app`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val clock = Clock(now)
        val usage = FakeUsage()
        val st = blockedState(Allowances(music = Allowance(60, sessionMinutes = 60)), now)
        val track = MediaPlaybackInfo("ru.yandex.music", "Яндекс Музыка", "Трек", "Исполнитель")
        var playing = true
        var fgCalls = 0
        var mediaCalls = 0
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = clock,
            classify = { _, _, _ -> fgCalls++; verdict("music", activity = "music app") },
            classifyMedia = { _, _, _ -> mediaCalls++; verdict("music", activity = "track plays") },
            mediaProvider = { if (playing) listOf(track) else emptyList() },
        )
        val yandex = win("ru.yandex.music", "Яндекс Музыка", "Яндекс Музыка")
        val launcher = win("com.google.android.apps.nexuslauncher", "Pixel Launcher", "Pixel Launcher")

        // Foreground first tick: opens the music app, playback begins.
        assertNull(engine.tick(yandex))
        assertEquals(1, fgCalls)
        assertEquals(1, mediaCalls)

        // User immediately leaves to the home screen; the track keeps playing in the background.
        clock.now = now + 2
        assertNull(engine.tick(launcher))
        clock.now = now + 4
        assertNull(engine.tick(launcher))
        assertEquals(4.0, usage.buckets.sumOf { it.third }, 0.001)
        assertEquals(1, mediaCalls) // media verdict is cached by package/title/artist
        assertEquals(1, fgCalls) // trusted launcher does not call AI

        // Pausing playback stops accounting.
        playing = false
        clock.now = now + 8
        assertNull(engine.tick(launcher))
        assertEquals(4.0, usage.buckets.sumOf { it.third }, 0.001)
    }

    @Test fun `background music hits daily limit and returns background block request`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val clock = Clock(now)
        val usage = FakeUsage()
        usage.buckets.add(Triple(now - 100, "music", 3598.0))
        val st = blockedState(Allowances(music = Allowance(60, sessionMinutes = 60)), now)
        val track = MediaPlaybackInfo("ru.yandex.music", "Яндекс Музыка", "Трек", "Исполнитель")
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = clock,
            classify = { _, _, _ -> verdict("work") },
            classifyMedia = { _, _, _ -> verdict("music", activity = "track plays") },
            mediaProvider = { listOf(track) },
        )
        val launcher = win("com.google.android.apps.nexuslauncher", "Pixel Launcher", "Pixel Launcher")
        assertNull(engine.tick(launcher))
        assertEquals("monitoring", engine.snapshot().state)
        assertEquals("music", engine.snapshot().category)

        clock.now = now + 2
        val req = engine.tick(launcher)
        assertNotNull(req)
        req!!
        assertTrue(req.backgroundMedia)
        assertEquals("daily_limit", req.decision.reasonCode)
        assertEquals("music", req.decision.category)
        assertEquals("ru.yandex.music", req.window.packageName)
        assertEquals("Трек — Исполнитель", req.window.title)
        assertEquals("Яндекс Музыка", req.window.appLabel)
        assertEquals("blocked", engine.snapshot().state)
        assertEquals(1, usage.events.count { it.kind == "blocked" && it.app == "ru.yandex.music" })
        assertEquals(3600.0, usage.buckets.sumOf { it.third }, 0.001)
    }

    @Test fun `locked screen still blocks active background media`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val usage = FakeUsage()
        val st = blockedState(now = now) // no allowances for leisure
        val track = MediaPlaybackInfo("ru.yandex.music", "Яндекс Музыка", "Трек", "Исполнитель")
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = { now },
            classify = { _, _, _ -> verdict("work") },
            classifyMedia = { _, _, _ -> verdict("music") },
            mediaProvider = { listOf(track) },
        )
        val req = engine.tick(win("ru.yandex.music", "Яндекс Музыка"), locked = true)
        assertNotNull(req)
        req!!
        assertTrue(req.backgroundMedia)
        assertEquals("no_allowance", req.decision.reasonCode)
        assertEquals("ru.yandex.music", req.window.packageName)
    }

    @Test fun `background media without allowance blocks immediately even on trusted screen`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val usage = FakeUsage()
        val st = blockedState(now = now) // no allowances, no protected hours
        val track = MediaPlaybackInfo("ru.yandex.music", "Яндекс Музыка", "Трек", "Исполнитель")
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = { now },
            classify = { _, _, _ -> verdict("work") },
            classifyMedia = { _, _, _ -> verdict("music") },
            mediaProvider = { listOf(track) },
        )
        val req = engine.tick(win("com.google.android.apps.nexuslauncher", "Pixel Launcher", "Pixel Launcher"))
        assertNotNull(req)
        req!!
        assertTrue(req.backgroundMedia)
        assertEquals("no_allowance", req.decision.reasonCode)
        assertTrue(usage.buckets.isEmpty())
        assertEquals(1, usage.events.count { it.kind == "blocked" && it.app == "ru.yandex.music" })
    }

    @Test fun `playing media is classified even when its app is in the trusted list`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val usage = FakeUsage()
        val base = blockedState(now = now)
        val st = base.copy(config = base.config.copy(monitor = base.config.monitor.copy(trustedPackages = listOf("org.telegram.messenger"))))
        val track = MediaPlaybackInfo("org.telegram.messenger", "Telegram", "Трек", "Исполнитель")
        var mediaCalls = 0
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = { now },
            classify = { _, _, _ -> verdict("work") },
            classifyMedia = { _, _, _ -> mediaCalls++; verdict("music") },
            mediaProvider = { listOf(track) },
        )
        val req = engine.tick(win("org.telegram.messenger", "Telegram", "Telegram"))
        assertNotNull(req)
        req!!
        assertTrue(req.backgroundMedia)
        assertEquals("no_allowance", req.decision.reasonCode)
        assertEquals("music", req.decision.category)
        assertEquals(1, mediaCalls)
    }

    @Test fun `telegram pip video counts while another app or telegram chat is foreground`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val clock = Clock(now)
        val usage = FakeUsage()
        val st = blockedState(Allowances(entertainment = Allowance(60, sessionMinutes = 60)), now)
        val pip = MediaPlaybackInfo("org.telegram.messenger", "Telegram", "Видео", mimeType = "video/*")
        var mediaCalls = 0
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = clock,
            classify = { w, _, _ -> if (w.packageName == "org.telegram.messenger") verdict("communication") else verdict("work") },
            classifyMedia = { _, _, _ -> mediaCalls++; verdict("entertainment", activity = "PiP video") },
            mediaProvider = { listOf(pip) },
        )
        val work = win("com.example.docs", "Docs", "Docs")
        val telegramChat = win("org.telegram.messenger", "Telegram", "Telegram")

        assertNull(engine.tick(work))
        clock.now = now + 2
        assertNull(engine.tick(work))
        assertEquals(2.0, usage.buckets.filter { it.second == "entertainment" }.sumOf { it.third }, 0.001)
        assertEquals("entertainment", engine.snapshot().category)

        // Telegram chat is open (allowed communication) while the PiP video keeps playing:
        // the media stream is still entertainment and continues accruing.
        clock.now = now + 4
        assertNull(engine.tick(telegramChat))
        clock.now = now + 6
        assertNull(engine.tick(telegramChat))
        assertEquals(6.0, usage.buckets.filter { it.second == "entertainment" }.sumOf { it.third }, 0.001)
        assertTrue(usage.buckets.none { it.second == "work" || it.second == "communication" })
        assertEquals(1, mediaCalls)
    }

    @Test fun `foreground and background media of same category are not double counted`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val clock = Clock(now)
        val usage = FakeUsage()
        val st = blockedState(Allowances(music = Allowance(60, sessionMinutes = 60)), now)
        val track = MediaPlaybackInfo("ru.yandex.music", "Яндекс Музыка", "Трек", "Исполнитель")
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = clock,
            classify = { _, _, _ -> verdict("music") },
            classifyMedia = { _, _, _ -> verdict("music") },
            mediaProvider = { listOf(track) },
        )
        val yandex = win("ru.yandex.music", "Яндекс Музыка", "Яндекс Музыка")
        val launcher = win("com.google.android.apps.nexuslauncher", "Pixel Launcher", "Pixel Launcher")

        assertNull(engine.tick(yandex))
        clock.now = now + 2
        assertNull(engine.tick(yandex))
        clock.now = now + 4
        assertNull(engine.tick(yandex))
        // 4 seconds elapsed in the foreground app, counted once.
        assertEquals(4.0, usage.buckets.sumOf { it.third }, 0.001)

        // Leaving to the home screen continues seamlessly from the last media tick.
        clock.now = now + 6
        assertNull(engine.tick(launcher))
        assertEquals(6.0, usage.buckets.sumOf { it.third }, 0.001)
    }

    @Test fun `disabled control resets status and cache persists to saver`() = runBlocking {
        val now = ts(2026, 3, 10, 12)
        val usage = FakeUsage()
        val st = blockedState(Allowances(gaming = Allowance(60, sessionMinutes = 60)), now)
        var saved: List<CacheEntry> = emptyList()
        val engine = MonitorEngine(
            stateProvider = { st }, stats = usage, clock = { now },
            classify = { _, _, _ -> verdict("gaming") },
            cacheLoader = { emptyList() },
            cacheSaver = { saved = it },
        )
        val w = win("com.example.game", "Game")
        assertNull(engine.tick(w))
        assertTrue(saved.isNotEmpty())
        assertEquals("gaming", saved.first().verdict.category)
        val disabled = st.copy(runtime = st.runtime.copy(enabled = false))
        val engine2 = MonitorEngine(
            stateProvider = { disabled }, stats = usage, clock = { now },
            classify = { _, _, _ -> verdict("gaming") },
        )
        assertNull(engine2.tick(w))
        assertEquals("off", engine2.snapshot().state)
    }
}
