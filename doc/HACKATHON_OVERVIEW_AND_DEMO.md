# YAZH — HACK FOR GOOD (VYUH 11.0) Submission Overview & Demo Guide

## 1. Project Overview
**YAZH (Earn-to-Unlock)** is an AI-assisted digital wellbeing and task-gated device-access platform in the **Education** domain. Instead of relying on purely punitive screen-time locks, YAZH lets children earn screen minutes by completing educational quizzes, reading logs, physical movement, mood check-ins, and parent-approved tasks.

## 2. Problem Statement
Children spend excessive daily hours on recreational apps, while parents struggle to balance screen limits with educational engagement. Traditional parental controls only block apps, creating parent-child conflict without motivating learning.

## 3. Proposed Solution
- **Parent Portal (`/parent`) & Android Parent App**: Create child profiles, generate AI daily learning plans (requiring parent approval), configure bedtime/reward rules, approve photo proof, monitor weekly insights/safety alerts, and trigger instant remote lock or bonus time.
- **Child App (`/child`) & Android Child Agent**: Complete adaptive quizzes, reading/exercise tasks, daily mood check-ins (+5 mindfulness pts), and talk to AI Buddy Coach (browser speech locally, or optional ElevenLabs ConvAI), redeeming earned points for **HMAC-SHA256 signed screen-time grants**.

## 4. Innovation & Differentiation
Compared to existing parental controls (**Google Family Link, Apple Screen Time, Qustodio, Bark**), which focus on time caps and content filtering:
- **Positive Reinforcement Loop**: Links screen access directly to verified micro-learning and wellbeing habits.
- **Adaptive Difficulty**: Adjusts quiz level (`1–3`) dynamically from recent `QuizAttempt` accuracy.
- **Fail-Closed Verification & Privacy**: Fernet-encrypted photo proof, safety/prompt-injection screening, and automatic routing to parent review if AI verification is unavailable.

## 5. System Architecture

```mermaid
flowchart LR
    P["Parent Portal (/parent) / Parent APK"] -->|JWT REST| API["FastAPI Backend (--workers 1)"]
    C["Child Portal (/child) / Child APK"] -->|JWT REST + Heartbeat| API
    C <-->|SSE Real-Time Commands| API
    API --> AI["AI Planner, Verifier & Coach<br/>(Gemini / OpenRouter + Deterministic Fallback)"]
    API --> DB[("SQLite / PostgreSQL")]
    API --> Media[("encrypted_media/ (Fernet AES)")]
```

## 6. Live Demonstration Workflow (5 Minutes)
1. Start local server (`uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1`) and open `/parent` and `/child` side-by-side.
2. **Parent (`/parent`)**: Register/login → Add child → Click **Generate AI Daily Plan** → Click **Approve All Proposed** → Click **Generate Pairing Code**.
3. **Child (`/child`)**: Enter 6-character pairing code → Log a **Daily Mood Check-In** (+5 pts) → Ask **AI Buddy Coach** a question or hint → Answer the adaptive quiz and click **Submit** (+15–20 pts) → Click **Use 10m** to redeem an HMAC-signed unlock grant.
4. **Parent Supervision (`/parent`)**: Click **Refresh** to show updated balance, streak, and weekly report → Click **Lock Phone Now** → Observe `/child` immediately switch to **Device Paused by Parent** over SSE.

## 7. Deployment Instructions (Free-Tier / Self-Hosted)
Because no cloud CLI or Docker daemon is installed in the current local workspace, public deployment is documented below:
- **Docker / VPS (Caddy + Postgres + API)**:
  ```bash
  cp backend/.env.example backend/.env
  # Fill JWT_SECRET_KEY, GRANT_HMAC_SECRET, POSTGRES_USER, POSTGRES_PASSWORD, DOMAIN
  docker compose -f deploy/docker-compose.prod.yml up -d --build
  ```
- **Free PaaS (e.g., Render / Railway Web Service)**:
  - Root directory: `backend`
  - Build command: `pip install -r requirements.txt`
  - Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`
  - Health check path: `/health`

## 8. Limitations & Future Scope
- Single-worker Uvicorn (`--workers 1`) required until `RealtimeCommandBus` is migrated to Redis pub/sub.
- ElevenLabs live audio and Android Device Owner mode require optional external credentials / ADB provisioning.
- Future scope: Redis SSE pub/sub, native ElevenLabs ConvAI client streaming, and school/curriculum LMS integrations.
