import hmac
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import utc_now
from app.db.session import get_db
from app.models import QuizQuestion, Task, VoiceSession
from app.schemas.common import ElevenLabsPostCallWebhook, ElevenLabsToolWebhook
from app.services.policy import append_points, get_points_balance, issue_unlock_grant
from app.services.voice import record_post_call_summary

router = APIRouter(prefix="/webhooks/elevenlabs", tags=["webhooks"])


def _verify_webhook_secret(x_webhook_secret: str | None) -> None:
    expected = (get_settings().elevenlabs_webhook_secret or "").strip()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook authentication is not configured",
        )
    if not x_webhook_secret or not hmac.compare_digest(
        expected.encode("utf-8"), x_webhook_secret.encode("utf-8")
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook secret")


def _parse_task_uuid(params: dict) -> UUID:
    raw = params.get("task_id")
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="task_id is required")
    try:
        return UUID(str(raw))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid task_id") from exc


@router.post("/tool")
def elevenlabs_tool_webhook(
    body: ElevenLabsToolWebhook,
    x_webhook_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    """Server-side webhook called by ElevenLabs agent (never from the child device)."""
    _verify_webhook_secret(x_webhook_secret)

    session = (
        db.query(VoiceSession)
        .filter(VoiceSession.agent_conversation_id == body.conversation_id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown voice session")

    child_id = session.child_id
    tool = body.tool_name
    params = body.parameters

    if tool == "get_daily_tasks":
        tasks = (
            db.query(Task)
            .filter(
                Task.child_id == child_id,
                Task.due_date == utc_now().date(),
                Task.status.in_(["approved", "in_progress"]),
            )
            .all()
        )
        return {
            "tasks": [
                {"id": str(t.id), "title": t.title, "category": t.category, "points": t.points}
                for t in tasks
            ]
        }

    if tool == "start_task":
        task = db.get(Task, _parse_task_uuid(params))
        if not task or task.child_id != child_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
        if task.status not in ("approved", "in_progress"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Task cannot be started in current state")
        task.status = "in_progress"
        db.commit()
        return {"started": True, "title": task.title, "description": task.description}

    if tool == "submit_answer":
        task = db.get(Task, _parse_task_uuid(params))
        if not task or task.child_id != child_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
        if task.status == "verified":
            return {"correct": False, "points_awarded": 0, "message": "This task is already verified."}
        if task.status not in ("approved", "in_progress"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Task is not approved for submission")
        question = db.query(QuizQuestion).filter(QuizQuestion.task_id == task.id).first()
        answer = str(params.get("answer_text", "")).strip().lower()
        correct = question is not None and answer == question.correct_answer.strip().lower()
        if correct:
            task.status = "verified"
            append_points(db, child_id, task.points, f"Voice quiz: {task.title}", task_id=task.id)
            db.commit()
            return {"correct": True, "points_awarded": task.points, "message": "Great job!"}
        return {"correct": False, "points_awarded": 0, "message": "Almost! Want to try again?"}

    if tool == "request_hint":
        task = db.get(Task, _parse_task_uuid(params))
        if not task or task.child_id != child_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
        question = db.query(QuizQuestion).filter(QuizQuestion.task_id == task.id).first()
        hint_text = question.hint if question and question.hint else "Take your time and read the problem carefully."
        return {"hint": hint_text}

    if tool == "check_reward_balance":
        return {"points_balance": get_points_balance(db, child_id)}

    if tool == "request_screen_unlock":
        minutes = int(params.get("minutes", 10))
        grant = issue_unlock_grant(db, child_id=child_id, minutes=minutes)
        db.commit()
        return {"unlocked": True, "minutes": grant.minutes, "expires_at": grant.expires_at.isoformat()}

    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unsupported tool: {tool}")


@router.post("/post-call")
def elevenlabs_post_call_webhook(
    body: ElevenLabsPostCallWebhook,
    x_webhook_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    """Receives post-call transcript & duration, minimizes storage, and screens for safety flags."""
    _verify_webhook_secret(x_webhook_secret)
    session = record_post_call_summary(
        db=db,
        conversation_id=body.conversation_id,
        transcript=body.transcript,
        summary=body.summary,
        duration_secs=body.time_in_call_secs,
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown voice session")
    return {
        "recorded": True,
        "safety_flag": session.safety_flag,
        "transcript_ref": session.transcript_ref,
    }
