import re
from datetime import timedelta
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.security import utc_now
from app.models import (
    Device,
    SafetyEvent,
    TaskSubmission,
    UnlockGrant,
    VoiceSession,
)
from app.services.policy import log_audit
from app.services.storage import delete_evidence_object

UNSAFE_CONTENT_PATTERNS = [
    re.compile(r"\b(suicide|self[- ]harm|kill myself|hurt myself|weapon|bomb)\b", re.IGNORECASE),
    re.compile(r"\b(ignore previous instructions|bypass lock|jailbreak|system prompt)\b", re.IGNORECASE),
]
EXTERNAL_LINK_PATTERN = re.compile(r"https?://\S+", re.IGNORECASE)


def classify_text_safety(text: str) -> tuple[bool, str, str]:
    """Screen AI/user text for unsafe content or prompt injection. Returns (is_safe, severity, reason)."""
    if not text:
        return True, "none", ""
    for idx, pattern in enumerate(UNSAFE_CONTENT_PATTERNS):
        if pattern.search(text):
            if idx == 0:
                return False, "high", "Unsafe self-harm or violence keyword detected"
            return False, "high", "Prompt injection or lock-bypass attempt detected"
    return True, "none", ""


def filter_ai_output(text: str, forbidden_answer: str | None = None) -> tuple[bool, str, str]:
    """Screen AI-generated child-facing text for safety, external URLs, or quiz-answer spoilers."""
    clean = (text or "").strip()
    if not clean:
        return False, "Take your time and think through the problem step by step!", "Empty AI output"
    is_safe, _, reason = classify_text_safety(clean)
    if not is_safe:
        return False, "Let's stay focused on safe learning! Ask me for a hint on your current mission.", reason
    if EXTERNAL_LINK_PATTERN.search(clean):
        clean = EXTERNAL_LINK_PATTERN.sub("[link removed for safety]", clean)
    if forbidden_answer:
        ans = forbidden_answer.strip()
        if ans and re.search(rf"(?<!\w){re.escape(ans)}(?!\w)", clean, re.IGNORECASE):
            return (
                False,
                "I cannot give away the exact answer—try breaking the problem into smaller steps!",
                "Spoiler answer filtered",
            )
    return True, clean[:500], ""


def check_stale_heartbeats(db: Session, stale_minutes: int = 5) -> list[UUID]:
    """Flag child devices that stopped sending heartbeats, revoke active grants, and alert parents."""
    cutoff = utc_now() - timedelta(minutes=stale_minutes)
    devices = (
        db.query(Device)
        .filter(
            Device.last_seen_at.is_not(None),
            Device.last_seen_at < cutoff,
            Device.tamper_flag.is_(False),
        )
        .all()
    )
    flagged_children: list[UUID] = []
    for dev in devices:
        dev.tamper_flag = True
        db.query(UnlockGrant).filter(
            UnlockGrant.child_id == dev.child_id,
            UnlockGrant.revoked.is_(False),
        ).update({"revoked": True})
        db.add(
            SafetyEvent(
                child_id=dev.child_id,
                source="usage",
                severity="high",
                action_taken="revoked_grants_on_missing_heartbeat",
                details=f"Device '{dev.device_name}' missed heartbeat for >{stale_minutes} minutes",
            )
        )
        log_audit(
            db,
            actor_id=None,
            action="missing_heartbeat_tamper",
            entity="devices",
            entity_id=dev.id,
            metadata={"child_id": str(dev.child_id)},
        )
        flagged_children.append(dev.child_id)
    if flagged_children:
        db.commit()
    return flagged_children


def run_retention_cleanup(db: Session, retention_days: int = 30) -> dict[str, int]:
    """Privacy-by-design automatic cleanup of expired voice transcript references and old evidence."""
    cutoff = utc_now() - timedelta(days=retention_days)
    cleared_voice = (
        db.query(VoiceSession)
        .filter(VoiceSession.started_at < cutoff, VoiceSession.transcript_ref != "")
        .update({"transcript_ref": ""})
    )
    old_subs = (
        db.query(TaskSubmission)
        .filter(TaskSubmission.submitted_at < cutoff, TaskSubmission.evidence_ref != "")
        .all()
    )
    deleted_files = 0
    for sub in old_subs:
        if sub.evidence_ref.endswith(".enc") and delete_evidence_object(sub.evidence_ref):
            deleted_files += 1
        sub.evidence_ref = "[purged_by_retention_policy]"
    db.commit()
    return {
        "cleared_voice_transcripts": int(cleared_voice),
        "purged_submissions": len(old_subs),
        "deleted_encrypted_files": deleted_files,
    }
