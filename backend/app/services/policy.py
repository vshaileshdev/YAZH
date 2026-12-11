from datetime import datetime, time, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.security import sign_unlock_grant, utc_now
from app.models import (
    AuditLog,
    Child,
    Device,
    FamilyMember,
    ParentNotification,
    PointLedger,
    RewardRule,
    UnlockGrant,
)
from app.services.push import command_bus


def log_audit(
    db: Session,
    actor_id: UUID | None,
    action: str,
    entity: str,
    entity_id: UUID | None = None,
    metadata: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            entity=entity,
            entity_id=entity_id,
            metadata_json=metadata or {},
        )
    )


def create_parent_notification(
    db: Session,
    *,
    child_id: UUID,
    event_type: str,
    title: str,
    message: str,
    entity_type: str = "",
    entity_id: str = "",
    dedup_key: str | None = None,
) -> list[ParentNotification]:
    """Create deduplicated in-app notifications for all guardians of a child and push over parent SSE."""
    child = db.get(Child, child_id)
    if not child:
        return []
    parent_ids: list[UUID] = [child.parent_id]
    for row in db.query(FamilyMember.user_id).filter(FamilyMember.child_id == child_id).all():
        if row[0] not in parent_ids:
            parent_ids.append(row[0])

    created: list[ParentNotification] = []
    for pid in parent_ids:
        scoped_dedup = f"{dedup_key}:{pid}" if dedup_key else None
        if scoped_dedup:
            exists = (
                db.query(ParentNotification.id)
                .filter(ParentNotification.dedup_key == scoped_dedup)
                .first()
            )
            if exists:
                continue
        notif = ParentNotification(
            parent_id=pid,
            child_id=child_id,
            event_type=event_type,
            title=title[:160],
            message=message,
            entity_type=entity_type,
            entity_id=str(entity_id or ""),
            dedup_key=scoped_dedup,
            is_read=False,
        )
        db.add(notif)
        db.flush()
        created.append(notif)
        command_bus.publish_parent(
            pid,
            {
                "id": str(notif.id),
                "child_id": str(child_id),
                "event_type": event_type,
                "title": notif.title,
                "message": notif.message,
                "entity_type": entity_type,
                "entity_id": notif.entity_id,
            },
        )
    return created


def get_points_balance(db: Session, child_id: UUID) -> int:
    total = (
        db.query(func.coalesce(func.sum(PointLedger.delta), 0))
        .filter(PointLedger.child_id == child_id)
        .scalar()
    )
    return int(total or 0)


def append_points(
    db: Session,
    child_id: UUID,
    delta: int,
    reason: str,
    task_id: UUID | None = None,
) -> PointLedger:
    current = get_points_balance(db, child_id)
    new_balance = max(0, current + delta)
    entry = PointLedger(
        child_id=child_id,
        delta=delta,
        reason=reason,
        task_id=task_id,
        balance_after=new_balance,
    )
    db.add(entry)
    db.flush()
    return entry


def get_or_create_reward_rule(db: Session, child_id: UUID) -> RewardRule:
    rule = db.query(RewardRule).filter(RewardRule.child_id == child_id).first()
    if not rule:
        rule = RewardRule(child_id=child_id)
        db.add(rule)
        db.flush()
    return rule


def _is_within_time_window(now_t: time, start_t: time, end_t: time) -> bool:
    if start_t <= end_t:
        return start_t <= now_t < end_t
    return now_t >= start_t or now_t < end_t


def check_schedule_allows_unlock(rule: RewardRule, now: datetime) -> tuple[bool, str]:
    """Enforce bedtime and school-hour rules which always override earned time."""
    now_t = now.time().replace(tzinfo=None)
    if _is_within_time_window(now_t, rule.bedtime_start, rule.bedtime_end):
        return False, "Bedtime lock is active"

    school = rule.school_hours or {}
    if school.get("enabled"):
        allowed_days = school.get("days", [1, 2, 3, 4, 5])
        if now.isoweekday() in allowed_days:
            start_str = school.get("start", "08:30")
            end_str = school.get("end", "15:00")
            s_h, s_m = map(int, start_str.split(":"))
            e_h, e_m = map(int, end_str.split(":"))
            if _is_within_time_window(now_t, time(s_h, s_m), time(e_h, e_m)):
                return False, "School-hours lock is active"
    return True, ""


def issue_unlock_grant(
    db: Session,
    child_id: UUID,
    minutes: int,
    app_group: str = "all_restricted",
    bypass_schedule_and_points: bool = False,
    granted_by: str = "earned",
) -> UnlockGrant:
    now = utc_now()
    rule = get_or_create_reward_rule(db, child_id)

    if not bypass_schedule_and_points:
        locked_device = (
            db.query(Device)
            .filter(Device.child_id == child_id, Device.force_locked.is_(True))
            .first()
        )
        if locked_device:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Device is currently locked by parent",
            )

        allowed, reason = check_schedule_allows_unlock(rule, now)
        if not allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=reason)

        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        used_today = (
            db.query(func.coalesce(func.sum(UnlockGrant.minutes), 0))
            .filter(
                UnlockGrant.child_id == child_id,
                UnlockGrant.issued_at >= day_start,
                UnlockGrant.revoked.is_(False),
                UnlockGrant.granted_by == "earned",
            )
            .scalar()
        ) or 0
        if used_today + minutes > rule.daily_max_minutes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Exceeds daily max of {rule.daily_max_minutes} minutes",
            )

        required_points = int(round(minutes * rule.points_per_minute))
        balance = get_points_balance(db, child_id)
        if balance < required_points:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Need {required_points} points, current balance is {balance}",
            )
        append_points(db, child_id, -required_points, f"Unlocked {app_group} for {minutes}m")

    grant_id = uuid4()
    expires_at = now + timedelta(minutes=minutes)
    sig = sign_unlock_grant(grant_id, child_id, app_group, minutes, now, expires_at)

    grant = UnlockGrant(
        id=grant_id,
        child_id=child_id,
        app_group=app_group,
        minutes=minutes,
        issued_at=now,
        expires_at=expires_at,
        signature=sig,
        revoked=False,
        granted_by=granted_by,
    )
    db.add(grant)
    log_audit(
        db,
        actor_id=child_id,
        action="unlock_grant_issued",
        entity="unlock_grants",
        entity_id=grant_id,
        metadata={"minutes": minutes, "app_group": app_group, "granted_by": granted_by},
    )
    db.flush()
    return grant
