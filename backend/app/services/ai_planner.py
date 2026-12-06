import hashlib
import hmac
import json
from datetime import date
from uuid import UUID

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import utc_now
from app.models import Child, QuizAttempt, QuizQuestion, SafetyEvent, Task
from app.services.policy import log_audit
from app.services.safety import classify_text_safety


def compute_offline_answer_hash(task_id: UUID, answer: str) -> str:
    """Compute keyed hash so the Android app can grade offline without storing plaintext answers."""
    secret = get_settings().grant_hmac_secret.encode("utf-8")
    msg = f"{task_id}|{answer.strip().lower()}".encode("utf-8")
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()


def _age_from_birth_year(birth_year: int) -> int:
    return max(5, min(17, utc_now().year - birth_year))


def _compute_adaptive_difficulty(db: Session, child_id: UUID, default_diff: int) -> int:
    recent = (
        db.query(QuizAttempt)
        .join(Task, QuizAttempt.task_id == Task.id)
        .filter(Task.child_id == child_id)
        .order_by(QuizAttempt.created_at.desc())
        .limit(10)
        .all()
    )
    if len(recent) < 2:
        return default_diff
    acc = sum(1 for a in recent if a.is_correct) / len(recent)
    if acc >= 0.8:
        return 3
    if acc >= 0.5:
        return 2
    return 1


def _fallback_plan(child: Child, adaptive_diff: int | None = None) -> list[dict]:
    age = _age_from_birth_year(child.birth_year)
    interest = child.interests[0] if child.interests else "science"
    diff = adaptive_diff or (1 if age <= 8 else (2 if age <= 12 else 3))

    if diff == 1:
        q_prompt = "What is 8 + 6?"
        q_opts = ["12", "14", "15", "16"]
        q_ans = "14"
        q_hint = "Add 2 to 8 to make 10, then add 4."
        read_mins = 10
    elif diff == 2:
        q_prompt = "If a book has 120 pages and you read 15 pages a day, how many days to finish?"
        q_opts = ["6", "7", "8", "9"]
        q_ans = "8"
        q_hint = "Divide 120 by 15."
        read_mins = 15
    else:
        q_prompt = "A bike travels 45 km in 1.5 hours. What is its average speed in km/h?"
        q_opts = ["25", "30", "35", "40"]
        q_ans = "30"
        q_hint = "Speed = Distance / Time (45 / 1.5)."
        read_mins = 20

    return [
        {
            "title": f"Daily Brain Boost ({interest.title()})",
            "description": f"Solve today's adaptive level-{diff} logic & math challenge.",
            "category": "learning",
            "verification_type": "auto",
            "points": 15,
            "questions": [
                {
                    "prompt": q_prompt,
                    "options": q_opts,
                    "correct_answer": q_ans,
                    "hint": q_hint,
                    "difficulty": diff,
                }
            ],
        },
        {
            "title": f"{read_mins}-Minute Quiet Reading",
            "description": f"Read a book or story about {interest} for {read_mins} minutes with the timer.",
            "category": "reading",
            "verification_type": "timer",
            "points": 20,
            "questions": [],
        },
        {
            "title": "Active Break (500 Steps or Stretches)",
            "description": "Complete 500 steps or 5 minutes of movement using the sensor/timer.",
            "category": "exercise",
            "verification_type": "sensor",
            "points": 15,
            "questions": [],
        },
    ]


def _try_llm_plan(child: Child, adaptive_diff: int = 1) -> list[dict] | None:
    settings = get_settings()
    api_key = settings.llm_api_key.strip()
    if not api_key:
        return None
    age = _age_from_birth_year(child.birth_year)
    prompt = (
        f"Generate 3 child-safe daily tasks for a {age}-year-old child "
        f"(grade: {child.grade or 'general'}, interests: {child.interests}, target quiz difficulty: {adaptive_diff}/3). "
        "Return strict JSON array with objects having keys: "
        "title, description, category (learning|reading|chore|wellbeing), "
        "verification_type (auto|timer|parent), points (10-30), "
        "questions (array of {prompt, options, correct_answer, hint, difficulty})."
    )
    try:
        text = ""
        if api_key.startswith("sk-or-"):
            model_name = settings.llm_model if ("/" in settings.llm_model or settings.llm_model == "openrouter/free") else "openrouter/free"
            resp = httpx.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={"model": model_name, "messages": [{"role": "user", "content": prompt}], "max_tokens": 550},
                timeout=12.0,
            )
            if resp.status_code != 200:
                return None
            text = resp.json()["choices"][0]["message"]["content"]
        else:
            resp = httpx.post(
                "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent",
                params={"key": api_key},
                json={"contents": [{"parts": [{"text": prompt}]}]},
                timeout=10.0,
            )
            if resp.status_code != 200:
                return None
            text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        cleaned = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        start, end = cleaned.find("["), cleaned.rfind("]")
        if start != -1 and end > start:
            cleaned = cleaned[start : end + 1]
        parsed = json.loads(cleaned)
        if isinstance(parsed, list) and len(parsed) >= 1:
            return parsed[:5]
    except Exception:
        return None
    return None


def generate_daily_plan(db: Session, child: Child, actor_id: UUID, due: date | None = None) -> list[Task]:
    """Create AI-proposed tasks for parent review (never auto-approved)."""
    age = _age_from_birth_year(child.birth_year)
    default_diff = 1 if age <= 8 else (2 if age <= 12 else 3)
    adaptive_diff = _compute_adaptive_difficulty(db, child.id, default_diff)
    plan_items = _try_llm_plan(child, adaptive_diff=adaptive_diff) or _fallback_plan(child, adaptive_diff=adaptive_diff)
    target_date = due or utc_now().date()
    created: list[Task] = []

    for item in plan_items:
        title = str(item.get("title", "Daily Task"))[:200]
        desc = str(item.get("description", ""))
        is_safe, sev, reason = classify_text_safety(f"{title} {desc}")
        if not is_safe:
            db.add(
                SafetyEvent(
                    child_id=child.id,
                    source="content",
                    severity=sev,
                    action_taken="blocked_unsafe_ai_task",
                    details=reason,
                )
            )
            continue

        task = Task(
            child_id=child.id,
            title=title,
            description=desc,
            category=str(item.get("category", "learning")),
            verification_type=str(item.get("verification_type", "parent")),
            points=int(item.get("points", 15)),
            source="ai",
            status="proposed",
            due_date=target_date,
        )
        db.add(task)
        db.flush()

        for q in item.get("questions", []):
            db.add(
                QuizQuestion(
                    task_id=task.id,
                    prompt=str(q["prompt"]),
                    options=[str(o) for o in q.get("options", [])],
                    correct_answer=str(q["correct_answer"]),
                    hint=str(q.get("hint", "")),
                    difficulty=int(q.get("difficulty", 1)),
                )
            )
        created.append(task)

    log_audit(
        db,
        actor_id=actor_id,
        action="ai_plan_generated",
        entity="children",
        entity_id=child.id,
        metadata={"task_count": len(created), "due_date": target_date.isoformat()},
    )
    db.flush()
    return created
