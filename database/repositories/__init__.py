"""PostgreSQL repository implementations for AUTOX 2.0."""

from database.repositories.auth import (
    InvalidRefreshTokenError,
    RefreshTokenReplayDetectedError,
    SqlAlchemyAdministratorRepository,
    SqlAlchemyAuditEventRepository,
    SqlAlchemyMembershipRepository,
    SqlAlchemyRefreshTokenRepository,
    SqlAlchemySessionRepository,
    SqlAlchemyWorkspaceRepository,
    rotate_refresh_token_atomic,
)
from database.repositories.records import (
    AdministratorRecord,
    AuditEventRecord,
    AuditOutcome,
    AuthSessionRecord,
    MembershipStatus,
    RefreshTokenRecord,
    SessionStatus,
    WorkspaceMembershipRecord,
    WorkspaceRecord,
)

__all__ = [
    "AdministratorRecord",
    "AuditEventRecord",
    "AuditOutcome",
    "AuthSessionRecord",
    "InvalidRefreshTokenError",
    "MembershipStatus",
    "RefreshTokenRecord",
    "RefreshTokenReplayDetectedError",
    "SessionStatus",
    "SqlAlchemyAdministratorRepository",
    "SqlAlchemyAuditEventRepository",
    "SqlAlchemyMembershipRepository",
    "SqlAlchemyRefreshTokenRepository",
    "SqlAlchemySessionRepository",
    "SqlAlchemyWorkspaceRepository",
    "WorkspaceMembershipRecord",
    "WorkspaceRecord",
    "rotate_refresh_token_atomic",
]
