"""Unified LLM provider abstraction: Emergent primary gateway with OpenRouter/Gemini fallback."""
import json
import logging
import time
from collections import deque
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_CALL_TIMESTAMPS: deque[float] = deque()
_CACHE: dict[str, tuple[float, str]] = {}
_COOLDOWN_UNTIL: float = 0.0
_EMERGENT_VERIFIED: bool | None = None
_EMERGENT_STATUS_NOTE: str = ""
_CACHE_TTL_SECS = 300.0
_COOLDOWN_SECS = 120.0


def reset_provider_state() -> None:
    """Clear in-memory rate-limit/cache state (used in tests)."""
    global _COOLDOWN_UNTIL, _EMERGENT_VERIFIED, _EMERGENT_STATUS_NOTE
    _CALL_TIMESTAMPS.clear()
    _CACHE.clear()
    _COOLDOWN_UNTIL = 0.0
    _EMERGENT_VERIFIED = None
    _EMERGENT_STATUS_NOTE = ""


def _allow_live_call(max_per_min: int) -> bool:
    now = time.monotonic()
    if now < _COOLDOWN_UNTIL:
        return False
    while _CALL_TIMESTAMPS and (now - _CALL_TIMESTAMPS[0]) > 60.0:
        _CALL_TIMESTAMPS.popleft()
    return len(_CALL_TIMESTAMPS) < max(1, max_per_min)


def get_ai_provider_status() -> dict[str, Any]:
    """Return active AI provider status without ever exposing secrets."""
    settings = get_settings()
    emergent_key = settings.resolved_emergent_key
    emergent_ready = bool(emergent_key)
    gemini_key = settings.resolved_gemini_key
    fallback_key = settings.llm_api_key.strip()
    fallback_ready = bool(gemini_key or (fallback_key and not fallback_key.startswith("sk-emergent-")))
    fallback_name = (
        "gemini"
        if gemini_key
        else ("openrouter" if fallback_key.startswith("sk-or-") else "none")
    )
    if emergent_ready and _EMERGENT_VERIFIED is True:
        active_mode = "emergent_live"
    elif emergent_ready and _EMERGENT_VERIFIED is False:
        fb = f"{fallback_name}_fallback" if fallback_ready else "deterministic_offline"
        active_mode = f"{fb} (emergent_{_EMERGENT_STATUS_NOTE or 'unavailable'})"
    elif emergent_ready:
        active_mode = "emergent_configured_unverified"
    elif fallback_ready:
        active_mode = f"{fallback_name}_fallback"
    else:
        active_mode = "deterministic_offline"

    return {
        "primary_provider": "emergent",
        "emergent_configured": emergent_ready,
        "emergent_verified": _EMERGENT_VERIFIED,
        "emergent_status_note": _EMERGENT_STATUS_NOTE or (
            "key_prefix_not_sk_emergent" if (emergent_ready and not emergent_key.startswith("sk-emergent-")) else "ok_or_untested"
        ),
        "emergent_endpoint": settings.emergent_base_url.rstrip("/") + "/chat/completions",
        "emergent_model": settings.emergent_model,
        "fallback_provider": fallback_name,
        "fallback_configured": fallback_ready,
        "active_mode": active_mode,
        "rate_limit_per_min": settings.llm_max_calls_per_min,
    }


def _to_gemini_parts(content: Any) -> list[dict[str, Any]]:
    if isinstance(content, str):
        return [{"text": content}]
    parts: list[dict[str, Any]] = []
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


def _post_with_retries(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, str] | None = None,
    json_body: dict[str, Any],
    timeout: float,
    max_retries: int = 2,
    post_fn=None,
) -> httpx.Response | None:
    """Execute HTTP POST with bounded retries on transient 5xx/network errors and 429 cooldown."""
    global _COOLDOWN_UNTIL
    sender = post_fn or httpx.post
    for attempt in range(max_retries + 1):
        try:
            resp = sender(
                url,
                headers=headers or {},
                params=params or {},
                json=json_body,
                timeout=timeout,
            )
            if resp.status_code == 429:
                _COOLDOWN_UNTIL = time.monotonic() + _COOLDOWN_SECS
                logger.warning("LLM provider rate limited (429); entering %ss cooldown", _COOLDOWN_SECS)
                return None
            if resp.status_code == 200:
                return resp
            if resp.status_code >= 500 and attempt < max_retries:
                time.sleep(0.15 * (attempt + 1))
                continue
            return None
        except (httpx.TimeoutException, httpx.RequestError):
            if attempt < max_retries:
                time.sleep(0.15 * (attempt + 1))
                continue
            return None
        except Exception:
            return None
    return None


def call_llm_chat(
    messages: list[dict[str, Any]],
    *,
    max_tokens: int = 450,
    temperature: float = 0.4,
    cache_key: str | None = None,
    model_override: str | None = None,
    use_cache: bool = True,
    post_fn=None,
) -> str | None:
    """Call Emergent gateway first, then controlled OpenRouter/Gemini fallback with rate limits & retries."""
    settings = get_settings()
    if use_cache and cache_key:
        cached = _CACHE.get(cache_key)
        if cached and (time.monotonic() - cached[0]) < _CACHE_TTL_SECS:
            return cached[1]

    if not _allow_live_call(settings.llm_max_calls_per_min):
        return None

    timeout = max(3.0, float(settings.emergent_timeout_secs or 12.0))

    # 1. Primary: Emergent Universal LLM Gateway (OpenAI-compatible chat/completions)
    emergent_key = settings.resolved_emergent_key
    fallback_key = settings.llm_api_key.strip()
    if emergent_key or (fallback_key and not fallback_key.startswith("sk-emergent-")):
        _CALL_TIMESTAMPS.append(time.monotonic())
    global _EMERGENT_VERIFIED, _EMERGENT_STATUS_NOTE
    if emergent_key:
        base = settings.emergent_base_url.rstrip("/")
        endpoint = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
        model_name = model_override or settings.emergent_model or "gemini-2.5-flash"
        resp = _post_with_retries(
            endpoint,
            headers={"Authorization": f"Bearer {emergent_key}", "Content-Type": "application/json"},
            json_body={
                "model": model_name,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": temperature,
            },
            timeout=timeout,
            post_fn=post_fn,
        )
        if resp is not None:
            try:
                text = (resp.json().get("choices") or [{}])[0].get("message", {}).get("content", "").strip()
                if text:
                    _EMERGENT_VERIFIED = True
                    _EMERGENT_STATUS_NOTE = "verified_200"
                    if use_cache and cache_key:
                        _CACHE[cache_key] = (time.monotonic(), text)
                    return text
            except Exception:
                pass
        _EMERGENT_VERIFIED = False
        _EMERGENT_STATUS_NOTE = "request_rejected_or_unreachable"

    # 2. Controlled Fallback: Google Gemini (GEMINI_API_KEY / LLM_API_KEY) or OpenRouter
    gemini_key = settings.resolved_gemini_key
    if fallback_key.startswith("sk-or-"):
        models = [model_override] if model_override else [
            settings.llm_model if ("/" in settings.llm_model or settings.llm_model == "openrouter/free") else "openrouter/free",
            settings.llm_fallback_model if "/" in settings.llm_fallback_model else "google/gemini-2.5-flash-lite",
        ]
        for model_name in dict.fromkeys(m for m in models if m):
            resp = _post_with_retries(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {fallback_key}",
                    "HTTP-Referer": "https://yazh.family",
                    "X-Title": "YAZH Family Coach",
                },
                json_body={
                    "model": model_name,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                },
                timeout=timeout,
                max_retries=1,
                post_fn=post_fn,
            )
            if resp is not None:
                try:
                    text = (resp.json().get("choices") or [{}])[0].get("message", {}).get("content", "").strip()
                    if text:
                        if use_cache and cache_key:
                            _CACHE[cache_key] = (time.monotonic(), text)
                        return text
                except Exception:
                    continue

    if not gemini_key:
        return None

    # Google Gemini REST fallback / Study Doubt provider
    system_msgs = [str(m.get("content", "")) for m in messages if m.get("role") == "system"]
    contents = [
        {
            "role": "model" if m.get("role") == "assistant" else "user",
            "parts": _to_gemini_parts(m.get("content", "")),
        }
        for m in messages
        if m.get("role") != "system"
    ]
    payload: dict[str, Any] = {
        "contents": contents,
        "generationConfig": {"maxOutputTokens": max_tokens, "temperature": temperature},
    }
    if system_msgs:
        payload["system_instruction"] = {"parts": [{"text": "\n".join(system_msgs)}]}

    for model_name in dict.fromkeys(m for m in [settings.llm_model, settings.llm_fallback_model, "gemini-2.5-flash", "gemini-2.0-flash"] if m and "/" not in m):
        resp = _post_with_retries(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent",
            params={"key": gemini_key},
            json_body=payload,
            timeout=timeout,
            max_retries=1,
            post_fn=post_fn,
        )
        if resp is not None:
            try:
                candidates = resp.json().get("candidates", [])
                parts = candidates[0]["content"]["parts"] if candidates else []
                text = parts[0].get("text", "").strip() if parts else ""
                if text:
                    if use_cache and cache_key:
                        _CACHE[cache_key] = (time.monotonic(), text)
                    return text
            except Exception:
                continue
    return None


def parse_json_payload(raw: str, expect_type: type = dict) -> Any | None:
    """Safely extract and parse JSON object or array from an LLM response."""
    if not raw:
        return None
    cleaned = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    start_ch, end_ch = ("[", "]") if expect_type is list else ("{", "}")
    s, e = cleaned.find(start_ch), cleaned.rfind(end_ch)
    if s != -1 and e > s:
        cleaned = cleaned[s : e + 1]
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, expect_type) else None
    except Exception:
        return None
