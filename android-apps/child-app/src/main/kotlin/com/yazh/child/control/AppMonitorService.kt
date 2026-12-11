package com.yazh.child.control

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.os.Build
import android.os.IBinder
import com.yazh.child.data.ChildSessionStore
import com.yazh.child.ui.LockOverlayActivity
import com.yazh.shared.model.DeviceHeartbeatRequest
import com.yazh.shared.model.InstalledAppInfo
import com.yazh.shared.model.UsageItem
import kotlinx.coroutines.*
import okhttp3.OkHttpClient
import okhttp3.Request
import java.util.Calendar
import java.util.concurrent.TimeUnit

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED) {
            val serviceIntent = Intent(context, AppMonitorService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                context.startForegroundService(serviceIntent)
            } else {
                context.startService(serviceIntent)
            }
        }
    }
}

class AppMonitorService : Service() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private lateinit var store: ChildSessionStore
    private var lastHeartbeatAt = 0L
    private var lastBlockedLaunchAt = 0L

    override fun onCreate() {
        super.onCreate()
        store = ChildSessionStore(this)
        startForeground(NOTIFICATION_ID, buildNotification())
        ChildDeviceAdminReceiver.applyUninstallProtectionIfOwner(this)

        scope.launch {
            while (isActive) {
                try {
                    checkForegroundApp()
                    val now = System.currentTimeMillis()
                    if (now - lastHeartbeatAt >= HEARTBEAT_INTERVAL_MS) {
                        sendHeartbeat()
                        lastHeartbeatAt = now
                    }
                } catch (_: Exception) {
                    // Keep service alive even if network or stats temporarily fail
                }
                delay(1500L)
            }
        }

        // Real-time SSE listener for instant parent lock/unlock commands
        scope.launch(Dispatchers.IO) {
            val sseClient = OkHttpClient.Builder().readTimeout(0, TimeUnit.MILLISECONDS).build()
            while (isActive) {
                val token = store.accessToken
                if (token.isNullOrBlank()) {
                    delay(5000L)
                    continue
                }
                try {
                    val req = Request.Builder()
                        .url("${store.baseUrl.trimEnd('/')}/api/v1/devices/events")
                        .addHeader("Authorization", "Bearer $token")
                        .build()
                    sseClient.newCall(req).execute().use { resp ->
                        if (resp.code == 401) {
                            store.createApiClient().ensureFreshAccessToken()
                            delay(2000L)
                            return@use
                        }
                        if (!resp.isSuccessful) {
                            delay(5000L)
                            return@use
                        }
                        val source = resp.body?.source()
                        while (isActive && source != null && !source.exhausted()) {
                            val line = source.readUtf8Line() ?: break
                            if (line.startsWith("data:") && !line.endsWith("{}")) {
                                sendHeartbeat()
                                checkForegroundApp()
                            }
                        }
                    }
                } catch (_: Exception) {
                    delay(5000L)
                }
            }
        }
    }

    private fun checkForegroundApp() {
        val foregroundPkg = detectForegroundPackage() ?: return
        if (store.isPackageBlockedNow(foregroundPkg)) {
            val now = System.currentTimeMillis()
            if (now - lastBlockedLaunchAt > 2000L) {
                lastBlockedLaunchAt = now
                val lockIntent = Intent(this, LockOverlayActivity::class.java).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
                    putExtra("blocked_package", foregroundPkg)
                    putExtra("force_locked", store.forceLocked)
                }
                startActivity(lockIntent)
            }
        }
    }

    private fun detectForegroundPackage(): String? {
        val usm = getSystemService(Context.USAGE_STATS_SERVICE) as UsageStatsManager
        val end = System.currentTimeMillis()
        val start = end - 10_000L
        val events = usm.queryEvents(start, end)
        val event = UsageEvents.Event()
        var latestPkg: String? = null
        while (events.hasNextEvent()) {
            events.getNextEvent(event)
            if (event.eventType == UsageEvents.Event.ACTIVITY_RESUMED) {
                latestPkg = event.packageName
            }
        }
        return latestPkg
    }

    private suspend fun sendHeartbeat() {
        if (store.accessToken.isNullOrBlank()) return
        val api = store.createApiClient()
        val installed = collectLaunchableApps()
        val usage = collectTodayUsage()
        val tamper = store.tamperPendingReport
        val tamperReason = store.tamperReason

        val resp = api.heartbeat(
            DeviceHeartbeatRequest(
                agentVersion = "0.1.0",
                isDeviceOwner = ChildDeviceAdminReceiver.isDeviceOwner(this),
                tamperDetected = tamper,
                tamperReason = tamperReason,
                installedApps = installed,
                usageToday = usage,
            )
        )
        store.saveHeartbeatPolicy(resp)
        sendBroadcast(Intent(ACTION_POLICY_UPDATED).setPackage(packageName))
        if (tamper) {
            store.tamperPendingReport = false
            store.tamperReason = ""
        }
    }

    private fun collectLaunchableApps(): List<InstalledAppInfo> {
        val pm = packageManager
        val apps = pm.getInstalledApplications(0)
        return apps
            .filter { (it.flags and ApplicationInfo.FLAG_SYSTEM) == 0 && it.packageName != packageName }
            .take(100)
            .map {
                InstalledAppInfo(
                    packageName = it.packageName,
                    appLabel = pm.getApplicationLabel(it).toString(),
                )
            }
    }

    private fun collectTodayUsage(): List<UsageItem> {
        val usm = getSystemService(Context.USAGE_STATS_SERVICE) as UsageStatsManager
        val cal = Calendar.getInstance().apply {
            set(Calendar.HOUR_OF_DAY, 0)
            set(Calendar.MINUTE, 0)
            set(Calendar.SECOND, 0)
        }
        val stats = usm.queryUsageStats(UsageStatsManager.INTERVAL_DAILY, cal.timeInMillis, System.currentTimeMillis())
        return stats
            .filter { it.totalTimeInForeground > 60_000L }
            .map {
                UsageItem(
                    packageOrGroup = it.packageName,
                    foregroundMinutes = (it.totalTimeInForeground / 60_000L).toInt(),
                )
            }
    }

    private fun buildNotification(): Notification {
        val channelId = "yazh_monitor"
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(channelId, "Earn-to-Unlock Protection", NotificationManager.IMPORTANCE_LOW)
            val nm = getSystemService(NotificationManager::class.java)
            nm.createNotificationChannel(channel)
        }
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, channelId)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }
        return builder
            .setContentTitle("Earn-to-Unlock Active")
            .setContentText("Protecting healthy screen time")
            .setSmallIcon(android.R.drawable.ic_lock_lock)
            .setOngoing(true)
            .build()
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    companion object {
        const val ACTION_POLICY_UPDATED = "com.yazh.child.POLICY_UPDATED"
        private const val NOTIFICATION_ID = 1001
        private const val HEARTBEAT_INTERVAL_MS = 10_000L
    }
}
