"""AI-powered automatic task & camera photo submission verifier with limited-key budget protection."""
import base64
import json
import re

import httpx

from app.core.config import get_settings
from app.models import QuizQuestion, Task
from app.services.safety import classify_text_safety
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


def _extract_json_verdict(raw: str) -> dict | None:
    cleaned = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    s, e = cleaned.find("{"), cleaned.rfind("}")
    if s != -1 and e > s:
        cleaned = cleaned[s : e + 1]
    parsed = json.loads(cleaned)
    if isinstance(parsed, dict) and "passed" in parsed:
        return parsed
    return None


def _to_gemini_parts(content) -> list[dict]:
    if isinstance(content, str):
        return [{"text": content}]
    parts: list[dict] = []
    for item in content or []:
        if item.get("type") == "text":
            parts.append({"text": str(item.get("text", ""))})
        elif item.get("type") == "image_url":
            url = str(item.get("image_url", {}).get("url", ""))
            if url.startswith("data:") and ";base64," in url:
                header, b64_data = url.split(";base64,", 1)
                mime = header.removeprefix("data:") or "image/jpeg"
                parts.append({"inline_data": {"mime_type": mime, "data": b64_data}})
    return parts


def _call_openrouter_json(messages: list[dict], model_override: str | None = None) -> dict | None:
    settings = get_settings()
    api_key = settings.llm_api_key.strip()
    if not api_key:
        return None

    if api_key.startswith("sk-or-"):
        models = [model_override] if model_override else [
            settings.llm_model if "/" in settings.llm_model else "openrouter/free",
            "google/gemini-2.5-flash-lite",
        ]
        for model_name in dict.fromkeys(m for m in models if m):
            try:
                resp = httpx.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": model_name,
                        "messages": messages,
                        "max_tokens": 220,
                        "temperature": 0.2,
                    },
                    timeout=12.0,
                )
                if resp.status_code != 200:
                    continue
                raw = resp.json()["choices"][0]["message"]["content"]
                parsed = _extract_json_verdict(raw)
                if parsed is not None:
                    return parsed
            except Exception:
                continue
        return None

    # Google Gemini REST fallback when LLM_API_KEY is a Gemini key
    gemini_contents = [
        {"role": "model" if m.get("role") == "assistant" else "user", "parts": _to_gemini_parts(m.get("content", ""))}
        for m in messages
    ]
    gemini_models = [settings.llm_model, settings.llm_fallback_model, "gemini-2.0-flash"]
    for model_name in dict.fromkeys(m for m in gemini_models if m and "/" not in m):
        try:
            resp = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent",
                params={"key": api_key},
                json={
                    "contents": gemini_contents,
                    "generationConfig": {"maxOutputTokens": 220, "temperature": 0.2},
                },
                timeout=12.0,
            )
            if resp.status_code != 200:
                continue
            candidates = resp.json().get("candidates", [])
            parts = candidates[0]["content"]["parts"] if candidates else []
            raw = parts[0].get("text", "") if parts else ""
            parsed = _extract_json_verdict(raw)
            if parsed is not None:
                return parsed
        except Exception:
            continue
    return None


def _is_low_effort_text(text: str) -> bool:
    clean = text.strip().lower()
    if len(clean) < 2:
        return True
    if clean in {"done", "ok", "yes", "finished", "asdf", "test", "na", "n/a"}:
        return True
    return False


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

    # 1. Photo / Camera evidence evaluation (never fail open)
    if task.verification_type == "photo" or evidence_type == "photo" or (evidence_ref and evidence_ref.endswith(".enc")):
        try:
            if not evidence_ref or not evidence_ref.endswith(".enc"):
                return {
                    "passed": False,
                    "status": "rejected",
                    "score": 0.0,
                    "feedback": "Valid encrypted photo evidence is required.",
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
                    "feedback": "Photo evidence could not be loaded or decrypted.",
                    "verified_by": "photo_rule",
                    "unsafe": False,
                }

            # Real image header check (JPEG FF D8 / PNG 89 50)
            if not img_bytes or len(img_bytes) <= 128 or not (
                img_bytes.startswith(b"\xff\xd8") or img_bytes.startswith(b"\x89PNG")
            ):
                return {
                    "passed": False,
                    "status": "rejected",
                    "score": 0.0,
                    "feedback": "Invalid or corrupt image evidence. Please upload a valid JPEG or PNG photo.",
                    "verified_by": "photo_rule",
                    "unsafe": False,
                }

            b64 = base64.b64encode(img_bytes).decode("ascii")
            mime = "image/png" if img_bytes.startswith(b"\x89PNG") else "image/jpeg"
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
                return {
                    "passed": passed,
                    "status": "verified" if passed else "rejected",
                    "score": float(ai_res.get("score", 0.9 if passed else 0.2)),
                    "feedback": str(ai_res.get("feedback", "AI checked your photo proof."))[:240],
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
                "score": 1.0,
                "feedback": f"Correct! '{raw_ans}' matches the answer.",
                "verified_by": "ai_quiz",
                "unsafe": False,
            }
        # Ask AI for semantic/equivalence check before rejecting
        ai_quiz = _call_openrouter_json(
            [
                {
                    "role": "user",
                    "content": (
                        f"Question: '{question.prompt}'. Expected answer: '{expected}'. "
                        f"Child answered: '{raw_ans}'. Accept if mathematically or semantically equivalent "
                        "(e.g. 'twelve' for '12', '8 days' for '8'). "
                        'Return JSON: {"passed": true|false, "score": 0.0-1.0, "feedback": "short kind feedback"}.'
                    ),
                }
            ]
        )
        if ai_quiz is not None:
            return {
                "passed": bool(ai_quiz.get("passed", False)),
                "score": float(ai_quiz.get("score", 1.0 if ai_quiz.get("passed") else 0.0)),
                "feedback": str(ai_quiz.get("feedback", "Checked your quiz answer."))[:240],
                "verified_by": "ai_quiz",
                "unsafe": False,
            }
        hint = question.hint or "Check the problem carefully and try once more."
        return {
            "passed": False,
            "score": 0.0,
            "feedback": f"Not quite right. Hint: {hint}",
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
                "score": 1.0,
                "feedback": f"Awesome movement! Verified {recorded or 'active'} steps for '{task.title}'.",
                "verified_by": "ai_sensor",
                "unsafe": False,
            }
        return {
            "passed": False,
            "score": 0.2,
            "feedback": f"Record at least {min(target_steps, 50)} steps or explain your exercise for '{task.title}'.",
            "verified_by": "rule_sensor",
            "unsafe": False,
        }

    # Use AI to verify general reading/reflection/task completion notes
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
        return {
            "passed": bool(ai_task.get("passed", True)),
            "score": float(ai_task.get("score", 0.95 if ai_task.get("passed") else 0.2)),
            "feedback": str(ai_task.get("feedback", "AI reviewed your work."))[:240],
            "verified_by": "ai_eval",
            "unsafe": False,
        }

    if evidence_type == "timer" or not _is_low_effort_text(ans_clean):
        return {
            "passed": True,
            "score": 0.9,
            "feedback": f"Verified completion of '{task.title}'.",
            "verified_by": "rule_eval",
            "unsafe": False,
        }
    return {
        "passed": False,
        "score": 0.2,
        "feedback": f"Write a short note (or attach a camera photo) showing how you finished '{task.title}'.",
        "verified_by": "rule_eval",
        "unsafe": False,
    }
