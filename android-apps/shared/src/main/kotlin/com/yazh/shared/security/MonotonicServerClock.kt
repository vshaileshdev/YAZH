package com.yazh.shared.security

import android.os.SystemClock
import java.time.Instant

/**
 * Combines last trusted server timestamp with Android's monotonic elapsedRealtime clock
 * so changing the device's wall clock cannot extend an unlock grant.
 */
class MonotonicServerClock {
    @Volatile
    private var syncedServerEpochMs: Long = 0L

    @Volatile
    private var syncedElapsedRealtimeMs: Long = 0L

    fun syncWithServer(serverIsoTime: String) {
        val parsed = Instant.parse(serverIsoTime).toEpochMilli()
        syncedServerEpochMs = parsed
        syncedElapsedRealtimeMs = SystemClock.elapsedRealtime()
    }

    fun currentTrustedEpochMs(): Long {
        if (syncedServerEpochMs == 0L) {
            return System.currentTimeMillis()
        }
        val delta = (SystemClock.elapsedRealtime() - syncedElapsedRealtimeMs).coerceAtLeast(0L)
        return syncedServerEpochMs + delta
    }

    fun isGrantActive(expiresAtIso: String, revoked: Boolean): Boolean {
        if (revoked) return false
        val expiresMs = runCatching { Instant.parse(expiresAtIso).toEpochMilli() }.getOrDefault(0L)
        return currentTrustedEpochMs() < expiresMs
    }
}
