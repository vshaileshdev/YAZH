import hashlib
import hmac
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import utc_now
from app.models import Child, MoodCheckIn, QuizAttempt, QuizQuestion, SafetyEvent, Task
from app.services.llm_provider import call_llm_chat, parse_json_payload
from app.services.policy import log_audit
from app.services.safety import classify_text_safety, filter_ai_output


def compute_offline_answer_hash(task_id: UUID, answer: str) -> str:
    """Compute keyed hash so the Android app can grade offline without storing plaintext answers."""
    secret = get_settings().grant_hmac_secret.encode("utf-8")
    msg = f"{task_id}|{answer.strip().lower()}".encode("utf-8")
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()


def _age_from_birth_year(birth_year: int) -> int:
    return max(5, min(17, utc_now().year - birth_year))


def _compute_adaptive_difficulty(db: Session, child_id: UUID, default_diff: int) -> tuple[int, dict]:
    """Compute adaptive difficulty (1..3) and performance summary from stored QuizAttempt history."""
    recent = (
        db.query(QuizAttempt)
        .join(Task, QuizAttempt.task_id == Task.id)
        .filter(Task.child_id == child_id)
        .order_by(QuizAttempt.created_at.desc())
        .limit(15)
        .all()
    )
    if len(recent) < 2:
        return default_diff, {"attempts": len(recent), "accuracy_pct": None, "avg_hints": 0.0}

    acc = sum(1 for a in recent if a.is_correct) / len(recent)
    avg_hints = sum(int(a.hints_used or 0) for a in recent) / len(recent)
    if acc >= 0.8 and avg_hints <= 0.6:
        level = 3
    elif acc >= 0.5:
        level = 2
    else:
        level = 1
    return level, {
        "attempts": len(recent),
        "accuracy_pct": round(acc * 100.0, 1),
        "avg_hints": round(avg_hints, 2),
    }


def _collect_learning_context(db: Session, child: Child) -> dict:
    """Gather actual stored task, quiz, and mood data to personalize plans."""
    cutoff = utc_now().date() - timedelta(days=14)
    tasks = (
        db.query(Task)
        .filter(Task.child_id == child.id, Task.due_date >= cutoff)
        .all()
    )
    verified = [t for t in tasks if t.status == "verified"]
    cat_counts: dict[str, int] = {}
    for t in verified:
        cat_counts[t.category] = cat_counts.get(t.category, 0) + 1

    latest_mood = (
        db.query(MoodCheckIn)
        .filter(MoodCheckIn.child_id == child.id)
        .order_by(MoodCheckIn.created_at.desc())
        .first()
    )
    return {
        "recent_verified_count": len(verified),
        "category_counts": cat_counts,
        "latest_mood": latest_mood.mood if latest_mood else None,
    }


def _fallback_plan(
    child: Child,
    adaptive_diff: int = 1,
    learning_goal: str = "",
    focus_subjects: list[str] | None = None,
) -> list[dict]:
    age = _age_from_birth_year(child.birth_year)
    subjects = [s.strip() for s in (focus_subjects or []) if s.strip()]
    interest = subjects[0] if subjects else (child.interests[0] if child.interests else "science")
    diff = max(1, min(3, adaptive_diff or (1 if age <= 8 else (2 if age <= 12 else 3))))
    goal_note = f" Goal focus: {learning_goal.strip()[:80]}." if learning_goal.strip() else ""

    if diff == 1:
        q_prompt = "What is 8 + 6?"
        q_opts = ["12", "14", "15", "16"]
        q_ans = "14"
        q_hint = "Add 2 to 8 to make 10, then add the remaining 4."
        read_mins = 10
        obj = "Objective: Solve single- and two-digit addition fluently without guessing."
    elif diff == 2:
        q_prompt = "If a book has 120 pages and you read 15 pages a day, how many days to finish?"
        q_opts = ["6", "7", "8", "9"]
        q_ans = "8"
        q_hint = "Think how many groups of 15 make 120 (try 15 x 4 = 60 first)."
        read_mins = 15
        obj = "Objective: Apply division & multi-step reasoning to real-world reading schedules."
    else:
        q_prompt = "A bike travels 45 km in 1.5 hours. What is its average speed in km/h?"
        q_opts = ["25", "30", "35", "40"]
        q_ans = "30"
        q_hint = "Use Speed = Distance / Time; try converting 1.5 hours into 3/2 hours."
        read_mins = 20
        obj = "Objective: Calculate rate/speed accurately using decimal or fraction division."

    return [
        {
            "title": f"Adaptive Level-{diff} Challenge ({interest.title()})",
            "description": (
                f"{obj}{goal_note}\n"
                f"Instructions: 1. Read the problem carefully. 2. Choose or type your answer. 3. Ask AI Buddy for a hint if stuck.\n"
                f"Difficulty: Level {diff}/3 | Est. Time: 10 mins | Evidence: Quiz answer"
            ),
            "category": "learning",
            "verification_type": "auto",
            "points": 15 + (diff - 1) * 5,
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
            "title": f"{read_mins}-Minute Focused Reading ({interest.title()})",
            "description": (
                f"Objective: Read about {interest} for {read_mins} minutes and summarize 2 key facts.{goal_note}\n"
                f"Instructions: 1. Start the reading timer. 2. Read quietly without switching apps. 3. Write a 2-sentence summary.\n"
                f"Difficulty: Level {diff}/3 | Est. Time: {read_mins} mins | Evidence: Timer + short summary"
            ),
            "category": "reading",
            "verification_type": "timer",
            "points": 20,
            "questions": [],
        },
        {
            "title": "Active Movement & Reset Break",
            "description": (
                "Objective: Record at least 500 steps or 5 minutes of healthy physical movement.\n"
                "Instructions: 1. Stand up and stretch or walk around. 2. Sync your step count or describe your activity.\n"
                "Difficulty: Easy | Est. Time: 5 mins | Evidence: Step sensor or activity note"
            ),
            "category": "exercise",
            "verification_type": "sensor",
            "points": 15,
            "questions": [],
        },
    ]


def _try_llm_plan(
    child: Child,
    adaptive_diff: int = 1,
    perf: dict | None = None,
    ctx: dict | None = None,
    learning_goal: str = "",
    focus_subjects: list[str] | None = None,
) -> list[dict] | None:
    age = _age_from_birth_year(child.birth_year)
    subjects = [s.strip() for s in (focus_subjects or []) if s.strip()] or list(child.interests or ["math", "reading"])
    perf_note = ""
    if perf and perf.get("accuracy_pct") is not None:
        perf_note = f"Recent quiz accuracy: {perf['accuracy_pct']}% across {perf['attempts']} attempts (avg hints: {perf['avg_hints']}). "
    goal_note = f"Parent learning goal: '{learning_goal.strip()[:140]}'. " if learning_goal.strip() else ""

    prompt = (
        f"Design 3 child-safe, age-appropriate daily tasks for a {age}-year-old student "
        f"(grade: {child.grade or 'general'}, subjects/interests: {subjects}, adaptive quiz difficulty: {adaptive_diff}/3). "
        f"{perf_note}{goal_note}"
        "Every description must use this clean multi-line format:\n"
        "Objective: <measurable learning objective>\n"
        "Instructions: <numbered 1-2-3 steps for the child>\n"
        "Difficulty: <Easy|Medium|Challenge> | Est. Time: <5-25> mins | Evidence: <what to submit>\n"
        "Return STRICT JSON array of 3 objects with keys: "
        "title, description, category (learning|reading|exercise|chore), "
        "verification_type (auto|timer|sensor|parent), points (10-30), "
        "questions (Task 1 MUST use verification_type='auto' with 1 item {prompt, options (4 choices), correct_answer, hint (without spoiling answer), difficulty (1-3)}; tasks 2-3 use empty [])."
    )
    raw = call_llm_chat(
        [
            {"role": "system", "content": "You are an educational curriculum designer creating safe, measurable tasks for children."},
            {"role": "user", "content": prompt},
        ],
        max_tokens=900,
        temperature=0.45,
        use_cache=False,
    )
    parsed = parse_json_payload(raw or "", expect_type=list)
    if parsed and len(parsed) >= 1:
        return parsed[:5]
    return None


def generate_daily_plan(
    db: Session,
    child: Child,
    actor_id: UUID,
    due: date | None = None,
    learning_goal: str = "",
    focus_subjects: list[str] | None = None,
    difficulty_override: int | None = None,
) -> list[Task]:
    """Create AI-proposed tasks for parent review (never auto-approved or unlock-granting)."""
    age = _age_from_birth_year(child.birth_year)
    default_diff = 1 if age <= 8 else (2 if age <= 12 else 3)
    computed_diff, perf = _compute_adaptive_difficulty(db, child.id, default_diff)
    adaptive_diff = max(1, min(3, difficulty_override)) if difficulty_override else computed_diff
    ctx = _collect_learning_context(db, child)

    fallback_items = _fallback_plan(
        child,
        adaptive_diff=adaptive_diff,
        learning_goal=learning_goal,
        focus_subjects=focus_subjects,
    )
    plan_items = _try_llm_plan(
        child,
        adaptive_diff=adaptive_diff,
        perf=perf,
        ctx=ctx,
        learning_goal=learning_goal,
        focus_subjects=focus_subjects,
    ) or list(fallback_items)

    if not any(
        it.get("verification_type") == "auto"
        and isinstance(it.get("questions"), list)
        and len(it["questions"]) > 0
        for it in plan_items
    ):
        plan_items = [fallback_items[0]] + list(plan_items[:2])
    while len(plan_items) < 3 and len(plan_items) < len(fallback_items):
        plan_items.append(fallback_items[len(plan_items)])
    plan_items = plan_items[:3]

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

        _, safe_desc, _ = filter_ai_output(desc)
        if safe_desc and "objective:" not in safe_desc.lower():
            safe_desc = f"Objective: {safe_desc}"
        v_type = str(item.get("verification_type", "parent"))
        if v_type not in ("auto", "timer", "sensor", "photo", "parent"):
            v_type = "parent"
        points = max(5, min(50, int(item.get("points", 15))))

        task = Task(
            child_id=child.id,
            title=title,
            description=safe_desc,
            category=str(item.get("category", "learning"))[:32],
            verification_type=v_type,
            points=points,
            source="ai",
            status="proposed",
            due_date=target_date,
        )
        db.add(task)
        db.flush()

        for q in item.get("questions", []) or []:
            if not isinstance(q, dict) or not q.get("prompt") or not q.get("correct_answer"):
                continue
            ans_str = str(q["correct_answer"])[:255]
            raw_hint = str(q.get("hint", ""))
            _, safe_hint, _ = filter_ai_output(raw_hint, forbidden_answer=ans_str)
            db.add(
                QuizQuestion(
                    task_id=task.id,
                    prompt=str(q["prompt"]),
                    options=[str(o) for o in q.get("options", [])],
                    correct_answer=ans_str,
                    hint=safe_hint,
                    difficulty=max(1, min(3, int(q.get("difficulty", adaptive_diff)))),
                )
            )
        created.append(task)

    log_audit(
        db,
        actor_id=actor_id,
        action="ai_plan_generated",
        entity="children",
        entity_id=child.id,
        metadata={
            "task_count": len(created),
            "due_date": target_date.isoformat(),
            "adaptive_difficulty": adaptive_diff,
            "learning_goal": learning_goal[:120],
        },
    )
    db.flush()
    return created
