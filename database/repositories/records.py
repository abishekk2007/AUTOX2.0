"""Domain record dataclasses matching backend/app/auth/interfaces.py."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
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
