package com.strictor.mobile.monitor

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.AccessibilityServiceInfo
import android.accessibilityservice.GestureDescription
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Path
import android.graphics.Rect
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Base64
import android.util.Log
import android.view.Display
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityWindowInfo
import androidx.annotation.RequiresApi
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.suspendCancellableCoroutine
import java.io.ByteArrayOutputStream
import kotlin.coroutines.resume

data class ForegroundState(
    val packageName: String? = null,
    val className: String = "",
    val title: String = "",
    val updatedTs: Double = 0.0,
    val lastUserEventTs: Double = 0.0,
)

/** A small floating video window detected through accessibility (fallback when PiP has no MediaSession). */
data class PipWindowInfo(val packageName: String, val title: String = "")

/**
 * Accessibility service: reports the foreground app and captures screenshots for
 * the visual classifier (API 30+ takeScreenshot, no MediaProjection prompt).
 */
class StrictorAccessibilityService : AccessibilityService() {

    override fun onServiceConnected() {
        super.onServiceConnected()
        runCatching {
            val si = serviceInfo
            if (si != null) {
                si.flags = si.flags or AccessibilityServiceInfo.FLAG_RETRIEVE_INTERACTIVE_WINDOWS
                setServiceInfo(si)
            }
        }
        instance = this
        connected.value = true
    }

    override fun onDestroy() {
        if (instance === this) instance = null
        connected.value = false
        super.onDestroy()
    }

    override fun onUnbind(intent: android.content.Intent?): Boolean {
        if (instance === this) instance = null
        connected.value = false
        return super.onUnbind(intent)
    }

    override fun onInterrupt() = Unit

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event == null) return
        val pkg = event.packageName?.toString()?.takeIf { it.isNotBlank() } ?: return
        if (pkg.contains("inputmethod", ignoreCase = true)) return
        val now = System.currentTimeMillis() / 1000.0
        // System bars, notification shade, volume dialogs and keyguard are NOT "the foreground app".
        // They fire window events on every notification update (including our own monitor notification),
        // which previously made the tracker flap to System UI (trusted) while a browser was on screen.
        if (pkg == "com.android.systemui" || pkg == "android") {
            val prev = foreground.value
            if (event.eventType != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED && event.eventType != AccessibilityEvent.TYPE_WINDOWS_CHANGED) {
                foreground.value = prev.copy(lastUserEventTs = now)
            }
            return
        }
        when (event.eventType) {
            AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED, AccessibilityEvent.TYPE_WINDOWS_CHANGED -> {
                val cls = event.className?.toString() ?: ""
                if (cls.contains("InputMethod", ignoreCase = true)) return
                val title = event.text?.firstOrNull()?.toString()?.take(180)
                    ?: event.contentDescription?.toString()?.take(180) ?: ""
                val prev = foreground.value
                val samePackage = prev.packageName == pkg
                foreground.value = ForegroundState(
                    packageName = pkg,
                    className = cls,
                    title = title.ifBlank { if (samePackage) prev.title else "" },
                    updatedTs = now,
                    lastUserEventTs = now,
                )
            }
            AccessibilityEvent.TYPE_VIEW_CLICKED, AccessibilityEvent.TYPE_VIEW_SCROLLED, AccessibilityEvent.TYPE_VIEW_TEXT_CHANGED,
            AccessibilityEvent.TYPE_TOUCH_INTERACTION_START, AccessibilityEvent.TYPE_TOUCH_INTERACTION_END -> {
                val prev = foreground.value
                foreground.value = prev.copy(lastUserEventTs = now)
            }
        }
    }

    /** Returns a downscaled JPEG of the current display encoded as base64, or null when unavailable. */
    @RequiresApi(Build.VERSION_CODES.R)
    suspend fun captureScreenshotBase64(maxWidth: Int, quality: Int): String? = suspendCancellableCoroutine { cont ->
        try {
            takeScreenshot(Display.DEFAULT_DISPLAY, mainExecutor, object : AccessibilityService.TakeScreenshotCallback {
                override fun onSuccess(screenshot: AccessibilityService.ScreenshotResult) {
                    val hb = screenshot.hardwareBuffer
                    var bmp: Bitmap? = null
                    try {
                        val wrapped = Bitmap.wrapHardwareBuffer(hb, screenshot.colorSpace)
                        bmp = wrapped?.copy(Bitmap.Config.ARGB_8888, false)
                    } catch (_: Throwable) {
                        bmp = null
                    } finally {
                        runCatching { hb.close() }
                    }
                    val encoded = try {
                        bmp?.let { encodeJpeg(it, maxWidth, quality) }
                    } catch (_: Throwable) {
                        null
                    }
                    if (cont.isActive) cont.resume(encoded)
                }

                override fun onFailure(errorCode: Int) {
                    if (cont.isActive) cont.resume(null)
                }
            })
        } catch (_: Throwable) {
            if (cont.isActive) cont.resume(null)
        }
    }

    fun performHome(): Boolean = performGlobalAction(GLOBAL_ACTION_HOME)

    fun performBack(): Boolean = performGlobalAction(GLOBAL_ACTION_BACK)

    /** Reads current browser page address/title from the active window's accessibility tree. */
    fun currentBrowserPage(): BrowserPageInfo = runCatching {
        BrowserPages.extract(rootInActiveWindow)
    }.getOrDefault(BrowserPageInfo())

    private fun AccessibilityWindowInfo.isPipWindow(): Boolean {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            val api = runCatching { isInPictureInPictureMode() }.getOrNull()
            if (api != null) return api
        }
        if (type != AccessibilityWindowInfo.TYPE_APPLICATION) return false
        val dm = resources.displayMetrics
        val sw = dm.widthPixels.toFloat()
        val sh = dm.heightPixels.toFloat()
        if (sw <= 0f || sh <= 0f) return false
        val b = Rect()
        getBoundsInScreen(b)
        val ww = b.width()
        val hh = b.height()
        if (ww <= 0 || hh <= 0) return false
        val wf = ww / sw
        val hf = hh / sh
        if (wf > 0.62f || hf > 0.62f) return false
        val area = wf * hf
        if (area < 0.06f || area > 0.30f) return false
        val aspect = maxOf(ww, hh).toFloat() / minOf(ww, hh).toFloat()
        return aspect in 1.15f..2.4f
    }

    /** True when the package declares at least one activity with android:supportsPictureInPicture. */
    fun supportsPip(packageName: String): Boolean = runCatching {
        @Suppress("DEPRECATION")
        val info = packageManager.getPackageInfo(packageName, PackageManager.GET_ACTIVITIES)
        // ActivityInfo.FLAG_SUPPORTS_PICTURE_IN_PICTURE (hidden public-SDK constant value).
        info.activities?.any { it.flags and 0x00400000 != 0 } == true
    }.getOrDefault(false)

    private fun findPipWindow(packageName: String, titleHint: String = ""): AccessibilityWindowInfo? = runCatching {
        val pipWindows = windows?.filter { it.isPipWindow() } ?: return null
        // The app's PiP window is normally TYPE_APPLICATION. A secure/video PiP window can expose a
        // null accessibility root (Telegram video), so fall back to the title and then to the single
        // application PiP window (Android allows only one PiP task per display).
        val appPip = pipWindows.filter { it.type == AccessibilityWindowInfo.TYPE_APPLICATION }
        appPip.firstOrNull { w ->
            runCatching { w.root?.packageName?.toString() }.getOrNull() == packageName
        }?.let { return it }
        val hint = titleHint.trim()
        if (hint.isNotEmpty()) {
            appPip.firstOrNull { w ->
                val t = w.title?.toString()?.trim().orEmpty()
                t.isNotEmpty() && (t == hint || t.contains(hint, ignoreCase = true) || hint.contains(t, ignoreCase = true))
            }?.let { return it }
        }
        appPip.firstOrNull { w -> runCatching { w.root?.packageName?.toString() }.getOrNull().isNullOrBlank() }
            ?: if (appPip.size == 1) appPip[0] else null
    }.getOrNull()

    /**
     * Looks for a floating picture-in-picture application window. Used only as a fallback when the PiP
     * app does not publish a MediaSession; media sessions remain the primary source.
     */
    fun currentPipWindow(): PipWindowInfo? = runCatching {
        val list = windows ?: return null
        for (w in list) {
            if (!w.isPipWindow()) continue
            val pkg = w.root?.packageName?.toString()?.takeIf { it.isNotBlank() } ?: continue
            if (pkg == "com.android.systemui") continue
            val title = w.title?.toString()?.trim().orEmpty()
            return PipWindowInfo(pkg, title)
        }
        null
    }.getOrNull()

    private suspend fun tapAt(x: Float, y: Float): Boolean = suspendCancellableCoroutine { cont ->
        val path = Path().apply { moveTo(x.coerceAtLeast(1f), y.coerceAtLeast(1f)) }
        val gesture = GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, 0L, 60L))
            .build()
        try {
            val ok = dispatchGesture(
                gesture,
                object : AccessibilityService.GestureResultCallback() {
                    override fun onCompleted(gestureDescription: GestureDescription?) {
                        if (cont.isActive) cont.resume(true)
                    }
                    override fun onCancelled(gestureDescription: GestureDescription?) {
                        if (cont.isActive) cont.resume(false)
                    }
                },
                Handler(Looper.getMainLooper()),
            )
            if (!ok && cont.isActive) cont.resume(false)
        } catch (_: Throwable) {
            if (cont.isActive) cont.resume(false)
        }
    }

    private fun collectClickableNodes(root: AccessibilityNodeInfo, out: MutableList<AccessibilityNodeInfo>, depth: Int = 0) {
        if (depth > 20 || out.size >= 200) return
        val clickable = root.isClickable || root.actionList.any { it.id == AccessibilityNodeInfo.ACTION_CLICK }
        if (clickable) out.add(root)
        for (i in 0 until minOf(root.childCount, 80)) {
            val child = runCatching { root.getChild(i) }.getOrNull() ?: continue
            collectClickableNodes(child, out, depth + 1)
        }
    }

    private fun clickPipClose(pipBounds: Rect): Boolean {
        val candidates = mutableListOf<AccessibilityNodeInfo>()
        val list = runCatching { windows }.getOrNull().orEmpty()
        // Use only the system PiP menu window (SystemUI), never the app's own PiP content:
        // video players/ads may have their own "close_ad" or similar buttons inside PiP.
        for (w in list) {
            if (!w.isPipWindow()) continue
            val root = runCatching { w.root }.getOrNull() ?: continue
            val rootPkg = runCatching { root.packageName?.toString() }.getOrNull().orEmpty()
            val isMenu = w.type == AccessibilityWindowInfo.TYPE_SYSTEM || rootPkg == "com.android.systemui"
            if (!isMenu) continue
            collectClickableNodes(root, candidates)
        }
        if (candidates.isEmpty()) return false
        val closeWord = Regex("close|dismiss|закры|сверн")
        fun describe(n: AccessibilityNodeInfo): String =
            listOfNotNull(n.viewIdResourceName, n.contentDescription?.toString(), n.text?.toString()).joinToString(" ").lowercase()
        fun nodeBounds(n: AccessibilityNodeInfo): Rect = Rect().also { n.getBoundsInScreen(it) }
        val prioritized = candidates.filter { n -> closeWord.containsMatchIn(describe(n)) }
        val topRight = candidates
            .filter { n ->
                val r = nodeBounds(n)
                Rect.intersects(pipBounds, r) &&
                    r.centerX() > pipBounds.left + pipBounds.width() * 0.62f &&
                    r.centerY() < pipBounds.top + pipBounds.height() * 0.45f
            }
            .maxByOrNull { n -> nodeBounds(n).centerX() }
        val close = prioritized.firstOrNull() ?: topRight ?: candidates
            .filter { n -> Rect.intersects(pipBounds, nodeBounds(n)) }
            .minByOrNull { n ->
                val r = nodeBounds(n)
                val dx = pipBounds.right - r.centerX()
                val dy = r.centerY() - pipBounds.top
                (dx * dx + dy * dy).toLong()
            }
        if (close == null) return false
        val pkg = close.packageName?.toString().orEmpty()
        val id = close.viewIdResourceName.orEmpty()
        val desc = close.contentDescription?.toString().orEmpty()
        Log.i("StrictorMonitor", "pip close candidate pkg=$pkg id=$id desc=\"${desc.take(60)}\" prioritized=${prioritized.isNotEmpty()}")
        val clicked = runCatching { close.performAction(AccessibilityNodeInfo.ACTION_CLICK) }.getOrDefault(false)
        // Some layouts put the click action on an ancestor container.
        if (!clicked) {
            var p = runCatching { close.parent }.getOrNull()
            var hops = 0
            while (p != null && hops < 3) {
                if (runCatching { p.performAction(AccessibilityNodeInfo.ACTION_CLICK) }.getOrDefault(false)) return true
                p = runCatching { p.parent }.getOrNull()
                hops++
            }
        }
        return clicked
    }

    /**
     * Stops playback of [packageName] when it is or becomes picture-in-picture: tries ACTION_DISMISS on
     * the PiP root, then taps the PiP to reveal the system menu and clicks its Close button. Works for
     * apps like Telegram that play video without publishing a MediaSession, and also removes the PiP
     * window that would otherwise stay above Strictor's guard overlay.
     */
    suspend fun stopPipWindow(packageName: String, waitMs: Long = 700, titleHint: String = ""): Boolean {
        val target = packageName.trim()
        if (target.isEmpty()) return false
        var pip = findPipWindow(target, titleHint)
        val deadline = SystemClock.uptimeMillis() + waitMs
        while (pip == null && SystemClock.uptimeMillis() < deadline) {
            delay(50)
            pip = findPipWindow(target, titleHint)
        }
        if (pip == null) {
            val seen = runCatching {
                windows?.joinToString("; ") { w ->
                    val rootPkg = runCatching { w.root?.packageName?.toString() }.getOrNull()
                    val b = Rect().also { w.getBoundsInScreen(it) }
                    "t=${w.type} pip=${w.isPipWindow()} title=\"${w.title}\" root=\"$rootPkg\" b=$b"
                }
            }.getOrNull().orEmpty()
            Log.i("StrictorMonitor", "pip not found package=$target hint=\"$titleHint\" allWindows=[$seen]")
            return false
        }
        val matchedTitle = pip.title?.toString().orEmpty()
        val root = runCatching { pip.root }.getOrNull()
        if (root != null) {
            val dismissed = runCatching { root.performAction(AccessibilityNodeInfo.ACTION_DISMISS) }.getOrDefault(false)
            Log.i("StrictorMonitor", "pip dismiss action=$dismissed package=$target title=\"$matchedTitle\"")
            if (dismissed) {
                delay(150)
                if (findPipWindow(target, titleHint) == null) return true
            }
        } else {
            Log.i("StrictorMonitor", "pip root unavailable package=$target title=\"$matchedTitle\" — using PiP menu")
        }
        val bounds = Rect()
        pip.getBoundsInScreen(bounds)
        val menuVisible = runCatching {
            windows?.any { w -> w.isPipWindow() && w.type == AccessibilityWindowInfo.TYPE_SYSTEM } == true
        }.getOrDefault(false)
        var lastTapAt = 0L
        if (!menuVisible) {
            val tapped = tapAt(bounds.centerX().toFloat(), bounds.centerY().toFloat())
            lastTapAt = SystemClock.uptimeMillis()
            Log.i("StrictorMonitor", "pip menu tap=$tapped package=$target bounds=$bounds")
            delay(120)
        }
        var clicked = false
        val clickDeadline = SystemClock.uptimeMillis() + 1200
        while (SystemClock.uptimeMillis() < clickDeadline) {
            if (findPipWindow(target, titleHint) == null) return true
            if (clickPipClose(bounds)) {
                clicked = true
                break
            }
            val now = SystemClock.uptimeMillis()
            if (now - lastTapAt > 600) {
                val tapped = tapAt(bounds.centerX().toFloat(), bounds.centerY().toFloat())
                lastTapAt = now
                Log.i("StrictorMonitor", "pip menu retap=$tapped package=$target")
            }
            delay(70)
        }
        Log.i("StrictorMonitor", "pip close clicked=$clicked package=$target")
        delay(180)
        return findPipWindow(target, titleHint) == null
    }

    companion object {
        @Volatile
        var instance: StrictorAccessibilityService? = null
            private set

        val connected = MutableStateFlow(false)
        val foreground = MutableStateFlow(ForegroundState())

        fun encodeJpeg(bitmap: Bitmap, maxWidth: Int, quality: Int): String {
            val scaled = if (bitmap.width > maxWidth) {
                val h = (bitmap.height * (maxWidth.toDouble() / bitmap.width)).toInt().coerceAtLeast(1)
                Bitmap.createScaledBitmap(bitmap, maxWidth, h, true)
            } else bitmap
            val out = ByteArrayOutputStream()
            scaled.compress(Bitmap.CompressFormat.JPEG, quality.coerceIn(40, 90), out)
            if (scaled !== bitmap) scaled.recycle()
            return Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
        }

    }
}
