package com.strictor.mobile

import android.app.Application
import android.content.Context
import android.content.Intent
import androidx.core.content.ContextCompat
import com.strictor.mobile.core.MonitorSnapshot
import com.strictor.mobile.core.StrictorCore
import com.strictor.mobile.data.KeystoreCrypto
import com.strictor.mobile.data.StateStore
import com.strictor.mobile.data.UsageStore
import com.strictor.mobile.monitor.MonitorService
import kotlinx.coroutines.flow.MutableStateFlow
import java.io.File

/** Manual dependency container shared by UI, monitor service and accessibility bridge. */
class AppGraph(app: Application) {
    val store: StateStore = StateStore(File(app.filesDir, "strictor"), KeystoreCrypto())
    val usage: UsageStore = UsageStore(app)
    val core: StrictorCore = StrictorCore(store, usage)

    val monitorStatus = MutableStateFlow(MonitorSnapshot(state = "off"))
    val serviceRunning = MutableStateFlow(false)

    var integrityError: String? = null
        private set

    init {
        try {
            core.loadIfConfigured()
        } catch (e: Exception) {
            integrityError = e.message ?: "Файлы состояния повреждены"
        }
    }

    fun startMonitor(context: Context) {
        if (!core.isConfigured) return
        val intent = Intent(context, MonitorService::class.java)
        runCatching { ContextCompat.startForegroundService(context, intent) }
    }

    fun stopMonitor(context: Context) {
        runCatching { context.stopService(Intent(context, MonitorService::class.java)) }
    }
}

class StrictorApp : Application() {
    lateinit var graph: AppGraph
        private set

    override fun onCreate() {
        super.onCreate()
        graph = AppGraph(this)
    }
}

val Context.appGraph: AppGraph
    get() = (applicationContext as StrictorApp).graph
