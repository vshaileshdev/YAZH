# YAZH — Post-Quantum Cryptography (PQC) Login & Transport Architecture

## 1. Security Strategy (Standards-Based, No Improvised Crypto)

YAZH separates login protection into two standard layers rather than inventing an ad-hoc client-side encryption scheme:

1. **Transport Layer (Hybrid Post-Quantum Key Establishment)**:
   - Uses **TLS 1.3 with `X25519MLKEM768`** (combining classical `X25519` ECDH with **NIST FIPS 203 `ML-KEM-768`**) terminated at **Caddy v2.10+** (`deploy/Caddyfile`, pinned `caddy:2.10-alpine` in `deploy/docker-compose.prod.yml`, built on Go 1.24+ `crypto/tls`).
   - Preserves `x25519` as a classical fallback curve so conventional clients continue connecting without weakening TLS 1.3.

2. **Password & Session Hardening**:
   - **Argon2id (`argon2-cffi`)**: All newly registered accounts hash passwords with Argon2id (memory-hard resistance against classical and Grover-assisted brute-force attacks).
   - **Zero-Breakage Account Migration**: Legacy `bcrypt` (`$2b$`) accounts remain valid and automatically upgrade to Argon2id upon successful login (`backend/app/core/security.py`, `backend/app/api/v1/auth.py`).
   - **Session Security**: Short-lived JWT access tokens (`15m`), SHA-256 hashed rotating refresh tokens (`30d`), and optional TOTP 2FA.

---

## 2. Configured vs. Negotiated vs. Verified PQ Protection

| Level | Meaning in YAZH | Current Status |
|---|---|---|
| **Configured** | `deploy/Caddyfile` (`caddy:2.10-alpine`) sets `protocols tls1.3` and `curves x25519mlkem768 x25519 secp256r1 secp384r1` | **YES** (in `deploy/Caddyfile` & `deploy/docker-compose.prod.yml`) |
| **Negotiated** | Client & Caddy actually select `X25519MLKEM768` during a live TLS 1.3 handshake | **Requires live Caddy 2.10+ HTTPS deployment** (older Android/TLS clients fall back safely to `x25519`/`secp256r1`) |
| **Verified** | External handshake inspection (`openssl s_client -groups X25519MLKEM768:X25519`) confirms `X25519MLKEM768` against the live HTTPS host | **NOT YET VERIFIED** (no Docker/public HTTPS host running locally; `/api/v1/auth/pqc-status` explicitly reports `current_request_pq_verified: false`) |

---

## 3. Honest Coverage Matrix

| Communication Path | Current Protection | Post-Quantum Status |
|---|---|---|
| **Modern Browser (Chrome 131+, Edge, Firefox) ↔ Caddy 2.10+ HTTPS** | TLS 1.3 + `X25519MLKEM768` + HSTS | **Hybrid PQ Protected** (`X25519` + FIPS 203 `ML-KEM-768`) |
| **Caddy Reverse Proxy ↔ FastAPI (`api:8000`)** | Internal Docker bridge network | Private internal hop |
| **Local Dev (`http://localhost:8000`)** | Plaintext HTTP | **NOT PQ Protected** (dev-only; explicitly reported by `/api/v1/auth/pqc-status`) |
| **Android OkHttp Client ↔ Caddy 2.10+ HTTPS** | TLS 1.3 (`X25519` on standard Conscrypt unless OS/Cronet supports PQ) | **Conventional TLS** on older Android Conscrypt; automatically upgrades when device/Cronet supports `X25519MLKEM768` |
| **Stored User Passwords (SQLite / PostgreSQL)** | Argon2id (legacy `bcrypt` upgraded on login) | **Memory-hard (Grover-resistant)** |

---

## 3. Infrastructure & Client Migration Steps

1. **Production Deployment**: Run `deploy/docker-compose.prod.yml` with `caddy:2.10-alpine` and a public `DOMAIN` so Caddy terminates HTTPS with `tls { protocols tls1.3; curves x25519mlkem768 x25519 }`.
2. **Verify Handshake**:
   ```bash
   openssl s_client -connect your-domain.example:443 -groups X25519MLKEM768:X25519
   ```
   *(Requires OpenSSL 3.5+ on the verification host; local Windows Python currently links OpenSSL 3.0.21, which is why TLS 1.3 hybrid PQ termination is delegated to Caddy 2.10+ / Go 1.24+.)*
3. **Android Future Upgrade**: Integrate Cronet (`org.chromium.net:cronet-api`) or Android Conscrypt versions supporting `X25519MLKEM768` into `YazhApiClient.kt` to bring hybrid PQ TLS to mobile devices running older Android OS builds.
