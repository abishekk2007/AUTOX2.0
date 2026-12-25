"""Cryptographic token generation, hashing, and session-bound CSRF utilities."""

import hashlib
import hmac
import secrets
from uuid import UUID


def generate_opaque_token(nbytes: int = 32) -> str:
    """Generate a URL-safe cryptographically random opaque token."""
    return secrets.token_urlsafe(nbytes)


def hash_token(raw_token: str, pepper: str | None = None) -> str:
    """Return a deterministic hex SHA-256 (or HMAC-SHA256) digest for storage."""
    if not raw_token:
        raise ValueError("Token must not be empty.")
    encoded = raw_token.encode("utf-8")
    if pepper:
        return hmac.new(pepper.encode("utf-8"), encoded, hashlib.sha256).hexdigest()
    return hashlib.sha256(encoded).hexdigest()


def verify_token_hash(
    raw_token: str, expected_hash: str, pepper: str | None = None
) -> bool:
    """Constant-time verification of a raw token against its stored digest."""
    if not raw_token or not expected_hash:
        return False
    actual = hash_token(raw_token, pepper=pepper)
    return hmac.compare_digest(actual, expected_hash)


def generate_csrf_token(
    signing_key: str | None = None, *, session_id: UUID | None = None
) -> str:
    """Generate a CSRF token bound to `session_id` via HMAC-SHA256 when key is given."""
    nonce = secrets.token_urlsafe(24)
    if not signing_key:
        return nonce
    scope = str(session_id) if session_id is not None else "global"
    sig = hmac.new(
        signing_key.encode("utf-8"),
        f"csrf:{scope}:{nonce}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{nonce}.{sig}"


def verify_session_csrf_token(
    token: str | None, *, session_id: UUID, signing_key: str
) -> bool:
    """Verify that `token` carries a valid HMAC-SHA256 signature for `session_id`."""
    if not token or not signing_key or "." not in token:
        return False
    nonce, provided_sig = token.split(".", 1)
    if not nonce or not provided_sig:
        return False
    expected_sig = hmac.new(
        signing_key.encode("utf-8"),
        f"csrf:{session_id}:{nonce}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(provided_sig, expected_sig)


def verify_csrf_token(cookie_or_expected: str | None, header_value: str | None) -> bool:
    """Constant-time verification of CSRF header token against cookie/expected token."""
    if not cookie_or_expected or not header_value:
        return False
    return hmac.compare_digest(cookie_or_expected, header_value)
