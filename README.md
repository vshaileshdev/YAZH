# YAZH — Earn-to-Unlock

**AI-Assisted Digital Wellbeing & Task-Gated Device-Access Platform for Children**

YAZH helps parents guide children's screen habits by turning recreational device access into an **earn-to-unlock** loop: children complete parent-approved educational, reading, exercise, or chore missions to earn points, which redeem time-limited screen-time grants—while parents keep full real-time override authority.

---

## 1. Problem Statement

Children frequently spend excessive time on recreational apps, while parents struggle with rigid all-or-nothing app blockers that create household friction instead of encouraging productive learning habits.

## 2. Proposed Solution

YAZH replaces purely punitive blocking with **positive reinforcement**:
- Parents set screen-time rules, bedtime/school-hour windows, and app policies, or generate AI-assisted daily learning plans.
- Children complete quizzes, reading logs, chores (with encrypted photo proof), or daily mood check-ins to earn points.
- Earned points convert into **HMAC-SHA256 signed unlock grants** for restricted apps, while parents monitor progress, safety alerts, and weekly wellbeing insights.

---

## 3. Feature Status (Implemented vs. Optional / External)

### Implemented & Verified in Backend + Web Portals
- **Parent Auth & Security**: Email/password registration (`bcrypt`), JWT access + rotating refresh tokens, optional TOTP 2FA (`/auth/mfa/setup`, `/auth/mfa/verify`), and co-parent RBAC (`view` vs. `manage`).
- **Child Profiles & Pairing**: 6-character pairing codes (`/children/{id}/pairing-code`, `/auth/pair-device`) and parental consent tracking (`/children/{id}/consents`).
- **Tasks & AI Planning**: Parent-created tasks and AI-generated daily plans (`/ai-plan/generate`) with mandatory parent approval (`/ai-plan/approve-all` or per-task `PATCH /tasks/{id}`) and adaptive quiz difficulty (`1–3` based on recent `QuizAttempt` accuracy).
- **Task & Photo Verification**: Deterministic + AI-assisted verification (`/tasks/{id}/submit`) supporting OpenRouter and Gemini APIs. Photo evidence is Fernet-encrypted at rest (`encrypted_media/`) with strict task/child ownership checks (`_validate_task_evidence_key`) and **fail-closed** handling (missing keys, timeouts, or provider errors route submissions to `pending` parent review rather than auto-approving).
- **Earn-to-Unlock & Guardrails**: Points ledger, bedtime/school-hour checks, daily minute caps, HMAC-SHA256 signed unlock grants (`/unlock-requests`), and parent overrides (`/remote-lock`, `/bonus-unlock`).
- **Wellbeing, Reports & Privacy**: Daily mood check-ins (+5 bonus pts/day), 7-day streak calendar, family leaderboard, weekly reports (`/reports/weekly`), safety/tamper alerts, JSON data export (`/export`), retention cleanup, and cascade deletion.
- **Web Portals**: Landing page (`/`), Parent Portal (`/parent`), Child App (`/child`), and Combined Workbench (`/console`).

### Optional / Requires External Credentials or Hardware
- **Live LLM Generation & Vision**: Requires `LLM_API_KEY` (OpenRouter or Gemini). Falls back cleanly to deterministic adaptive task templates and math/rule-based coaching when unconfigured or rate-limited.
- **ElevenLabs Conversational AI**: Backend supports `get_signed_url`, `conversation_id` binding (`/voice/session/{id}/bind`), and fail-closed webhook handlers (`/webhooks/elevenlabs/tool`, `/post-call` requiring `X-Webhook-Secret`). **Without ElevenLabs credentials**, web portals operate honestly using **Browser Web Speech API** (`SpeechRecognition` / `speechSynthesis`) and local backend coaching, and Android uses native `TextToSpeech`.
- **Android Native Enforcement (`android-apps/`)**: Kotlin + Jetpack Compose `:parent-app` and `:child-app` implement `UsageStatsManager`, `LockOverlayActivity`, `Room` offline `sync_queue` + `WorkManager`, and `ChildDeviceAdminReceiver`. Hard uninstall protection (`setUninstallBlocked`) requires **Device Owner** provisioning via ADB on a reset/account-free Android device; cannot be rebuilt or verified without the Android SDK.
- **FCM Push Notifications**: Requires `FCM_CREDENTIALS_JSON`; defaults to SSE (`RealtimeCommandBus`) when unset.

---

## 4. System Architecture

```mermaid
flowchart LR
    subgraph Clients
        Web["Web Portals<br/>/parent, /child, /console"]
        ParentAPK["Android Parent App<br/>(:parent-app)"]
        ChildAPK["Android Child Agent<br/>(:child-app + Room + UsageStats)"]
    end

    subgraph API["FastAPI Backend (--workers 1)"]
        Routes["REST API (/api/v1/*)<br/>auth, children, tasks, control, webhooks"]
        SSE["SSE Command Bus<br/>(/api/v1/devices/events)"]
        AI["AI Services<br/>ai_planner, ai_verifier, coach"]
        Policy["Policy & Crypto<br/>JWT, TOTP, HMAC Grants, Fernet Storage"]
    end

    subgraph Storage["Persistence & External APIs"]
        DB[("SQLite (dev) / PostgreSQL (prod)")]
        Media[("encrypted_media/ (Fernet)")]
        LLM["OpenRouter / Gemini (Optional)"]
        EL["ElevenLabs ConvAI (Optional)"]
    end

    Web --> Routes
    ParentAPK --> Routes
    ChildAPK --> Routes
    ChildAPK <--> SSE
    Routes --> AI
    Routes --> Policy
    Policy --> DB
    Policy --> Media
    AI -.-> LLM
    Routes -.-> EL
```

---

## 5. Technology Stack

- **Backend**: Python, FastAPI `0.115.6`, Uvicorn `0.34.0`, SQLAlchemy `2.0.36`, Alembic `1.14.0`, Pydantic `2.10.4`, PyJWT `2.10.1`, bcrypt `4.2.1`, cryptography `44.0.0`, httpx `0.28.1`, pytest `8.3.4`.
- **Frontend**: Vanilla HTML5, CSS3 (Squeeze-Cream design tokens), JavaScript, Browser Web Speech API (`SpeechRecognition` / `speechSynthesis`).
- **Android**: Kotlin, Jetpack Compose (Material 3), OkHttp `4.12.0`, Room `2.6.1`, WorkManager `2.10.0`, `UsageStatsManager`, `DevicePolicyManager`.
- **AI & External Integrations**: Google Gemini / OpenRouter REST APIs (optional), ElevenLabs ConvAI webhooks (optional), Firebase Cloud Messaging v1 (optional).
- **Development Tools**: Built upon the original YAZH codebase with AI coding-assistant support used for security auditing, bug fixes, regression testing, and documentation.

---

## 6. Setup & Running Locally (Windows / Cross-Platform)

### A. Environment Setup
1. Copy the environment template:
   ```powershell
   cd D:\YAZH\YAZH\backend
   copy .env.example .env
   ```
2. Edit `backend\.env` if you have an optional `LLM_API_KEY` or `ELEVENLABS_*` credentials (leave blank for offline/local fallback mode).

### B. Backend & Web Portals
Create a fresh Python virtual environment (tested on Python 3.13):
```powershell
cd D:\YAZH\YAZH\backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000 --workers 1
```
> **Important:** Run Uvicorn with `--workers 1` while `RealtimeCommandBus` uses process-local in-memory SSE pub/sub.
> *(Windows note: If Windows Smart App Control blocks DLLs inside a `D:\` virtual environment, create the virtual environment in a user-trusted directory under `C:\Users\<YourUser>\...` and run `uvicorn` from there.)*

Access the running portals:
- Landing Page: `http://localhost:8000/`
- Parent Portal: `http://localhost:8000/parent`
- Child Portal: `http://localhost:8000/child`
- Combined Workbench: `http://localhost:8000/console`
- Interactive OpenAPI Docs: `http://localhost:8000/docs`

### C. Android Build & Device Setup (Optional)
Requires JDK 17/21 and Android SDK (`local.properties` pointing to your SDK):
```powershell
cd D:\YAZH\YAZH\android-apps
.\gradlew.bat :shared:assembleDebug :child-app:assembleDebug :parent-app:assembleDebug --no-daemon
```
Update the server URL in the Parent/Child app settings to point to your backend host (default `http://10.31.192.2:8000` in session stores).

---

## 7. API Overview

| Group | Key Endpoints |
|---|---|
| **Auth** | `POST /api/v1/auth/register`, `login`, `refresh`, `pair-device`, `mfa/setup`, `mfa/verify` |
| **Children & Wellbeing** | `POST/GET /api/v1/children`, `pairing-code`, `overview`, `moods`, `gamification`, `leaderboard`, `reports/weekly`, `consents`, `export`, `DELETE /{id}` |
| **Tasks & AI** | `POST/GET /children/{id}/tasks`, `ai-plan/generate`, `ai-plan/approve-all`, `POST /tasks/{id}/evidence`, `GET /tasks/{id}/evidence/{key}`, `POST /tasks/{id}/submit`, `POST /submissions/{id}/decision`, `GET /children/{id}/offline-bundle` |
| **Coach & Voice** | `POST /children/{id}/ask`, `voice/session`, `voice/session/{sid}/bind`, `voice/session/{cid}/end`, `voice/turn` |
| **Device Control** | `POST /children/{id}/remote-lock`, `bonus-unlock`, `unlock-requests`, `PUT/GET /rules`, `apps`, `POST /devices/heartbeat`, `GET /devices/events` (SSE) |
| **Webhooks** | `POST /api/v1/webhooks/elevenlabs/tool`, `post-call` (requires `X-Webhook-Secret`) |

---

## 8. Running Tests

```powershell
cd D:\YAZH\YAZH\backend
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m compileall -q app tests
```

Current automated suite (`9 passed`):
- `tests/test_api_flow.py`: End-to-end parent-child lifecycle, refresh-token rotation, TOTP MFA, co-parent RBAC, AI plan + offline bundle, tamper handling, mood/leaderboard/coach.
- `tests/test_security_p0.py`: Evidence IDOR & traversal blocking, fail-closed webhook auth, fail-closed AI photo verification (`verified` / `rejected` / `inconclusive`).
- `tests/test_phase2b_fixes.py`: Voice quiz `QuizAttempt` persistence, ElevenLabs fallback + `conversation_id` binding + `409` conflict guard, JWT `/voice/session/{id}/end`, Gemini verifier REST handling, and `RealtimeCommandBus` pub/sub.

---

## 9. Known Limitations & Future Improvements

- **Single-Worker SSE**: `RealtimeCommandBus` is in-memory; horizontal scaling across multiple workers/containers requires replacing it with Redis pub/sub (`deploy/docker-compose.prod.yml` is pinned to `--workers 1`).
- **PostgreSQL RLS**: Migration `7c292a4f9161` enables RLS in PostgreSQL, but runtime sessions do not yet issue `SET LOCAL app.current_parent_id`; production currently relies on SQLite/application-layer RBAC (`deps.py`).
- **Legal Compliance**: YAZH includes technical controls inspired by COPPA / GDPR-K / India DPDP (consent records, export, retention cleanup), which do not constitute formal legal certification.
- **Future Work**: Redis-backed SSE pub/sub, native ElevenLabs ConvAI WebSocket client, and Play Store production hardening.

---

## 10. Authorship, Attribution & Redistribution Notice

- **Original Base Project**: Received as an existing codebase (`YAZH`) from a senior developer. All original architecture, models, Android Kotlin modules, and Squeeze-Cream UI belong to the original author.
- **Improvements & Hardening**: Security remediation (evidence ownership IDOR fix, fail-closed webhook auth, fail-closed AI photo verification), runtime bug fixes (`QuizAttempt` persistence, Gemini verifier fallback, voice session binding/end endpoints, single-worker SSE alignment), frontend XSS/UX polish, regression tests, and documentation were added during HACK FOR GOOD (VYUH 11.0) preparation.
- **Redistribution Status**: Because no open-source license or explicit public redistribution grant from the original author was included in the supplied archive, **public GitHub publication must occur only with the original author's explicit permission** and proper team/organizer disclosure per VYUH 11.0 rules.
