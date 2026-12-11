package com.yazh.shared.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class TokenPairResponse(
    @SerialName("access_token") val accessToken: String,
    @SerialName("refresh_token") val refreshToken: String,
    @SerialName("token_type") val tokenType: String = "bearer",
    val role: String,
    @SerialName("user_id") val userId: String? = null,
    @SerialName("child_id") val childId: String? = null,
    @SerialName("device_id") val deviceId: String? = null,
)

@Serializable
data class ParentRegisterRequest(
    val email: String,
    val password: String,
    @SerialName("display_name") val displayName: String,
)

@Serializable
data class ParentLoginRequest(
    val email: String,
    val password: String,
    @SerialName("mfa_code") val mfaCode: String? = null,
)

@Serializable
data class MfaSetupResponse(
    val secret: String,
    @SerialName("otpauth_uri") val otpauthUri: String,
)

@Serializable
data class MfaVerifyRequest(
    val code: String,
)

@Serializable
data class EvidenceUploadResponse(
    @SerialName("evidence_ref") val evidenceRef: String,
    val encrypted: Boolean = true,
)

@Serializable
data class ChildCreateRequest(
    @SerialName("display_name") val displayName: String,
    @SerialName("birth_year") val birthYear: Int,
    val grade: String = "",
    val language: String = "en",
    val interests: List<String> = emptyList(),
)

@Serializable
data class ChildDto(
    val id: String,
    @SerialName("display_name") val displayName: String,
    @SerialName("birth_year") val birthYear: Int,
    val grade: String = "",
    val language: String = "en",
    val interests: List<String> = emptyList(),
    @SerialName("voice_enabled") val voiceEnabled: Boolean = true,
    @SerialName("points_balance") val pointsBalance: Int = 0,
)

@Serializable
data class PairingCodeResponse(
    val code: String,
    @SerialName("child_id") val childId: String,
    @SerialName("expires_at") val expiresAt: String,
    @SerialName("qr_payload") val qrPayload: String = "",
    @SerialName("qr_svg") val qrSvg: String = "",
)

@Serializable
data class DevicePairRequest(
    val code: String,
    @SerialName("device_name") val deviceName: String,
    val platform: String = "android",
    @SerialName("agent_version") val agentVersion: String = "0.1.0",
    @SerialName("is_device_owner") val isDeviceOwner: Boolean = false,
)

@Serializable
data class QuizQuestionPublic(
    val id: String,
    val prompt: String,
    val options: List<String> = emptyList(),
    val difficulty: Int = 1,
)

@Serializable
data class QuizQuestionCreate(
    val prompt: String,
    val options: List<String> = emptyList(),
    @SerialName("correct_answer") val correctAnswer: String,
    val hint: String = "",
)

@Serializable
data class TaskCreateRequest(
    val title: String,
    val description: String = "",
    val category: String = "learning",
    @SerialName("verification_type") val verificationType: String = "auto",
    val points: Int = 10,
    val questions: List<QuizQuestionCreate> = emptyList(),
)

@Serializable
data class TaskDto(
    val id: String,
    @SerialName("child_id") val childId: String,
    val title: String,
    val description: String = "",
    val category: String,
    @SerialName("verification_type") val verificationType: String,
    val points: Int,
    val source: String,
    val status: String,
    @SerialName("due_date") val dueDate: String,
    val questions: List<QuizQuestionPublic> = emptyList(),
)

@Serializable
data class TaskSubmissionRequest(
    @SerialName("client_uuid") val clientUuid: String,
    @SerialName("evidence_type") val evidenceType: String = "text",
    @SerialName("evidence_ref") val evidenceRef: String = "",
    @SerialName("answer_text") val answerText: String? = null,
    @SerialName("submitted_at") val submittedAt: String? = null,
)

@Serializable
data class TaskSubmissionResponse(
    @SerialName("submission_id") val submissionId: String,
    @SerialName("task_id") val taskId: String,
    @SerialName("task_status") val taskStatus: String,
    @SerialName("parent_decision") val parentDecision: String,
    @SerialName("points_awarded") val pointsAwarded: Int,
    @SerialName("new_balance") val newBalance: Int,
    val deduplicated: Boolean = false,
)

@Serializable
data class UnlockGrantDto(
    val id: String,
    @SerialName("child_id") val childId: String,
    @SerialName("app_group") val appGroup: String,
    val minutes: Int,
    @SerialName("issued_at") val issuedAt: String,
    @SerialName("expires_at") val expiresAt: String,
    val signature: String,
    val revoked: Boolean = false,
    @SerialName("granted_by") val grantedBy: String = "earned",
)

@Serializable
data class RestrictedAppDto(
    @SerialName("package_name") val packageName: String,
    @SerialName("app_label") val appLabel: String = "",
    @SerialName("app_group") val appGroup: String = "entertainment",
    val policy: String = "earn_to_unlock",
)

@Serializable
data class RestrictedAppsUpdateRequest(
    val apps: List<RestrictedAppDto>,
)

@Serializable
data class RewardRuleDto(
    @SerialName("child_id") val childId: String,
    @SerialName("points_per_minute") val pointsPerMinute: Double,
    @SerialName("daily_max_minutes") val dailyMaxMinutes: Int,
    @SerialName("bedtime_start") val bedtimeStart: String,
    @SerialName("bedtime_end") val bedtimeEnd: String,
    @SerialName("approval_threshold_points") val approvalThresholdPoints: Int,
    @SerialName("offline_daily_cap_minutes") val offlineDailyCapMinutes: Int,
)

@Serializable
data class RewardRuleUpdateRequest(
    @SerialName("points_per_minute") val pointsPerMinute: Double? = null,
    @SerialName("daily_max_minutes") val dailyMaxMinutes: Int? = null,
    @SerialName("bedtime_start") val bedtimeStart: String? = null,
    @SerialName("bedtime_end") val bedtimeEnd: String? = null,
)

@Serializable
data class InstalledAppInfo(
    @SerialName("package_name") val packageName: String,
    @SerialName("app_label") val appLabel: String,
)

@Serializable
data class UsageItem(
    @SerialName("package_or_group") val packageOrGroup: String,
    @SerialName("foreground_minutes") val foregroundMinutes: Int,
)

@Serializable
data class DeviceCommandDto(
    val id: String,
    @SerialName("command_type") val commandType: String,
    val status: String,
    @SerialName("created_at") val createdAt: String,
)

@Serializable
data class DeviceHeartbeatRequest(
    @SerialName("agent_version") val agentVersion: String = "0.1.0",
    @SerialName("is_device_owner") val isDeviceOwner: Boolean = false,
    @SerialName("tamper_detected") val tamperDetected: Boolean = false,
    @SerialName("tamper_reason") val tamperReason: String = "",
    @SerialName("installed_apps") val installedApps: List<InstalledAppInfo>? = null,
    @SerialName("usage_today") val usageToday: List<UsageItem>? = null,
)

@Serializable
data class DeviceHeartbeatResponse(
    @SerialName("server_time") val serverTime: String,
    @SerialName("force_locked") val forceLocked: Boolean,
    @SerialName("active_grants") val activeGrants: List<UnlockGrantDto>,
    @SerialName("restricted_apps") val restrictedApps: List<RestrictedAppDto>,
    @SerialName("reward_rule") val rewardRule: RewardRuleDto,
    @SerialName("pending_commands") val pendingCommands: List<DeviceCommandDto> = emptyList(),
)

@Serializable
data class RemoteLockRequest(
    val locked: Boolean,
    val reason: String = "Parent remote control",
)

@Serializable
data class BonusUnlockRequest(
    val minutes: Int,
    @SerialName("app_group") val appGroup: String = "all_restricted",
    val reason: String = "Parent bonus",
)

@Serializable
data class RequestUnlockBody(
    val minutes: Int,
    @SerialName("app_group") val appGroup: String = "all_restricted",
)

@Serializable
data class ChildOverviewDto(
    val child: ChildDto,
    @SerialName("points_balance") val pointsBalance: Int,
    @SerialName("unlocked_minutes_today") val unlockedMinutesToday: Int,
    @SerialName("tasks_completed_today") val tasksCompletedToday: Int,
    @SerialName("tasks_total_today") val tasksTotalToday: Int,
    @SerialName("force_locked") val forceLocked: Boolean,
    @SerialName("active_grants") val activeGrants: List<UnlockGrantDto>,
    @SerialName("pending_approvals") val pendingApprovals: Int,
    @SerialName("recent_alerts") val recentAlerts: Int,
)

@Serializable
data class SafetyEventDto(
    val id: String,
    val source: String,
    val severity: String,
    @SerialName("action_taken") val actionTaken: String,
    val details: String,
    val reviewed: Boolean,
    @SerialName("created_at") val createdAt: String,
)

@Serializable
data class PendingSubmissionItem(
    @SerialName("submission_id") val submissionId: String,
    @SerialName("task_id") val taskId: String,
    @SerialName("task_title") val taskTitle: String,
    val points: Int,
    @SerialName("evidence_type") val evidenceType: String,
    @SerialName("evidence_ref") val evidenceRef: String,
    @SerialName("submitted_at") val submittedAt: String,
)

@Serializable
data class ParentApprovalRequest(
    val decision: String,
)

@Serializable
data class OfflineQuizQuestion(
    val id: String,
    val prompt: String,
    val options: List<String> = emptyList(),
    val hint: String = "",
    val difficulty: Int = 1,
    @SerialName("answer_hash") val answerHash: String,
)

@Serializable
data class OfflineTaskBundleItem(
    val id: String,
    val title: String,
    val description: String = "",
    val category: String,
    @SerialName("verification_type") val verificationType: String,
    val points: Int,
    val questions: List<OfflineQuizQuestion> = emptyList(),
)

@Serializable
data class OfflineBundleResponse(
    @SerialName("child_id") val childId: String,
    @SerialName("server_time") val serverTime: String,
    @SerialName("offline_daily_cap_minutes") val offlineDailyCapMinutes: Int,
    val tasks: List<OfflineTaskBundleItem>,
)

@Serializable
data class PushTokenUpdateRequest(
    @SerialName("device_token") val deviceToken: String,
)

@Serializable
data class VoiceSessionStartResponse(
    @SerialName("session_id") val sessionId: String,
    @SerialName("conversation_id") val conversationId: String,
    val mode: String,
    @SerialName("tts_model") val ttsModel: String,
    @SerialName("signed_url") val signedUrl: String? = null,
    @SerialName("child_name") val childName: String,
    val language: String,
)

@Serializable
data class UsageByAppItem(
    @SerialName("package_or_group") val packageOrGroup: String,
    val minutes: Int,
)

@Serializable
data class WellbeingInsightItem(
    val id: String,
    @SerialName("insight_type") val insightType: String,
    val message: String,
    @SerialName("parent_seen") val parentSeen: Boolean,
    @SerialName("period_end") val periodEnd: String,
)

@Serializable
data class WeeklyReportResponse(
    @SerialName("child_id") val childId: String,
    @SerialName("period_start") val periodStart: String,
    @SerialName("period_end") val periodEnd: String,
    @SerialName("points_balance") val pointsBalance: Int,
    @SerialName("points_earned_7d") val pointsEarned7d: Int,
    @SerialName("unlocked_minutes_7d") val unlockedMinutes7d: Int,
    @SerialName("tasks_completed_7d") val tasksCompleted7d: Int,
    @SerialName("tasks_total_7d") val tasksTotal7d: Int,
    @SerialName("reading_tasks_completed_7d") val readingTasksCompleted7d: Int,
    @SerialName("chore_tasks_completed_7d") val choreTasksCompleted7d: Int,
    @SerialName("quiz_attempts_7d") val quizAttempts7d: Int,
    @SerialName("quiz_accuracy_pct") val quizAccuracyPct: Double,
    @SerialName("total_screen_minutes_7d") val totalScreenMinutes7d: Int,
    @SerialName("usage_by_app") val usageByApp: List<UsageByAppItem>,
    val insights: List<WellbeingInsightItem>,
)

@Serializable
data class ConsentUpdateRequest(
    val purpose: String,
    val granted: Boolean,
)

@Serializable
data class ConsentItemResponse(
    val purpose: String,
    val granted: Boolean,
    @SerialName("policy_version") val policyVersion: String,
    val timestamp: String,
)

@Serializable
data class FamilyMemberInviteRequest(
    val email: String,
    @SerialName("permission_level") val permissionLevel: String = "view",
)

@Serializable
data class FamilyMemberResponse(
    @SerialName("user_id") val userId: String,
    val email: String,
    @SerialName("display_name") val displayName: String,
    @SerialName("permission_level") val permissionLevel: String,
)

@Serializable
data class PointLedgerItem(
    val id: String,
    val delta: Int,
    val reason: String,
    @SerialName("task_id") val taskId: String? = null,
    @SerialName("balance_after") val balanceAfter: Int,
    @SerialName("created_at") val createdAt: String,
)

@Serializable
data class MoodCreateRequest(
    val mood: String,
    val note: String? = null,
)

@Serializable
data class MoodCheckInDto(
    val id: String,
    @SerialName("child_id") val childId: String,
    val mood: String,
    val note: String? = null,
    @SerialName("logged_date") val loggedDate: String,
    @SerialName("points_awarded") val pointsAwarded: Int,
    @SerialName("points_balance") val pointsBalance: Int,
    @SerialName("flagged_safety") val flaggedSafety: Boolean = false,
    @SerialName("created_at") val createdAt: String,
)

@Serializable
data class LeaderboardEntryDto(
    val rank: Int,
    @SerialName("child_id") val childId: String,
    val name: String,
    @SerialName("age_band") val ageBand: String,
    @SerialName("points_balance") val pointsBalance: Int,
    @SerialName("tasks_completed_7d") val tasksCompleted7d: Int,
    @SerialName("current_streak") val currentStreak: Int,
    @SerialName("today_mood") val todayMood: String? = null,
)

@Serializable
data class WeekDayStatusDto(
    val label: String,
    val date: String,
    val completed: Boolean,
    @SerialName("is_today") val isToday: Boolean = false,
    @SerialName("tasks_completed") val tasksCompleted: Int = 0,
    @SerialName("points_earned") val pointsEarned: Int = 0,
    val mood: String? = null,
    val summary: String = "",
)

@Serializable
data class GamificationResponseDto(
    @SerialName("child_id") val childId: String,
    @SerialName("child_name") val childName: String,
    @SerialName("points_balance") val pointsBalance: Int,
    @SerialName("daily_goal_minutes") val dailyGoalMinutes: Int,
    @SerialName("unlocked_minutes_today") val unlockedMinutesToday: Int,
    @SerialName("daily_goal_pct") val dailyGoalPct: Int,
    @SerialName("current_streak") val currentStreak: Int,
    @SerialName("longest_streak") val longestStreak: Int,
    @SerialName("tasks_completed_today") val tasksCompletedToday: Int,
    @SerialName("tasks_total_active") val tasksTotalActive: Int,
    @SerialName("today_mood") val todayMood: String? = null,
    @SerialName("allowance_points") val allowancePoints: Int,
    @SerialName("allowance_usd") val allowanceUsd: Double,
    @SerialName("week_days") val weekDays: List<WeekDayStatusDto> = emptyList(),
    @SerialName("recent_moods") val recentMoods: List<MoodCheckInDto> = emptyList(),
)

@Serializable
data class ChatTurnDto(
    val role: String,
    val text: String,
)

@Serializable
data class AskCoachRequest(
    val question: String,
    val history: List<ChatTurnDto> = emptyList(),
)

@Serializable
data class AskCoachResponse(
    val answer: String,
    @SerialName("flagged_safety") val flaggedSafety: Boolean = false,
    val category: String? = null,
    @SerialName("suggested_action") val suggestedAction: String? = null,
)

@Serializable
data class VoiceTurnRequest(
    @SerialName("conversation_id") val conversationId: String? = null,
    @SerialName("user_text") val userText: String,
    val history: List<ChatTurnDto> = emptyList(),
)

@Serializable
data class VoiceTurnResponse(
    @SerialName("conversation_id") val conversationId: String,
    @SerialName("reply_text") val replyText: String,
    @SerialName("tool_executed") val toolExecuted: String? = null,
    @SerialName("points_balance") val pointsBalance: Int,
    @SerialName("points_awarded") val pointsAwarded: Int = 0,
    @SerialName("flagged_safety") val flaggedSafety: Boolean = false,
    @SerialName("suggested_action") val suggestedAction: String? = null,
    @SerialName("voice_provider") val voiceProvider: String = "local_browser_speech",
    @SerialName("audio_base64") val audioBase64: String? = null,
    @SerialName("audio_mime") val audioMime: String? = null,
)

@Serializable
data class ParentNotificationDto(
    val id: String,
    @SerialName("child_id") val childId: String,
    @SerialName("event_type") val eventType: String,
    val title: String,
    val message: String,
    @SerialName("entity_type") val entityType: String = "",
    @SerialName("entity_id") val entityId: String = "",
    @SerialName("is_read") val isRead: Boolean = false,
    @SerialName("created_at") val createdAt: String = "",
)

@Serializable
data class ParentNotificationsResponse(
    @SerialName("unread_count") val unreadCount: Int = 0,
    val notifications: List<ParentNotificationDto> = emptyList(),
)

@Serializable
data class AiProviderStatusDto(
    @SerialName("active_mode") val activeMode: String = "deterministic_offline",
    @SerialName("fallback_provider") val fallbackProvider: String = "none",
    @SerialName("fallback_configured") val fallbackConfigured: Boolean = false,
    @SerialName("emergent_configured") val emergentConfigured: Boolean = false,
)
