from datetime import date, datetime, time
from typing import Any
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class TokenPairResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    role: str
    user_id: UUID | None = None
    child_id: UUID | None = None
    device_id: UUID | None = None


class ParentRegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=1, max_length=100)
    locale: str = "en-US"
    consent_version: str = "1.0"


class ParentLoginRequest(BaseModel):
    email: EmailStr
    password: str
    mfa_code: str | None = None


class MfaSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str


class MfaVerifyRequest(BaseModel):
    code: str = Field(min_length=6, max_length=6)


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class ChildCreateRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=100)
    birth_year: int = Field(ge=2005, le=2024)
    grade: str = ""
    language: str = "en"
    interests: list[str] = Field(default_factory=list)
    voice_enabled: bool = True


class ChildResponse(BaseModel):
    id: UUID
    display_name: str
    birth_year: int
    grade: str
    language: str
    interests: list[str]
    voice_enabled: bool
    points_balance: int = 0

    model_config = {"from_attributes": True}


class PairingCodeResponse(BaseModel):
    code: str
    child_id: UUID
    expires_at: datetime
    qr_payload: str = ""
    qr_svg: str = ""


class DevicePairRequest(BaseModel):
    code: str = Field(min_length=4, max_length=12)
    device_name: str = Field(default="Android Phone", max_length=128)
    platform: str = "android"
    device_token: str = ""
    agent_version: str = "0.1.0"
    is_device_owner: bool = False


class QuizQuestionCreate(BaseModel):
    prompt: str
    options: list[str] = Field(default_factory=list)
    correct_answer: str
    hint: str = ""
    difficulty: int = 1


class QuizQuestionPublic(BaseModel):
    id: UUID
    prompt: str
    options: list[str]
    difficulty: int

    model_config = {"from_attributes": True}


class TaskCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    category: str = "learning"
    verification_type: str = "auto"
    points: int = Field(default=10, ge=1, le=500)
    due_date: date | None = None
    source: str = "parent"
    questions: list[QuizQuestionCreate] = Field(default_factory=list)


class TaskResponse(BaseModel):
    id: UUID
    child_id: UUID
    title: str
    description: str
    category: str
    verification_type: str
    points: int
    source: str
    status: str
    due_date: date
    questions: list[QuizQuestionPublic] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class TaskUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    category: str | None = None
    points: int | None = Field(default=None, ge=1, le=500)
    status: str | None = Field(default=None, pattern="^(proposed|approved|in_progress|submitted|verified|rejected|expired)$")
    due_date: date | None = None


class PendingSubmissionItem(BaseModel):
    submission_id: UUID
    task_id: UUID
    task_title: str
    points: int
    evidence_type: str
    evidence_ref: str
    submitted_at: datetime


class PointLedgerItem(BaseModel):
    id: UUID
    delta: int
    reason: str
    task_id: UUID | None = None
    balance_after: int
    created_at: datetime

    model_config = {"from_attributes": True}


class TaskSubmissionRequest(BaseModel):
    client_uuid: str = Field(min_length=8, max_length=64)
    evidence_type: str = "text"
    evidence_ref: str = ""
    answer_text: str | None = None
    submitted_at: datetime | None = None


class TaskSubmissionResponse(BaseModel):
    submission_id: UUID
    task_id: UUID
    task_status: str
    parent_decision: str
    points_awarded: int
    new_balance: int
    deduplicated: bool = False
    ai_feedback: str = ""
    ai_score: float | None = None


class ParentApprovalRequest(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")


class RewardRuleUpdateRequest(BaseModel):
    points_per_minute: float | None = Field(default=None, gt=0, le=100)
    daily_max_minutes: int | None = Field(default=None, ge=0, le=480)
    bedtime_start: time | None = None
    bedtime_end: time | None = None
    school_hours: dict[str, Any] | None = None
    approval_threshold_points: int | None = Field(default=None, ge=0, le=1000)
    offline_daily_cap_minutes: int | None = Field(default=None, ge=0, le=120)


class RewardRuleResponse(BaseModel):
    child_id: UUID
    points_per_minute: float
    daily_max_minutes: int
    bedtime_start: time
    bedtime_end: time
    school_hours: dict[str, Any]
    approval_threshold_points: int
    offline_daily_cap_minutes: int

    model_config = {"from_attributes": True}


class RestrictedAppItem(BaseModel):
    package_name: str
    app_label: str = ""
    app_group: str = "entertainment"
    policy: str = Field(default="earn_to_unlock", pattern="^(always_locked|earn_to_unlock|always_allowed)$")


class RestrictedAppsUpdateRequest(BaseModel):
    apps: list[RestrictedAppItem]


class RequestUnlockBody(BaseModel):
    minutes: int = Field(ge=1, le=120)
    app_group: str = "all_restricted"


class UnlockGrantResponse(BaseModel):
    id: UUID
    child_id: UUID
    app_group: str
    minutes: int
    issued_at: datetime
    expires_at: datetime
    signature: str
    revoked: bool
    granted_by: str

    model_config = {"from_attributes": True}


class RemoteLockRequest(BaseModel):
    locked: bool
    reason: str = "Parent remote control"


class BonusUnlockRequest(BaseModel):
    minutes: int = Field(ge=1, le=240)
    app_group: str = "all_restricted"
    reason: str = "Parent bonus"


class InstalledAppInfo(BaseModel):
    package_name: str
    app_label: str


class UsageItem(BaseModel):
    package_or_group: str
    foreground_minutes: int = Field(ge=0, le=1440)


class DeviceHeartbeatRequest(BaseModel):
    agent_version: str = "0.1.0"
    is_device_owner: bool = False
    tamper_detected: bool = False
    tamper_reason: str = ""
    installed_apps: list[InstalledAppInfo] | None = None
    usage_today: list[UsageItem] | None = None


class DeviceCommandResponse(BaseModel):
    id: UUID
    command_type: str
    payload: dict[str, Any]
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class DeviceHeartbeatResponse(BaseModel):
    server_time: datetime
    force_locked: bool
    active_grants: list[UnlockGrantResponse]
    restricted_apps: list[RestrictedAppItem]
    reward_rule: RewardRuleResponse
    pending_commands: list[DeviceCommandResponse]


class ChildOverviewResponse(BaseModel):
    child: ChildResponse
    points_balance: int
    unlocked_minutes_today: int
    tasks_completed_today: int
    tasks_total_today: int
    force_locked: bool
    active_grants: list[UnlockGrantResponse]
    pending_approvals: int
    recent_alerts: int


class ElevenLabsToolWebhook(BaseModel):
    tool_call_id: str
    tool_name: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    conversation_id: str


class OfflineQuizQuestion(BaseModel):
    id: UUID
    prompt: str
    options: list[str]
    hint: str
    difficulty: int
    answer_hash: str


class OfflineTaskBundleItem(BaseModel):
    id: UUID
    title: str
    description: str
    category: str
    verification_type: str
    points: int
    questions: list[OfflineQuizQuestion] = Field(default_factory=list)


class OfflineBundleResponse(BaseModel):
    child_id: UUID
    server_time: datetime
    offline_daily_cap_minutes: int
    tasks: list[OfflineTaskBundleItem]


class PushTokenUpdateRequest(BaseModel):
    device_token: str = Field(min_length=1, max_length=512)


class VoiceSessionStartResponse(BaseModel):
    session_id: str
    conversation_id: str
    mode: str
    tts_model: str
    signed_url: str | None = None
    child_name: str
    language: str


class VoiceSessionBindRequest(BaseModel):
    conversation_id: str = Field(min_length=3, max_length=128)


class VoiceSessionEndRequest(BaseModel):
    transcript: str = ""
    summary: str = ""
    time_in_call_secs: int = 0


class ElevenLabsPostCallWebhook(BaseModel):
    conversation_id: str
    transcript: str = ""
    summary: str = ""
    time_in_call_secs: int = 0


class ConsentUpdateRequest(BaseModel):
    purpose: str = Field(min_length=2, max_length=64)
    granted: bool
    policy_version: str = "1.0"


class ConsentItemResponse(BaseModel):
    purpose: str
    granted: bool
    policy_version: str
    timestamp: datetime


class FamilyMemberInviteRequest(BaseModel):
    email: EmailStr
    permission_level: str = Field(default="view", pattern="^(view|manage)$")


class FamilyMemberResponse(BaseModel):
    user_id: UUID
    email: str
    display_name: str
    permission_level: str


class UsageByAppItem(BaseModel):
    package_or_group: str
    minutes: int


class WellbeingInsightItem(BaseModel):
    id: str
    insight_type: str
    message: str
    parent_seen: bool
    period_end: str


class WeeklyReportResponse(BaseModel):
    child_id: str
    period_start: str
    period_end: str
    points_balance: int
    points_earned_7d: int
    unlocked_minutes_7d: int
    tasks_completed_7d: int
    tasks_total_7d: int
    reading_tasks_completed_7d: int
    chore_tasks_completed_7d: int
    quiz_attempts_7d: int
    quiz_accuracy_pct: float
    total_screen_minutes_7d: int
    usage_by_app: list[UsageByAppItem]
    insights: list[WellbeingInsightItem]
    adaptive_level: int = 1
    strengths: list[str] = Field(default_factory=list)
    learning_gaps: list[str] = Field(default_factory=list)
    recommended_goal: str = ""
    category_breakdown: dict[str, dict[str, int]] = Field(default_factory=dict)
    difficulty_breakdown: dict[str, dict[str, float | int]] = Field(default_factory=dict)


class AiPlanGenerateRequest(BaseModel):
    learning_goal: str = Field(default="", max_length=200)
    focus_subjects: list[str] = Field(default_factory=list, max_length=6)
    difficulty_override: int | None = Field(default=None, ge=1, le=3)


class MoodCreateRequest(BaseModel):
    mood: str = Field(pattern="^(happy|calm|sleepy|bored|frustrated|excited)$")
    note: str | None = Field(default=None, max_length=240)


class MoodCheckInResponse(BaseModel):
    id: str
    child_id: str
    mood: str
    note: str | None = None
    logged_date: str
    points_awarded: int
    points_balance: int
    flagged_safety: bool = False
    created_at: str


class LeaderboardEntry(BaseModel):
    rank: int
    child_id: str
    name: str
    age_band: str
    points_balance: int
    tasks_completed_7d: int
    current_streak: int
    today_mood: str | None = None


class WeekDayStatus(BaseModel):
    label: str
    date: str
    completed: bool
    is_today: bool = False
    tasks_completed: int = 0
    points_earned: int = 0
    mood: str | None = None
    summary: str = ""


class GamificationResponse(BaseModel):
    child_id: str
    child_name: str
    points_balance: int
    daily_goal_minutes: int
    unlocked_minutes_today: int
    daily_goal_pct: int
    current_streak: int
    longest_streak: int
    tasks_completed_today: int
    tasks_total_active: int
    today_mood: str | None = None
    allowance_points: int
    allowance_usd: float
    week_days: list[WeekDayStatus]
    recent_moods: list[MoodCheckInResponse]


class ChatTurn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    text: str = Field(min_length=1, max_length=600)


class AskCoachRequest(BaseModel):
    question: str = Field(min_length=1, max_length=400)
    history: list[ChatTurn] = Field(default_factory=list, max_length=12)


class AskCoachResponse(BaseModel):
    answer: str
    flagged_safety: bool = False
    category: str | None = None
    suggested_action: str | None = None


class VoiceTurnRequest(BaseModel):
    conversation_id: str | None = None
    user_text: str = Field(min_length=1, max_length=500)
    history: list[ChatTurn] = Field(default_factory=list, max_length=12)


class VoiceTurnResponse(BaseModel):
    conversation_id: str
    reply_text: str
    tool_executed: str | None = None
    points_balance: int
    points_awarded: int = 0
    flagged_safety: bool = False
    suggested_action: str | None = None
    voice_provider: str = "local_browser_speech"
    audio_base64: str | None = None
    audio_mime: str | None = None

