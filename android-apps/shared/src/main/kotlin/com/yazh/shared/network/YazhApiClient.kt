package com.yazh.shared.network

import com.yazh.shared.model.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.TimeUnit

class ApiException(val statusCode: Int, message: String) : Exception(message)

class YazhApiClient(
    var baseUrl: String = "https://yazh-web-api.onrender.com",
    private val accessTokenProvider: () -> String? = { null },
    private val refreshTokenProvider: (() -> String?)? = null,
    private val onTokensRefreshed: ((TokenPairResponse) -> Unit)? = null,
) {
    val json = Json {
        ignoreUnknownKeys = true
        encodeDefaults = true
    }

    private val refreshLock = Any()

    private val client = OkHttpClient.Builder()
        .connectTimeout(45, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .writeTimeout(60, TimeUnit.SECONDS)
        .build()

    private val jsonMediaType = "application/json; charset=utf-8".toMediaType()

    private fun cleanErrorMessage(code: Int, raw: String): String {
        val parsed = runCatching {
            val elem = json.parseToJsonElement(raw).jsonObject["detail"]
            when (elem) {
                is JsonPrimitive -> elem.content
                is JsonArray -> elem.mapNotNull { item ->
                    (item as? JsonObject)?.get("msg")?.jsonPrimitive?.content
                }.joinToString(", ").ifBlank { null }
                else -> null
            }
        }.getOrNull()
        return parsed?.takeIf { it.isNotBlank() } ?: when (code) {
            401 -> "Please sign in again."
            403 -> "Action blocked or forbidden right now."
            404 -> "Item not found on server."
            else -> "Server notice ($code). Try again."
        }
    }

    private fun tryRefreshAccessTokenSync(failedToken: String?): Boolean {
        val refreshProv = refreshTokenProvider ?: return false
        synchronized(refreshLock) {
            val currentAccess = accessTokenProvider()
            if (!currentAccess.isNullOrBlank() && currentAccess != failedToken) {
                return true
            }
            val rTok = refreshProv()?.takeIf { it.isNotBlank() } ?: return false
            val cleanBase = baseUrl.trimEnd('/')
            val payload = buildJsonObject { put("refresh_token", rTok) }.toString()
            val req = Request.Builder()
                .url("$cleanBase/api/v1/auth/refresh")
                .post(payload.toRequestBody(jsonMediaType))
                .build()
            return runCatching {
                client.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) return@use false
                    val body = resp.body?.string().orEmpty()
                    val pair = json.decodeFromString<TokenPairResponse>(body)
                    onTokensRefreshed?.invoke(pair)
                    true
                }
            }.getOrDefault(false)
        }
    }

    suspend fun ensureFreshAccessToken(): Boolean = withContext(Dispatchers.IO) {
        tryRefreshAccessTokenSync(accessTokenProvider())
    }

    private suspend fun execute(
        method: String,
        path: String,
        bodyJson: String? = null,
        authenticated: Boolean = true,
    ): String = withContext(Dispatchers.IO) {
        val cleanBase = baseUrl.trimEnd('/')
        fun buildCall(token: String?): Request {
            val builder = Request.Builder().url("$cleanBase$path")
            if (authenticated && !token.isNullOrBlank()) {
                builder.addHeader("Authorization", "Bearer $token")
            }
            val reqBody = bodyJson?.toRequestBody(jsonMediaType)
            when (method) {
                "GET" -> builder.get()
                "POST" -> builder.post(reqBody ?: "{}".toRequestBody(jsonMediaType))
                "PUT" -> builder.put(reqBody ?: "{}".toRequestBody(jsonMediaType))
                "DELETE" -> builder.delete(reqBody)
            }
            return builder.build()
        }

        val usedToken = if (authenticated) accessTokenProvider() else null
        try {
            client.newCall(buildCall(usedToken)).execute().use { resp ->
                val raw = resp.body?.string().orEmpty()
                if (resp.code == 401 && authenticated && path != "/api/v1/auth/refresh") {
                    if (tryRefreshAccessTokenSync(usedToken)) {
                        val freshToken = accessTokenProvider()
                        client.newCall(buildCall(freshToken)).execute().use { retryResp ->
                            val retryRaw = retryResp.body?.string().orEmpty()
                            if (!retryResp.isSuccessful) {
                                throw ApiException(retryResp.code, cleanErrorMessage(retryResp.code, retryRaw))
                            }
                            return@withContext retryRaw
                        }
                    }
                }
                if (!resp.isSuccessful) {
                    throw ApiException(resp.code, cleanErrorMessage(resp.code, raw))
                }
                raw
            }
        } catch (ex: ApiException) {
            throw ex
        } catch (ex: Exception) {
            throw ApiException(
                0,
                "Cannot reach server at $cleanBase. Check internet connection or wait a few seconds if the server is waking up (${ex.javaClass.simpleName})."
            )
        }
    }

    suspend fun registerParent(req: ParentRegisterRequest): TokenPairResponse =
        json.decodeFromString(execute("POST", "/api/v1/auth/register", json.encodeToString(req), false))

    suspend fun loginParent(req: ParentLoginRequest): TokenPairResponse =
        json.decodeFromString(execute("POST", "/api/v1/auth/login", json.encodeToString(req), false))

    suspend fun pairDevice(req: DevicePairRequest): TokenPairResponse =
        json.decodeFromString(execute("POST", "/api/v1/auth/pair-device", json.encodeToString(req), false))

    suspend fun listChildren(): List<ChildDto> =
        json.decodeFromString(execute("GET", "/api/v1/children"))

    suspend fun createChild(req: ChildCreateRequest): ChildDto =
        json.decodeFromString(execute("POST", "/api/v1/children", json.encodeToString(req)))

    suspend fun createPairingCode(childId: String): PairingCodeResponse =
        json.decodeFromString(execute("POST", "/api/v1/children/$childId/pairing-code"))

    suspend fun getChildOverview(childId: String): ChildOverviewDto =
        json.decodeFromString(execute("GET", "/api/v1/children/$childId/overview"))

    suspend fun listTasks(childId: String): List<TaskDto> =
        json.decodeFromString(execute("GET", "/api/v1/children/$childId/tasks"))

    suspend fun createTask(childId: String, req: TaskCreateRequest): TaskDto =
        json.decodeFromString(execute("POST", "/api/v1/children/$childId/tasks", json.encodeToString(req)))

    suspend fun submitTask(taskId: String, req: TaskSubmissionRequest): TaskSubmissionResponse =
        json.decodeFromString(execute("POST", "/api/v1/tasks/$taskId/submit", json.encodeToString(req)))

    suspend fun requestUnlock(childId: String, minutes: Int): UnlockGrantDto =
        json.decodeFromString(
            execute("POST", "/api/v1/children/$childId/unlock-requests", json.encodeToString(RequestUnlockBody(minutes)))
        )

    suspend fun getRestrictedApps(childId: String): List<RestrictedAppDto> =
        json.decodeFromString(execute("GET", "/api/v1/children/$childId/apps"))

    suspend fun updateRestrictedApps(childId: String, apps: List<RestrictedAppDto>): List<RestrictedAppDto> =
        json.decodeFromString(
            execute("PUT", "/api/v1/children/$childId/apps", json.encodeToString(RestrictedAppsUpdateRequest(apps)))
        )

    suspend fun getRewardRules(childId: String): RewardRuleDto =
        json.decodeFromString(execute("GET", "/api/v1/children/$childId/rules"))

    suspend fun updateRewardRules(childId: String, req: RewardRuleUpdateRequest): RewardRuleDto =
        json.decodeFromString(execute("PUT", "/api/v1/children/$childId/rules", json.encodeToString(req)))

    suspend fun deleteTask(taskId: String) {
        execute("DELETE", "/api/v1/tasks/$taskId")
    }

    suspend fun listPendingSubmissions(childId: String): List<PendingSubmissionItem> =
        json.decodeFromString(execute("GET", "/api/v1/children/$childId/submissions/pending"))

    suspend fun decideSubmission(submissionId: String, decision: String): TaskSubmissionResponse =
        json.decodeFromString(
            execute("POST", "/api/v1/submissions/$submissionId/decision", json.encodeToString(ParentApprovalRequest(decision)))
        )

    suspend fun remoteLock(childId: String, locked: Boolean, reason: String = "Parent remote lock") {
        execute("POST", "/api/v1/children/$childId/remote-lock", json.encodeToString(RemoteLockRequest(locked, reason)))
    }

    suspend fun bonusUnlock(childId: String, minutes: Int, reason: String = "Parent bonus"): UnlockGrantDto =
        json.decodeFromString(
            execute("POST", "/api/v1/children/$childId/bonus-unlock", json.encodeToString(BonusUnlockRequest(minutes, reason = reason)))
        )

    suspend fun listSafetyEvents(childId: String): List<SafetyEventDto> =
        json.decodeFromString(execute("GET", "/api/v1/children/$childId/safety-events"))

    suspend fun reviewSafetyEvent(childId: String, eventId: String) {
        execute("POST", "/api/v1/children/$childId/safety-events/$eventId/review")
    }

    suspend fun generateAiPlan(childId: String): List<TaskDto> =
        json.decodeFromString(execute("POST", "/api/v1/children/$childId/ai-plan/generate"))

    suspend fun approveAiPlan(childId: String): List<TaskDto> =
        json.decodeFromString(execute("POST", "/api/v1/children/$childId/ai-plan/approve-all"))

    suspend fun getOfflineBundle(childId: String): OfflineBundleResponse =
        json.decodeFromString(execute("GET", "/api/v1/children/$childId/offline-bundle"))

    suspend fun startVoiceSession(childId: String): VoiceSessionStartResponse =
        json.decodeFromString(execute("POST", "/api/v1/children/$childId/voice/session"))

    suspend fun updatePushToken(deviceToken: String) {
        execute("POST", "/api/v1/devices/push-token", json.encodeToString(PushTokenUpdateRequest(deviceToken)))
    }

    suspend fun getWeeklyReport(childId: String): WeeklyReportResponse =
        json.decodeFromString(execute("GET", "/api/v1/children/$childId/reports/weekly"))

    suspend fun setConsent(childId: String, req: ConsentUpdateRequest): ConsentItemResponse =
        json.decodeFromString(execute("POST", "/api/v1/children/$childId/consents", json.encodeToString(req)))

    suspend fun listFamilyMembers(childId: String): List<FamilyMemberResponse> =
        json.decodeFromString(execute("GET", "/api/v1/children/$childId/family-members"))

    suspend fun inviteFamilyMember(childId: String, req: FamilyMemberInviteRequest): FamilyMemberResponse =
        json.decodeFromString(execute("POST", "/api/v1/children/$childId/family-members", json.encodeToString(req)))

    suspend fun deleteChild(childId: String) {
        execute("DELETE", "/api/v1/children/$childId")
    }

    suspend fun getPointsLedger(childId: String): List<PointLedgerItem> =
        json.decodeFromString(execute("GET", "/api/v1/children/$childId/ledger"))

    suspend fun setupMfa(): MfaSetupResponse =
        json.decodeFromString(execute("POST", "/api/v1/auth/mfa/setup"))

    suspend fun verifyMfa(code: String) {
        execute("POST", "/api/v1/auth/mfa/verify", json.encodeToString(MfaVerifyRequest(code)))
    }

    suspend fun uploadTaskEvidence(taskId: String, bytes: ByteArray, filename: String = "photo.jpg"): EvidenceUploadResponse =
        withContext(Dispatchers.IO) {
            val cleanBase = baseUrl.trimEnd('/')
            val lower = filename.lowercase()
            val mediaType = when {
                lower.endsWith(".pdf") -> "application/pdf"
                lower.endsWith(".png") -> "image/png"
                lower.endsWith(".webp") -> "image/webp"
                else -> "image/jpeg"
            }.toMediaType()
            val body = MultipartBody.Builder()
                .setType(MultipartBody.FORM)
                .addFormDataPart(
                    "file",
                    filename,
                    bytes.toRequestBody(mediaType),
                )
                .build()
            val builder = Request.Builder().url("$cleanBase/api/v1/tasks/$taskId/evidence").post(body)
            accessTokenProvider()?.let { builder.addHeader("Authorization", "Bearer $it") }
            client.newCall(builder.build()).execute().use { resp ->
                val raw = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) throw ApiException(resp.code, raw)
                json.decodeFromString(raw)
            }
        }

    suspend fun downloadEvidenceBytes(taskId: String, objectKey: String): ByteArray =
        withContext(Dispatchers.IO) {
            val cleanBase = baseUrl.trimEnd('/')
            val builder = Request.Builder().url("$cleanBase/api/v1/tasks/$taskId/evidence/$objectKey").get()
            accessTokenProvider()?.let { builder.addHeader("Authorization", "Bearer $it") }
            client.newCall(builder.build()).execute().use { resp ->
                if (!resp.isSuccessful) throw ApiException(resp.code, "HTTP ${resp.code}")
                resp.body?.bytes() ?: ByteArray(0)
            }
        }

    suspend fun heartbeat(req: DeviceHeartbeatRequest): DeviceHeartbeatResponse =
        json.decodeFromString(execute("POST", "/api/v1/devices/heartbeat", json.encodeToString(req)))

    suspend fun logMood(childId: String, mood: String, note: String? = null): MoodCheckInDto =
        json.decodeFromString(execute("POST", "/api/v1/children/$childId/moods", json.encodeToString(MoodCreateRequest(mood, note))))

    suspend fun listMoods(childId: String): List<MoodCheckInDto> =
        json.decodeFromString(execute("GET", "/api/v1/children/$childId/moods"))

    suspend fun getGamification(childId: String, weekOffset: Int = 0): GamificationResponseDto =
        json.decodeFromString(execute("GET", "/api/v1/children/$childId/gamification?week_offset=$weekOffset"))

    suspend fun getLeaderboard(childId: String): List<LeaderboardEntryDto> =
        json.decodeFromString(execute("GET", "/api/v1/children/$childId/leaderboard"))

    suspend fun askCoach(
        childId: String,
        question: String,
        history: List<ChatTurnDto> = emptyList(),
    ): AskCoachResponse =
        json.decodeFromString(execute("POST", "/api/v1/children/$childId/ask", json.encodeToString(AskCoachRequest(question, history))))

    suspend fun voiceTurn(childId: String, req: VoiceTurnRequest): VoiceTurnResponse =
        json.decodeFromString(execute("POST", "/api/v1/children/$childId/voice/turn", json.encodeToString(req)))

    suspend fun getAiStatus(): AiProviderStatusDto =
        json.decodeFromString(execute("GET", "/api/v1/auth/ai-status", null, false))

    suspend fun listParentNotifications(): ParentNotificationsResponse =
        json.decodeFromString(execute("GET", "/api/v1/notifications"))

    suspend fun markNotificationRead(notificationId: String) {
        execute("POST", "/api/v1/notifications/$notificationId/read")
    }

    suspend fun markAllNotificationsRead() {
        execute("POST", "/api/v1/notifications/read-all")
    }
}
