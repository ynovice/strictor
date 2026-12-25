package com.strictor.mobile.monitor

import android.service.notification.NotificationListenerService

/**
 * Minimal notification listener. It does not read notifications: being an enabled
 * listener is the Android requirement for MediaSessionManager.getActiveSessions(),
 * which Strictor uses to pause playback of the blocked app when the user taps "Свернуть".
 */
class StrictorNotificationListenerService : NotificationListenerService()
