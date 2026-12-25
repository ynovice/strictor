package com.strictor.mobile.monitor

import android.content.ComponentName
import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaMetadata
import android.media.session.MediaController
import android.media.session.MediaSessionManager
import android.media.session.PlaybackState
import com.strictor.mobile.core.MediaPlaybackInfo

/** Reads active media sessions, pauses blocked playback (Firefox, Chrome, YouTube, Yandex Music, etc.). */
object MediaControl {

    @Volatile
    private var pauseFocus: AudioFocusRequest? = null

    @Volatile
    private var pauseFocusGranted: Boolean = false

    /**
     * Fallback for players that do not publish a MediaSession (for example Telegram video): grabbing
     * audio focus makes a well-behaved player pause/stop its audio immediately. Held until the guard
     * overlay is dismissed, then released.
     */
    @Synchronized
    fun requestPauseFocus(context: Context): Boolean {
        if (pauseFocus != null && pauseFocusGranted) return true
        val am = context.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return false
        pauseFocus?.let { runCatching { am.abandonAudioFocusRequest(it) } }
        pauseFocus = null
        pauseFocusGranted = false
        val attrs = AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_MEDIA)
            .setContentType(AudioAttributes.CONTENT_TYPE_UNKNOWN)
            .build()
        val req = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
            .setAudioAttributes(attrs)
            .setAcceptsDelayedFocusGain(false)
            .setWillPauseWhenDucked(true)
            .setOnAudioFocusChangeListener { focusChange ->
                if (focusChange < 0) {
                    pauseFocusGranted = false
                }
            }
            .build()
        val res = runCatching { am.requestAudioFocus(req) }.getOrDefault(AudioManager.AUDIOFOCUS_REQUEST_FAILED)
        if (res == AudioManager.AUDIOFOCUS_REQUEST_GRANTED) {
            pauseFocus = req
            pauseFocusGranted = true
            return true
        }
        return false
    }

    @Synchronized
    fun abandonPauseFocus(context: Context) {
        pauseFocusGranted = false
        val req = pauseFocus ?: return
        pauseFocus = null
        val am = context.getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return
        runCatching { am.abandonAudioFocusRequest(req) }
    }

    private fun isActiveState(state: Int?): Boolean =
        state == PlaybackState.STATE_PLAYING || state == PlaybackState.STATE_BUFFERING || state == PlaybackState.STATE_CONNECTING

    /**
     * Currently PLAYING media sessions with package and metadata (title/artist/album).
     * Used by the monitor to account for background music and PiP video even when another app is on screen.
     * No-op without notification-listener access.
     */
    fun activePlayback(context: Context): List<MediaPlaybackInfo> {
        if (!Access.isNotificationListenerEnabled(context)) return emptyList()
        val out = mutableListOf<MediaPlaybackInfo>()
        try {
            val manager = context.getSystemService(Context.MEDIA_SESSION_SERVICE) as? MediaSessionManager ?: return emptyList()
            val listener = ComponentName(context, StrictorNotificationListenerService::class.java)
            val sessions: List<MediaController> = manager.getActiveSessions(listener)
            for (controller in sessions) {
                try {
                    val state = controller.playbackState
                    if (state == null || state.state != PlaybackState.STATE_PLAYING) continue
                    val pkg = controller.packageName?.takeIf { it.isNotBlank() } ?: continue
                    val meta = controller.metadata
                    val title = firstNonBlank(
                        meta?.getString(MediaMetadata.METADATA_KEY_TITLE),
                        meta?.getString(MediaMetadata.METADATA_KEY_DISPLAY_TITLE),
                        meta?.getString(MediaMetadata.METADATA_KEY_DISPLAY_SUBTITLE),
                    )
                    val artist = firstNonBlank(
                        meta?.getString(MediaMetadata.METADATA_KEY_ARTIST),
                        meta?.getString(MediaMetadata.METADATA_KEY_ALBUM_ARTIST),
                    )
                    val album = meta?.getString(MediaMetadata.METADATA_KEY_ALBUM)?.trim().orEmpty()
                    out.add(
                        MediaPlaybackInfo(
                            packageName = pkg,
                            title = title.take(200),
                            artist = artist.take(160),
                            album = album.take(160),
                        )
                    )
                } catch (_: Throwable) {
                }
            }
        } catch (_: SecurityException) {
            // Notification access was revoked or not granted.
        } catch (_: Throwable) {
        }
        return out
    }

    private fun firstNonBlank(vararg values: String?): String =
        values.firstOrNull { !it.isNullOrBlank() }?.trim().orEmpty()

    /**
     * Pauses all active media sessions owned by [packageName].
     * Returns how many sessions were asked to pause. No-op without notification-listener access.
     */
    fun pausePackage(context: Context, packageName: String): Int {
        if (packageName.isBlank() || !Access.isNotificationListenerEnabled(context)) return 0
        var paused = 0
        try {
            val manager = context.getSystemService(Context.MEDIA_SESSION_SERVICE) as? MediaSessionManager ?: return 0
            val listener = ComponentName(context, StrictorNotificationListenerService::class.java)
            val sessions: List<MediaController> = manager.getActiveSessions(listener)
            for (controller in sessions) {
                if (controller.packageName != packageName) continue
                val state = controller.playbackState
                val actions = state?.actions ?: 0L
                try {
                    when {
                        // null playback state is rare but still worth a pause attempt
                        state != null && !isActiveState(state.state) -> Unit
                        actions and PlaybackState.ACTION_PAUSE != 0L -> {
                            controller.transportControls.pause()
                            paused++
                        }
                        actions and PlaybackState.ACTION_STOP != 0L -> {
                            controller.transportControls.stop()
                            paused++
                        }
                        else -> {
                            // Some players do not advertise actions; pause() is still worth trying.
                            controller.transportControls.pause()
                            paused++
                        }
                    }
                } catch (_: Throwable) {
                }
            }
        } catch (_: SecurityException) {
            // Notification access was revoked or not granted.
        } catch (_: Throwable) {
        }
        return paused
    }
}
