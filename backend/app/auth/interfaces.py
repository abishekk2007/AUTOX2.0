"""Domain records and repository interfaces for Phase 2 auth & workspace isolation."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol
from uuid import UUID

MembershipStatus = Literal["active", "revoked"]
SessionStatus = Literal["active", "revoked", "expired"]
AuditOutcome = Literal["success", "denied", "failure"]


@dataclass(slots=True)
class WorkspaceRecord:
    id: UUID
    slug: str
    name: str
    timezone: str = "Asia/Kolkata"
    is_active: bool = True
    created_at: datetime | None = None


@dataclass(slots=True)
class AdministratorRecord:
    id: UUID
    email: str
    display_name: str
    password_hash: str
    is_active: bool = True
    created_at: datetime | None = None


@dataclass(slots=True)
class WorkspaceMembershipRecord:
    id: UUID
    administrator_id: UUID
    workspace_id: UUID
    role: str = "workspace_admin"
    status: MembershipStatus = "active"
    created_at: datetime | None = None
    revoked_at: datetime | None = None


@dataclass(slots=True)
class AuthSessionRecord:
    id: UUID
    administrator_id: UUID
    workspace_id: UUID
    status: SessionStatus = "active"
    created_at: datetime | None = None
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    revoked_reason: str | None = None


@dataclass(slots=True)
class RefreshTokenRecord:
    id: UUID
    session_id: UUID
    token_hash: str
    expires_at: datetime
    parent_token_id: UUID | None = None
    is_used: bool = False
    is_revoked: bool = False
    created_at: datetime | None = None
    used_at: datetime | None = None
    revoked_at: datetime | None = None


@dataclass(slots=True)
class AuditEventRecord:
    id: UUID
    event_type: str
    outcome: AuditOutcome
    created_at: datetime
    actor_administrator_id: UUID | None = None
    workspace_id: UUID | None = None
    request_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class WorkspaceContext:
    """Server-derived authorization context attached to authenticated requests."""

    admin_id: UUID
    email: str
    display_name: str
    workspace_id: UUID
    workspace_name: str
    role: str
    session_id: UUID


class AdministratorRepository(Protocol):
    def get_by_id(self, admin_id: UUID) -> AdministratorRecord | None: ...
    def get_by_email(self, normalized_email: str) -> AdministratorRecord | None: ...
    def create(self, admin: AdministratorRecord) -> AdministratorRecord: ...


class WorkspaceRepository(Protocol):
    def get_by_id(self, workspace_id: UUID) -> WorkspaceRecord | None: ...
    def create(self, workspace: WorkspaceRecord) -> WorkspaceRecord: ...


class MembershipRepository(Protocol):
    def get_active_for_admin(
        self, admin_id: UUID
    ) -> WorkspaceMembershipRecord | None: ...
    def get_for_admin_and_workspace(
        self, admin_id: UUID, workspace_id: UUID
    ) -> WorkspaceMembershipRecord | None: ...
    def create(
        self, membership: WorkspaceMembershipRecord
    ) -> WorkspaceMembershipRecord: ...
    def revoke(
        self, membership_id: UUID, *, revoked_at: datetime
    ) -> None: ...


class SessionRepository(Protocol):
    def create(self, session: AuthSessionRecord) -> AuthSessionRecord: ...
    def get_by_id(self, session_id: UUID) -> AuthSessionRecord | None: ...
    def revoke(
        self, session_id: UUID, *, reason: str, revoked_at: datetime
    ) -> None: ...


class RefreshTokenRepository(Protocol):
    def create(self, token: RefreshTokenRecord) -> RefreshTokenRecord: ...
    def get_by_hash(self, token_hash: str) -> RefreshTokenRecord | None: ...
    def mark_used(self, token_id: UUID, *, used_at: datetime) -> None: ...
    def revoke_all_for_session(
        self, session_id: UUID, *, revoked_at: datetime
    ) -> None: ...


class AuditEventRepository(Protocol):
    def record(self, event: AuditEventRecord) -> AuditEventRecord: ...
