"""Fernet AES encryption utilities for exchange API credentials."""
import base64
import hashlib
from cryptography.fernet import Fernet
from src.core.config import settings


def _get_fernet() -> Fernet:
    """Derive deterministic 32-byte Fernet key from application secret_key."""
    digest = hashlib.sha256(settings.secret_key.encode("utf-8")).digest()
    key_b64 = base64.urlsafe_b64encode(digest)
    return Fernet(key_b64)


def encrypt_secret(plain_text: str) -> str:
    """Encrypt a plaintext API key, secret, or passphrase."""
    if not plain_text:
        return ""
    return _get_fernet().encrypt(plain_text.encode("utf-8")).decode("utf-8")


def decrypt_secret(cipher_text: str) -> str:
    """Decrypt a stored Fernet token back to plaintext."""
    if not cipher_text:
        return ""
    return _get_fernet().decrypt(cipher_text.encode("utf-8")).decode("utf-8")


def mask_api_key(plain_key: str) -> str:
    """Return a masked representation like 'ab12****xy89' for safe UI display."""
    s = (plain_key or "").strip()
    if len(s) <= 8:
        return "****"
    return f"{s[:4]}****{s[-4:]}"
