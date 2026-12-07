"""Honest runtime Post-Quantum Cryptography (PQC) and authentication posture inspection."""
import ssl
from typing import Any

from fastapi import Request

from app.core.config import get_settings


def get_auth_pqc_posture(request: Request | None = None) -> dict[str, Any]:
    """Report configured vs. negotiated vs. verified PQC status without trusting spoofable headers."""
    settings = get_settings()
    direct_scheme = request.url.scheme if request else "http"
    forwarded_proto = (request.headers.get("x-forwarded-proto", "") if request else "").lower()

    # Never mark a request PQ-verified from unauthenticated HTTP headers alone:
    # FastAPI sits behind Caddy in Docker production, so actual TLS handshake proof requires
    # external TLS verification (e.g., openssl s_client -groups X25519MLKEM768) against Caddy HTTPS.
    return {
        "password_hashing": "Argon2id (argon2-cffi, legacy bcrypt verified & auto-upgraded on login)",
        "session_tokens": "JWT HS256 + rotating SHA-256 refresh tokens + optional TOTP 2FA",
        "direct_transport_scheme": direct_scheme,
        "observed_forwarded_proto": forwarded_proto or None,
        "openssl_runtime": ssl.OPENSSL_VERSION,
        "configured_pq_key_exchange": "TLS 1.3 Hybrid X25519MLKEM768 (NIST FIPS 203 ML-KEM-768 + X25519) in deploy/Caddyfile",
        "conventional_fallback_curves": ["x25519", "secp256r1", "secp384r1"],
        "tls_pq_proxy_configured_in_deploy": True,
        "current_request_pq_verified": False,
        "pq_status_level": "configured_in_deploy_unverified_at_app_layer" if forwarded_proto == "https" else "conventional_or_local_http",
        "coverage_summary": (
            "Caddy 2.10+ (Go 1.24+) is configured in deploy/Caddyfile for TLS 1.3 X25519MLKEM768 with classical fallback, "
            "but PQ negotiation cannot be cryptographically verified from the unencrypted internal HTTP hop."
        ),
        "limitations": [
            "Local development over http://localhost:8000 is unencrypted HTTP (no TLS or PQ protection).",
            f"Python OpenSSL runtime ({ssl.OPENSSL_VERSION}) is < 3.5; Uvicorn relies on Caddy 2.10+ TLS termination for X25519MLKEM768.",
            "Caddy TLS handshake with X25519MLKEM768 has not yet been verified against a live HTTPS domain on this host.",
            "Android OkHttp uses platform Conscrypt; older Android devices fall back to X25519/P-256 unless Cronet/BoringSSL PQ is added.",
        ],
        "environment": settings.environment,
    }
