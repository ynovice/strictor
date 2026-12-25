package com.strictor.mobile.monitor

import android.app.KeyguardManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import com.strictor.mobile.MainActivity
import com.strictor.mobile.R
import com.strictor.mobile.appGraph
import com.strictor.mobile.core.BlockRequest
import com.strictor.mobile.core.Classifier
import com.strictor.mobile.core.DeepSeekException
import com.strictor.mobile.core.ForegroundInfo
import com.strictor.mobile.core.MediaPlaybackInfo
import com.strictor.mobile.core.MonitorEngine
import com.strictor.mobile.core.MonitorSnapshot
import com.strictor.mobile.core.TimeUtil
import com.strictor.mobile.ui.OverlayController
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import java.util.Locale

/** Foreground service that runs the monitoring loop and hosts the full-screen overlay. */
class MonitorService : Service() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var loopJob: Job? = null
    private lateinit var overlay: OverlayController
    private lateinit var engine: MonitorEngine
    private var powerManager: PowerManager? = null
    private var keyguardManager: KeyguardManager? = null
    private val labelCache = HashMap<String, String>()
    private var lastNotificationText: String? = null
    /** True while the guard overlay is displayed; the loop keeps enforcing media pause meanwhile. */
    private var overlayShowing = false
    private var blockedPackage: String? = null
    private var lockedFocusHeld = false

    companion object {
        const val CHANNEL_ID = "strictor_monitor"
        const val NOTIFICATION_ID = 1001
    }

    override fun onCreate() {
        super.onCreate()
        val graph = appGraph
        overlay = OverlayController(this)
        powerManager = getSystemService(Context.POWER_SERVICE) as PowerManager
        keyguardManager = getSystemService(Context.KEYGUARD_SERVICE) as KeyguardManager
        createChannel()
        startForegroundCompat(buildNotification(MonitorSnapshot(state = "starting")))
        graph.serviceRunning.value = true

        engine = MonitorEngine(
            stateProvider = { graph.core.state() },
            stats = graph.usage,
            clock = { TimeUtil.epochNow() },
            classify = { win, st, now ->
                val svc = StrictorAccessibilityService.instance
                    ?: throw DeepSeekException("Нет доступа к экрану (Accessibility)", code = "no_accessibility")
                if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
                    throw DeepSeekException("Для проверки экрана нужен Android 11+", code = "unsupported")
                }
                val b64 = svc.captureScreenshotBase64(st.config.vision.screenshotMaxWidth, st.config.vision.screenshotJpegQuality)
                    ?: throw DeepSeekException("Не удалось снять скриншот экрана", code = "capture_failed")
                Classifier.classify(graph.core.client(), b64, win, st.policy, st.config, now)
            },
            onStatus = { snap ->
                graph.monitorStatus.value = snap
                maybeNotify(snap)
            },
            cacheLoader = { graph.store.loadCache() },
            cacheSaver = { graph.store.saveCache(it) },
            mediaProvider = provider@{
                val sessions = runCatching { MediaControl.activePlayback(this) }.getOrDefault(emptyList())
                val base = sessions.map { it.copy(appLabel = appLabel(it.packageName)) }
                if (base.isNotEmpty()) return@provider base
                // Fallback for PiP video apps that do not publish a MediaSession: a small floating
                // application window plus active media audio. MediaSession remains the primary source.
                val pip = StrictorAccessibilityService.instance?.currentPipWindow()
                val audioActive = runCatching {
                    (getSystemService(Context.AUDIO_SERVICE) as? android.media.AudioManager)?.isMusicActive == true
                }.getOrDefault(false)
                if (pip != null && audioActive) {
                    listOf(
                        MediaPlaybackInfo(
                            packageName = pip.packageName,
                            appLabel = appLabel(pip.packageName),
                            title = pip.title,
                            mimeType = "video/*",
                        )
                    )
                } else emptyList()
            },
            classifyMedia = { media, st, now ->
                Classifier.classifyMedia(graph.core.client(), media, st.policy, st.config, now)
            },
        )
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (loopJob?.isActive != true) loopJob = scope.launch { monitorLoop() }
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        loopJob?.cancel()
        scope.cancel()
        runCatching { MediaControl.abandonPauseFocus(this) }
        runCatching { overlay.hide() }
        appGraph.serviceRunning.value = false
        appGraph.monitorStatus.value = MonitorSnapshot(state = "off")
        super.onDestroy()
    }

    private fun appLabel(pkg: String): String {
        labelCache[pkg]?.let { return it }
        val label = runCatching {
            val info = packageManager.getApplicationInfo(pkg, 0)
            packageManager.getApplicationLabel(info).toString()
        }.getOrDefault(pkg)
        labelCache[pkg] = label
        return label
    }

    private suspend fun monitorLoop() {
        val graph = appGraph
        while (scope.isActive) {
            val st = runCatching { graph.core.state() }.getOrNull()
            if (st == null || !graph.core.isConfigured) {
                delay(1000)
                continue
            }
            val interval = (st.config.monitor.pollIntervalSeconds * 1000).toLong().coerceIn(200L, 2000L)
            if (!st.runtime.enabled) {
                if (lockedFocusHeld) {
                    runCatching { MediaControl.abandonPauseFocus(this) }
                    lockedFocusHeld = false
                }
                engine.tick(null)
                delay(700)
                continue
            }
            if (overlayShowing) {
                val lockedNow = powerManager?.isInteractive == false || keyguardManager?.isKeyguardLocked == true
                if (lockedNow) {
                    // Application overlays are hidden behind the keyguard; keep the loop alive instead of
                    // hanging on an invisible overlay and blocking playback without enforcement.
                    runCatching { overlay.hide() }
                    delay(200)
                    continue
                }
                val target = blockedPackage
                if (!target.isNullOrBlank()) {
                    runCatching { MediaControl.pausePackage(this, target) }
                }
                runCatching { MediaControl.requestPauseFocus(this) }
                delay(150)
                continue
            }
            val svc = StrictorAccessibilityService.instance
            if (svc == null) {
                graph.monitorStatus.value = MonitorSnapshot(state = "no_access", reasonCode = "no_accessibility")
                maybeNotify(MonitorSnapshot(state = "no_access", reasonCode = "no_accessibility"))
                delay(1200)
                continue
            }
            val fg = StrictorAccessibilityService.foreground.value
            val wakeBaseTs = fg.updatedTs
            val locked = powerManager?.isInteractive == false || keyguardManager?.isKeyguardLocked == true
            val win = fg.packageName?.let { pkg ->
                val browser = pkg.lowercase() in com.strictor.mobile.core.BROWSER_PACKAGES
                val page = if (browser) StrictorAccessibilityService.instance?.currentBrowserPage() else null
                val pageTitle = page?.title?.takeIf { it.isNotBlank() }
                ForegroundInfo(
                    packageName = pkg,
                    appLabel = appLabel(pkg),
                    title = pageTitle ?: fg.title,
                    className = fg.className,
                    pageUrl = page?.url ?: "",
                    contentSignature = page?.signature ?: "",
                )
            }
            val request: BlockRequest? = try {
                engine.tick(win, idleSeconds = 0.0, locked = locked)
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                null
            }
            if (request != null) {
                // Stop playback of the blocked app immediately, before the block screen appears.
                // Android does not allow one app to force-stop another (killBackgroundProcesses is ignored since Android 14),
                // so the media session of the blocked package is paused (requires notification-listener access).
                val pausedOnBlock = runCatching { MediaControl.pausePackage(this, request.window.packageName) }.getOrDefault(0)
                if (locked) {
                    // Never open the overlay behind the keyguard: it is invisible there and used to leave the
                    // monitor loop suspended while the lockscreen media widget could resume playback for free.
                    runCatching { MediaControl.requestPauseFocus(this) }.let { if (it.getOrDefault(false)) lockedFocusHeld = true }
                    android.util.Log.i(
                        "StrictorMonitor",
                        "locked block paused=$pausedOnBlock package=${request.window.packageName} backgroundMedia=${request.backgroundMedia}",
                    )
                    delay(120)
                    continue
                }
                // Players without MediaSession (e.g. Telegram video) still honour audio focus loss.
                lockedFocusHeld = false
                val focusHeld = runCatching { MediaControl.requestPauseFocus(this) }.getOrDefault(false)
                val svcForPip = StrictorAccessibilityService.instance
                val pipCapable = runCatching { svcForPip?.supportsPip(request.window.packageName) == true }.getOrDefault(false)
                if (!request.backgroundMedia) {
                    // A background media violation must not minimize the unrelated foreground app.
                    // For PiP-capable video apps (Telegram video, YouTube, VK Video, etc.) HOME would
                    // automatically create a PiP window above the guard overlay. Sending BACK first closes
                    // the fullscreen video/player without entering PiP, and only then HOME minimizes the app.
                    if (pipCapable || pausedOnBlock == 0) {
                        val wentBack = runCatching { svc.performBack() }.getOrDefault(false)
                        android.util.Log.i(
                            "StrictorMonitor",
                            "pre-home back=$wentBack pipCapable=$pipCapable package=${request.window.packageName}",
                        )
                        delay(180)
                    }
                    runCatching { svc.performHome() }
                    delay(160)
                }
                // Fallback if the app still entered PiP (e.g. BACK did not close its player): give the PiP
                // window a moment to appear, then dismiss it through the system PiP menu.
                val pipWaitMs = when {
                    request.backgroundMedia -> 150L
                    pipCapable -> 900L
                    else -> 200L
                }
                val pipClosedNow = runCatching {
                    svcForPip?.stopPipWindow(
                        request.window.packageName,
                        waitMs = pipWaitMs,
                        titleHint = request.window.title,
                    ) == true
                }.getOrDefault(false)
                if (pipClosedNow) {
                    runCatching { MediaControl.pausePackage(this, request.window.packageName) }
                }
                val pipWatch: Job? = if (!pipClosedNow) {
                    val svcInstance = svcForPip
                    if (svcInstance != null) scope.launch {
                        android.util.Log.i("StrictorMonitor", "pip watcher start package=${request.window.packageName} title=\"${request.window.title.take(50)}\"")
                        val closed = runCatching {
                            svcInstance.stopPipWindow(request.window.packageName, waitMs = 6000, titleHint = request.window.title)
                        }.getOrDefault(false)
                        if (closed) {
                            runCatching { MediaControl.pausePackage(this@MonitorService, request.window.packageName) }
                            android.util.Log.i("StrictorMonitor", "pip closed during overlay package=${request.window.packageName}")
                        }
                    } else null
                } else null
                android.util.Log.i(
                    "StrictorMonitor",
                    "block overlay showing paused=$pausedOnBlock pipClosed=$pipClosedNow backgroundMedia=${request.backgroundMedia} package=${request.window.packageName} title=\"${request.window.title.take(70)}\" page=${request.window.pageUrl.take(90)}",
                )
                overlayShowing = true
                blockedPackage = request.window.packageName
                scope.launch {
                    try {
                        val action = overlay.show(request)
                        // Pause again on dismiss in case playback was resumed while the overlay was shown.
                        val pausedOnDismiss = runCatching { MediaControl.pausePackage(this@MonitorService, request.window.packageName) }.getOrDefault(0)
                        android.util.Log.i("StrictorMonitor", "overlay closed with action=$action paused=$pausedOnDismiss focusHeld=$focusHeld package=${request.window.packageName}")
                        val deviceLocked = powerManager?.isInteractive == false || keyguardManager?.isKeyguardLocked == true
                        if (!deviceLocked) runCatching { StrictorAccessibilityService.instance?.performHome() }
                        engine.overlayClosed(action)
                    } catch (e: CancellationException) {
                        throw e
                    } catch (e: Exception) {
                        android.util.Log.e("StrictorMonitor", "overlay coroutine failed", e)
                    } finally {
                        pipWatch?.cancel()
                        if (focusHeld) runCatching { MediaControl.abandonPauseFocus(this@MonitorService) }
                        blockedPackage = null
                        overlayShowing = false
                    }
                }
                delay(60)
                continue
            } else {
                if (lockedFocusHeld) {
                    runCatching { MediaControl.abandonPauseFocus(this) }
                    lockedFocusHeld = false
                }
                // Poll at most `interval`, but wake up immediately when the foreground window changes
                // so a newly opened forbidden app/tab is handled as fast as technically possible.
                if (locked) {
                    // Accessibility events do not fire for lockscreen media widget interactions; poll
                    // faster so music restarted on the lockscreen is stopped again right away.
                    delay(minOf(interval, 350L))
                } else {
                    withTimeoutOrNull(interval) {
                        StrictorAccessibilityService.foreground.first { it.updatedTs != wakeBaseTs }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------------ notifications
    private fun createChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            val ch = NotificationChannel(CHANNEL_ID, "Страж дисциплины", NotificationManager.IMPORTANCE_LOW).apply {
                description = "Фоновое наблюдение Strictor"
                setShowBadge(false)
            }
            nm.createNotificationChannel(ch)
        }
    }

    private fun statusText(snap: MonitorSnapshot): String = when (snap.state) {
        "off" -> "Контроль выключен"
        "no_access" -> "Нужен доступ к экрану (Специальные возможности)"
        "monitoring" -> when {
            snap.source == "trusted" -> "Доверенное приложение: ${snap.process}"
            snap.decision == "allow" -> "Наблюдение: ${snap.process.ifBlank { "экран" }}"
            else -> "Наблюдение"
        }
        "blocked" -> "Нарушение: ${snap.process.ifBlank { "экран" }}"
        "grace" -> "Повторная проверка через ${snap.recheckSeconds ?: 10} с"
        "idle" -> "Ожидание"
        "own_ui" -> "Strictor открыт"
        else -> "Страж на посту"
    }

    private fun buildNotification(snap: MonitorSnapshot, text: String = statusText(snap)): Notification {
        val pi = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_strictor)
            .setContentTitle("Strictor")
            .setContentText(text)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setSilent(true)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .setContentIntent(pi)
            .build()
    }

    private fun startForegroundCompat(notification: Notification) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
            } else {
                startForeground(NOTIFICATION_ID, notification)
            }
        } catch (_: Exception) {
            runCatching { startForeground(NOTIFICATION_ID, notification) }
        }
    }

    private fun maybeNotify(snap: MonitorSnapshot) {
        // Post only when the status line actually changes: re-posting on every 0.7s tick
        // spams System UI (and used to feed window events back into Accessibility).
        val text = statusText(snap)
        if (text == lastNotificationText) return
        lastNotificationText = text
        runCatching {
            val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            nm.notify(NOTIFICATION_ID, buildNotification(snap, text))
        }
    }
}
