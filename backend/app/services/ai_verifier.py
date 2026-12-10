"""AI-powered automatic task & photo submission verifier with Emergent primary, fallback, and fail-closed safety."""
import base64
import re

import httpx

from app.models import QuizQuestion, Task
from app.services.llm_provider import call_llm_chat, parse_json_payload
from app.services.safety import classify_text_safety, filter_ai_output
from app.services.storage import load_and_decrypt_evidence

WORD_NUMBERS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "ten": "10", "eleven": "11", "twelve": "12", "thirteen": "13",
    "fourteen": "14", "fifteen": "15", "sixteen": "16", "seventeen": "17",
    "eighteen": "18", "nineteen": "19", "twenty": "20", "thirty": "30",
    "forty": "40", "fifty": "50",
}


def _normalize_token(text: str) -> str:
    low = text.strip().lower()
    return WORD_NUMBERS.get(low, low)


def _call_openrouter_json(messages: list[dict], model_override: str | None = None) -> dict | None:
    """Invoke configured LLM provider (Emergent primary -> OpenRouter/Gemini fallback) and parse JSON verdict."""
    raw = call_llm_chat(
        messages,
        max_tokens=220,
        temperature=0.2,
        model_override=model_override,
        use_cache=False,
        post_fn=httpx.post,
    )
    if not raw:
        return None
    parsed = parse_json_payload(raw, expect_type=dict)
    if isinstance(parsed, dict) and "passed" in parsed:
        return parsed
    return None


def _is_low_effort_text(text: str) -> bool:
    clean = text.strip().lower()
    if len(clean) < 2:
        return True
    if clean in {"done", "ok", "yes", "finished", "asdf", "test", "na", "n/a"}:
        return True
    return False


def _explain_wrong_quiz_attempt(question: QuizQuestion, raw_ans: str, expected: str) -> str:
    """Return a constructive explanation + hint for a wrong quiz answer without revealing the answer."""
    hint = question.hint or "Break the question into smaller steps and check each number carefully."
    explanation = f"'{raw_ans}' is not quite right yet. Hint: {hint}"
    _, safe_feedback, _ = filter_ai_output(explanation, forbidden_answer=expected)
    return safe_feedback


def evaluate_task_submission_with_ai(
    task: Task,
    answer_text: str,
    evidence_type: str,
    evidence_ref: str,
    question: QuizQuestion | None = None,
) -> dict:
    """Analyze child's task submission (text, quiz, timer, sensor, or encrypted camera photo)."""
    combined_text = f"{answer_text} {evidence_ref if not evidence_ref.endswith('.enc') else ''}".strip()
    is_safe, _, reason = classify_text_safety(combined_text)
    if not is_safe:
        return {
            "passed": False,
            "status": "rejected",
            "score": 0.0,
            "feedback": f"Submission blocked for safety: {reason}",
            "verified_by": "safety_guard",
            "unsafe": True,
        }

    # 1. Photo / PDF document evidence evaluation (never fail open)
    if task.verification_type == "photo" or evidence_type in ("photo", "pdf") or (evidence_ref and evidence_ref.endswith(".enc")):
        try:
            if not evidence_ref or not evidence_ref.endswith(".enc"):
                return {
                    "passed": False,
                    "status": "rejected",
                    "score": 0.0,
                    "feedback": "Valid encrypted photo or PDF evidence is required.",
                    "verified_by": "photo_rule",
                    "unsafe": False,
                }
            try:
                img_bytes = load_and_decrypt_evidence(evidence_ref)
            except Exception:
                return {
                    "passed": False,
                    "status": "rejected",
                    "score": 0.0,
                    "feedback": "Evidence file could not be loaded or decrypted.",
                    "verified_by": "photo_rule",
                    "unsafe": False,
                }

            # PDF document proof -> route safely to parent review (cannot award points blindly)
            if img_bytes and img_bytes.startswith(b"%PDF") and len(img_bytes) > 64:
                return {
                    "passed": False,
                    "status": "inconclusive",
                    "score": 0.0,
                    "feedback": "PDF document uploaded and encrypted. Waiting for parent review.",
                    "verified_by": "pdf_document_rule",
                    "unsafe": False,
                }

            is_jpeg = bool(img_bytes and img_bytes.startswith(b"\xff\xd8"))
            is_png = bool(img_bytes and img_bytes.startswith(b"\x89PNG"))
            is_webp = bool(img_bytes and len(img_bytes) > 12 and img_bytes[:4] == b"RIFF" and img_bytes[8:12] == b"WEBP")

            # Real image header check (JPEG / PNG / WebP)
            if not img_bytes or len(img_bytes) <= 128 or not (is_jpeg or is_png or is_webp):
                return {
                    "passed": False,
                    "status": "rejected",
                    "score": 0.0,
                    "feedback": "Invalid or corrupt file evidence. Please upload a valid JPEG, PNG, WebP photo or PDF document.",
                    "verified_by": "photo_rule",
                    "unsafe": False,
                }

            b64 = base64.b64encode(img_bytes).decode("ascii")
            mime = "image/png" if is_png else ("image/webp" if is_webp else "image/jpeg")
            vision_prompt = (
                f"Task assigned to child: '{task.title}'. Description: '{task.description}'. "
                f"Child note: '{answer_text}'. Inspect the image and decide if it plausibly shows "
                "completed work/chore/reading/exercise (reject completely black/blank/irrelevant memes). "
                'Return strict JSON: {"passed": true|false, "score": 0.0-1.0, "feedback": "1 friendly sentence"}.'
            )
            ai_res = _call_openrouter_json(
                [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": vision_prompt},
                            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                        ],
                    }
                ],
                model_override="google/gemini-2.5-flash-lite",
            )
            if ai_res is not None:
                passed = bool(ai_res.get("passed", False))
                _, safe_fb, _ = filter_ai_output(str(ai_res.get("feedback", "AI checked your photo proof.")))
                return {
                    "passed": passed,
                    "status": "verified" if passed else "rejected",
                    "score": float(ai_res.get("score", 0.9 if passed else 0.2)),
                    "feedback": safe_fb[:240],
                    "verified_by": "ai_vision",
                    "unsafe": False,
                }

            return {
                "passed": False,
                "status": "inconclusive",
                "score": None,
                "feedback": "AI photo verification is unavailable right now. Sent to your parent for review.",
                "verified_by": "ai_unavailable",
                "unsafe": False,
            }
        except Exception:
            return {
                "passed": False,
                "status": "inconclusive",
                "score": None,
                "feedback": "Photo verification encountered an error. Sent to your parent for review.",
                "verified_by": "ai_error",
                "unsafe": False,
            }

    # 2. Quiz tasks with expected answer
    if task.verification_type == "auto" and question is not None:
        raw_ans = (answer_text or evidence_ref or "").strip()
        expected = question.correct_answer.strip()
        if _normalize_token(raw_ans) == _normalize_token(expected):
            return {
                "passed": True,
                "status": "verified",
                "score": 1.0,
                "feedback": f"Correct! '{raw_ans}' matches the answer.",
                "verified_by": "ai_quiz",
                "unsafe": False,
            }
        ai_quiz = _call_openrouter_json(
            [
                {
                    "role": "user",
                    "content": (
                        f"Question: '{question.prompt}'. Expected answer: '{expected}'. "
                        f"Child answered: '{raw_ans}'. Accept ONLY if mathematically or semantically equivalent "
                        "(e.g. 'twelve' for '12'). If wrong, explain the mistake gently and give a hint WITHOUT revealing the answer. "
                        'Return JSON: {"passed": true|false, "score": 0.0-1.0, "feedback": "1-2 supportive sentences"}.'
                    ),
                }
            ]
        )
        if ai_quiz is not None:
            passed = bool(ai_quiz.get("passed", False))
            raw_fb = str(ai_quiz.get("feedback", "Checked your quiz answer."))
            _, safe_fb, _ = filter_ai_output(raw_fb, forbidden_answer=None if passed else expected)
            return {
                "passed": passed,
                "status": "verified" if passed else "rejected",
                "score": float(ai_quiz.get("score", 1.0 if passed else 0.0)),
                "feedback": safe_fb[:240],
                "verified_by": "ai_quiz",
                "unsafe": False,
            }
        return {
            "passed": False,
            "status": "rejected",
            "score": 0.0,
            "feedback": _explain_wrong_quiz_attempt(question, raw_ans, expected),
            "verified_by": "rule_quiz",
            "unsafe": False,
        }

    # 3. Reading / Timer / Sensor / General approved tasks
    ans_clean = (answer_text or evidence_ref or "").strip()
    if evidence_type == "sensor" or task.verification_type == "sensor":
        nums = [int(n) for n in re.findall(r"\d+", ans_clean)]
        goal_nums = [int(n) for n in re.findall(r"\d+", f"{task.title} {task.description}")]
        target_steps = goal_nums[0] if goal_nums else 50
        recorded = nums[0] if nums else 0
        if recorded >= min(target_steps, 50) or (not _is_low_effort_text(ans_clean) and "step" in ans_clean.lower()):
            return {
                "passed": True,
                "status": "verified",
                "score": 1.0,
                "feedback": f"Awesome movement! Verified {recorded or 'active'} steps for '{task.title}'.",
                "verified_by": "ai_sensor",
                "unsafe": False,
            }
        return {
            "passed": False,
            "status": "rejected",
            "score": 0.2,
            "feedback": f"Record at least {min(target_steps, 50)} steps or explain your exercise for '{task.title}'.",
            "verified_by": "rule_sensor",
            "unsafe": False,
        }

    ai_task = _call_openrouter_json(
        [
            {
                "role": "user",
                "content": (
                    f"Evaluate if a child genuinely completed this task. "
                    f"Task: '{task.title}' (category={task.category}, desc='{task.description}'). "
                    f"Child's submitted response: '{ans_clean}'. "
                    "Reject empty gibberish or irrelevant evasion; accept reasonable kid-level summaries, reading logs, or valid completions. "
                    'Return JSON: {"passed": true|false, "score": 0.0-1.0, "feedback": "1 supportive sentence"}.'
                ),
            }
        ]
    )
    if ai_task is not None:
        passed = bool(ai_task.get("passed", True))
        _, safe_fb, _ = filter_ai_output(str(ai_task.get("feedback", "AI reviewed your work.")))
        return {
            "passed": passed,
            "status": "verified" if passed else "rejected",
            "score": float(ai_task.get("score", 0.95 if passed else 0.2)),
            "feedback": safe_fb[:240],
            "verified_by": "ai_eval",
            "unsafe": False,
        }

    if evidence_type == "timer" or not _is_low_effort_text(ans_clean):
        return {
            "passed": True,
            "status": "verified",
            "score": 0.9,
            "feedback": f"Verified completion of '{task.title}'.",
            "verified_by": "rule_eval",
            "unsafe": False,
        }
    return {
        "passed": False,
        "status": "rejected",
        "score": 0.2,
        "feedback": f"Write a short note (or attach a camera photo) showing how you finished '{task.title}'.",
        "verified_by": "rule_eval",
        "unsafe": False,
    }
