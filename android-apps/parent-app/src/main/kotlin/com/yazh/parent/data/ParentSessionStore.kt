package com.yazh.parent.data

import android.content.Context
import com.yazh.shared.network.YazhApiClient

class ParentSessionStore(context: Context) {
    private val prefs = context.getSharedPreferences("yazh_parent_prefs", Context.MODE_PRIVATE)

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

    fun clear() {
        prefs.edit().remove("access_token").remove("refresh_token").apply()
    }

    fun createApiClient(): YazhApiClient = YazhApiClient(baseUrl = baseUrl) { accessToken }
}
