"""Cryptographic token generation and hashing utilities."""

import hashlib
import hmac
import secrets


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


def generate_csrf_token() -> str:
    """Generate a random CSRF token for double-submit header validation."""
    return secrets.token_urlsafe(24)


def verify_csrf_token(cookie_or_expected: str | None, header_value: str | None) -> bool:
    """Constant-time verification of CSRF header token."""
    if not cookie_or_expected or not header_value:
        return False
    return hmac.compare_digest(cookie_or_expected, header_value)
