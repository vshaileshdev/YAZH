from dataclasses import dataclass
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.session import get_db
from app.models import Child, FamilyMember, User

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthContext:
    subject_id: UUID
    role: str
    scopes: list[str]
    device_id: UUID | None = None
    child_id: UUID | None = None


def get_auth_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthContext:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")
    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token") from exc

    return AuthContext(
        subject_id=UUID(payload["sub"]),
        role=payload["role"],
        scopes=payload.get("scopes", []),
        device_id=UUID(payload["device_id"]) if payload.get("device_id") else None,
        child_id=UUID(payload["child_id"]) if payload.get("child_id") else None,
    )


def require_parent(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> User:
    if auth.role not in ("parent", "guardian", "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Parent role required")
    user = db.get(User, auth.subject_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return user


def verify_parent_child_access(
    db: Session,
    user: User,
    child_id: UUID,
    require_manage: bool = False,
) -> Child:
    child = db.get(Child, child_id)
    if not child:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Child not found")
    if child.parent_id == user.id:
        return child
    member = (
        db.query(FamilyMember)
        .filter(FamilyMember.child_id == child_id, FamilyMember.user_id == user.id)
        .first()
    )
    if not member:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No access to this child")
    if require_manage and member.permission_level != "manage":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Manage permission required")
    return child


def verify_child_or_parent_access(db: Session, auth: AuthContext, child_id: UUID) -> Child:
    child = db.get(Child, child_id)
    if not child:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Child not found")
    if auth.role == "child":
        if auth.child_id != child_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-child access denied")
        return child
    user = db.get(User, auth.subject_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return verify_parent_child_access(db, user, child_id)
