"""Security, hashing and encryption utilities."""
import os
import base64
from datetime import datetime, timedelta, timezone
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from jose import jwt, JWTError
import pyotp
from src.core.exceptions import AuthenticationException

_hasher = PasswordHasher()

def hash_password(password: str) -> str:
    """Hash password using Argon2id."""
    return _hasher.hash(password)

def verify_password(password: str, hashed_password: str) -> bool:
    """Verify password against Argon2id hash."""
    try:
        return _hasher.verify(hashed_password, password)
    except VerifyMismatchError:
        return False

def create_access_token(data: dict, secret_key: str, algorithm: str = "HS256", expires_delta: timedelta | None = None) -> str:
    """Generate signed JWT access token."""
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=60))
    to_encode.update({"exp": expire, "iat": datetime.now(timezone.utc)})
    return jwt.encode(to_encode, secret_key, algorithm=algorithm)

def decode_access_token(token: str, secret_key: str, algorithm: str = "HS256") -> dict:
    """Validate and decode JWT access token."""
    try:
        return jwt.decode(token, secret_key, algorithms=[algorithm])
    except JWTError as err:
        raise AuthenticationException("Invalid or expired token") from err

def generate_totp_secret() -> str:
    """Create a new random Base32 TOTP secret for 2FA."""
    return pyotp.random_base32()

def verify_totp_code(secret: str, code: str) -> bool:
    """Validate a 6-digit TOTP code with time tolerance."""
    totp = pyotp.TOTP(secret)
    return totp.verify(code, valid_window=1)

def encrypt_wallet_private_key(private_key_text: str, master_key_hex: str) -> str:
    """Encrypt private key string with AES-256-GCM. Returns base64 payload."""
    key = bytes.fromhex(master_key_hex)
    if len(key) != 32:
        raise ValueError("Master encryption key must be 32 bytes (64 hex characters)")
    aesgcm = AESGCM(key)
    nonce = os.urandom(12)
    ciphertext = aesgcm.encrypt(nonce, private_key_text.encode("utf-8"), None)
    return base64.b64encode(nonce + ciphertext).decode("ascii")

def decrypt_wallet_private_key(encrypted_payload_b64: str, master_key_hex: str) -> str:
    """Decrypt base64 AES-256-GCM payload back to private key text."""
    key = bytes.fromhex(master_key_hex)
    data = base64.b64decode(encrypted_payload_b64.encode("ascii"))
    nonce = data[:12]
    ciphertext = data[12:]
    aesgcm = AESGCM(key)
    return aesgcm.decrypt(nonce, ciphertext, None).decode("utf-8")
