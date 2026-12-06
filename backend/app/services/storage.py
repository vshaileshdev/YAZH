import base64
import hashlib
import secrets
from pathlib import Path
from uuid import UUID

from cryptography.fernet import Fernet

from app.core.config import get_settings


def _get_fernet() -> Fernet:
    settings = get_settings()
    if settings.media_encryption_key:
        key_bytes = settings.media_encryption_key.encode("utf-8")
    else:
        digest = hashlib.sha256(settings.grant_hmac_secret.encode("utf-8")).digest()
        key_bytes = base64.urlsafe_b64encode(digest)
    return Fernet(key_bytes)


def _storage_root() -> Path:
    root = Path(get_settings().media_storage_dir)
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
