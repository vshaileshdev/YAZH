from datetime import timedelta
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.security import utc_now
from app.models import (
    Device,
    PointLedger,
    QuizAttempt,
    Task,
    UnlockGrant,
    UsageSummary,
    WellbeingInsight,
)
from app.services.policy import get_points_balance


def compute_weekly_report(db: Session, child_id: UUID) -> dict:
    """Aggregate 7-day tasks, reading/quiz metrics, app usage, and generate wellbeing insights."""
    now = utc_now()
    end_date = now.date()
    start_date = end_date - timedelta(days=6)
    start_dt = now - timedelta(days=6)

    tasks = (
        db.query(Task)
        .filter(Task.child_id == child_id, Task.due_date >= start_date, Task.due_date <= end_date)
        .all()
    )
    verified_tasks = [t for t in tasks if t.status == "verified"]
    reading_tasks = [t for t in verified_tasks if t.category == "reading"]
    chore_tasks = [t for t in verified_tasks if t.category == "chore"]

    attempts = (
        db.query(QuizAttempt)
        .join(Task, QuizAttempt.task_id == Task.id)
        .filter(Task.child_id == child_id, QuizAttempt.created_at >= start_dt)
        .all()
    )
    total_q = len(attempts)
    correct_q = sum(1 for a in attempts if a.is_correct)
    quiz_accuracy = round((correct_q / total_q) * 100.0, 1) if total_q else 0.0

    usage_rows = (
        db.query(UsageSummary.package_or_group, func.sum(UsageSummary.foreground_minutes))
        .join(Device, UsageSummary.device_id == Device.id)
        .filter(Device.child_id == child_id, UsageSummary.date >= start_date)
        .group_by(UsageSummary.package_or_group)
        .all()
    )
    usage_by_app = [
        {"package_or_group": pkg, "minutes": int(mins or 0)} for pkg, mins in usage_rows
    ]
    total_screen_minutes = sum(u["minutes"] for u in usage_by_app)

    earned_points = (
        db.query(func.coalesce(func.sum(PointLedger.delta), 0))
        .filter(PointLedger.child_id == child_id, PointLedger.delta > 0, PointLedger.created_at >= start_dt)
        .scalar()
    ) or 0

    unlocked_minutes = (
        db.query(func.coalesce(func.sum(UnlockGrant.minutes), 0))
        .filter(
            UnlockGrant.child_id == child_id,
            UnlockGrant.issued_at >= start_dt,
            UnlockGrant.revoked.is_(False),
        )
        .scalar()
    ) or 0

    # Generate actionable wellbeing insight if none exists for today's period
    insight_msg = _derive_insight_message(
        total_tasks=len(tasks),
        completed=len(verified_tasks),
        quiz_accuracy=quiz_accuracy,
        total_q=total_q,
        reading_count=len(reading_tasks),
    )
    existing = (
        db.query(WellbeingInsight)
        .filter(WellbeingInsight.child_id == child_id, WellbeingInsight.period_end == end_date)
        .first()
    )
    if not existing:
        db.add(
            WellbeingInsight(
                child_id=child_id,
                period_start=start_date,
                period_end=end_date,
                insight_type="weekly_summary",
                message=insight_msg,
                parent_seen=False,
            )
        )
        db.commit()

    insights = (
        db.query(WellbeingInsight)
        .filter(WellbeingInsight.child_id == child_id)
        .order_by(WellbeingInsight.created_at.desc())
        .limit(10)
        .all()
    )

    return {
        "child_id": str(child_id),
        "period_start": start_date.isoformat(),
        "period_end": end_date.isoformat(),
        "points_balance": get_points_balance(db, child_id),
        "points_earned_7d": int(earned_points),
        "unlocked_minutes_7d": int(unlocked_minutes),
        "tasks_completed_7d": len(verified_tasks),
        "tasks_total_7d": len(tasks),
        "reading_tasks_completed_7d": len(reading_tasks),
        "chore_tasks_completed_7d": len(chore_tasks),
        "quiz_attempts_7d": total_q,
        "quiz_accuracy_pct": quiz_accuracy,
        "total_screen_minutes_7d": total_screen_minutes,
        "usage_by_app": usage_by_app,
        "insights": [
            {
                "id": str(i.id),
                "insight_type": i.insight_type,
                "message": i.message,
                "parent_seen": i.parent_seen,
                "period_end": i.period_end.isoformat(),
            }
            for i in insights
        ],
    }


def _derive_insight_message(
    total_tasks: int,
    completed: int,
    quiz_accuracy: float,
    total_q: int,
    reading_count: int,
) -> str:
    if total_tasks == 0:
        return "Generate an AI daily plan to establish a consistent learning and screen-time routine."
    rate = (completed / total_tasks) * 100.0
    if total_q >= 2 and quiz_accuracy >= 85.0:
        return f"Great momentum: {quiz_accuracy}% quiz accuracy across {total_q} attempts. Adaptive difficulty will step up."
    if reading_count == 0 and rate >= 50.0:
        return "Tasks are on track! Consider approving a 15-minute reading task to balance screen habits."
    return f"Completed {completed} of {total_tasks} tasks ({round(rate)}%) this week."
