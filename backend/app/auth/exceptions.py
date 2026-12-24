"""Domain security exceptions for authentication and workspace authorization."""


class AuthError(Exception):
    """Base security error."""


class AuthConfigurationError(AuthError):
    """Raised when required cryptographic/auth configuration is missing or unsafe."""


class PasswordPolicyError(AuthError):
    """Raised when a candidate password violates configured password policy."""


class InvalidCredentialsError(AuthError):
    """Raised for any failed credential, disabled account, or missing membership check."""


class RateLimitExceededError(AuthError):
    """Raised when login attempts exceed configured rate limits."""


class TokenError(AuthError):
    """Base JWT or refresh token validation error."""


class TokenExpiredError(TokenError):
    """Raised when a token has expired."""


class InvalidTokenError(TokenError):
    """Raised when a token is malformed, tampered, or fails claim validation."""


class RefreshTokenReplayError(TokenError):
    """Raised when an already-used or revoked refresh token is presented."""


class WorkspaceAccessDeniedError(AuthError):
    """Raised when an actor attempts unauthorized or cross-workspace access."""
