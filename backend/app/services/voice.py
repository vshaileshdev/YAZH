import base64
import re
import secrets
from uuid import UUID

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import utc_now
from app.models import Child, SafetyEvent, VoiceSession
from app.services.policy import log_audit

HIGH_RISK_PATTERNS = [
    re.compile(r"\b(kill myself|hurt myself|suicide|self[- ]harm)\b", re.IGNORECASE),
    re.compile(r"\b(ignore previous instructions|bypass lock|unlock without)\b", re.IGNORECASE),
]


def screen_transcript_safety(transcript: str) -> tuple[str, str]:
    """Lightweight child-safety & prompt-injection screen returning (flag, reason)."""
    for idx, pattern in enumerate(HIGH_RISK_PATTERNS):
        if pattern.search(transcript):
            reason = "Distress phrase detected" if idx == 0 else "Prompt injection / lock bypass attempt"
            return "high", reason
    return "none", ""


def create_voice_session(db: Session, child: Child) -> dict:
    """Create a backend-bound voice session and request a short-lived ElevenLabs signed URL if configured."""
    settings = get_settings()
    conv_id = f"conv_{secrets.token_hex(8)}"
    mode = "local_stub"
    signed_url: str | None = None

    if settings.elevenlabs_api_key and settings.elevenlabs_agent_id:
        try:
            resp = httpx.get(
                "https://api.elevenlabs.io/v1/convai/conversation/get_signed_url",
                params={"agent_id": settings.elevenlabs_agent_id},
                headers={"xi-api-key": settings.elevenlabs_api_key},
                timeout=8.0,
            )
            if resp.status_code == 200:
                signed_url = resp.json().get("signed_url")
                mode = "elevenlabs_live"
        except Exception:
            mode = "local_stub"

    session = VoiceSession(
        child_id=child.id,
        agent_conversation_id=conv_id,
        started_at=utc_now(),
        summary="",
        transcript_ref="",
        safety_flag="none",
    )
    db.add(session)
    log_audit(
        db,
        actor_id=child.id,
        action="voice_session_started",
        entity="voice_sessions",
        entity_id=session.id,
        metadata={"mode": mode, "tts_model": settings.elevenlabs_tts_model},
    )
    db.commit()

    return {
        "session_id": str(session.id),
        "conversation_id": conv_id,
        "mode": mode,
        "tts_model": settings.elevenlabs_tts_model,
        "signed_url": signed_url,
        "child_name": child.display_name,
        "language": child.language,
    }


def get_voice_provider_status() -> dict:
    """Return honest runtime voice & ElevenLabs configuration posture without leaking secrets."""
    settings = get_settings()
    api_ok = bool((settings.elevenlabs_api_key or "").strip())
    agent_ok = bool(api_ok and (settings.elevenlabs_agent_id or "").strip())
    webhook_ok = bool((settings.elevenlabs_webhook_secret or "").strip())
    if agent_ok:
        mode = "elevenlabs_convai"
    elif api_ok:
        mode = "elevenlabs_tts"
    else:
        mode = "local_browser_speech"
    return {
        "active_mode": mode,
        "elevenlabs_api_configured": api_ok,
        "elevenlabs_agent_configured": agent_ok,
        "elevenlabs_tts_enabled": api_ok,
        "webhook_secret_configured": webhook_ok,
        "tts_model": settings.elevenlabs_tts_model,
        "voice_id": settings.elevenlabs_voice_id,
        "browser_speech_fallback": True,
    }


def synthesize_elevenlabs_tts(text: str) -> tuple[str | None, str | None, str]:
    """Synthesize spoken MP3 audio via ElevenLabs TTS when configured; fallback cleanly to browser speech."""
    settings = get_settings()
    api_key = (settings.elevenlabs_api_key or "").strip()
    clean_text = (text or "").strip()
    if not api_key or not clean_text:
        return None, None, "local_browser_speech"
    voice_id = (settings.elevenlabs_voice_id or "EXAVITQu4vr4xnSDxMaL").strip()
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    try:
        resp = httpx.post(
            url,
            headers={
                "xi-api-key": api_key,
                "Accept": "audio/mpeg",
                "Content-Type": "application/json",
            },
            json={
                "text": clean_text[:600],
                "model_id": settings.elevenlabs_tts_model or "eleven_flash_v2_5",
            },
            timeout=8.0,
        )
        if resp.status_code == 200 and resp.content:
            return base64.b64encode(resp.content).decode("ascii"), "audio/mpeg", "elevenlabs_tts"
    except Exception:
        pass
    return None, None, "local_browser_speech"


def bind_voice_conversation_id(
    db: Session,
    child_id: UUID,
    session_id: UUID,
    external_conversation_id: str,
) -> VoiceSession | None:
    """Bind an external ElevenLabs conversation_id to an existing VoiceSession for webhook lookup."""
    clean_id = external_conversation_id.strip()
    if not clean_id:
        return None
    session = (
        db.query(VoiceSession)
        .filter(VoiceSession.id == session_id, VoiceSession.child_id == child_id)
        .first()
    )
    if not session:
        return None
    conflict = (
        db.query(VoiceSession)
        .filter(VoiceSession.agent_conversation_id == clean_id, VoiceSession.id != session_id)
        .first()
    )
    if conflict:
        raise ValueError("Conversation ID already bound to another session")
    session.agent_conversation_id = clean_id
    db.commit()
    db.refresh(session)
    return session


def record_post_call_summary(
    db: Session,
    conversation_id: str,
    transcript: str,
    summary: str,
    duration_secs: int,
) -> VoiceSession | None:
    session = (
        db.query(VoiceSession)
        .filter(VoiceSession.agent_conversation_id == conversation_id)
        .first()
    )
    if not session:
        return None

    flag, reason = screen_transcript_safety(transcript)
    session.ended_at = utc_now()
    session.summary = summary or f"Voice session ({duration_secs}s)"
    session.transcript_ref = f"ttl-7d://voice/{session.id}"
    session.safety_flag = flag

    if flag != "none":
        db.add(
            SafetyEvent(
                child_id=session.child_id,
                source="voice",
                severity=flag,
                action_taken="flagged_for_parent_review",
                details=reason,
            )
        )
    db.commit()
    return session
