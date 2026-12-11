import io
from datetime import datetime, time as dt_time, timedelta, timezone
from urllib.parse import quote
from uuid import UUID

import qrcode
import qrcode.image.svg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthContext,
    get_auth_context,
    require_parent,
    verify_child_or_parent_access,
    verify_parent_child_access,
)
from app.core.config import get_settings
from app.core.security import generate_pairing_code, utc_now
from app.db.session import get_db
from app.models import (
    AuditLog,
    Child,
    Consent,
    Device,
    DevicePairingCode,
    FamilyMember,
    MoodCheckIn,
    PointLedger,
    RewardRule,
    SafetyEvent,
    Task,
    TaskSubmission,
    UnlockGrant,
    User,
    VoiceSession,
)
from app.schemas.common import (
    AskCoachRequest,
    AskCoachResponse,
    ChildCreateRequest,
    ChildOverviewResponse,
    ChildResponse,
    ConsentItemResponse,
    ConsentUpdateRequest,
    FamilyMemberInviteRequest,
    FamilyMemberResponse,
    GamificationResponse,
    LeaderboardEntry,
    MoodCheckInResponse,
    MoodCreateRequest,
    PairingCodeResponse,
    UnlockGrantResponse,
    VoiceSessionBindRequest,
    VoiceSessionEndRequest,
    VoiceSessionStartResponse,
    VoiceTurnRequest,
    VoiceTurnResponse,
    WeekDayStatus,
    WeeklyReportResponse,
)
from app.services.coach import generate_conversational_reply
from app.services.policy import append_points, get_or_create_reward_rule, get_points_balance, log_audit
from app.services.reports import compute_weekly_report
from app.services.safety import check_stale_heartbeats, classify_text_safety, run_retention_cleanup
from app.services.voice import (
    bind_voice_conversation_id,
    create_voice_session,
    record_post_call_summary,
    synthesize_elevenlabs_tts,
)

router = APIRouter(prefix="/children", tags=["children"])


@router.post("", response_model=ChildResponse, status_code=status.HTTP_201_CREATED)
def create_child(
    body: ChildCreateRequest,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    child = Child(
        parent_id=parent.id,
        display_name=body.display_name,
        birth_year=body.birth_year,
        grade=body.grade,
        language=body.language,
        interests=body.interests,
        voice_enabled=body.voice_enabled,
    )
    db.add(child)
    db.flush()
    db.add(FamilyMember(child_id=child.id, user_id=parent.id, permission_level="manage"))
    db.add(RewardRule(child_id=child.id))
    log_audit(db, actor_id=parent.id, action="child_created", entity="children", entity_id=child.id)
    db.commit()
    db.refresh(child)

    return ChildResponse(
        id=child.id,
        display_name=child.display_name,
        birth_year=child.birth_year,
        grade=child.grade,
        language=child.language,
        interests=child.interests,
        voice_enabled=child.voice_enabled,
        points_balance=0,
    )


@router.get("", response_model=list[ChildResponse])
def list_children(parent: User = Depends(require_parent), db: Session = Depends(get_db)):
    shared_ids = [
        row.child_id
        for row in db.query(FamilyMember).filter(FamilyMember.user_id == parent.id).all()
    ]
    children = (
        db.query(Child)
        .filter((Child.parent_id == parent.id) | (Child.id.in_(shared_ids)))
        .all()
    )
    return [
        ChildResponse(
            id=c.id,
            display_name=c.display_name,
            birth_year=c.birth_year,
            grade=c.grade,
            language=c.language,
            interests=c.interests,
            voice_enabled=c.voice_enabled,
            points_balance=get_points_balance(db, c.id),
        )
        for c in children
    ]


@router.post("/{child_id}/pairing-code", response_model=PairingCodeResponse)
def create_pairing_code(
    child_id: UUID,
    request: Request,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id)
    code = generate_pairing_code()
    expires_at = utc_now() + timedelta(minutes=15)
    db.add(
        DevicePairingCode(
            code=code,
            parent_id=parent.id,
            child_id=child_id,
            expires_at=expires_at,
        )
    )
    db.commit()
    base_url = str(request.base_url).rstrip("/")
    qr_payload = f"yazh://pair?code={code}&url={quote(base_url, safe='')}"
    qr = qrcode.QRCode(version=None, box_size=8, border=2)
    qr.add_data(qr_payload)
    qr.make(fit=True)
    img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
    buf = io.BytesIO()
    img.save(buf)
    qr_svg = buf.getvalue().decode("utf-8")
    return PairingCodeResponse(
        code=code,
        child_id=child_id,
        expires_at=expires_at,
        qr_payload=qr_payload,
        qr_svg=qr_svg,
    )


@router.get("/{child_id}/overview", response_model=ChildOverviewResponse)
def get_child_overview(
    child_id: UUID,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    child = verify_parent_child_access(db, parent, child_id)
    now = utc_now()
    today = now.date()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    balance = get_points_balance(db, child_id)
    unlocked_today = (
        db.query(func.coalesce(func.sum(UnlockGrant.minutes), 0))
        .filter(
            UnlockGrant.child_id == child_id,
            UnlockGrant.issued_at >= day_start,
            UnlockGrant.revoked.is_(False),
        )
        .scalar()
    ) or 0

    tasks_today = db.query(Task).filter(Task.child_id == child_id, Task.due_date == today).all()
    completed_today = sum(1 for t in tasks_today if t.status == "verified")

    active_grants = (
        db.query(UnlockGrant)
        .filter(
            UnlockGrant.child_id == child_id,
            UnlockGrant.revoked.is_(False),
            UnlockGrant.expires_at > now,
        )
        .all()
    )
    locked = (
        db.query(Device)
        .filter(Device.child_id == child_id, Device.force_locked.is_(True))
        .first()
        is not None
    )
    pending_approvals = (
        db.query(TaskSubmission)
        .join(Task, TaskSubmission.task_id == Task.id)
        .filter(Task.child_id == child_id, TaskSubmission.parent_decision == "pending")
        .count()
    )
    recent_alerts = (
        db.query(SafetyEvent)
        .filter(SafetyEvent.child_id == child_id, SafetyEvent.reviewed_by.is_(None))
        .count()
    )

    return ChildOverviewResponse(
        child=ChildResponse(
            id=child.id,
            display_name=child.display_name,
            birth_year=child.birth_year,
            grade=child.grade,
            language=child.language,
            interests=child.interests,
            voice_enabled=child.voice_enabled,
            points_balance=balance,
        ),
        points_balance=balance,
        unlocked_minutes_today=int(unlocked_today),
        tasks_completed_today=completed_today,
        tasks_total_today=len(tasks_today),
        force_locked=locked,
        active_grants=[UnlockGrantResponse.model_validate(g) for g in active_grants],
        pending_approvals=pending_approvals,
        recent_alerts=recent_alerts,
    )


@router.get("/{child_id}/safety-events")
def list_safety_events(
    child_id: UUID,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id)
    events = (
        db.query(SafetyEvent)
        .filter(SafetyEvent.child_id == child_id)
        .order_by(SafetyEvent.created_at.desc())
        .limit(50)
        .all()
    )
    return [
        {
            "id": str(e.id),
            "source": e.source,
            "severity": e.severity,
            "action_taken": e.action_taken,
            "details": e.details,
            "reviewed": e.reviewed_by is not None,
            "created_at": e.created_at.isoformat(),
        }
        for e in events
    ]


@router.post("/{child_id}/safety-events/{event_id}/review")
def review_safety_event(
    child_id: UUID,
    event_id: UUID,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id)
    event = db.get(SafetyEvent, event_id)
    if not event or event.child_id != child_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Safety event not found")
    event.reviewed_by = parent.id
    log_audit(db, actor_id=parent.id, action="safety_event_reviewed", entity="safety_events", entity_id=event.id)
    db.commit()
    return {"id": str(event.id), "reviewed": True}


@router.get("/{child_id}/audit-logs")
def list_audit_logs(
    child_id: UUID,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id)
    child_task_ids = [r[0] for r in db.query(Task.id).filter(Task.child_id == child_id).all()]
    rows = (
        db.query(AuditLog)
        .filter(
            or_(
                AuditLog.entity_id == child_id,
                AuditLog.entity_id.in_(child_task_ids) if child_task_ids else False,
                AuditLog.actor_id == parent.id,
            )
        )
        .order_by(AuditLog.created_at.desc())
        .limit(40)
        .all()
    )
    return [
        {
            "id": str(r.id),
            "action": r.action,
            "entity": r.entity,
            "entity_id": str(r.entity_id) if r.entity_id else None,
            "metadata": r.metadata_json,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/{child_id}/voice/session", response_model=VoiceSessionStartResponse)
def start_voice_session(
    child_id: UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    child = verify_child_or_parent_access(db, auth, child_id)
    if not child.voice_enabled:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Voice is disabled by parent")
    return VoiceSessionStartResponse(**create_voice_session(db, child))


@router.post("/{child_id}/voice/session/{session_id}/bind")
def bind_voice_session(
    child_id: UUID,
    session_id: UUID,
    body: VoiceSessionBindRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """Bind an external ElevenLabs conversation_id to the backend VoiceSession."""
    verify_child_or_parent_access(db, auth, child_id)
    if not body.conversation_id.strip():
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="conversation_id cannot be blank")
    try:
        session = bind_voice_conversation_id(db, child_id, session_id, body.conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Voice session not found")
    return {"session_id": str(session.id), "conversation_id": session.agent_conversation_id}


@router.post("/{child_id}/voice/session/{conversation_id}/end")
def end_voice_session(
    child_id: UUID,
    conversation_id: str,
    body: VoiceSessionEndRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """JWT-authenticated endpoint to close a local/browser voice session and run safety screening."""
    verify_child_or_parent_access(db, auth, child_id)
    existing = (
        db.query(VoiceSession)
        .filter(VoiceSession.agent_conversation_id == conversation_id, VoiceSession.child_id == child_id)
        .first()
    )
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Voice session not found")
    session = record_post_call_summary(
        db=db,
        conversation_id=conversation_id,
        transcript=body.transcript,
        summary=body.summary,
        duration_secs=body.time_in_call_secs,
    )
    return {
        "recorded": True,
        "safety_flag": session.safety_flag if session else "none",
        "transcript_ref": session.transcript_ref if session else "",
    }


@router.get("/{child_id}/reports/weekly", response_model=WeeklyReportResponse)
def get_weekly_report(
    child_id: UUID,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id)
    return WeeklyReportResponse(**compute_weekly_report(db, child_id))


@router.get("/{child_id}/consents", response_model=list[ConsentItemResponse])
def list_consents(
    child_id: UUID,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id)
    rows = (
        db.query(Consent)
        .filter(Consent.child_id == child_id)
        .order_by(Consent.timestamp.desc())
        .all()
    )
    latest_by_purpose: dict[str, Consent] = {}
    for row in rows:
        if row.purpose not in latest_by_purpose:
            latest_by_purpose[row.purpose] = row
    return [
        ConsentItemResponse(
            purpose=c.purpose,
            granted=c.granted,
            policy_version=c.policy_version,
            timestamp=c.timestamp,
        )
        for c in latest_by_purpose.values()
    ]


@router.post("/{child_id}/consents", response_model=ConsentItemResponse)
def set_consent(
    child_id: UUID,
    body: ConsentUpdateRequest,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    child = verify_parent_child_access(db, parent, child_id, require_manage=True)
    now = utc_now()
    entry = Consent(
        user_id=parent.id,
        child_id=child_id,
        purpose=body.purpose,
        granted=body.granted,
        policy_version=body.policy_version,
        timestamp=now,
    )
    db.add(entry)
    if body.purpose == "voice_assistant":
        child.voice_enabled = body.granted
    log_audit(
        db,
        actor_id=parent.id,
        action="consent_updated",
        entity="consents",
        entity_id=child_id,
        metadata={"purpose": body.purpose, "granted": body.granted},
    )
    db.commit()
    return ConsentItemResponse(
        purpose=entry.purpose,
        granted=entry.granted,
        policy_version=entry.policy_version,
        timestamp=entry.timestamp,
    )


@router.get("/{child_id}/export")
def export_child_data(
    child_id: UUID,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    """COPPA / GDPR-K / India DPDP data portability export for parents."""
    child = verify_parent_child_access(db, parent, child_id)
    tasks = db.query(Task).filter(Task.child_id == child_id).all()
    ledger = db.query(PointLedger).filter(PointLedger.child_id == child_id).all()
    voices = db.query(VoiceSession).filter(VoiceSession.child_id == child_id).all()
    events = db.query(SafetyEvent).filter(SafetyEvent.child_id == child_id).all()
    consents = db.query(Consent).filter(Consent.child_id == child_id).all()
    log_audit(db, actor_id=parent.id, action="child_data_exported", entity="children", entity_id=child_id)
    db.commit()
    return {
        "exported_at": utc_now().isoformat(),
        "child": {
            "id": str(child.id),
            "display_name": child.display_name,
            "birth_year": child.birth_year,
            "grade": child.grade,
            "language": child.language,
            "interests": child.interests,
        },
        "tasks": [{"id": str(t.id), "title": t.title, "category": t.category, "status": t.status} for t in tasks],
        "point_ledger": [
            {"delta": p.delta, "reason": p.reason, "balance_after": p.balance_after, "at": p.created_at.isoformat()}
            for p in ledger
        ],
        "voice_sessions": [
            {"id": str(v.id), "summary": v.summary, "safety_flag": v.safety_flag, "started_at": v.started_at.isoformat()}
            for v in voices
        ],
        "safety_events": [
            {"source": e.source, "severity": e.severity, "details": e.details, "at": e.created_at.isoformat()}
            for e in events
        ],
        "consents": [
            {"purpose": c.purpose, "granted": c.granted, "version": c.policy_version, "at": c.timestamp.isoformat()}
            for c in consents
        ],
    }


@router.get("/{child_id}/family-members", response_model=list[FamilyMemberResponse])
def list_family_members(
    child_id: UUID,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id)
    rows = (
        db.query(FamilyMember, User)
        .join(User, FamilyMember.user_id == User.id)
        .filter(FamilyMember.child_id == child_id)
        .all()
    )
    return [
        FamilyMemberResponse(
            user_id=u.id,
            email=u.email,
            display_name=u.display_name,
            permission_level=fm.permission_level,
        )
        for fm, u in rows
    ]


@router.post("/{child_id}/family-members", response_model=FamilyMemberResponse)
def invite_family_member(
    child_id: UUID,
    body: FamilyMemberInviteRequest,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id, require_manage=True)
    target_user = db.query(User).filter(User.email == body.email.lower()).first()
    if not target_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Guardian email not registered yet")

    existing = (
        db.query(FamilyMember)
        .filter(FamilyMember.child_id == child_id, FamilyMember.user_id == target_user.id)
        .first()
    )
    if existing:
        existing.permission_level = body.permission_level
    else:
        db.add(
            FamilyMember(
                child_id=child_id,
                user_id=target_user.id,
                permission_level=body.permission_level,
            )
        )
    log_audit(
        db,
        actor_id=parent.id,
        action="family_member_updated",
        entity="children",
        entity_id=child_id,
        metadata={"target_user": str(target_user.id), "permission_level": body.permission_level},
    )
    db.commit()
    return FamilyMemberResponse(
        user_id=target_user.id,
        email=target_user.email,
        display_name=target_user.display_name,
        permission_level=body.permission_level,
    )


@router.post("/{child_id}/check-heartbeats")
def trigger_heartbeat_check(
    child_id: UUID,
    stale_minutes: int = 5,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id)
    flagged = check_stale_heartbeats(db, stale_minutes=stale_minutes)
    return {"flagged_count": len(flagged), "child_flagged": child_id in flagged}


@router.post("/{child_id}/retention-cleanup")
def trigger_retention_cleanup(
    child_id: UUID,
    retention_days: int = 30,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id, require_manage=True)
    return run_retention_cleanup(db, retention_days=retention_days)


@router.delete("/{child_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_child_data(
    child_id: UUID,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    """Privacy control: allow parent to delete child profile and cascaded data."""
    child = verify_parent_child_access(db, parent, child_id, require_manage=True)
    log_audit(db, actor_id=parent.id, action="child_data_deleted", entity="children", entity_id=child_id)
    db.delete(child)
    db.commit()


def _active_dates_for_child(db: Session, child_id: UUID) -> set:
    task_dates = {
        row[0].date()
        for row in db.query(TaskSubmission.submitted_at)
        .join(Task, TaskSubmission.task_id == Task.id)
        .filter(Task.child_id == child_id, Task.status == "verified")
        .all()
        if row[0] is not None
    }
    mood_dates = {
        row[0]
        for row in db.query(MoodCheckIn.logged_date)
        .filter(MoodCheckIn.child_id == child_id)
        .all()
    }
    return task_dates | mood_dates


def _compute_streaks_and_week(
    db: Session, child_id: UUID, week_offset: int = 0
) -> tuple[int, int, list[WeekDayStatus]]:
    today = utc_now().date()
    active_dates = _active_dates_for_child(db, child_id)

    current_streak = 0
    cursor = today
    if cursor not in active_dates and (today - timedelta(days=1)) in active_dates:
        cursor = today - timedelta(days=1)
    while cursor in active_dates:
        current_streak += 1
        cursor -= timedelta(days=1)

    longest_streak = current_streak
    if active_dates:
        sorted_dates = sorted(active_dates)
        run = 1
        best = 1
        for i in range(1, len(sorted_dates)):
            if (sorted_dates[i] - sorted_dates[i - 1]).days == 1:
                run += 1
                best = max(best, run)
            else:
                run = 1
        longest_streak = max(longest_streak, best)

    # Sunday-first week strip matching S-M-T-W-T-F-S design + per-day breakdown
    days_since_sunday = (today.weekday() + 1) % 7
    sunday = today - timedelta(days=days_since_sunday) + timedelta(weeks=week_offset)
    week_end = sunday + timedelta(days=6)

    verified_by_day: dict = {}
    for row in (
        db.query(TaskSubmission.submitted_at)
        .join(Task, TaskSubmission.task_id == Task.id)
        .filter(Task.child_id == child_id, Task.status == "verified")
        .all()
    ):
        if row[0] is not None:
            d = row[0].date()
            if sunday <= d <= week_end:
                verified_by_day[d] = verified_by_day.get(d, 0) + 1

    points_by_day: dict = {}
    for row in (
        db.query(PointLedger.created_at, PointLedger.delta)
        .filter(PointLedger.child_id == child_id, PointLedger.delta > 0)
        .all()
    ):
        if row[0] is not None:
            d = row[0].date()
            if sunday <= d <= week_end:
                points_by_day[d] = points_by_day.get(d, 0) + int(row[1])

    mood_by_day: dict = {}
    for row in (
        db.query(MoodCheckIn)
        .filter(MoodCheckIn.child_id == child_id, MoodCheckIn.logged_date >= sunday, MoodCheckIn.logged_date <= week_end)
        .order_by(MoodCheckIn.created_at.asc())
        .all()
    ):
        mood_by_day[row.logged_date] = row.mood

    labels = ["S", "M", "T", "W", "T", "F", "S"]
    week_days = []
    for idx in range(7):
        day_date = sunday + timedelta(days=idx)
        t_cnt = verified_by_day.get(day_date, 0)
        pts = points_by_day.get(day_date, 0)
        m_val = mood_by_day.get(day_date)
        parts = []
        if t_cnt:
            parts.append(f"{t_cnt} task{'s' if t_cnt > 1 else ''}")
        if pts:
            parts.append(f"+{pts} pts")
        if m_val:
            parts.append(f"Mood: {m_val}")
        summary = " | ".join(parts) if parts else ("Future day" if day_date > today else "No activity logged")
        week_days.append(
            WeekDayStatus(
                label=labels[idx],
                date=day_date.isoformat(),
                completed=day_date in active_dates,
                is_today=day_date == today,
                tasks_completed=t_cnt,
                points_earned=pts,
                mood=m_val,
                summary=summary,
            )
        )
    return current_streak, longest_streak, week_days


@router.post("/{child_id}/moods", response_model=MoodCheckInResponse, status_code=status.HTTP_201_CREATED)
def log_mood_checkin(
    child_id: UUID,
    body: MoodCreateRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    verify_child_or_parent_access(db, auth, child_id)
    today = utc_now().date()
    flagged = False
    clean_note = (body.note or "").strip()
    if clean_note:
        is_safe, severity, reason = classify_text_safety(clean_note)
        if not is_safe:
            flagged = True
            db.add(
                SafetyEvent(
                    child_id=child_id,
                    source="mood_checkin",
                    severity=severity,
                    action_taken="flagged_mood_note",
                    details=reason,
                )
            )
            clean_note = "[Filtered for safety]"

    existing_today = (
        db.query(MoodCheckIn)
        .filter(
            MoodCheckIn.child_id == child_id,
            MoodCheckIn.logged_date == today,
            MoodCheckIn.points_awarded > 0,
        )
        .first()
    )
    bonus = 0 if existing_today else 5
    entry = MoodCheckIn(
        child_id=child_id,
        mood=body.mood,
        note=clean_note,
        logged_date=today,
        points_awarded=bonus,
    )
    db.add(entry)
    db.flush()

    if bonus > 0:
        append_points(db, child_id, bonus, "daily_mood_checkin")

    log_audit(db, actor_id=auth.subject_id, action="mood_logged", entity="mood_checkins", entity_id=entry.id)
    db.commit()
    db.refresh(entry)
    balance = get_points_balance(db, child_id)

    return MoodCheckInResponse(
        id=str(entry.id),
        child_id=str(entry.child_id),
        mood=entry.mood,
        note=entry.note or None,
        logged_date=entry.logged_date.isoformat(),
        points_awarded=entry.points_awarded,
        points_balance=balance,
        flagged_safety=flagged,
        created_at=entry.created_at.isoformat(),
    )


@router.get("/{child_id}/moods", response_model=list[MoodCheckInResponse])
def list_mood_checkins(
    child_id: UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    verify_child_or_parent_access(db, auth, child_id)
    rows = (
        db.query(MoodCheckIn)
        .filter(MoodCheckIn.child_id == child_id)
        .order_by(MoodCheckIn.created_at.desc())
        .limit(14)
        .all()
    )
    balance = get_points_balance(db, child_id)
    return [
        MoodCheckInResponse(
            id=str(r.id),
            child_id=str(r.child_id),
            mood=r.mood,
            note=r.note or None,
            logged_date=r.logged_date.isoformat(),
            points_awarded=r.points_awarded,
            points_balance=balance,
            flagged_safety=False,
            created_at=r.created_at.isoformat(),
        )
        for r in rows
    ]


@router.get("/{child_id}/gamification", response_model=GamificationResponse)
def get_child_gamification(
    child_id: UUID,
    week_offset: int = Query(default=0, ge=-12, le=4),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    child = verify_child_or_parent_access(db, auth, child_id)
    rule = get_or_create_reward_rule(db, child_id)
    balance = get_points_balance(db, child_id)
    now = utc_now()
    today = now.date()

    today_start = datetime.combine(today, dt_time.min, tzinfo=timezone.utc)
    today_end = today_start + timedelta(days=1)
    unlocked_today = (
        db.query(func.coalesce(func.sum(UnlockGrant.minutes), 0))
        .filter(
            UnlockGrant.child_id == child_id,
            UnlockGrant.revoked.is_(False),
            UnlockGrant.issued_at >= today_start,
            UnlockGrant.issued_at < today_end,
        )
        .scalar()
    ) or 0
    daily_cap = max(1, int(rule.daily_max_minutes or 90))
    daily_goal_pct = min(100, round((int(unlocked_today) / daily_cap) * 100))

    tasks = db.query(Task).filter(Task.child_id == child_id).all()
    tasks_completed_today = sum(
        1 for t in tasks if t.status == "verified" and t.due_date == today
    )
    tasks_total_active = sum(1 for t in tasks if t.status in {"approved", "in_progress"})

    current_streak, longest_streak, week_days = _compute_streaks_and_week(db, child_id, week_offset=week_offset)
    recent_rows = (
        db.query(MoodCheckIn)
        .filter(MoodCheckIn.child_id == child_id)
        .order_by(MoodCheckIn.created_at.desc())
        .limit(7)
        .all()
    )
    today_mood_row = next((r for r in recent_rows if r.logged_date == today), None)
    recent_moods = [
        MoodCheckInResponse(
            id=str(r.id),
            child_id=str(r.child_id),
            mood=r.mood,
            note=r.note or None,
            logged_date=r.logged_date.isoformat(),
            points_awarded=r.points_awarded,
            points_balance=balance,
            flagged_safety=False,
            created_at=r.created_at.isoformat(),
        )
        for r in recent_rows
    ]
    allowance_usd = round(balance / 20.0, 2)

    return GamificationResponse(
        child_id=str(child.id),
        child_name=child.display_name,
        points_balance=balance,
        daily_goal_minutes=daily_cap,
        unlocked_minutes_today=int(unlocked_today),
        daily_goal_pct=daily_goal_pct,
        current_streak=current_streak,
        longest_streak=longest_streak,
        tasks_completed_today=tasks_completed_today,
        tasks_total_active=tasks_total_active,
        today_mood=today_mood_row.mood if today_mood_row else None,
        allowance_points=balance,
        allowance_usd=allowance_usd,
        week_days=week_days,
        recent_moods=recent_moods,
    )


@router.get("/{child_id}/leaderboard", response_model=list[LeaderboardEntry])
def get_family_leaderboard(
    child_id: UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    child = verify_child_or_parent_access(db, auth, child_id)
    now = utc_now()
    today = now.date()
    week_start = today - timedelta(days=6)

    family_children = db.query(Child).filter(Child.parent_id == child.parent_id).all()
    if not family_children:
        family_children = [child]

    entries: list[LeaderboardEntry] = []
    for member in family_children:
        bal = get_points_balance(db, member.id)
        done_7d = (
            db.query(Task)
            .filter(
                Task.child_id == member.id,
                Task.status == "verified",
                Task.due_date >= week_start,
            )
            .count()
        )
        streak, _, _ = _compute_streaks_and_week(db, member.id)
        mood_row = (
            db.query(MoodCheckIn)
            .filter(MoodCheckIn.child_id == member.id, MoodCheckIn.logged_date == today)
            .order_by(MoodCheckIn.created_at.desc())
            .first()
        )
        age = max(5, now.year - member.birth_year)
        entries.append(
            LeaderboardEntry(
                rank=1,
                child_id=str(member.id),
                name=member.display_name,
                age_band=f"Age {age}",
                points_balance=bal,
                tasks_completed_7d=int(done_7d),
                current_streak=streak,
                today_mood=mood_row.mood if mood_row else None,
            )
        )

    entries.sort(key=lambda e: (-e.points_balance, -e.tasks_completed_7d, -e.current_streak, e.name.lower()))
    for idx, entry in enumerate(entries, start=1):
        entry.rank = idx
    return entries


@router.post("/{child_id}/ask", response_model=AskCoachResponse)
def ask_smart_coach(
    child_id: UUID,
    body: AskCoachRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    child = verify_child_or_parent_access(db, auth, child_id)
    streak, _, _ = _compute_streaks_and_week(db, child_id)
    res = generate_conversational_reply(
        db=db,
        child=child,
        user_text=body.question,
        history=[t.model_dump() for t in body.history],
        streak=streak,
        source_tag="coach",
        allow_voice_submit=True,
    )
    return AskCoachResponse(
        answer=res["reply"],
        flagged_safety=res["flagged_safety"],
        category=res["category"],
        suggested_action=res["suggested_action"],
    )


@router.post("/{child_id}/voice/turn", response_model=VoiceTurnResponse)
def voice_bidirectional_turn(
    child_id: UUID,
    body: VoiceTurnRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """Bidirectional voice conversation turn backed by safety screening, voice tools, and quota-safe LLM."""
    child = verify_child_or_parent_access(db, auth, child_id)
    conv_id = body.conversation_id
    if not conv_id:
        created = create_voice_session(db, child)
        conv_id = created["conversation_id"]

    streak, _, _ = _compute_streaks_and_week(db, child_id)
    res = generate_conversational_reply(
        db=db,
        child=child,
        user_text=body.user_text,
        history=[t.model_dump() for t in body.history],
        streak=streak,
        source_tag="voice",
        allow_voice_submit=True,
    )
    session = (
        db.query(VoiceSession)
        .filter(VoiceSession.agent_conversation_id == conv_id)
        .first()
    )
    if session:
        session.summary = f"Child: {body.user_text[:80]} | Buddy: {res['reply'][:100]}"
        if res["flagged_safety"]:
            session.safety_flag = "high"
        db.commit()

    audio_b64, audio_mime, v_provider = synthesize_elevenlabs_tts(res["reply"])
    return VoiceTurnResponse(
        conversation_id=conv_id,
        reply_text=res["reply"],
        tool_executed=res["tool_executed"],
        points_balance=res["points_balance"],
        points_awarded=res["points_awarded"],
        flagged_safety=res["flagged_safety"],
        suggested_action=res["suggested_action"],
        voice_provider=v_provider,
        audio_base64=audio_b64,
        audio_mime=audio_mime,
    )
