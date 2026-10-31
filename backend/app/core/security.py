import hashlib
import hmac
import os
import secrets
from typing import Tuple


def generate_opaque_session_token() -> str:
    """
    Generates a cryptographically secure 256-bit opaque random session token.
    This raw token is provided to the client via an HttpOnly cookie.
    """
    return secrets.token_urlsafe(32)


def hash_session_token(raw_token: str) -> str:
    """
    Computes a deterministic SHA-256 hash of the opaque session token.
    Only this hash is stored in the PostgreSQL sessions table, ensuring that
    even a complete database leak cannot reveal active session bearer tokens.
    """
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def hash_password(password: str, salt: str = None) -> str:
    """
    Hashes a password using PBKDF2-HMAC-SHA256 with 100,000 iterations.
    Returns: 'salt$hex_hash'
    """
    if not salt:
        salt = secrets.token_hex(16)
    key = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        100000
    )
    return f"{salt}${key.hex()}"


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """
    Verifies a plain password against the stored salt$hex_hash.
    Uses constant-time comparison to prevent timing attacks.
    """
    try:
        salt, expected_hash = stored_hash.split("$", 1)
        actual_key = hashlib.pbkdf2_hmac(
            "sha256",
            plain_password.encode("utf-8"),
            salt.encode("utf-8"),
            100000
        )
        return hmac.compare_digest(actual_key.hex(), expected_hash)
    except Exception:
        return False
