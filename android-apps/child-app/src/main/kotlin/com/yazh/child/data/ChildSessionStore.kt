package com.yazh.child.data

import android.content.Context
import com.yazh.shared.model.DeviceHeartbeatResponse
import com.yazh.shared.model.OfflineBundleResponse
import com.yazh.shared.model.RestrictedAppDto
import com.yazh.shared.model.UnlockGrantDto
import com.yazh.shared.network.YazhApiClient
import com.yazh.shared.security.MonotonicServerClock
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

class ChildSessionStore(context: Context) {
    private val prefs = context.getSharedPreferences("yazh_child_prefs", Context.MODE_PRIVATE)
    private val json = Json { ignoreUnknownKeys = true }

    var baseUrl: String
        get() {
            val saved = prefs.getString("base_url", "http://10.31.192.2:8000") ?: "http://10.31.192.2:8000"
            return if (saved == "http://10.0.2.2:8000") "http://10.31.192.2:8000" else saved
        }
        set(value) = prefs.edit().putString("base_url", value).apply()

    var accessToken: String?
        get() = prefs.getString("access_token", null)
        set(value) = prefs.edit().putString("access_token", value).apply()

    var refreshToken: String?
        get() = prefs.getString("refresh_token", null)
        set(value) = prefs.edit().putString("refresh_token", value).apply()

    var childId: String?
        get() = prefs.getString("child_id", null)
        set(value) = prefs.edit().putString("child_id", value).apply()

    var forceLocked: Boolean
        get() = prefs.getBoolean("force_locked", false)
        set(value) = prefs.edit().putBoolean("force_locked", value).apply()

    var tamperPendingReport: Boolean
        get() = prefs.getBoolean("tamper_pending", false)
        set(value) = prefs.edit().putBoolean("tamper_pending", value).apply()

    var tamperReason: String
        get() = prefs.getString("tamper_reason", "") ?: ""
        set(value) = prefs.edit().putString("tamper_reason", value).apply()

    fun saveHeartbeatPolicy(resp: DeviceHeartbeatResponse) {
        clock.syncWithServer(resp.serverTime)
        prefs.edit()
            .putBoolean("force_locked", resp.forceLocked)
            .putString("active_grants_json", json.encodeToString(resp.activeGrants))
            .putString("restricted_apps_json", json.encodeToString(resp.restrictedApps))
            .apply()
    }

    fun getCachedGrants(): List<UnlockGrantDto> {
        val raw = prefs.getString("active_grants_json", null) ?: return emptyList()
        return runCatching { json.decodeFromString<List<UnlockGrantDto>>(raw) }.getOrDefault(emptyList())
    }

    fun saveOfflineBundle(bundle: OfflineBundleResponse) {
        prefs.edit().putString("offline_bundle_json", json.encodeToString(bundle)).apply()
    }

    fun getCachedOfflineBundle(): OfflineBundleResponse? {
        val raw = prefs.getString("offline_bundle_json", null) ?: return null
        return runCatching { json.decodeFromString<OfflineBundleResponse>(raw) }.getOrNull()
    }

    fun getCachedRestrictedApps(): List<RestrictedAppDto> {
        val raw = prefs.getString("restricted_apps_json", null) ?: return emptyList()
        return runCatching { json.decodeFromString<List<RestrictedAppDto>>(raw) }.getOrDefault(emptyList())
    }

    fun isPackageBlockedNow(packageName: String): Boolean {
        if (packageName == "com.yazh.child") return false
        if (forceLocked) return true

        val rule = getCachedRestrictedApps().firstOrNull { it.packageName == packageName } ?: return false
        return when (rule.policy) {
            "always_locked" -> true
            "always_allowed" -> false
            "earn_to_unlock" -> {
                val validGrant = getCachedGrants().any { grant ->
                    (grant.appGroup == "all_restricted" || grant.appGroup == rule.appGroup) &&
                        clock.isGrantActive(grant.expiresAt, grant.revoked)
                }
                !validGrant
            }
            else -> false
        }
    }

    fun createApiClient(): YazhApiClient = YazhApiClient(baseUrl = baseUrl) { accessToken }

    companion object {
        val clock = MonotonicServerClock()
    }
}
