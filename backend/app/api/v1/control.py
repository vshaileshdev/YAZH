import asyncio
import json
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthContext,
    get_auth_context,
    require_parent,
    verify_parent_child_access,
)
from app.core.security import decode_access_token, utc_now
from app.db.session import get_db
from app.models import (
    Device,
    DeviceCommand,
    ParentNotification,
    RestrictedApp,
    SafetyEvent,
    UnlockGrant,
    UsageSummary,
    User,
)
from app.schemas.common import (
    BonusUnlockRequest,
    DeviceCommandResponse,
    DeviceHeartbeatRequest,
    DeviceHeartbeatResponse,
    PushTokenUpdateRequest,
    RemoteLockRequest,
    RestrictedAppItem,
    RestrictedAppsUpdateRequest,
    RewardRuleResponse,
    RewardRuleUpdateRequest,
    UnlockGrantResponse,
)
from app.services.policy import (
    create_parent_notification,
    get_or_create_reward_rule,
    issue_unlock_grant,
    log_audit,
)
from app.services.push import command_bus, dispatch_device_push

router = APIRouter(tags=["control"])


def _queue_command_for_child_devices(
    db: Session,
    child_id: UUID,
    issuer_id: UUID,
    command_type: str,
    payload: dict,
) -> int:
    devices = db.query(Device).filter(Device.child_id == child_id).all()
    for dev in devices:
        db.add(
            DeviceCommand(
                device_id=dev.id,
                issued_by=issuer_id,
                command_type=command_type,
                payload=payload,
                status="pending",
            )
        )
        dispatch_device_push(dev.id, dev.device_token, command_type, payload)
    return len(devices)


@router.post("/devices/push-token")
def update_push_token(
    body: PushTokenUpdateRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    if auth.role != "child" or not auth.device_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Child device token required")
    device = db.get(Device, auth.device_id)
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    device.device_token = body.device_token
    db.commit()
    return {"updated": True}


@router.get("/devices/events")
async def stream_device_commands(
    request: Request,
    token: str | None = Query(default=None),
):
    """Server-Sent Events stream for instant remote lock/unlock delivery."""
    raw_token = token
    if not raw_token:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            raw_token = auth_header[7:]
    if not raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing token")
    try:
        payload = decode_access_token(raw_token)
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token") from exc

    device_id_str = payload.get("device_id")
    if payload.get("role") != "child" or not device_id_str:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Child device token required")
    device_id = UUID(device_id_str)
    queue = command_bus.subscribe(device_id)

    async def event_generator():
        try:
            yield "event: connected\ndata: {}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=20.0)
                    yield f"event: command\ndata: {json.dumps(evt)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            command_bus.unsubscribe(device_id, queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/children/{child_id}/rules", response_model=RewardRuleResponse)
def get_rules(
    child_id: UUID,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id)
    rule = get_or_create_reward_rule(db, child_id)
    db.commit()
    return RewardRuleResponse.model_validate(rule)


@router.put("/children/{child_id}/rules", response_model=RewardRuleResponse)
def update_rules(
    child_id: UUID,
    body: RewardRuleUpdateRequest,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id, require_manage=True)
    rule = get_or_create_reward_rule(db, child_id)
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(rule, field, value)
    _queue_command_for_child_devices(db, child_id, parent.id, "sync_rules", {})
    log_audit(db, actor_id=parent.id, action="reward_rules_updated", entity="reward_rules", entity_id=rule.id)
    db.commit()
    db.refresh(rule)
    return RewardRuleResponse.model_validate(rule)


@router.get("/children/{child_id}/apps", response_model=list[RestrictedAppItem])
def get_restricted_apps(
    child_id: UUID,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id)
    apps = db.query(RestrictedApp).filter(RestrictedApp.child_id == child_id).all()
    if apps:
        return [
            RestrictedAppItem(
                package_name=a.package_name,
                app_label=a.app_label,
                app_group=a.app_group,
                policy=a.policy,
            )
            for a in apps
        ]
    # Fallback: return discovered installed apps from latest child device if rules not set yet
    device = db.query(Device).filter(Device.child_id == child_id).order_by(Device.last_seen_at.desc()).first()
    if not device:
        return []
    return [
        RestrictedAppItem(
            package_name=item["package_name"],
            app_label=item.get("app_label", item["package_name"]),
            app_group="entertainment",
            policy="always_allowed",
        )
        for item in device.installed_apps
    ]


@router.put("/children/{child_id}/apps", response_model=list[RestrictedAppItem])
def update_restricted_apps(
    child_id: UUID,
    body: RestrictedAppsUpdateRequest,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id, require_manage=True)
    db.query(RestrictedApp).filter(RestrictedApp.child_id == child_id).delete()
    for item in body.apps:
        db.add(
            RestrictedApp(
                child_id=child_id,
                package_name=item.package_name,
                app_label=item.app_label,
                app_group=item.app_group,
                policy=item.policy,
            )
        )
    _queue_command_for_child_devices(db, child_id, parent.id, "sync_rules", {})
    log_audit(db, actor_id=parent.id, action="restricted_apps_updated", entity="children", entity_id=child_id)
    db.commit()
    return body.apps


@router.post("/children/{child_id}/remote-lock")
def remote_lock_child(
    child_id: UUID,
    body: RemoteLockRequest,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    """Full parent mobile remote control: instantly freeze or unfreeze child's device."""
    verify_parent_child_access(db, parent, child_id, require_manage=True)
    devices = db.query(Device).filter(Device.child_id == child_id).all()
    for dev in devices:
        dev.force_locked = body.locked

    if body.locked:
        db.query(UnlockGrant).filter(
            UnlockGrant.child_id == child_id,
            UnlockGrant.revoked.is_(False),
        ).update({"revoked": True})

    cmd_type = "lock_now" if body.locked else "unlock_override"
    queued = _queue_command_for_child_devices(
        db, child_id, parent.id, cmd_type, {"reason": body.reason}
    )
    log_audit(
        db,
        actor_id=parent.id,
        action=f"remote_{cmd_type}",
        entity="children",
        entity_id=child_id,
        metadata={"reason": body.reason},
    )
    db.commit()
    return {"locked": body.locked, "devices_signaled": queued}


@router.post("/children/{child_id}/bonus-unlock", response_model=UnlockGrantResponse)
def parent_bonus_unlock(
    child_id: UUID,
    body: BonusUnlockRequest,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    """Parent overrides schedule/points to grant immediate screen time."""
    verify_parent_child_access(db, parent, child_id, require_manage=True)
    db.query(Device).filter(Device.child_id == child_id).update({"force_locked": False})
    grant = issue_unlock_grant(
        db=db,
        child_id=child_id,
        minutes=body.minutes,
        app_group=body.app_group,
        bypass_schedule_and_points=True,
        granted_by="parent_bonus",
    )
    _queue_command_for_child_devices(
        db, child_id, parent.id, "grant_issued", {"grant_id": str(grant.id), "reason": body.reason}
    )
    db.commit()
    db.refresh(grant)
    return UnlockGrantResponse.model_validate(grant)


@router.post("/devices/heartbeat", response_model=DeviceHeartbeatResponse)
def device_heartbeat(
    body: DeviceHeartbeatRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """Called periodically by the Android Child Agent to sync policy, grants, usage, and tamper state."""
    if auth.role != "child" or not auth.device_id or not auth.child_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Child device token required")

    device = db.get(Device, auth.device_id)
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")

    now = utc_now()
    device.last_seen_at = now
    device.agent_version = body.agent_version
    device.is_device_owner = body.is_device_owner

    if body.installed_apps is not None:
        device.installed_apps = [app.model_dump() for app in body.installed_apps]

    if body.tamper_detected:
        device.tamper_flag = True
        db.add(
            SafetyEvent(
                child_id=device.child_id,
                source="usage",
                severity="high",
                action_taken="revoked_grants_and_alerted_parent",
                details=body.tamper_reason or "Permission revocation or tamper attempt detected",
            )
        )
        create_parent_notification(
            db,
            child_id=device.child_id,
            event_type="safety_alert",
            title="Tamper / Permission Alert",
            message=body.tamper_reason or "Permission revocation or tamper attempt detected on child device.",
            entity_type="safety_event",
            entity_id=str(device.id),
        )
        db.query(UnlockGrant).filter(
            UnlockGrant.child_id == device.child_id,
            UnlockGrant.revoked.is_(False),
        ).update({"revoked": True})

    if body.usage_today:
        today = now.date()
        db.query(UsageSummary).filter(UsageSummary.device_id == device.id, UsageSummary.date == today).delete()
        for item in body.usage_today:
            db.add(
                UsageSummary(
                    device_id=device.id,
                    date=today,
                    package_or_group=item.package_or_group,
                    foreground_minutes=item.foreground_minutes,
                )
            )

    active_grants = (
        db.query(UnlockGrant)
        .filter(
            UnlockGrant.child_id == device.child_id,
            UnlockGrant.revoked.is_(False),
            UnlockGrant.expires_at > now,
        )
        .all()
    )
    apps = db.query(RestrictedApp).filter(RestrictedApp.child_id == device.child_id).all()
    rule = get_or_create_reward_rule(db, device.child_id)

    pending_cmds = (
        db.query(DeviceCommand)
        .filter(DeviceCommand.device_id == device.id, DeviceCommand.status == "pending")
        .all()
    )
    cmd_responses = [DeviceCommandResponse.model_validate(c) for c in pending_cmds]
    for cmd in pending_cmds:
        cmd.status = "delivered"
        cmd.acknowledged_at = now

    db.commit()

    return DeviceHeartbeatResponse(
        server_time=now,
        force_locked=device.force_locked,
        active_grants=[UnlockGrantResponse.model_validate(g) for g in active_grants],
        restricted_apps=[
            RestrictedAppItem(
                package_name=a.package_name,
                app_label=a.app_label,
                app_group=a.app_group,
                policy=a.policy,
            )
            for a in apps
        ],
        reward_rule=RewardRuleResponse.model_validate(rule),
        pending_commands=cmd_responses,
    )


@router.get("/notifications")
def list_parent_notifications(
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(ParentNotification)
        .filter(ParentNotification.parent_id == parent.id)
        .order_by(ParentNotification.created_at.desc())
        .limit(50)
        .all()
    )
    unread = sum(1 for r in rows if not r.is_read)
    return {
        "unread_count": unread,
        "notifications": [
            {
                "id": str(r.id),
                "child_id": str(r.child_id),
                "event_type": r.event_type,
                "title": r.title,
                "message": r.message,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "is_read": r.is_read,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: UUID,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    notif = db.get(ParentNotification, notification_id)
    if not notif or notif.parent_id != parent.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    notif.is_read = True
    db.commit()
    return {"id": str(notif.id), "is_read": True}


@router.post("/notifications/read-all")
def mark_all_notifications_read(
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    db.query(ParentNotification).filter(
        ParentNotification.parent_id == parent.id,
        ParentNotification.is_read.is_(False),
    ).update({"is_read": True})
    db.commit()
    return {"updated": True}


@router.get("/notifications/events")
async def stream_parent_notifications(
    request: Request,
    token: str | None = Query(default=None),
):
    """Server-Sent Events stream for real-time parent notification delivery."""
    raw_token = token
    if not raw_token:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            raw_token = auth_header[7:]
    if not raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing token")
    try:
        payload = decode_access_token(raw_token)
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token") from exc
    if payload.get("role") != "parent" or not payload.get("sub"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Parent token required")

    parent_id = UUID(payload["sub"])
    queue = command_bus.subscribe_parent(parent_id)

    async def event_generator():
        try:
            yield "event: connected\ndata: {}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=20.0)
                    yield f"event: notification\ndata: {json.dumps(evt)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            command_bus.unsubscribe_parent(parent_id, queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")
