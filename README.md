# YAZH — Earn-to-Unlock

**AI-Assisted Digital Wellbeing & Task-Gated Device-Access Platform for Children (Ages 6–14)**  
*Education & Family Digital Wellbeing Domain · VYUH 11.0 Hack for Good*

YAZH replaces rigid screen-time conflicts with an **earn-to-unlock** learning loop: parents configure limits and approve daily educational, reading, or chore missions, children complete verified tasks and mood check-ins to earn points, and earned points convert into cryptographically signed (`HMAC-SHA256`), temporary screen-time grants—while parents retain instant remote override control.

---

## Live Links & Judge Prototype Access

| Resource | Link / Command | Notes |
|---|---|---|
| **Live Public Web Demo** | **https://yazh-web-api.onrender.com** | Hosted on Render Cloud (Free Web + Free PostgreSQL via `render.yaml`) |
| **Live Health Check** | https://yazh-web-api.onrender.com/health | Returns `{"status":"ok","environment":"production"}` |
| **Landing Page & `9:16` Reel** | https://yazh-web-api.onrender.com/ | Creative 3D UI, orbiting feature widgets, chapter-synced product reel (`yazh_promo_9x16.mp4`) |
| **Combined Workbench** | https://yazh-web-api.onrender.com/console | Side-by-side Parent Console + Child Device Simulator (`Live SSE`) |
| **Parent Portal** | https://yazh-web-api.onrender.com/parent | Remote locks, AI task approvals, policies, alerts, weekly reports & TOTP 2FA |
| **Child App** | https://yazh-web-api.onrender.com/child | Missions, mood check-ins (+5 pts), AI Buddy voice/chat coach & leaderboard |
| **OpenAPI / Swagger UI** | https://yazh-web-api.onrender.com/docs | Interactive REST API explorer |
| **GitHub Repository** | https://github.com/vshaileshdev/YAZH | Synchronized codebase with visible architecture diagram (`docs/architecture.md`) |
| **Demo Walkthrough Video** | `DEMO_VIDEO/YAZH_HACKATHON_DEMO.mp4` *(local package)* | Genuine Edge browser E2E walkthrough (`1280×720`, `28.44s`, `0` console errors) |
| **Prebuilt Parent APK** | https://yazh-web-api.onrender.com/downloads/parent-app.apk | Signed release APK `v0.3.0` (`application/vnd.android.package-archive`) |
| **Prebuilt Child APK** | https://yazh-web-api.onrender.com/downloads/child-app.apk | Signed release APK `v0.3.0` (`application/vnd.android.package-archive`, CameraX QR scanner + ElevenLabs playback) |

### Judge Test Credentials & Implemented Roles

| Role | Field / Credentials | Notes |
|---|---|---|
| **Parent Account (Live Render & Preview)** | `judge.parent@example.com` / `JudgeDemo#2026!` | Seeded on Render PostgreSQL (`Display Name: Judge Demo Parent`, child: `Meera`) |
| **Parent Account (Fresh Sandbox Defaults)** | `anita@example.com` / `Password123!` (`Anita`) | Pre-filled starter form values when initializing a blank DB |
| **Child Profile** | `Meera` -> **`Generate Pairing Code`** -> `/child` | Generates 6-character code on `/parent` or left pane of `/console` |
| **Teacher Account** | **Not applicable** | No educator/teacher role or portal is implemented in the current YAZH codebase |

> **First-time flow on https://yazh-web-api.onrender.com/console or `/parent`:** Click **Sign In** with `judge.parent@example.com` / `JudgeDemo#2026!` (or **Create Parent Account** on a fresh DB) → select or add `Meera` → click **Generate Pairing Code** → paste the 6-character code into `/child` (or right pane of `/console`) → click **Pair Child App**. *(Note: Render Free tier may sleep after inactivity and take ~30–50s on first cold request.)*

---

## Domain & Problem Context

Rigid all-or-nothing app blockers trigger daily negotiation instead of helping children build lasting digital self-regulation:

- **High Recreational Screen Exposure:** Daily entertainment screen use reaches **8.3 hrs/day** among teens (`5.0 hrs` tweens, `3.5 hrs` ages 5–8, `2.1 hrs` ages 2–4) compared to the **1.0 hr/day** WHO early-years cap *(WHO 2019; Common Sense Media 2021–2025)*.
- **Rule Fatigue:** **86%** of families set screen rules, yet only **19%** sustain them; **42%** of parents of children under 12 (**47%** for ages 8–12) want better screen-management tools *(Pew Research, Jul 2020 & Oct 2025, n=3,054)*.
- **Learning vs. Entertainment Gap:** **ASER 2024** reports nearly **90%** of rural Indian teens (14–16y) access smartphones, with **76%** using social media vs. **57%** for education.
- **Behavioral Foundation & Social Impact:** Designed around **AAP 5 Cs** & *Kroshus et al. (2024)* guided autonomy principles and aligned with **UN SDG 3 (Good Health & Wellbeing)** and **UN SDG 4 (Quality Education)**.

### How YAZH Compares Fairly Against Passive Screen-Time Tools

| Capability | Google Family Link | Apple Screen Time | Qustodio | YAZH |
|---|---|---|---|---|
| Daily Time Caps & Bedtime Locks | ✓ | ✓ | ✓ | **✓** |
| School / Focus Hour Schedules | ✓ | ✓ | ✓ | **✓** |
| Task-Gated Screen Unlock | ✕ | ✕ | ✕ | **✓** |
| Parent-Approved AI Study Plans & Adaptive Quizzes | ✕ | ✕ | ✕ | **✓** |
| Fail-Closed Photo Chore Verification | ✕ | ✕ | ✕ | **✓** |
| Daily Mood Check-In (+5pt) & Anti-Spoiler Coach | ✕ | ✕ | ✕ | **✓** |
| Cross-Platform Web + Android & Zero Ad SDKs | ~ *(partial ads/ecosystem)* | ~ *(Apple only)* | ~ *(tiered plans)* | **✓** |

*(`✓` = Supported · `✕` = Not Supported · `~` = Partial / OS- or plan-dependent based on official product documentation as of Dec 2026.)*

---

## What YAZH Does (Core Capabilities)

1. **Argon2id Authentication, PQC Readiness, RBAC & 2FA:** OWASP memory-hard **`Argon2id`** password hashing (`core/security.py`) with automatic transparent upgrade of legacy `$2b$` `bcrypt` accounts on login, JWT access tokens + rotating refresh tokens, optional TOTP 2FA (`/api/v1/auth/mfa/setup`, `/verify`), co-parent permissions (`view` vs. `manage`), anti-spoofing `/api/v1/auth/pqc-status` (`core/pqc.py`), and `X25519MLKEM768` hybrid post-quantum TLS 1.3 edge configuration in `deploy/Caddyfile`.
2. **6-Character Child Pairing & Consents:** Generates clean 6-character device codes (`/children/{id}/pairing-code`, `/auth/pair-device`) and tracks explicit parental privacy consents (`/children/{id}/consents`).
3. **Emergent AI Gateway, Fallback Routing & Adaptive Tasks:** `services/llm_provider.py` routes AI daily plan drafting (`/ai-plan/generate`), adaptive tutoring, and answer checks through the **Emergent AI gateway (`gemini-2.5-flash`)** with live **OpenRouter / Gemini fallback** and deterministic offline templates. `services/safety.py` strips child PII and blocks quiz spoilers/URLs. Drafted tasks remain strictly in `proposed` status until parent approval (`/ai-plan/approve-all` or `PATCH /tasks/{id}`). Quiz difficulty adapts across levels `1–3` from `QuizAttempt` history.
4. **Fail-Closed Verification & Encrypted Photo Proofs:** Task submissions (`/tasks/{id}/submit`) verify answers deterministically or via optional multimodal LLM (`ai_verifier.py`). Uploaded chore photos (`encrypted_media/`) use **Fernet symmetric encryption** at rest, gated by `_validate_task_evidence_key` (IDOR & path traversal prevention). Inconclusive/failed AI checks route strictly to parent manual review rather than auto-approving.
5. **ElevenLabs ConvAI + Flash v2.5 TTS & Browser Speech Fallback:** `voice.py` & `webhooks.py` broker ElevenLabs ConvAI `get_signed_url`, fail-closed HMAC webhooks (`X-Webhook-Secret`), and ElevenLabs Flash TTS (`eleven_flash_v2_5` via `synthesize_elevenlabs_tts`), plus `GET /api/v1/auth/voice-status` and graceful client playback fallback to Browser Web Speech API (`SpeechRecognition` / `speechSynthesis`) when `ELEVENLABS_API_KEY` is unset.
6. **Earn-to-Unlock, Tamper-Resistant Grants & Real-Time Control:** `PointLedger` rewards convert into **HMAC-SHA256 signed unlock grants** (`/unlock-requests`) bounded by bedtime windows, school-hour rules, daily minute caps, and monotonic elapsed-clock tamper checks (`/devices/heartbeat`). Includes daily 6-emotion mood check-ins (+5 bonus pts/day), 7-day interactive streak calendar, sibling podium, safety alerts, weekly reports (`/reports/weekly`), SSE push commands (`/devices/events`), JSON export (`/export`), and retention cleanup.

*(Clarification on `APEC` & `Emergent` terminology: automated repository inspection confirms **no literal `APEC` acronym exists** in codebase files; the implemented AI, PQC/authentication security (`Argon2id`, `/auth/pqc-status`, `Caddyfile X25519MLKEM768`), voice, and Android APK modules are all documented accurately below.)*

---

## End-to-End System Architecture

Detailed breakdown & editable diagrams: **[`docs/architecture.md`](docs/architecture.md)** · **[`docs/architecture.mmd`](docs/architecture.mmd)**

![YAZH End-to-End System Architecture](docs/architecture.png)

### A. Live Component & Module Architecture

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

### B. Five-Stage End-to-End Earn-to-Unlock Request Lifecycle

```mermaid
sequenceDiagram
    actor P as Parent (/parent or :parent-app)
    actor C as Child (/child or :child-app)
    participant S as FastAPI Backend + Policy Engine
    participant AI as AI Planner / Verifier (Emergent -> OpenRouter -> Offline)

    P->>S: 1. Generate AI daily plan or assign task (POST /ai-plan/generate)
    S->>AI: Request adaptive missions (Level 1-3, PII stripped)
    AI-->>S: Draft tasks stored as status = "proposed"
    P->>S: Approve tasks (POST /ai-plan/approve-all)
    S-->>C: Tasks visible in Child missions & offline bundle

    C->>S: 2. Daily mood check-in (+5 pts) & complete quiz/chore photo
    S->>S: Fernet-encrypt uploaded photo proof -> encrypted_media/
    C->>S: Submit completion (POST /tasks/{id}/submit)
    S->>AI: Verify answer/photo (fail-closed)
    alt 3. Verified
        S-->>C: Award points -> update PointLedger & streak
    else Inconclusive / Error
        S-->>P: Route submission to pending parent review queue
    end

    C->>S: 4. Request screen minutes (POST /unlock-requests)
    S->>S: Check bedtime, school hours, daily max & point balance
    S-->>C: Return HMAC-SHA256 signed UnlockGrant + push via SSE

    P->>S: 5. Instant Override (POST /remote-lock or /bonus-unlock)
    S-->>C: Push immediate command via RealtimeCommandBus SSE / FCM
```

### C. ElevenLabs Bidirectional Voice & Safety Architecture

ElevenLabs powers YAZH's **AI Buddy Voice Assistant** design with a **server-trusted tool execution boundary**—the child client can speak naturally, while only authenticated backend webhooks can inspect approved tasks, award quiz points, or issue screen unlock grants:

```mermaid
sequenceDiagram
    actor C as Child App (/child or Android)
    participant B as FastAPI Backend (voice.py & webhooks.py)
    participant EL as ElevenLabs ConvAI / TTS API

    C->>B: 1. Start session or voice turn (/voice/session or /voice/turn)
    alt ELEVENLABS_API_KEY (+ AGENT_ID) configured
        B->>EL: GET /v1/convai/conversation/get_signed_url & TTS eleven_flash_v2_5
        EL-->>B: Ephemeral signed_url / audio_base64 MP3
    else Credentials omitted locally
        B-->>C: Fallback mode = "local_browser_speech" (Web Speech API / Android TTS)
    end
    opt External conversation_id issued by client
        C->>B: Bind ID (POST /voice/session/{sid}/bind, 409 conflict guard)
    end

    C->>EL: 2. Real-time voice / TTS audio request
    EL-->>C: Synthesized MP3 reply or ConvAI audio stream
    EL->>B: 3. Tool call (POST /api/v1/webhooks/elevenlabs/tool + X-Webhook-Secret)
    Note over B: Constant-time HMAC verification (fails closed: 503/401)<br/>Tools: get_daily_tasks · start_task · submit_answer · request_hint · check_reward_balance · request_screen_unlock
    B-->>EL: Deterministic points / hint / HMAC-signed grant response

    EL->>B: 4. Call finished (POST /api/v1/webhooks/elevenlabs/post-call + X-Webhook-Secret)
    Note over B: screen_transcript_safety() checks distress & bypass phrases<br/>Minimizes ref to ttl-7d://voice/{session.id} -> flags SafetyEvent if risk detected
```

- **Zero Direct Client Privilege:** Child browsers/APKs never modify points directly from voice; callbacks enforce `_verify_webhook_secret` (`X-Webhook-Secret`) and Policy Engine rules (`issue_unlock_grant`).
- **Child Safety Screening (`screen_transcript_safety`):** Flags distress or lock-bypass phrases as high-severity `SafetyEvent` alerts for parent review.
- **Media Narration Asset:** ElevenLabs TTS and Sound Generation also generated the pre-rendered voice-over narration, synth BGM, and SFX inside `yazh_promo_9x16.mp4`. *(Note honestly: Browser Web Speech fallback is used locally when `ELEVENLABS_API_KEY` is unconfigured and is never misrepresented as live ElevenLabs audio.)*

### D. Repository Directory Structure

```text
YAZH/
├── android-apps/                  # Kotlin + Jetpack Compose multi-module Android project
│   ├── shared/                    # Shared models, API client & cryptographic helpers
│   ├── parent-app/                # Parent mobile app (+ prebuilt release APKs)
│   └── child-app/                 # Child enforcement agent (+ UsageStats, Room, DeviceAdmin)
├── backend/
│   ├── alembic/                   # Database migrations (3 revisions -> 704b150a6bd4)
│   ├── app/
│   │   ├── api/v1/                # auth, children, tasks, control, webhooks endpoints
│   │   ├── core/                  # config, mfa (TOTP), pqc (post-quantum posture), security (Argon2id/JWT/HMAC)
│   │   ├── db/                    # SQLAlchemy base & session setup
│   │   ├── models/                # identity, tasks, control, safety ORM models
│   │   ├── schemas/               # Pydantic request/response schemas
│   │   ├── services/              # llm_provider, ai_planner, ai_verifier, coach, policy, reports, safety, voice, storage
│   │   └── static/                # Creative 3D Web UI (/, /console, /parent, /child) + 9:16 reel
│   └── tests/                     # 16 automated pytest tests (API, Phase 1 AI+PQC, Phase 2B, Security P0)
├── deploy/                        # Caddyfile (X25519MLKEM768), docker-compose.prod.yml, ADB setup script
├── docs/                          # System architecture Markdown, Mermaid (.mmd) & rendered SVG/PNG
├── doc/                           # Supplementary technical docs & PQC_LOGIN_ARCHITECTURE.md
├── render.yaml                    # Render free-tier Blueprint (FastAPI Web + PostgreSQL + /health)
└── README.md
```

---

## How to Use the System (Step-by-Step Guide)

### 1. Combined Quick Demo (`/console`)
1. Open **https://yazh-web-api.onrender.com/console** (or `/console` on local dev).
2. On the **Parent Console** (left card), click **Sign In** with `judge.parent@example.com` / `JudgeDemo#2026!` (or click **Create Parent Account** on a blank DB with `anita@example.com` / `Password123!`).
3. Select or add a child profile (e.g., `Meera`) and click **Generate Pairing Code** under **Remote Control**.
4. On the **Child Bento Experience** (right card), paste the 6-character code and click **Pair Child Device**.
5. Approve or assign tasks (`Tasks & AI Plan` → **Generate AI Daily Plan** → **Approve All Proposed**).
6. On the Child side: log a daily mood (+5 pts), ask **AI Buddy Coach**, submit a quiz answer or photo proof, redeem earned minutes (`Use 10m`), and test **Lock Phone Now** / **Grant +15m Bonus** in real time.

### 2. Separate Portals & Interactive Website (`/`, `/parent`, `/child`)
- **Landing Website (`/`):** Creative 3D fluffy penguin mascot hero, floating spatial capability chips (`Mood Check-In +5`, `Privacy Guard`, `Goal Gauge`, `Voice Buddy`), chapter-synced `9:16` promo reel, goal simulator slider, and 3D flip feature cards.
- **Parent Portal (`/parent`):** Manage child profiles, bedtime/school windows, app allow/block lists, encrypted photo approvals, weekly progress analytics, co-parent sharing, JSON data export, and TOTP 2FA.
- **Child App (`/child`):** Responsive explorer studio for missions, streak circles, daily mood check-ins, bidirectional Voice Buddy / Web Speech fallback, and family podium ranking.

---

## AI Tools, Environment Variables & Integration Status

### 1. AI Integrations & Actual Verified Status
| Module | Role in YAZH | Configured Behavior & Observed Reality |
|---|---|---|
| `llm_provider.py` + `safety.py` | Primary Emergent gateway (`gemini-2.5-flash`), OpenRouter/Gemini failover, offline templates, PII/spoiler filter | **Implemented:** Live check on `backend/.env` confirms `EMERGENT_API_KEY` (`sk_be6...`) is rejected by `integrations.emergentagent.com`, triggering seamless failover to live **OpenRouter** (`LLM_OUT: 'Sure thing.'` verified) |
| `ai_planner.py` & `ai_verifier.py` | Daily learning plans (Levels `1–3`), adaptive quizzes, multimodal fail-closed chore photo verification | Verified via unit & integration tests; uncertain checks queue for parents |
| `coach.py` + `voice.py` + `webhooks.py` | Anti-spoiler study coach, ElevenLabs ConvAI signed URLs, Flash v2.5 TTS, 6 fail-closed webhooks | **Implemented:** Mocked TTS, webhook `503`/`401` guards & Browser Web Speech fallback verified passing; live ElevenLabs audio requires `ELEVENLABS_API_KEY` |
| `core/security.py` & `core/pqc.py` | OWASP Argon2id password hashing + legacy bcrypt rehash; `/api/v1/auth/pqc-status` + `deploy/Caddyfile` `X25519MLKEM768` | **Implemented & Locally Verified:** Argon2id & anti-spoofing tested in pytest; production PQ handshake configured in Caddy blueprint |

### 2. Environment Variables (`.env.example`)
Key environment settings in `backend/.env.example`:
- `DATABASE_URL` (SQLite locally or PostgreSQL in production), `JWT_SECRET_KEY`, `UNLOCK_GRANT_HMAC_SECRET`, `MEDIA_FERNET_KEY`
- `EMERGENT_API_KEY` / `EMERGENT_BASE_URL` / `EMERGENT_MODEL`, `LLM_API_KEY` / `LLM_MODEL` / `LLM_MAX_CALLS_PER_MIN`
- `ELEVENLABS_API_KEY`, `ELEVENLABS_AGENT_ID`, `ELEVENLABS_WEBHOOK_SECRET`, `ELEVENLABS_TTS_MODEL=eleven_flash_v2_5`, `ELEVENLABS_VOICE_ID`
- `FCM_CREDENTIALS_JSON`, `CORS_ORIGINS`, `TRUST_PROXY_HEADERS`

### 3. AI Tools Used During Development
- **Google Antigravity (AI Coding Assistant):** Security remediation (`P0` evidence IDOR, fail-closed webhook/photo verification), Phase 1/2 Emergent + Argon2id/PQC upgrades, ElevenLabs TTS status hooks, Playwright E2E validation, and documentation/architecture refinement.
- **HyperFrames + ElevenLabs + FFmpeg:** Authored, narrated, scored, and compressed the `yazh_promo_9x16.mp4` product reel (from senior release).

---

## Local Development & Cloud Deployment

### Prerequisites
- Python `3.10+` (verified on Python `3.13.15` and `3.10.10`)
- *(Optional)* JDK 17/21 + Android SDK if recompiling `android-apps/` APKs (prebuilt APKs already included)

### Local Development (Run Backend & Portals Locally)

```powershell
cd backend
copy .env.example .env
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Open `http://127.0.0.1:8000/` in your browser.

> **Important:** Keep `--workers 1` while `RealtimeCommandBus` runs process-local in-memory SSE pub/sub.  
> *(Windows note: If Smart App Control blocks DLLs on a secondary drive, create `.venv` under `C:\Users\<User>\...` and invoke that interpreter from `backend/`.)*

### Production Deployment (Live on Render Cloud)
- **Live Service:** **https://yazh-web-api.onrender.com** (`yazh-web-api` Free Web Service + `yazh-postgres` Free PostgreSQL via [`render.yaml`](render.yaml)).
- **Startup Command:** `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1` (migration-before-start on Free plan).
- **Container Blueprint:** `deploy/docker-compose.prod.yml` and `deploy/Caddyfile` (`X25519MLKEM768` TLS 1.3) remain available for custom VPS/container deployments.

---

## Running Automated Tests & Verification Record

```powershell
cd backend
python -m pytest -v
python -m compileall -q app tests
```

### Verified Test Suite (`21 passed` — `compileall` & `pytest -v`)

| Test File | Verified Cases | Coverage Focus |
|---|---|---|
| `tests/test_api_flow.py` | **2 passed** | All 4 Creative 3D HTML portals (`/`, `/console`, `/parent`, `/child`), auth rotation, TOTP 2FA, co-parent RBAC, AI plans, tamper heartbeats, moods & coach |
| `tests/test_phase1_ai_and_pqc.py` | **5 passed** | Emergent primary gateway & failover status, personalized anti-spoiler plans, weekly analytics, `filter_ai_output` URL/spoiler blocking, Argon2id + bcrypt upgrade + `/auth/pqc-status` anti-spoofing, 7-step demo |
| `tests/test_phase2b_fixes.py` | **11 passed** | Voice `QuizAttempt` persistence, ElevenLabs signed URL fallback & `409` conflict guard, ElevenLabs Flash TTS mocked synthesis + `/auth/voice-status`, JWT `/voice/session/{id}/end`, `RealtimeCommandBus` SSE pub/sub, anti-point-farming, PDF/WebP evidence & audit logs, QR pairing & notifications, `MultiFernet` key rotation + `/auth/refresh` retention, structured task workflow |
| `tests/test_security_p0.py` | **3 passed** | Evidence IDOR & path-traversal defense, fail-closed `X-Webhook-Secret` HMAC checks (`503`/`401`), fail-closed chore photo verification |
| **Syntax & Browser E2E** | **Passed** | `compileall -q app tests` (`EXIT=0`), `node --check` on all 4 HTML scripts (`4/4` `EXIT=0`), headless Edge `1280×720` E2E walkthrough (`0` console errors, recorded at `DEMO_VIDEO/YAZH_HACKATHON_DEMO.mp4`) |

---

## API Endpoint Summary

| Group | Key Endpoints |
|---|---|
| **Auth & Status** | `POST /api/v1/auth/register`, `login`, `refresh`, `pair-device`, `mfa/setup`, `mfa/verify`, `GET /api/v1/auth/pqc-status`, `voice-status`, `ai-status`, `media-status` |
| **Children & Wellbeing** | `POST/GET /api/v1/children`, `pairing-code` (returns 6-char code + QR SVG/payload), `overview`, `moods`, `gamification`, `leaderboard`, `reports/weekly`, `audit-logs`, `consents`, `export`, `DELETE /{id}` |
| **Notifications** | `GET /api/v1/notifications`, `POST /api/v1/notifications/{id}/read`, `read-all`, `GET /api/v1/notifications/events` (parent SSE) |
| **Tasks & AI** | `POST/GET /children/{id}/tasks`, `ai-plan/generate`, `ai-plan/approve-all`, `POST /tasks/{id}/evidence`, `GET /tasks/{id}/evidence/{key}?download=1`, `POST /tasks/{id}/submit`, `POST /submissions/{id}/decision`, `GET /children/{id}/offline-bundle` |
| **Coach & Voice** | `POST /children/{id}/ask`, `GET /api/v1/ai-provider/status`, `voice/session`, `voice/session/{sid}/bind`, `voice/session/{cid}/end`, `voice/turn` |
| **Device Control** | `POST /children/{id}/remote-lock`, `bonus-unlock`, `unlock-requests`, `PUT/GET /rules`, `apps`, `POST /devices/heartbeat`, `GET /devices/events` (SSE) |
| **Webhooks** | `POST /api/v1/webhooks/elevenlabs/tool`, `post-call` (requires constant-time `X-Webhook-Secret`) |

---

## Latest Features & Security Architecture

- **ElevenLabs Child Voice Conversation Workflow:** `Settings` resolves `backend/.env` by absolute path so `ELEVENLABS_API_KEY` loads regardless of working directory. Children tap **Talk (Mic)** (Web Speech API in `child.html` / `index.html`, or `RECORD_AUDIO` + `RecognizerIntent` in Android `ChildMainActivity.kt`), see live status (`Listening...`, `Thinking...`, `Speaking`), send the recognized question with follow-up conversation history to `/api/v1/children/{id}/voice/turn`, hear ElevenLabs MP3 speech (`eleven_flash_v2_5` via Web Audio / Android `MediaPlayer`), and can tap **Replay** anytime—falling back cleanly to browser/device speech when ElevenLabs credentials are unavailable.
- **Backend-Only API Key Configuration:** All AI and speech secrets (`LLM_API_KEY`, `LLM_MODEL`, `LLM_FALLBACK_MODEL`, `LLM_MAX_CALLS_PER_MIN`, `ELEVENLABS_API_KEY`, `GEMINI_API_KEY`, `MEDIA_ENCRYPTION_KEY`) live strictly in `backend/.env` (never in frontend HTML/JS, Android APKs, or GitHub; see `backend/.env.example` for placeholders).
- **Floating Study Doubt Chat (Gemini / OpenRouter):** Non-obstructive bottom-right floating chat entry point on `/child`, `/console`, and Android Child (`Ask Doubt` FAB) backed by `/api/v1/children/{id}/ask`, supporting `GEMINI_API_KEY`, `LLM_API_KEY` (OpenRouter), and `EMERGENT_API_KEY` with follow-up context retention, child-safety output filtering, and honest provider badges via `/api/v1/auth/ai-status`.
- **Parent Notifications & Live SSE:** Task submissions, encrypted evidence uploads, screen unlock requests, device pairing, and tamper events generate deduplicated `ParentNotification` records (`parent_notifications`), pushed live over `/api/v1/notifications/events` (SSE) and surfaced with unread counts and direct **Open** navigation in Web & Parent Android.
- **QR Pairing & Android CameraX/ML Kit Scanner:** `POST /api/v1/children/{id}/pairing-code` generates single-use 15-minute tokens along with `yazh://pair?code=...` QR payloads and SVG/ZXing bitmaps. Android Child App requests `CAMERA` permission and scans QR codes live via CameraX + ML Kit Barcode Scanning (while retaining manual 6-char entry).
- **Permanent Encrypted Media Storage & Session Renewal:** Uploaded photos (JPEG/PNG/WebP) and PDF proofs are encrypted at rest under `backend/encrypted_media` using `MultiFernet` (`MEDIA_ENCRYPTION_KEY` primary + `LEGACY_MEDIA_ENCRYPTION_KEYS` / legacy `GRANT_HMAC_SECRET` keys for long-term backward compatibility, fail-closed on invalid keys). Web portals automatically renew expired parent/child JWTs via `/api/v1/auth/refresh` on `401` so historical evidence remains decryptable and viewable across logouts and key rotations.
- **Structured Parent Task Planning & Simplified Child Cards:** Parents create tasks with separated fields (Title, Subject/Category, Description, Learning Objective, Instructions, Difficulty, Est. Time, Points, Evidence Requirement, Due Date) and can edit AI-proposed tasks inline before approving. Child portals (`/child`, `/console`, Android Child App) parse structured tasks into clean, scannable cards (`What to do`, `Goal`, `Steps`, `Submit`, `Due`, `+X pts`).

---

## Known Limitations & Authorship Notice

- **Single-Worker SSE:** `RealtimeCommandBus` is in-memory; multi-worker horizontal scaling requires Redis pub/sub (`render.yaml` and `deploy/docker-compose.prod.yml` pin `--workers 1`).
- **External Keys & Hardware:** Live Emergent AI (`sk-emergent-*` accepted upstream), live ElevenLabs audio/ConvAI (`ELEVENLABS_*`), and FCM push (`FCM_CREDENTIALS_JSON`) require valid active keys; Android Device Owner hard lock requires ADB provisioning on an account-free test device.
- **Compliance Scope:** Includes technical privacy safeguards inspired by COPPA / GDPR-K / India DPDP (consent tracking, encrypted media, PII scrubbing, export/deletion), which do not constitute formal legal certification.
- **Attribution & Redistribution:** Built upon an initial YAZH codebase (`:shared`, `:parent-app`, `:child-app`, FastAPI core) and Creative 3D UI + `9:16` promo reel release received from a senior contributor, integrated with Phase 1/2 security upgrades (`Argon2id`, `X25519MLKEM768` config, Emergent gateway, safety filters), ElevenLabs Flash TTS hooks, automated tests, and submission documentation. Confirm original contributor authorization and team disclosure policies before sharing publicly.
