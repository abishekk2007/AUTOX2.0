"""Authentication and administrator workspace isolation module (Phase 2)."""

from .exceptions import (
    AuthConfigurationError,
    AuthError,
    InvalidCredentialsError,
    InvalidTokenError,
    PasswordPolicyError,
    RateLimitExceededError,
    RefreshTokenReplayError,
    TokenError,
    TokenExpiredError,
    WorkspaceAccessDeniedError,
)
from .interfaces import (
    AdministratorRecord,
    AuditEventRecord,
    AuthSessionRecord,
    RefreshTokenRecord,
    WorkspaceContext,
    WorkspaceMembershipRecord,
    WorkspaceRecord,
)
from .jwt import AccessTokenClaims, JWTService
from .passwords import PasswordService
from .rate_limit import InMemoryLoginRateLimiter, LoginRateLimiter
from .service import AuthenticationService, IssuedAuthBundle
from .tokens import (
    generate_csrf_token,
    generate_opaque_token,
    hash_token,
    verify_csrf_token,
    verify_token_hash,
)
from .workspace import (
    WorkspaceAuthorizationService,
    WorkspaceScopedRepository,
    build_workspace_context_dependency,
)

__all__ = [
    "AccessTokenClaims",
    "AdministratorRecord",
    "AuditEventRecord",
    "AuthConfigurationError",
    "AuthError",
    "AuthSessionRecord",
    "AuthenticationService",
    "InMemoryLoginRateLimiter",
    "LoginRateLimiter",
    "InvalidCredentialsError",
    "InvalidTokenError",
    "IssuedAuthBundle",
    "JWTService",
    "PasswordPolicyError",
    "PasswordService",
    "RateLimitExceededError",
    "RefreshTokenRecord",
    "RefreshTokenReplayError",
    "TokenError",
    "TokenExpiredError",
    "WorkspaceAccessDeniedError",
    "WorkspaceAuthorizationService",
    "WorkspaceContext",
    "WorkspaceMembershipRecord",
    "WorkspaceRecord",
    "WorkspaceScopedRepository",
    "build_workspace_context_dependency",
    "generate_csrf_token",
    "generate_opaque_token",
    "hash_token",
    "verify_csrf_token",
    "verify_token_hash",
]
