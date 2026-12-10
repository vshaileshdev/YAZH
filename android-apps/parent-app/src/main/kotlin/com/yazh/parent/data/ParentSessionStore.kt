package com.yazh.parent.data

import android.content.Context
import com.yazh.shared.network.YazhApiClient

class ParentSessionStore(context: Context) {
    private val prefs = context.getSharedPreferences("yazh_parent_prefs", Context.MODE_PRIVATE)

    var baseUrl: String
        get() {
            val saved = (prefs.getString("base_url", DEFAULT_BASE_URL) ?: DEFAULT_BASE_URL).trim()
            return normalizeBaseUrl(saved)
        }
        set(value) = prefs.edit().putString("base_url", normalizeBaseUrl(value)).apply()

    companion object {
        const val DEFAULT_BASE_URL = "https://yazh-web-api.onrender.com"
        private val LEGACY_LOCAL_URLS = setOf(
            "http://10.0.2.2:8000",
            "http://10.31.192.2:8000",
            "http://127.0.0.1:8000",
            "http://localhost:8000",
        )

        private fun normalizeBaseUrl(url: String): String {
            val cleaned = url.trim().trimEnd('/')
            return when {
                cleaned.isEmpty() || cleaned in LEGACY_LOCAL_URLS -> DEFAULT_BASE_URL
                cleaned == "http://yazh-web-api.onrender.com" || cleaned == "yazh-web-api.onrender.com" -> DEFAULT_BASE_URL
                !cleaned.startsWith("http://") && !cleaned.startsWith("https://") -> "https://$cleaned"
                else -> cleaned
            }
        }
    }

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
