import re
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Body, Depends, File, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthContext,
    get_auth_context,
    require_parent,
    verify_child_or_parent_access,
    verify_parent_child_access,
)
from app.core.security import utc_now
from app.db.session import get_db
from app.models import PointLedger, QuizAttempt, QuizQuestion, Task, TaskSubmission, User
from app.schemas.common import (
    AiPlanGenerateRequest,
    OfflineBundleResponse,
    OfflineQuizQuestion,
    OfflineTaskBundleItem,
    ParentApprovalRequest,
    PendingSubmissionItem,
    PointLedgerItem,
    QuizQuestionPublic,
    RequestUnlockBody,
    TaskCreateRequest,
    TaskResponse,
    TaskSubmissionRequest,
    TaskSubmissionResponse,
    TaskUpdateRequest,
    UnlockGrantResponse,
)
from app.services.ai_planner import compute_offline_answer_hash, generate_daily_plan
from app.services.ai_verifier import evaluate_task_submission_with_ai
from app.services.llm_provider import get_ai_provider_status
from app.services.policy import (
    append_points,
    create_parent_notification,
    get_or_create_reward_rule,
    get_points_balance,
    issue_unlock_grant,
    log_audit,
)
from app.services.storage import encrypt_and_save_evidence, load_and_decrypt_evidence

router = APIRouter(tags=["tasks"])


def _validate_task_evidence_key(db: Session, task: Task, object_key: str) -> str:
    """Validate object_key format, prevent traversal, and bind ownership to (task.child_id, task.id)."""
    clean_key = (object_key or "").strip()
    if (
        not clean_key
        or "/" in clean_key
        or "\\" in clean_key
        or ".." in clean_key
        or Path(clean_key).name != clean_key
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid evidence reference")

    pattern = rf"^{re.escape(str(task.child_id))}_{re.escape(str(task.id))}_[0-9a-f]{{16}}\.[a-z0-9]{{1,8}}\.enc$"
    if not re.match(pattern, clean_key):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Evidence does not belong to this task")

    linked_other = (
        db.query(TaskSubmission)
        .filter(TaskSubmission.evidence_ref == clean_key, TaskSubmission.task_id != task.id)
        .first()
    )
    if linked_other:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Evidence belongs to another task")
    return clean_key


def _to_task_response(db: Session, task: Task) -> TaskResponse:
    questions = db.query(QuizQuestion).filter(QuizQuestion.task_id == task.id).all()
    return TaskResponse(
        id=task.id,
        child_id=task.child_id,
        title=task.title,
        description=task.description,
        category=task.category,
        verification_type=task.verification_type,
        points=task.points,
        source=task.source,
        status=task.status,
        due_date=task.due_date,
        questions=[QuizQuestionPublic.model_validate(q) for q in questions],
    )


@router.post("/children/{child_id}/tasks", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(
    child_id: UUID,
    body: TaskCreateRequest,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id, require_manage=True)
    task = Task(
        child_id=child_id,
        title=body.title,
        description=body.description,
        category=body.category,
        verification_type=body.verification_type,
        points=body.points,
        source=body.source,
        status="approved",
        due_date=body.due_date or utc_now().date(),
        approved_by=parent.id,
    )
    db.add(task)
    db.flush()

    for q in body.questions:
        db.add(
            QuizQuestion(
                task_id=task.id,
                prompt=q.prompt,
                options=q.options,
                correct_answer=q.correct_answer,
                hint=q.hint,
                difficulty=q.difficulty,
            )
        )

    log_audit(db, actor_id=parent.id, action="task_created", entity="tasks", entity_id=task.id)
    db.commit()
    db.refresh(task)
    return _to_task_response(db, task)


@router.get("/children/{child_id}/tasks", response_model=list[TaskResponse])
def list_tasks(
    child_id: UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    verify_child_or_parent_access(db, auth, child_id)
    query = db.query(Task).filter(Task.child_id == child_id)
    if auth.role == "child":
        query = query.filter(Task.status.in_(["approved", "in_progress", "submitted", "verified"]))
    tasks = query.order_by(Task.created_at.desc()).all()
    return [_to_task_response(db, t) for t in tasks]


@router.post("/tasks/{task_id}/submit", response_model=TaskSubmissionResponse)
def submit_task(
    task_id: UUID,
    body: TaskSubmissionRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    verify_child_or_parent_access(db, auth, task.child_id)

    # Idempotency check for offline sync queue retries
    existing = db.query(TaskSubmission).filter(TaskSubmission.client_uuid == body.client_uuid).first()
    if existing:
        return TaskSubmissionResponse(
            submission_id=existing.id,
            task_id=task.id,
            task_status=task.status,
            parent_decision=existing.parent_decision,
            points_awarded=0,
            new_balance=get_points_balance(db, task.child_id),
            deduplicated=True,
        )

    if task.status == "proposed":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Task is not approved by parent yet")
    if task.status == "verified":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Task already verified")

    rule = get_or_create_reward_rule(db, task.child_id)
    clean_evidence_ref = (body.evidence_ref or "").strip()
    if clean_evidence_ref.endswith(".enc"):
        clean_evidence_ref = _validate_task_evidence_key(db, task, clean_evidence_ref)

    questions = db.query(QuizQuestion).filter(QuizQuestion.task_id == task.id).all()
    q0 = questions[0] if questions else None
    raw_ans = (body.answer_text or clean_evidence_ref).strip()

    ai_eval = evaluate_task_submission_with_ai(
        task=task,
        answer_text=raw_ans,
        evidence_type=body.evidence_type,
        evidence_ref=clean_evidence_ref,
        question=q0,
    )
    raw_score = ai_eval.get("score")
    auto_score: float | None = float(raw_score) if raw_score is not None else None
    ai_feedback: str = str(ai_eval.get("feedback", ""))
    eval_status = str(ai_eval.get("status") or ("verified" if ai_eval.get("passed") else "rejected"))

    if task.verification_type == "auto" and q0 is not None:
        is_correct = bool(ai_eval["passed"])
        db.add(
            QuizAttempt(
                task_id=task.id,
                question_ref=str(q0.id),
                submitted_answer=raw_ans.lower(),
                difficulty=q0.difficulty,
                is_correct=is_correct,
            )
        )

    # AI rejection stops invalid/wrong/gibberish work immediately with helpful feedback
    if eval_status == "rejected":
        submission = TaskSubmission(
            task_id=task.id,
            client_uuid=body.client_uuid,
            evidence_type=body.evidence_type,
            evidence_ref=raw_ans or body.evidence_ref,
            auto_score=auto_score,
            parent_decision="rejected",
            submitted_at=body.submitted_at or utc_now(),
        )
        db.add(submission)
        db.commit()
        return TaskSubmissionResponse(
            submission_id=submission.id,
            task_id=task.id,
            task_status=task.status,
            parent_decision="rejected",
            points_awarded=0,
            new_balance=get_points_balance(db, task.child_id),
            ai_feedback=ai_feedback,
            ai_score=auto_score,
        )

    # Inconclusive AI results, explicit parent chores, or high-point rewards wait for parent sign-off
    needs_parent = (
        eval_status == "inconclusive"
        or task.verification_type == "parent"
        or task.points > rule.approval_threshold_points
    )

    decision = "pending" if needs_parent else "approved"
    task.status = "submitted" if needs_parent else "verified"

    stored_ref = clean_evidence_ref if clean_evidence_ref.endswith(".enc") else (body.answer_text or clean_evidence_ref)
    submission = TaskSubmission(
        task_id=task.id,
        client_uuid=body.client_uuid,
        evidence_type=body.evidence_type,
        evidence_ref=stored_ref,
        auto_score=auto_score,
        parent_decision=decision,
        submitted_at=body.submitted_at or utc_now(),
    )
    db.add(submission)
    db.flush()

    awarded = 0
    if not needs_parent:
        entry = append_points(db, task.child_id, task.points, f"AI Verified: {task.title}", task_id=task.id)
        awarded = task.points
        balance = entry.balance_after
    else:
        balance = get_points_balance(db, task.child_id)
        create_parent_notification(
            db,
            child_id=task.child_id,
            event_type="task_submitted",
            title=f"Review needed: {task.title}",
            message=f"Submitted ({body.evidence_type}) and waiting for parent approval (+{task.points} pts).",
            entity_type="submission",
            entity_id=str(submission.id),
            dedup_key=f"sub:{submission.id}",
        )

    db.commit()
    return TaskSubmissionResponse(
        submission_id=submission.id,
        task_id=task.id,
        task_status=task.status,
        parent_decision=decision,
        points_awarded=awarded,
        new_balance=balance,
        ai_feedback=ai_feedback,
        ai_score=auto_score,
    )


@router.post("/submissions/{submission_id}/decision", response_model=TaskSubmissionResponse)
def decide_submission(
    submission_id: UUID,
    body: ParentApprovalRequest,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    submission = db.get(TaskSubmission, submission_id)
    if not submission:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")
    task = db.get(Task, submission.task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    verify_parent_child_access(db, parent, task.child_id, require_manage=True)

    if submission.parent_decision != "pending":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Submission already decided")

    submission.parent_decision = body.decision
    awarded = 0
    if body.decision == "approved":
        task.status = "verified"
        entry = append_points(db, task.child_id, task.points, f"Parent approved: {task.title}", task_id=task.id)
        awarded = task.points
        balance = entry.balance_after
    else:
        task.status = "rejected"
        balance = get_points_balance(db, task.child_id)

    log_audit(
        db,
        actor_id=parent.id,
        action=f"submission_{body.decision}",
        entity="task_submissions",
        entity_id=submission.id,
    )
    db.commit()
    return TaskSubmissionResponse(
        submission_id=submission.id,
        task_id=task.id,
        task_status=task.status,
        parent_decision=submission.parent_decision,
        points_awarded=awarded,
        new_balance=balance,
    )


@router.post("/children/{child_id}/unlock-requests", response_model=UnlockGrantResponse)
def request_unlock(
    child_id: UUID,
    body: RequestUnlockBody,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    verify_child_or_parent_access(db, auth, child_id)
    grant = issue_unlock_grant(
        db=db,
        child_id=child_id,
        minutes=body.minutes,
        app_group=body.app_group,
        bypass_schedule_and_points=False,
        granted_by="earned",
    )
    create_parent_notification(
        db,
        child_id=child_id,
        event_type="unlock_requested",
        title=f"Screen time unlocked ({body.minutes}m)",
        message=f"Child spent earned points for {body.minutes}m of {body.app_group}.",
        entity_type="unlock_grant",
        entity_id=str(grant.id),
        dedup_key=f"unlock:{grant.id}",
    )
    db.commit()
    db.refresh(grant)
    return UnlockGrantResponse.model_validate(grant)


@router.patch("/tasks/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: UUID,
    body: TaskUpdateRequest,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    verify_parent_child_access(db, parent, task.child_id, require_manage=True)

    for field, value in body.model_dump(exclude_none=True).items():
        setattr(task, field, value)
    if body.status == "approved":
        task.approved_by = parent.id
    log_audit(db, actor_id=parent.id, action="task_updated", entity="tasks", entity_id=task.id)
    db.commit()
    db.refresh(task)
    return _to_task_response(db, task)


@router.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    task_id: UUID,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    verify_parent_child_access(db, parent, task.child_id, require_manage=True)
    log_audit(db, actor_id=parent.id, action="task_deleted", entity="tasks", entity_id=task.id)
    db.delete(task)
    db.commit()


@router.get("/children/{child_id}/submissions/pending", response_model=list[PendingSubmissionItem])
def list_pending_submissions(
    child_id: UUID,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id)
    rows = (
        db.query(TaskSubmission, Task)
        .join(Task, TaskSubmission.task_id == Task.id)
        .filter(Task.child_id == child_id, TaskSubmission.parent_decision == "pending")
        .order_by(TaskSubmission.submitted_at.desc())
        .all()
    )
    return [
        PendingSubmissionItem(
            submission_id=sub.id,
            task_id=task.id,
            task_title=task.title,
            points=task.points,
            evidence_type=sub.evidence_type,
            evidence_ref=sub.evidence_ref,
            submitted_at=sub.submitted_at,
        )
        for sub, task in rows
    ]


@router.get("/children/{child_id}/ledger", response_model=list[PointLedgerItem])
def get_points_ledger(
    child_id: UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    verify_child_or_parent_access(db, auth, child_id)
    entries = (
        db.query(PointLedger)
        .filter(PointLedger.child_id == child_id)
        .order_by(PointLedger.created_at.desc())
        .limit(50)
        .all()
    )
    return [PointLedgerItem.model_validate(e) for e in entries]


@router.get("/ai-provider/status")
def ai_provider_status(parent: User = Depends(require_parent)):
    """Return configured AI provider posture (Emergent primary + fallback) without exposing credentials."""
    return get_ai_provider_status()


@router.post("/children/{child_id}/ai-plan/generate", response_model=list[TaskResponse])
def generate_ai_daily_plan(
    child_id: UUID,
    body: AiPlanGenerateRequest | None = Body(default=None),
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    child = verify_parent_child_access(db, parent, child_id, require_manage=True)
    req = body or AiPlanGenerateRequest()
    created = generate_daily_plan(
        db,
        child,
        actor_id=parent.id,
        learning_goal=req.learning_goal,
        focus_subjects=req.focus_subjects,
        difficulty_override=req.difficulty_override,
    )
    db.commit()
    return [_to_task_response(db, t) for t in created]


@router.post("/children/{child_id}/ai-plan/approve-all", response_model=list[TaskResponse])
def approve_all_proposed_tasks(
    child_id: UUID,
    parent: User = Depends(require_parent),
    db: Session = Depends(get_db),
):
    verify_parent_child_access(db, parent, child_id, require_manage=True)
    proposed = (
        db.query(Task)
        .filter(Task.child_id == child_id, Task.status == "proposed")
        .all()
    )
    for task in proposed:
        task.status = "approved"
        task.approved_by = parent.id
    log_audit(
        db,
        actor_id=parent.id,
        action="ai_plan_approved_all",
        entity="children",
        entity_id=child_id,
        metadata={"approved_count": len(proposed)},
    )
    db.commit()
    return [_to_task_response(db, t) for t in proposed]


@router.get("/children/{child_id}/offline-bundle", response_model=OfflineBundleResponse)
def get_offline_bundle(
    child_id: UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    verify_child_or_parent_access(db, auth, child_id)
    now = utc_now()
    rule = get_or_create_reward_rule(db, child_id)
    tasks = (
        db.query(Task)
        .filter(
            Task.child_id == child_id,
            Task.due_date == now.date(),
            Task.status.in_(["approved", "in_progress"]),
        )
        .all()
    )
    bundle_items: list[OfflineTaskBundleItem] = []
    for t in tasks:
        questions = db.query(QuizQuestion).filter(QuizQuestion.task_id == t.id).all()
        bundle_items.append(
            OfflineTaskBundleItem(
                id=t.id,
                title=t.title,
                description=t.description,
                category=t.category,
                verification_type=t.verification_type,
                points=t.points,
                questions=[
                    OfflineQuizQuestion(
                        id=q.id,
                        prompt=q.prompt,
                        options=q.options,
                        hint=q.hint,
                        difficulty=q.difficulty,
                        answer_hash=compute_offline_answer_hash(t.id, q.correct_answer),
                    )
                    for q in questions
                ],
            )
        )
    return OfflineBundleResponse(
        child_id=child_id,
        server_time=now,
        offline_daily_cap_minutes=rule.offline_daily_cap_minutes,
        tasks=bundle_items,
    )


@router.post("/tasks/{task_id}/evidence")
async def upload_task_evidence(
    task_id: UUID,
    file: UploadFile = File(...),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    verify_child_or_parent_access(db, auth, task.child_id)
    raw = await file.read()
    if not raw or len(raw) > 10 * 1024 * 1024:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File must be 1B to 10MB")

    raw_ext = (Path(file.filename or "").suffix.lstrip(".")).lower()
    ctype = (file.content_type or "").lower()
    if raw.startswith(b"%PDF") or raw_ext == "pdf" or ctype == "application/pdf":
        ext = "pdf"
        media_type = "application/pdf"
    elif raw.startswith(b"\x89PNG") or raw_ext == "png" or ctype == "image/png":
        ext = "png"
        media_type = "image/png"
    elif (len(raw) > 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP") or raw_ext == "webp" or ctype == "image/webp":
        ext = "webp"
        media_type = "image/webp"
    else:
        ext = "jpg"
        media_type = "image/jpeg"

    try:
        object_key = encrypt_and_save_evidence(task.child_id, task.id, raw, ext=ext)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    create_parent_notification(
        db,
        child_id=task.child_id,
        event_type="evidence_uploaded",
        title=f"Evidence uploaded: {task.title}",
        message=f"Child uploaded an encrypted {ext.upper()} proof for '{task.title}'.",
        entity_type="task",
        entity_id=str(task.id),
        dedup_key=f"ev:{object_key}",
    )
    db.commit()
    return {
        "evidence_ref": object_key,
        "encrypted": True,
        "evidence_type": "pdf" if ext == "pdf" else "photo",
        "media_type": media_type,
    }


@router.get("/tasks/{task_id}/evidence/{object_key}")
def download_task_evidence(
    task_id: UUID,
    object_key: str,
    download: bool = False,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    verify_child_or_parent_access(db, auth, task.child_id)
    clean_key = _validate_task_evidence_key(db, task, object_key)
    try:
        raw = load_and_decrypt_evidence(clean_key)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence not found") from exc

    lower_key = clean_key.lower()
    if ".pdf." in lower_key or raw.startswith(b"%PDF"):
        media_type = "application/pdf"
        ext = "pdf"
    elif ".png." in lower_key or raw.startswith(b"\x89PNG"):
        media_type = "image/png"
        ext = "png"
    elif ".webp." in lower_key or (len(raw) > 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"):
        media_type = "image/webp"
        ext = "webp"
    else:
        media_type = "image/jpeg"
        ext = "jpg"

    disp = "attachment" if download else "inline"
    filename = f"evidence_{str(task_id)[:8]}.{ext}"
    return Response(
        content=raw,
        media_type=media_type,
        headers={"Content-Disposition": f'{disp}; filename="{filename}"'},
    )
