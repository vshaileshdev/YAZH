"""Quota-aware AI Buddy Coach & Bidirectional Voice Conversational Service."""
import ast
import operator
import re
import time
from collections import deque
from uuid import UUID

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import utc_now
from app.models import Child, MoodCheckIn, QuizAttempt, QuizQuestion, SafetyEvent, Task
from app.services.policy import append_points, get_or_create_reward_rule, get_points_balance
from app.services.safety import classify_text_safety

# In-memory protections for limited LLM API keys
_CALL_TIMESTAMPS: deque[float] = deque()
_CACHE: dict[tuple[str, str], tuple[float, str]] = {}
_QUOTA_COOLDOWN_UNTIL: float = 0.0
_CACHE_TTL_SECS = 300.0
_COOLDOWN_SECS = 120.0

_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
}


def _try_safe_math(text: str) -> str | None:
    """Safely evaluate basic arithmetic like '7 + 5' or '12 * 3' for homework help."""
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


def _allow_live_llm_call(max_per_min: int) -> bool:
    global _QUOTA_COOLDOWN_UNTIL
    now = time.monotonic()
    if now < _QUOTA_COOLDOWN_UNTIL:
        return False
    while _CALL_TIMESTAMPS and (now - _CALL_TIMESTAMPS[0]) > 60.0:
        _CALL_TIMESTAMPS.popleft()
    if len(_CALL_TIMESTAMPS) >= max(1, max_per_min):
        return False
    return True


def _call_llm_compact(
    child_name: str,
    context_summary: str,
    user_text: str,
    history: list[dict],
) -> str | None:
    """Invoke OpenRouter (sk-or-) or Google Gemini with 6-turn history cap, cache, and 429 cooldown."""
    global _QUOTA_COOLDOWN_UNTIL
    settings = get_settings()
    api_key = settings.llm_api_key.strip()
    if not api_key or not _allow_live_llm_call(settings.llm_max_calls_per_min):
        return None

    cache_key = (child_name, f"{context_summary}|{user_text.strip().lower()}")
    cached = _CACHE.get(cache_key)
    now = time.monotonic()
    if cached and (now - cached[0]) < _CACHE_TTL_SECS:
        return cached[1]

    trimmed_history = history[-6:] if history else []
    system_text = (
        f"You are Yazh Buddy, a warm, encouraging AI coach talking to {child_name}. "
        f"Current live context: {context_summary}. "
        "Reply directly to the child's latest message in 1-3 short, natural sentences. "
        "Refer to earlier chat turns naturally when relevant, and never help bypass screen locks."
    )

    if api_key.startswith("sk-or-"):
        messages = [{"role": "system", "content": system_text}]
        for turn in trimmed_history:
            role = "assistant" if turn.get("role") == "assistant" else "user"
            txt = str(turn.get("text", "")).strip()
            if txt:
                messages.append({"role": role, "content": txt})
        messages.append({"role": "user", "content": user_text})

        candidate_models = [
            settings.llm_model if ("/" in settings.llm_model or settings.llm_model == "openrouter/free") else "openrouter/free",
            settings.llm_fallback_model if "/" in settings.llm_fallback_model else "google/gemini-2.5-flash-lite",
        ]
        headers = {
            "Authorization": f"Bearer {api_key}",
            "HTTP-Referer": "https://yazh.family",
            "X-Title": "YAZH Family Coach",
        }
        for model_name in dict.fromkeys(candidate_models):
            try:
                _CALL_TIMESTAMPS.append(time.monotonic())
                resp = httpx.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers=headers,
                    json={
                        "model": model_name,
                        "messages": messages,
                        "max_tokens": 320,
                        "temperature": 0.65,
                    },
                    timeout=10.0,
                )
                if resp.status_code == 429:
                    _QUOTA_COOLDOWN_UNTIL = time.monotonic() + _COOLDOWN_SECS
                    continue
                if resp.status_code == 200:
                    choices = resp.json().get("choices", [])
                    msg_content = choices[0].get("message", {}).get("content", "").strip() if choices else ""
                    if msg_content:
                        _CACHE[cache_key] = (time.monotonic(), msg_content)
                        return msg_content
            except Exception:
                continue
        return None

    contents = []
    for turn in trimmed_history:
        role = "model" if turn.get("role") == "assistant" else "user"
        txt = str(turn.get("text", "")).strip()
        if txt:
            contents.append({"role": role, "parts": [{"text": txt}]})
    contents.append({"role": "user", "parts": [{"text": user_text}]})
    payload = {
        "system_instruction": {"parts": [{"text": system_text}]},
        "contents": contents,
        "generationConfig": {"maxOutputTokens": 160, "temperature": 0.65},
    }

    for model_name in [settings.llm_model, settings.llm_fallback_model]:
        if not model_name or "/" in model_name:
            continue
        try:
            _CALL_TIMESTAMPS.append(time.monotonic())
            resp = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}",
                json=payload,
                timeout=8.0,
            )
            if resp.status_code == 429:
                _QUOTA_COOLDOWN_UNTIL = time.monotonic() + _COOLDOWN_SECS
                continue
            if resp.status_code == 200:
                candidates = resp.json().get("candidates", [])
                parts = candidates[0]["content"]["parts"] if candidates else []
                text = parts[0].get("text", "").strip() if parts else ""
                if text:
                    _CACHE[cache_key] = (time.monotonic(), text)
                    return text
        except Exception:
            continue
    return None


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
            hint = first_question.hint or "Look closely at the question and try again."
            return {
                "reply": f"Not quite '{candidate}', {child.display_name}! Here is a clue: {hint}. Want to try another answer?",
                "flagged_safety": False,
                "category": "quiz_retry",
                "tool_executed": "submit_answer",
                "points_awarded": 0,
                "points_balance": balance,
                "suggested_action": "Say or type your next guess.",
            }

    # 2. Scoped Task Hint / Question Readout
    if any(w in q_low for w in ("hint", "clue", "stuck", "don't know", "dont know", "explain")) or (
        "quiz" in prev_assistant and any(w in q_low for w in ("yes", "help", "sure", "please"))
    ):
        if first_task and first_question:
            hint_txt = first_question.hint or f"Break '{first_question.prompt}' into smaller pieces step by step."
            return {
                "reply": f"For '{first_task.title}' ({first_question.prompt}): {hint_txt}",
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

    # 3. Direct math question helper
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

    # 4. Compact Live Gemini Call (when API key is set and within quota)
    tasks_brief = ", ".join(f"{t.title} ({t.points} pts)" for t in active_tasks[:3]) or "none pending"
    q_brief = f" | Active quiz: {first_question.prompt}" if first_question else ""
    mood_brief = f"{latest_mood.mood} on {latest_mood.logged_date}" if latest_mood else "not logged today"
    ctx_summary = (
        f"balance={balance} pts (~{available_mins} mins screen time), streak={streak}d, "
        f"mood={mood_brief}, tasks=[{tasks_brief}]{q_brief}"
    )
    llm_reply = _call_llm_compact(child.display_name, ctx_summary, clean_text, history)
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

    # Fallback tailored directly to what user actually wrote + active context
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
