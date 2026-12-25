package com.strictor.mobile.ui

import android.content.Context
import android.graphics.PixelFormat
import android.os.Build
import android.os.Looper
import android.view.Gravity
import android.view.WindowManager
import androidx.compose.ui.platform.ComposeView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.LifecycleRegistry
import androidx.lifecycle.ViewModelStore
import androidx.lifecycle.ViewModelStoreOwner
import androidx.lifecycle.setViewTreeLifecycleOwner
import androidx.lifecycle.setViewTreeViewModelStoreOwner
import androidx.savedstate.SavedStateRegistry
import androidx.savedstate.SavedStateRegistryController
import androidx.savedstate.SavedStateRegistryOwner
import androidx.savedstate.setViewTreeSavedStateRegistryOwner
import com.strictor.mobile.core.BlockRequest
import com.strictor.mobile.ui.theme.StrictorTheme
import kotlinx.coroutines.CancellableContinuation
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlin.coroutines.resume

/** Hosts the full-screen Compose overlay (guardian quote / offline lock) above all apps. */
class OverlayController(private val context: Context) {

    private val windowManager = context.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    private var composeView: ComposeView? = null
    private var host: OverlayUiHost? = null
    private var continuation: CancellableContinuation<String>? = null

    suspend fun show(request: BlockRequest): String = suspendCancellableCoroutine { cont ->
        if (Looper.myLooper() != Looper.getMainLooper()) {
            cont.resume("minimize")
            return@suspendCancellableCoroutine
        }
        removeView()
        continuation = cont
        cont.invokeOnCancellation { runCatching { removeView() } }
        try {
            val uiHost = OverlayUiHost().also { it.attach() }
            val view = ComposeView(context).apply {
                setViewTreeLifecycleOwner(uiHost)
                setViewTreeViewModelStoreOwner(uiHost)
                setViewTreeSavedStateRegistryOwner(uiHost)
                setContent {
                    StrictorTheme {
                        OverlayScreen(
                            request = request,
                            onAction = { action -> finish(action) },
                        )
                    }
                }
            }
            val params = WindowManager.LayoutParams(
                WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                    WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS or
                    WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON or
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
                PixelFormat.TRANSLUCENT,
            ).apply {
                gravity = Gravity.TOP or Gravity.START
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                    layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS
                    // Cover the whole physical display, including the navigation-bar / rounded-corner strip.
                    // Without this the overlay window is inset by system bars and the wallpaper peeks out at the bottom.
                    fitInsetsTypes = 0
                    setFitInsetsIgnoringVisibility(true)
                }
                title = "Strictor"
            }
            windowManager.addView(view, params)
            composeView = view
            host = uiHost
        } catch (e: Exception) {
            android.util.Log.e("StrictorOverlay", "cannot show overlay", e)
            continuation = null
            runCatching { host?.detach() }
            host = null
            if (cont.isActive) cont.resume("minimize")
        }
    }

    private fun finish(action: String) {
        val cont = continuation
        continuation = null
        runCatching { removeView() }
        if (cont != null && cont.isActive) cont.resume(action)
    }

    fun hide() {
        val cont = continuation
        continuation = null
        runCatching { removeView() }
        if (cont != null && cont.isActive) cont.resume("minimize")
    }

    private fun removeView() {
        composeView?.let { view -> runCatching { windowManager.removeViewImmediate(view) } }
        composeView = null
        runCatching { host?.detach() }
        host = null
    }

    private class OverlayUiHost : LifecycleOwner, ViewModelStoreOwner, SavedStateRegistryOwner {
        private val lifecycleRegistry = LifecycleRegistry(this)
        private val store = ViewModelStore()
        private val savedStateController = SavedStateRegistryController.create(this)

        override val lifecycle: Lifecycle get() = lifecycleRegistry
        override val viewModelStore: ViewModelStore get() = store
        override val savedStateRegistry: SavedStateRegistry get() = savedStateController.savedStateRegistry

        fun attach() {
            // State restoration must happen while the owner is still in its initialization stage.
            savedStateController.performRestore(null)
            lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_CREATE)
            lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_START)
            lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_RESUME)
        }

        fun detach() {
            runCatching {
                lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_PAUSE)
                lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_STOP)
                lifecycleRegistry.handleLifecycleEvent(Lifecycle.Event.ON_DESTROY)
            }
            store.clear()
        }
    }
}
