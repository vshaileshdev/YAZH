import asyncio
import json
import logging
import time
from collections import defaultdict
from typing import Any
from uuid import UUID

import httpx
import jwt

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class RealtimeCommandBus:
    """In-memory pub/sub for instant SSE delivery to connected child devices and parent portals.

    Note: Process-local only; run Uvicorn with a single worker (--workers 1) unless backed by Redis pub/sub.
    """

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)
        self._parent_subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)

    def subscribe(self, device_id: UUID) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._subscribers[str(device_id)].add(q)
        return q

    def unsubscribe(self, device_id: UUID, q: asyncio.Queue[dict[str, Any]]) -> None:
        key = str(device_id)
        if key in self._subscribers:
            self._subscribers[key].discard(q)

    def publish(self, device_id: UUID, event: dict[str, Any]) -> None:
        for q in list(self._subscribers.get(str(device_id), ())):
            q.put_nowait(event)

    def subscribe_parent(self, parent_id: UUID) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._parent_subscribers[str(parent_id)].add(q)
        return q

    def unsubscribe_parent(self, parent_id: UUID, q: asyncio.Queue[dict[str, Any]]) -> None:
        key = str(parent_id)
        if key in self._parent_subscribers:
            self._parent_subscribers[key].discard(q)

    def publish_parent(self, parent_id: UUID, event: dict[str, Any]) -> None:
        for q in list(self._parent_subscribers.get(str(parent_id), ())):
            q.put_nowait(event)


command_bus = RealtimeCommandBus()


def _fetch_fcm_access_token(creds: dict[str, Any]) -> str:
    """Exchange a Firebase Service Account JSON key for an OAuth2 access token."""
    now = int(time.time())
    assertion = jwt.encode(
        {
            "iss": creds["client_email"],
            "scope": "https://www.googleapis.com/auth/firebase.messaging",
            "aud": "https://oauth2.googleapis.com/token",
            "iat": now,
            "exp": now + 3600,
        },
        creds["private_key"],
        algorithm="RS256",
    )
    resp = httpx.post(
        "https://oauth2.googleapis.com/token",
        data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": assertion,
        },
        timeout=5.0,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


def dispatch_device_push(
    device_id: UUID,
    device_token: str,
    command_type: str,
    payload: dict[str, Any],
) -> str:
    """Push command immediately over SSE bus and via FCM HTTP v1 when configured."""
    event = {"command_type": command_type, "payload": payload}
    command_bus.publish(device_id, event)

    settings = get_settings()
    if not settings.fcm_credentials_json or not device_token:
        logger.info("Local/SSE push dispatched for device=%s command=%s", device_id, command_type)
        return "sse_local"

    try:
        creds = json.loads(settings.fcm_credentials_json)
        project_id = creds.get("project_id", "")
        if not project_id or "private_key" not in creds:
            return "sse_fallback"
        access_token = _fetch_fcm_access_token(creds)
        resp = httpx.post(
            f"https://fcm.googleapis.com/v1/projects/{project_id}/messages:send",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "message": {
                    "token": device_token,
                    "data": {
                        "command_type": command_type,
                        "payload": json.dumps(payload),
                    },
                    "android": {"priority": "high"},
                }
            },
            timeout=5.0,
        )
        if resp.status_code == 200:
            return "fcm_dispatched"
        logger.warning("FCM HTTP %s: %s", resp.status_code, resp.text)
    except Exception as exc:
        logger.warning("FCM dispatch skipped (%s), using SSE fallback", exc)
    return "sse_fallback"
