import base64
import hashlib
import secrets
from pathlib import Path
from uuid import UUID

from cryptography.fernet import Fernet, MultiFernet

from app.core.config import get_settings

_BACKEND_ROOT = Path(__file__).resolve().parents[2]


def _derive_legacy_fernet(secret: str) -> Fernet:
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _get_fernet() -> MultiFernet:
    settings = get_settings()
    keys: list[Fernet] = []

    raw_key = (settings.media_encryption_key or "").strip()
    if raw_key:
        try:
            keys.append(Fernet(raw_key.encode("utf-8")))
        except Exception as exc:
            raise RuntimeError("Invalid MEDIA_ENCRYPTION_KEY configuration; refusing plaintext storage") from exc

    secret = (settings.grant_hmac_secret or "").strip()
    if settings.environment == "production" and not raw_key and (
        not secret or secret == "dev-grant-signing-secret-change-me"
    ):
        raise RuntimeError("MEDIA_ENCRYPTION_KEY or production GRANT_HMAC_SECRET is required")

    if secret:
        keys.append(_derive_legacy_fernet(secret))
    if not raw_key and secret != "dev-grant-signing-secret-change-me":
        # Backward compatibility for local dev files encrypted before GRANT_HMAC_SECRET was customized
        keys.append(_derive_legacy_fernet("dev-grant-signing-secret-change-me"))

    for extra in (settings.legacy_media_encryption_keys or "").split(","):
        k = extra.strip()
        if k:
            try:
                keys.append(Fernet(k.encode("utf-8")))
            except Exception:
                continue

    return MultiFernet(keys)


def get_media_encryption_status() -> dict:
    """Return non-secret encryption-at-rest configuration status."""
    settings = get_settings()
    dedicated = bool((settings.media_encryption_key or "").strip())
    # Validate key eagerly so status reflects broken config honestly
    _get_fernet()
    return {
        "encrypted_at_rest": True,
        "algorithm": "MultiFernet (AES-128-CBC + HMAC-SHA256)",
        "dedicated_key_configured": dedicated,
    }


def _storage_root() -> Path:
    raw_dir = Path(get_settings().media_storage_dir)
    root = raw_dir if raw_dir.is_absolute() else (_BACKEND_ROOT / raw_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


def encrypt_and_save_evidence(child_id: UUID, task_id: UUID, data: bytes, ext: str = "jpg") -> str:
    """Encrypt raw bytes at rest with Fernet (AES-128-CBC + HMAC-SHA256) and return an object key."""
    safe_ext = "".join(c for c in ext.lower() if c.isalnum())[:8] or "bin"
    object_key = f"{child_id}_{task_id}_{secrets.token_hex(8)}.{safe_ext}.enc"
    encrypted = _get_fernet().encrypt(data)
    (_storage_root() / object_key).write_bytes(encrypted)
    return object_key


def load_and_decrypt_evidence(object_key: str) -> bytes:
    """Decrypt stored evidence object after caller authorization check."""
    clean_name = Path(object_key).name
    target = _storage_root() / clean_name
    if not target.exists():
        raise FileNotFoundError(clean_name)
    return _get_fernet().decrypt(target.read_bytes())


def delete_evidence_object(object_key: str) -> bool:
    clean_name = Path(object_key).name
    target = _storage_root() / clean_name
    if target.exists():
        target.unlink()
        return True
    return False
