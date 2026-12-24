"""PyJWT access token generation and strict claim validation."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import jwt
from jwt import ExpiredSignatureError, InvalidTokenError as PyJWTInvalidTokenError

from .exceptions import (
    AuthConfigurationError,
    InvalidTokenError,
    TokenExpiredError,
)

_ALLOWED_ALGORITHMS = frozenset({"HS256"})


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    """Validated claims extracted from an administrator JWT access token."""

    admin_id: UUID
    workspace_id: UUID
    session_id: UUID
    role: str
    jti: UUID
    issued_at: datetime
    expires_at: datetime


class JWTService:
    """Issues and validates short-lived PyJWT access tokens."""

    def __init__(
        self,
        *,
        secret_key: str,
        algorithm: str = "HS256",
        issuer: str = "autox-backend",
        audience: str = "autox-admin-web",
        access_token_expire_minutes: int = 15,
    ) -> None:
        if not secret_key or len(secret_key) < 32:
            raise AuthConfigurationError(
                "JWT signing secret must be configured and at least 32 characters long."
            )
        if algorithm not in _ALLOWED_ALGORITHMS:
            raise AuthConfigurationError(
                f"Unsupported JWT algorithm '{algorithm}'. Allowed: {sorted(_ALLOWED_ALGORITHMS)}"
            )
        self._secret_key = secret_key
        self._algorithm = algorithm
        self._issuer = issuer
        self._audience = audience
        self._expire_minutes = access_token_expire_minutes

    def create_access_token(
        self,
        *,
        admin_id: UUID,
        workspace_id: UUID,
        session_id: UUID,
        role: str = "workspace_admin",
        now: datetime | None = None,
    ) -> tuple[str, AccessTokenClaims]:
        """Mint a signed short-lived JWT access token."""
        issued_at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        expires_at = issued_at + timedelta(minutes=self._expire_minutes)
        jti = uuid4()

        payload = {
            "sub": str(admin_id),
            "ws_id": str(workspace_id),
            "sid": str(session_id),
            "role": role,
            "typ": "access",
            "jti": str(jti),
            "iss": self._issuer,
            "aud": self._audience,
            "iat": int(issued_at.timestamp()),
            "exp": int(expires_at.timestamp()),
        }
        token = jwt.encode(payload, self._secret_key, algorithm=self._algorithm)
        claims = AccessTokenClaims(
            admin_id=admin_id,
            workspace_id=workspace_id,
            session_id=session_id,
            role=role,
            jti=jti,
            issued_at=issued_at,
            expires_at=expires_at,
        )
        return token, claims

    def decode_access_token(
        self, token: str, *, leeway_seconds: int = 0
    ) -> AccessTokenClaims:
        """Validate signature, algorithm, expiration, issuer, audience, and UUID claims."""
        if not token or not isinstance(token, str):
            raise InvalidTokenError("Missing or malformed access token.")

        try:
            payload = jwt.decode(
                token,
                self._secret_key,
                algorithms=[self._algorithm],
                issuer=self._issuer,
                audience=self._audience,
                leeway=leeway_seconds,
                options={
                    "require": ["sub", "ws_id", "sid", "role", "typ", "jti", "iss", "aud", "iat", "exp"],
                },
            )
        except ExpiredSignatureError as exc:
            raise TokenExpiredError("Access token has expired.") from exc
        except PyJWTInvalidTokenError as exc:
            raise InvalidTokenError("Access token is invalid.") from exc

        if payload.get("typ") != "access":
            raise InvalidTokenError("Unexpected token type.")

        try:
            return AccessTokenClaims(
                admin_id=UUID(str(payload["sub"])),
                workspace_id=UUID(str(payload["ws_id"])),
                session_id=UUID(str(payload["sid"])),
                role=str(payload["role"]),
                jti=UUID(str(payload["jti"])),
                issued_at=datetime.fromtimestamp(int(payload["iat"]), tz=timezone.utc),
                expires_at=datetime.fromtimestamp(int(payload["exp"]), tz=timezone.utc),
            )
        except (ValueError, TypeError, KeyError) as exc:
            raise InvalidTokenError("Access token claims are malformed.") from exc
