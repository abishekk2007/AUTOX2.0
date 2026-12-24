"""Argon2id password hashing and policy validation service."""

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from .exceptions import PasswordPolicyError


class PasswordService:
    """Manages Argon2id password hashing, verification, and policy enforcement."""

    def __init__(
        self,
        *,
        min_length: int = 12,
        time_cost: int = 2,
        memory_cost: int = 65536,
        parallelism: int = 1,
    ) -> None:
        self._min_length = min_length
        self._hasher = PasswordHasher(
            time_cost=time_cost,
            memory_cost=memory_cost,
            parallelism=parallelism,
            hash_len=32,
            salt_len=16,
            type=Type.ID,
        )
        # Pre-computed dummy hash for constant-work verification on unknown emails
        self._dummy_hash = self._hasher.hash("autox-dummy-constant-time-secret")

    def validate_policy(self, password: str) -> None:
        """Enforce minimum password requirements without logging the password."""
        if not isinstance(password, str) or not password.strip():
            raise PasswordPolicyError("Password must not be empty.")
        if len(password) < self._min_length:
            raise PasswordPolicyError(
                f"Password must be at least {self._min_length} characters long."
            )
        has_alpha = any(ch.isalpha() for ch in password)
        has_digit_or_symbol = any(not ch.isalpha() for ch in password)
        if not (has_alpha and has_digit_or_symbol):
            raise PasswordPolicyError(
                "Password must include letters and at least one number or symbol."
            )

    def hash_password(self, password: str) -> str:
        """Validate policy and return an Argon2id PHC hash string."""
        self.validate_policy(password)
        return self._hasher.hash(password)

    def verify_password(self, password_hash: str, candidate_password: str) -> bool:
        """Verify candidate password against stored Argon2id hash."""
        if not password_hash or not candidate_password:
            return False
        try:
            return self._hasher.verify(password_hash, candidate_password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def verify_dummy(self, candidate_password: str) -> None:
        """Run Argon2id verification against a dummy hash to equalize timing."""
        self.verify_password(self._dummy_hash, candidate_password or "x")

    def needs_rehash(self, password_hash: str) -> bool:
        """Return True if stored hash parameters are weaker than current policy."""
        try:
            return self._hasher.check_needs_rehash(password_hash)
        except InvalidHashError:
            return True
