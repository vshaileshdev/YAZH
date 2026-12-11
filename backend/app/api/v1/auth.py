from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import require_parent
from app.core.config import get_settings
from app.core.mfa import build_otpauth_uri, generate_totp_secret, verify_totp_code
from app.core.pqc import get_auth_pqc_posture
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    password_needs_rehash,
    utc_now,
    verify_password,
)
from app.db.session import get_db
from app.models import Child, Consent, Device, DevicePairingCode, RefreshToken, User
from app.schemas.common import (
    DevicePairRequest,
    MfaSetupResponse,
    MfaVerifyRequest,
    ParentLoginRequest,
    ParentRegisterRequest,
    RefreshTokenRequest,
    TokenPairResponse,
)
from app.services.llm_provider import get_ai_provider_status
from app.services.policy import create_parent_notification, log_audit
from app.services.push import command_bus
from app.services.storage import get_media_encryption_status
from app.services.voice import get_voice_provider_status

router = APIRouter(prefix="/auth", tags=["auth"])


def _issue_token_pair(
    db: Session,
    role: str,
    user_id=None,
    child_id=None,
    device_id=None,
) -> TokenPairResponse:
    settings = get_settings()
    scopes = (
        ["parent:manage", "child:read", "child:write"]
        if role in ("parent", "guardian", "admin")
        else ["child:read", "child:write"]
    )
    subject_id = user_id or child_id
    access = create_access_token(
        subject_id=subject_id,
        role=role,
        scopes=scopes,
        device_id=device_id,
        child_id=child_id,
    )
    raw_refresh = generate_refresh_token()
    db.add(
        RefreshToken(
            user_id=user_id,
            child_id=child_id,
            device_id=device_id,
            token_hash=hash_token(raw_refresh),
            expires_at=utc_now() + timedelta(days=settings.jwt_refresh_token_days),
        )
    )
    return TokenPairResponse(
        access_token=access,
        refresh_token=raw_refresh,
        role=role,
        user_id=user_id,
        child_id=child_id,
        device_id=device_id,
    )


@router.post("/register", response_model=TokenPairResponse, status_code=status.HTTP_201_CREATED)
def register_parent(body: ParentRegisterRequest, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == body.email.lower()).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    user = User(
        role="parent",
        email=body.email.lower(),
        password_hash=hash_password(body.password),
        display_name=body.display_name,
        locale=body.locale,
        consent_version=body.consent_version,
    )
    db.add(user)
    db.flush()
    tokens = _issue_token_pair(db, role="parent", user_id=user.id)
    log_audit(db, actor_id=user.id, action="parent_registered", entity="users", entity_id=user.id)
    db.commit()
    return tokens


@router.post("/login", response_model=TokenPairResponse)
def login_parent(body: ParentLoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email.lower()).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    if user.mfa_enabled:
        if not body.mfa_code or not verify_totp_code(user.mfa_secret, body.mfa_code):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="MFA code required or invalid",
            )

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)

    tokens = _issue_token_pair(db, role=user.role, user_id=user.id)
    log_audit(db, actor_id=user.id, action="parent_login", entity="users", entity_id=user.id)
    db.commit()
    return tokens


@router.get("/pqc-status")
def auth_pqc_status(request: Request):
    """Expose honest runtime post-quantum transport & password-hashing posture."""
    return get_auth_pqc_posture(request)


@router.post("/mfa/setup", response_model=MfaSetupResponse)
def setup_parent_mfa(parent: User = Depends(require_parent), db: Session = Depends(get_db)):
    secret = generate_totp_secret()
    parent.mfa_secret = secret
    db.commit()
    return MfaSetupResponse(secret=secret, otpauth_uri=build_otpauth_uri(secret, parent.email))


@router.post("/mfa/verify")
def verify_and_enable_mfa(
    body: MfaVerifyRequest,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    if not parent.mfa_secret or not verify_totp_code(parent.mfa_secret, body.code):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid TOTP code")
    parent.mfa_enabled = True
    log_audit(db, actor_id=parent.id, action="parent_mfa_enabled", entity="users", entity_id=parent.id)
    db.commit()
    return {"mfa_enabled": True}


@router.post("/refresh", response_model=TokenPairResponse)
def refresh_tokens(body: RefreshTokenRequest, db: Session = Depends(get_db)):
    token_row = (
        db.query(RefreshToken)
        .filter(RefreshToken.token_hash == hash_token(body.refresh_token))
        .first()
    )
    if not token_row or token_row.revoked:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    expires_at = token_row.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=utc_now().tzinfo)
    if expires_at < utc_now():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired")

    # Rotate refresh token immediately to detect replay
    token_row.revoked = True
    role = "child" if token_row.child_id else "parent"
    tokens = _issue_token_pair(
        db,
        role=role,
        user_id=token_row.user_id,
        child_id=token_row.child_id,
        device_id=token_row.device_id,
    )
    db.commit()
    return tokens


@router.post("/pair-device", response_model=TokenPairResponse)
def pair_child_device(body: DevicePairRequest, db: Session = Depends(get_db)):
    code_row = (
        db.query(DevicePairingCode)
        .filter(DevicePairingCode.code == body.code.strip().upper(), DevicePairingCode.used.is_(False))
        .first()
    )
    if not code_row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid pairing code")

    expires_at = code_row.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=utc_now().tzinfo)
    if expires_at < utc_now():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Pairing code expired")

    child = db.get(Child, code_row.child_id)
    if not child:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Child not found")

    code_row.used = True
    device = Device(
        child_id=child.id,
        platform=body.platform,
        device_name=body.device_name,
        device_token=body.device_token,
        agent_version=body.agent_version,
        last_seen_at=utc_now(),
        is_device_owner=body.is_device_owner,
    )
    db.add(device)
    db.flush()

    db.add(
        Consent(
            user_id=code_row.parent_id,
            child_id=child.id,
            purpose="device_monitoring_and_wellbeing",
            granted=True,
            policy_version="1.0",
            timestamp=utc_now(),
        )
    )
    tokens = _issue_token_pair(db, role="child", child_id=child.id, device_id=device.id)
    log_audit(
        db,
        actor_id=code_row.parent_id,
        action="device_paired",
        entity="devices",
        entity_id=device.id,
        metadata={"child_id": str(child.id), "is_device_owner": body.is_device_owner},
    )
    create_parent_notification(
        db,
        child_id=child.id,
        event_type="device_paired",
        title=f"{child.display_name} paired {body.device_name}",
        message=f"Device '{body.device_name}' ({body.platform}) connected to {child.display_name}'s profile.",
        entity_type="device",
        entity_id=str(device.id),
        dedup_key=f"pair:{device.id}",
    )
    db.commit()
    return tokens


@router.get("/voice-status")
def voice_provider_status():
    """Return non-secret runtime ElevenLabs / Browser Speech availability."""
    return get_voice_provider_status()


@router.get("/ai-status")
def ai_provider_status():
    """Return non-secret runtime Emergent / Gemini / OpenRouter availability."""
    return get_ai_provider_status()


@router.get("/media-status")
def media_encryption_status():
    """Return non-secret encrypted media storage status."""
    return get_media_encryption_status()
