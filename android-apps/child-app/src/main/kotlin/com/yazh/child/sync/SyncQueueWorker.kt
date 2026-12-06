package com.yazh.child.sync

import android.content.Context
import androidx.work.*
import com.yazh.child.data.ChildDatabase
import com.yazh.child.data.ChildSessionStore
import com.yazh.shared.model.TaskSubmissionRequest
import com.yazh.shared.network.ApiException
import kotlinx.serialization.json.Json
import java.util.concurrent.TimeUnit

class SyncQueueWorker(
    appContext: Context,
    params: WorkerParameters,
) : CoroutineWorker(appContext, params) {

    private val json = Json { ignoreUnknownKeys = true }

    override suspend fun doWork(): Result {
        val db = ChildDatabase.get(applicationContext)
        val dao = db.syncQueueDao()
        val store = ChildSessionStore(applicationContext)
        val api = store.createApiClient()

        val items = dao.getDrainable(maxRetries = 5)
        var shouldRetry = false

        for (item in items) {
            try {
                when (item.entityType) {
                    "task_submission" -> {
                        val req = json.decodeFromString<TaskSubmissionRequest>(item.payload)
                        api.submitTask(item.entityId, req)
                    }
                }
                dao.updateState(
                    id = item.id,
                    status = "synced",
                    retryCount = item.retryCount,
                    lastError = null,
                    updatedAt = System.currentTimeMillis(),
                )
            } catch (e: ApiException) {
                val now = System.currentTimeMillis()
                when {
                    e.statusCode == 409 -> {
                        dao.updateState(item.id, "conflict", item.retryCount, e.message, now)
                    }
                    e.statusCode in 400..499 -> {
                        dao.updateState(item.id, "failed", item.retryCount, e.message, now)
                    }
                    else -> {
                        dao.updateState(item.id, "failed", item.retryCount + 1, e.message, now)
                        shouldRetry = true
                    }
                }
            } catch (e: Exception) {
                dao.updateState(
                    id = item.id,
                    status = "failed",
                    retryCount = item.retryCount + 1,
                    lastError = e.message ?: "Network error",
                    updatedAt = System.currentTimeMillis(),
                )
                shouldRetry = true
            }
        }

        return if (shouldRetry) Result.retry() else Result.success()
    }

    companion object {
        private const val WORK_NAME = "yazh_sync_queue_drain"

        fun enqueue(context: Context) {
            val constraints = Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED)
                .build()
            val request = OneTimeWorkRequestBuilder<SyncQueueWorker>()
                .setConstraints(constraints)
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 15, TimeUnit.SECONDS)
                .build()
            WorkManager.getInstance(context)
                .enqueueUniqueWork(WORK_NAME, ExistingWorkPolicy.APPEND_OR_REPLACE, request)
        }
    }
}
