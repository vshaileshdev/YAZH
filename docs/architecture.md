# YAZH — System Architecture Documentation

Editable Mermaid source: [architecture.mmd](./architecture.mmd) · Static exports: [architecture.svg](./architecture.svg) · [architecture.png](./architecture.png)

## 1. End-to-End Architecture Diagram

```mermaid
flowchart TB
    subgraph Clients["1. Client Surfaces (0 Ad SDKs)"]
        Web["Creative 3D Web Portals<br/>/, /console, /parent, /child<br/>HTML5 / JS + Web Speech API"]
        ParentAPK["Android Parent App<br/>Kotlin + Jetpack Compose"]
        ChildAPK["Android Child Agent<br/>UsageStats + LockOverlay<br/>Room SyncQueue + DeviceAdmin"]
    end

    subgraph Edge["2. Edge TLS Blueprint (deploy/Caddyfile)"]
        Caddy["Caddy 2.10+ · TLS 1.3 · X25519MLKEM768 Hybrid PQC"]
    end

    subgraph Backend["3. FastAPI Monolith (--workers 1)"]
        API["REST & SSE Routers (/api/v1/*)<br/>auth · children · tasks · control · webhooks<br/>RealtimeCommandBus SSE (/devices/events)"]
        Core["Domain Services & Crypto Guards<br/>Argon2id + Bcrypt Upgrade · TOTP 2FA · HMAC Unlock Grants<br/>Fernet Media + IDOR Guard · safety.py · pqc.py"]
    end

    subgraph Data["4. Persistence & External AI / Voice"]
        DB[("SQLAlchemy + 3 Alembic Migrations<br/>SQLite (Local) / PostgreSQL (Prod)<br/>+ Fernet encrypted_media/")]
        AI["LLM Routing (llm_provider.py)<br/>Emergent Primary -> OpenRouter/Gemini<br/>-> Offline Deterministic Fallback"]
        Voice["Voice Assistant (voice.py & webhooks.py)<br/>ElevenLabs ConvAI + Flash v2.5 TTS<br/>6 HMAC Webhooks · Browser Speech Fallback"]
    end

    Web -->|REST + SSE| Caddy
    ParentAPK -->|REST| Caddy
    ChildAPK <-->|Heartbeat + SSE| Caddy
    Caddy --> API --> Core
    Core --> DB
    Core -.->|PII-Stripped| AI
    Core <-.->|Signed URL / Webhooks| Voice
```

![YAZH End-to-End System Architecture](./architecture.png)

---

## 2. Five-Stage Earn-to-Unlock Request Flow

1. **Plan & Parent Approval:** Parent creates manual quests or generates an AI daily plan (`POST /api/v1/children/{id}/ai-plan/generate`). Every drafted task enters `proposed` state and earns zero credits until approved (`POST /ai-plan/approve-all`).
2. **Child Completion & Mood Check-In:** Child completes adaptive quizzes (`Level 1–3`), uploads optional chore photos encrypted at rest with Fernet (`POST /tasks/{id}/evidence`), logs daily mood check-ins (`+5` bonus points/day via `POST /moods`), or chats with the anti-spoiler AI Buddy coach (`/ask`, `/voice/turn`).
3. **Fail-Closed Verification & PointLedger:** Quizzes grade deterministically (`QuizAttempt` persistence updates difficulty); chore photos pass through `ai_verifier.py`, which routes `inconclusive` or upstream errors strictly to pending parent review rather than auto-approving.
4. **Cryptographic Screen Unlock Grant:** Redeeming earned points (`POST /unlock-requests`) validates bedtime windows, school-hour rules, daily minute caps, and monotonic device clocks (`RewardRule`, `PolicyEngine`) before issuing an **HMAC-SHA256 signed `UnlockGrant`**.
5. **Instant Supervision, Override & Weekly Insights:** Parents retain real-time `Remote Lock Now` and `+15m Bonus` push overrides (`RealtimeCommandBus` SSE), receive tamper/safety alerts, and inspect 7-day learning analytics (`/reports/weekly`).

---

## 3. Core Implemented Components

| Layer | Repository Files | Responsibility |
|---|---|---|
| **Web UI Portals** | `backend/app/static/{website.html, index.html, parent.html, child.html}` | Landing page + `9:16` reel, dual-pane `/console`, standalone `/parent` and `/child` studios, Browser Web Speech fallback, ElevenLabs MP3 playback hook |
| **Android Modules** | `android-apps/{shared, parent-app, child-app}` | Native Kotlin parent management app, child UsageStats lock overlay, Room offline `SyncQueue`, WorkManager sync, Device Admin receiver |
| **API Routers** | `backend/app/api/v1/{auth.py, children.py, tasks.py, control.py, webhooks.py}` | JWT + rotating refresh auth, TOTP 2FA, co-parent RBAC, child pairing & consents, tasks & evidence IDOR check, locks & SSE stream, ElevenLabs HMAC webhooks |
| **AI Routing & Safety** | `backend/app/services/{llm_provider.py, ai_planner.py, ai_verifier.py, coach.py, safety.py}` | Emergent primary gateway (`gemini-2.5-flash`) with OpenRouter/Gemini fallback and offline templates; PII stripping (`sanitize_child_context`) & spoiler/URL filter (`filter_ai_output`) |
| **Voice Integration** | `backend/app/services/voice.py`, `auth.py (/voice-status)`, `webhooks.py` | ConvAI `get_signed_url`, Flash v2.5 TTS (`eleven_flash_v2_5`), single-owner `conversation_id` bind (`409` guard), post-call safety screening (`ttl-7d://voice/{session.id}`), Browser Speech fallback |
| **Security & PQC** | `backend/app/core/{security.py, pqc.py, mfa.py}`, `deploy/Caddyfile` | OWASP `Argon2id` hashing + transparent legacy `$2b$` `bcrypt` upgrade on login; `X25519MLKEM768` TLS 1.3 edge config; anti-spoofing `/api/v1/auth/pqc-status`; Fernet media encryption; `HMAC-SHA256` grants |
| **Database & Schema** | `backend/app/models/*`, `backend/alembic/versions/*` | SQLAlchemy models across `identity`, `tasks`, `control`, `safety` with 3 Alembic migrations (`initial_schema`, `add_mfa_and_pg_rls`, `add_mood_checkins`) |

> **Role Scope Note:** Only **Parent** (`parent` + co-parent RBAC) and **Child** (`child`) accounts exist in `identity.py` and the API routers; a dedicated Teacher portal/role is not implemented in this codebase.
