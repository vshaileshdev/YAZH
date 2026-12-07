"""Quota-aware AI Buddy Coach & Bidirectional Voice Conversational Service."""
import ast
import operator
import re

from sqlalchemy.orm import Session

from app.core.security import utc_now
from app.models import Child, MoodCheckIn, QuizAttempt, QuizQuestion, SafetyEvent, Task
from app.services.llm_provider import call_llm_chat
from app.services.policy import append_points, get_or_create_reward_rule, get_points_balance
from app.services.safety import classify_text_safety, filter_ai_output

_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
}


def _try_safe_math(text: str) -> str | None:
    """Safely evaluate basic arithmetic like '7 + 5' or '12 * 3' for homework practice."""
    cleaned = text.lower().replace("x", "*").replace("times", "*").replace("plus", "+").replace("minus", "-")
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*([+\-*/])\s*(-?\d+(?:\.\d+)?)", cleaned)
    if not m:
        return None
    try:
        node = ast.parse(f"{m.group(1)}{m.group(2)}{m.group(3)}", mode="eval").body
        if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
            if isinstance(node.op, ast.Div) and float(m.group(3)) == 0:
                return None
            val = _SAFE_OPS[type(node.op)](node.left.value, node.right.value)  # type: ignore[attr-defined]
            if isinstance(val, float) and val.is_integer():
                val = int(val)
            elif isinstance(val, float):
                val = round(val, 2)
            return f"{m.group(1)} {m.group(2)} {m.group(3)} = {val}"
    except Exception:
        return None
    return None


def _is_active_quiz_spoiler(user_text: str, active_question: QuizQuestion | None) -> bool:
    """Detect when a child asks the coach to directly compute their active quiz question."""
    if not active_question:
        return False
    q_nums = set(re.findall(r"\d+", active_question.prompt or ""))
    u_nums = set(re.findall(r"\d+", user_text or ""))
    return len(q_nums) >= 2 and q_nums.issubset(u_nums)


def _explain_mistake_with_coach(
    child_name: str,
    question: QuizQuestion,
    candidate: str,
) -> str:
    """Explain why a quiz guess missed and provide a scaffolded hint without revealing the answer or child PII."""
    llm_hint = call_llm_chat(
        [
            {
                "role": "system",
                "content": (
                    "You are Yazh Buddy coaching a student. "
                    "Never reveal the correct answer. Explain gently why the student's guess is off "
                    "and give one helpful next-step hint in 1-2 short sentences."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Question: '{question.prompt}'. Correct answer (SECRET - DO NOT SAY): '{question.correct_answer}'. "
                    f"Student guessed: '{candidate}'. Helpful hint: '{question.hint}'."
                ),
            },
        ],
        max_tokens=140,
        temperature=0.4,
        use_cache=False,
    )
    fallback = f"Not quite '{candidate}', {child_name}! Hint: {question.hint or 'Break the problem into smaller steps and try again.'}"
    raw = llm_hint or fallback
    _, safe_reply, _ = filter_ai_output(raw, forbidden_answer=question.correct_answer)
    return safe_reply


def _call_llm_compact(
    context_summary: str,
    user_text: str,
    history: list[dict],
    forbidden_answer: str | None = None,
) -> str | None:
    """Invoke unified LLM provider (Emergent primary -> OpenRouter/Gemini fallback) without sending child PII."""
    trimmed_history = history[-6:] if history else []
    system_text = (
        "You are Yazh Buddy, a warm, encouraging AI learning coach talking to a student. "
        f"Current anonymized learning context: {context_summary}. "
        "Explain concepts clearly and give hints rather than giving away active quiz answers. "
        "Reply in 1-3 short, age-appropriate sentences and never help bypass screen locks."
    )
    messages = [{"role": "system", "content": system_text}]
    for turn in trimmed_history:
        role = "assistant" if turn.get("role") == "assistant" else "user"
        txt = str(turn.get("text", "")).strip()
        if txt:
            messages.append({"role": role, "content": txt})
    messages.append({"role": "user", "content": user_text})

    cache_key = f"coach|student|{context_summary}|{user_text.strip().lower()}"
    raw = call_llm_chat(messages, max_tokens=220, temperature=0.55, cache_key=cache_key)
    if not raw:
        return None
    _, safe_reply, _ = filter_ai_output(raw, forbidden_answer=forbidden_answer)
    return safe_reply


def generate_conversational_reply(
    db: Session,
    child: Child,
    user_text: str,
    history: list[dict],
    streak: int,
    source_tag: str = "coach",
    allow_voice_submit: bool = False,
) -> dict:
    """Handle both AI Buddy Coach chat and Bidirectional Voice turns with safety & tool integration."""
    clean_text = user_text.strip()
    is_safe, severity, reason = classify_text_safety(clean_text)
    balance = get_points_balance(db, child.id)

    if not is_safe:
        db.add(
            SafetyEvent(
                child_id=child.id,
                source=source_tag,
                severity=severity,
                action_taken=f"blocked_{source_tag}_prompt",
                details=reason,
            )
        )
        db.commit()
        return {
            "reply": "I cannot help with that request, and I let your parent know to keep you safe. Ask me about a mission, a hint, or your streak instead!",
            "flagged_safety": True,
            "category": "safety_guard",
            "tool_executed": None,
            "points_awarded": 0,
            "points_balance": balance,
            "suggested_action": "Ask about today's missions or log a mood check-in.",
        }

    rule = get_or_create_reward_rule(db, child.id)
    pts_per_min = max(0.5, float(rule.points_per_minute or 2.0))
    available_mins = int(balance // pts_per_min)

    active_tasks = (
        db.query(Task)
        .filter(Task.child_id == child.id, Task.status.in_(["approved", "in_progress"]))
        .order_by(Task.created_at.asc())
        .all()
    )
    first_task = active_tasks[0] if active_tasks else None
    first_question = (
        db.query(QuizQuestion).filter(QuizQuestion.task_id == first_task.id).first()
        if first_task
        else None
    )
    latest_mood = (
        db.query(MoodCheckIn)
        .filter(MoodCheckIn.child_id == child.id)
        .order_by(MoodCheckIn.created_at.desc())
        .first()
    )

    q_low = clean_text.lower()
    prev_assistant = next(
        (str(t.get("text", "")).lower() for t in reversed(history) if t.get("role") == "assistant"),
        "",
    )

    # 1. Server-scoped answer submission via voice/chat when quiz is open
    if allow_voice_submit and first_task and first_question:
        ans_match = re.search(r"(?:my answer is|answer is|it is|i think)\s+(.+)$", q_low)
        candidate = ans_match.group(1).strip(" .!?") if ans_match else q_low.strip(" .!?")
        if ans_match or (len(candidate) <= 24 and candidate == first_question.correct_answer.strip().lower()):
            is_correct = candidate == first_question.correct_answer.strip().lower()
            db.add(
                QuizAttempt(
                    task_id=first_task.id,
                    question_ref=str(first_question.id),
                    submitted_answer=candidate[:255],
                    difficulty=first_question.difficulty,
                    is_correct=is_correct,
                )
            )
            if is_correct:
                first_task.status = "verified"
                entry = append_points(db, child.id, first_task.points, f"Voice quiz: {first_task.title}", task_id=first_task.id)
                db.commit()
                return {
                    "reply": f"Awesome job, {child.display_name}! '{first_question.correct_answer}' is right — you earned +{first_task.points} coins for '{first_task.title}', bringing your balance to {entry.balance_after} coins!",
                    "flagged_safety": False,
                    "category": "quiz_verified",
                    "tool_executed": "submit_answer",
                    "points_awarded": first_task.points,
                    "points_balance": entry.balance_after,
                    "suggested_action": "Ask for the next mission or redeem screen minutes.",
                }
            db.commit()
            return {
                "reply": _explain_mistake_with_coach(child.display_name, first_question, candidate),
                "flagged_safety": False,
                "category": "quiz_retry",
                "tool_executed": "submit_answer",
                "points_awarded": 0,
                "points_balance": balance,
                "suggested_action": "Say or type your next guess.",
            }

    # 2. Scoped Task Hint / Question Readout (without spoiling active answer)
    if any(w in q_low for w in ("hint", "clue", "stuck", "don't know", "dont know", "explain")) or (
        "quiz" in prev_assistant and any(w in q_low for w in ("yes", "help", "sure", "please"))
    ):
        if first_task and first_question:
            raw_hint = first_question.hint or f"Break '{first_question.prompt}' into smaller pieces step by step."
            _, safe_hint, _ = filter_ai_output(raw_hint, forbidden_answer=first_question.correct_answer)
            return {
                "reply": f"For '{first_task.title}' ({first_question.prompt}): {safe_hint}",
                "flagged_safety": False,
                "category": "hint",
                "tool_executed": "request_hint",
                "points_awarded": 0,
                "points_balance": balance,
                "suggested_action": f"Say 'my answer is ...' to complete {first_task.title}.",
            }
        if first_task:
            return {
                "reply": f"Your next task is '{first_task.title}' (+{first_task.points} pts): {first_task.description or 'finish it and tap Submit'}.",
                "flagged_safety": False,
                "category": "hint",
                "tool_executed": "get_daily_tasks",
                "points_awarded": 0,
                "points_balance": balance,
                "suggested_action": "Tap Submit once you finish this task.",
            }

    # 3. Direct math question helper (guided hint if matching active quiz, otherwise safe evaluation)
    if _is_active_quiz_spoiler(clean_text, first_question):
        hint_txt = (first_question.hint if first_question and first_question.hint else "Try breaking the numbers into smaller parts first.")
        _, safe_hint, _ = filter_ai_output(hint_txt, forbidden_answer=first_question.correct_answer if first_question else None)
        return {
            "reply": f"That looks like your active quiz! I won't spoil the answer — here is a clue: {safe_hint}",
            "flagged_safety": False,
            "category": "hint",
            "tool_executed": "request_hint",
            "points_awarded": 0,
            "points_balance": balance,
            "suggested_action": "Try solving it and say 'my answer is ...'.",
        }

    math_ans = _try_safe_math(clean_text)
    if math_ans:
        return {
            "reply": f"Good practice! {math_ans}. Want to try another one or check your missions?",
            "flagged_safety": False,
            "category": "math_helper",
            "tool_executed": None,
            "points_awarded": 0,
            "points_balance": balance,
            "suggested_action": "Try solving your next quiz question.",
        }

    # 4. Compact Live LLM Call (Emergent primary -> OpenRouter/Gemini fallback, anonymized context)
    tasks_brief = ", ".join(f"{t.title} ({t.points} pts)" for t in active_tasks[:3]) or "none pending"
    q_brief = f" | Active quiz: {first_question.prompt}" if first_question else ""
    ctx_summary = (
        f"balance={balance} pts (~{available_mins} mins screen time), streak={streak}d, "
        f"tasks=[{tasks_brief}]{q_brief}"
    )
    llm_reply = _call_llm_compact(
        ctx_summary,
        clean_text,
        history,
        forbidden_answer=first_question.correct_answer if first_question else None,
    )
    if llm_reply:
        return {
            "reply": llm_reply,
            "flagged_safety": False,
            "category": "ai_live",
            "tool_executed": None,
            "points_awarded": 0,
            "points_balance": balance,
            "suggested_action": "Keep chatting or check off your next mission.",
        }

    # 5. Context-aware conversational intents when API key is unset/exhausted
    if any(w in q_low for w in ("hello", "hi ", "hey", "good morning", "good evening")) or q_low in {"hi", "hey", "hello"}:
        next_line = f"You have {len(active_tasks)} active mission(s) starting with '{first_task.title}'." if first_task else "You finished all active tasks today!"
        return {
            "reply": f"Hey {child.display_name}! You have {balance} coins and a {streak}-day streak. {next_line} What would you like to do first?",
            "flagged_safety": False,
            "category": "greeting",
            "tool_executed": None,
            "points_awarded": 0,
            "points_balance": balance,
            "suggested_action": "Ask about tasks, hints, points, or log your mood.",
        }

    if any(w in q_low for w in ("task", "mission", "todo", "homework", "what should i do", "read")):
        if not active_tasks:
            return {
                "reply": f"All approved missions are done, {child.display_name}! You already earned {balance} coins ({available_mins} minutes available). Ask your parent if you want a bonus challenge.",
                "flagged_safety": False,
                "category": "tasks_list",
                "tool_executed": "get_daily_tasks",
                "points_awarded": 0,
                "points_balance": balance,
                "suggested_action": "Check the Podium tab to see your rank.",
            }
        listed = "; ".join(f"{i+1}) {t.title} (+{t.points} pts)" for i, t in enumerate(active_tasks[:3]))
        quiz_line = f" First quiz prompt: '{first_question.prompt}'." if first_question else ""
        return {
            "reply": f"Here is what is waiting for you, {child.display_name}: {listed}.{quiz_line}",
            "flagged_safety": False,
            "category": "tasks_list",
            "tool_executed": "get_daily_tasks",
            "points_awarded": 0,
            "points_balance": balance,
            "suggested_action": "Ask 'give me a hint' or start with mission #1.",
        }

    if any(w in q_low for w in ("point", "coin", "unlock", "minute", "screen", "allowance", "money", "dollar", "balance")):
        usd = round(balance / 20.0, 2)
        more_needed = f" Finishing '{first_task.title}' adds +{first_task.points} pts!" if first_task else ""
        return {
            "reply": f"Right now you have {balance} coins — enough for {available_mins} screen minutes (at {pts_per_min:g} pts/min) or ${usd:.2f} allowance.{more_needed}",
            "flagged_safety": False,
            "category": "points_balance",
            "tool_executed": "check_reward_balance",
            "points_awarded": 0,
            "points_balance": balance,
            "suggested_action": "Tap Allow 10m on Missions when ready.",
        }

    if any(w in q_low for w in ("mood", "feel", "sad", "tired", "sleepy", "bored", "angry", "frustrated", "happy", "calm", "stress")):
        today_str = utc_now().date().isoformat()
        already_today = latest_mood and latest_mood.logged_date.isoformat() == today_str
        bonus_msg = f"You already checked in as '{latest_mood.mood}' today." if already_today else "Tap your mood in Mood & AI for +5 mindfulness coins."
        return {
            "reply": f"Thanks for sharing, {child.display_name}. Taking 3 deep breaths or a quick stretch helps reset your focus. {bonus_msg}",
            "flagged_safety": False,
            "category": "wellbeing",
            "tool_executed": None,
            "points_awarded": 0,
            "points_balance": balance,
            "suggested_action": "Log today's mood or try a quick task.",
        }

    if any(w in q_low for w in ("thank", "awesome", "cool", "great", "ok", "okay", "bye")):
        return {
            "reply": f"Anytime, {child.display_name}! Your {streak}-day streak is looking strong. Ping me whenever you need a hint or want to talk!",
            "flagged_safety": False,
            "category": "closing",
            "tool_executed": None,
            "points_awarded": 0,
            "points_balance": balance,
            "suggested_action": None,
        }

    snippet = clean_text[:60] + ("..." if len(clean_text) > 60 else "")
    ctx_tail = (
        f"Your top mission '{first_task.title}' is ready for +{first_task.points} pts."
        if first_task
        else f"You hold {balance} coins and a {streak}-day streak."
    )
    return {
        "reply": f"Got it — you asked about \"{snippet}\". {ctx_tail} Tell me if you want a quiz hint, today's task list, a math check, or your screen-time balance!",
        "flagged_safety": False,
        "category": "conversational",
        "tool_executed": None,
        "points_awarded": 0,
        "points_balance": balance,
        "suggested_action": "Ask about a task, hint, math question, or your balance.",
    }
