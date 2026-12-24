"""In-memory repository test doubles for database-independent Phase 2 unit tests."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from backend.app.auth.interfaces import (
    AdministratorRecord,
    AuditEventRecord,
    AuthSessionRecord,
    RefreshTokenRecord,
    WorkspaceMembershipRecord,
    WorkspaceRecord,
)


@dataclass
class SyntheticWorkspaceResource:
    """Synthetic workspace-owned entity for testing WorkspaceScopedRepository."""

    id: UUID
    workspace_id: UUID
    label: str


class InMemoryAuthStore:
    """Cohesive in-memory test double implementing all Phase 2 repository protocols."""

    def __init__(self) -> None:
        self.admins: dict[UUID, AdministratorRecord] = {}
        self.workspaces: dict[UUID, WorkspaceRecord] = {}
        self.memberships: dict[UUID, WorkspaceMembershipRecord] = {}
        self.sessions: dict[UUID, AuthSessionRecord] = {}
        self.refresh_tokens: dict[UUID, RefreshTokenRecord] = {}
        self.audit_events: list[AuditEventRecord] = []

    # AdministratorRepository
    def get_by_id(self, admin_id: UUID) -> AdministratorRecord | None:
        return self.admins.get(admin_id)

    def get_by_email(self, normalized_email: str) -> AdministratorRecord | None:
        for admin in self.admins.values():
            if admin.email == normalized_email:
                return admin
        return None

    def create_admin(self, admin: AdministratorRecord) -> AdministratorRecord:
        self.admins[admin.id] = admin
        return admin


class InMemoryAdminRepo:
    def __init__(self, store: InMemoryAuthStore) -> None:
        self._store = store

    def get_by_id(self, admin_id: UUID) -> AdministratorRecord | None:
        return self._store.admins.get(admin_id)

    def get_by_email(self, normalized_email: str) -> AdministratorRecord | None:
        return self._store.get_by_email(normalized_email)

    def create(self, admin: AdministratorRecord) -> AdministratorRecord:
        return self._store.create_admin(admin)


class InMemoryWorkspaceRepo:
    def __init__(self, store: InMemoryAuthStore) -> None:
        self._store = store

    def get_by_id(self, workspace_id: UUID) -> WorkspaceRecord | None:
        return self._store.workspaces.get(workspace_id)

    def create(self, workspace: WorkspaceRecord) -> WorkspaceRecord:
        self._store.workspaces[workspace.id] = workspace
        return workspace


class InMemoryMembershipRepo:
    def __init__(self, store: InMemoryAuthStore) -> None:
        self._store = store

    def get_active_for_admin(
        self, admin_id: UUID
    ) -> WorkspaceMembershipRecord | None:
        for m in self._store.memberships.values():
            if m.administrator_id == admin_id and m.status == "active":
                return m
        return None

    def get_for_admin_and_workspace(
        self, admin_id: UUID, workspace_id: UUID
    ) -> WorkspaceMembershipRecord | None:
        for m in self._store.memberships.values():
            if m.administrator_id == admin_id and m.workspace_id == workspace_id:
                return m
        return None

    def create(
        self, membership: WorkspaceMembershipRecord
    ) -> WorkspaceMembershipRecord:
        self._store.memberships[membership.id] = membership
        return membership

    def revoke(self, membership_id: UUID, *, revoked_at: datetime) -> None:
        m = self._store.memberships.get(membership_id)
        if m is not None:
            m.status = "revoked"
            m.revoked_at = revoked_at


class InMemorySessionRepo:
    def __init__(self, store: InMemoryAuthStore) -> None:
        self._store = store

    def create(self, session: AuthSessionRecord) -> AuthSessionRecord:
        self._store.sessions[session.id] = session
        return session

    def get_by_id(self, session_id: UUID) -> AuthSessionRecord | None:
        return self._store.sessions.get(session_id)

    def revoke(
        self, session_id: UUID, *, reason: str, revoked_at: datetime
    ) -> None:
        s = self._store.sessions.get(session_id)
        if s is not None:
            s.status = "revoked"
            s.revoked_reason = reason
            s.revoked_at = revoked_at


class InMemoryRefreshTokenRepo:
    def __init__(self, store: InMemoryAuthStore) -> None:
        self._store = store

    def create(self, token: RefreshTokenRecord) -> RefreshTokenRecord:
        self._store.refresh_tokens[token.id] = token
        return token

    def get_by_hash(self, token_hash: str) -> RefreshTokenRecord | None:
        for token in self._store.refresh_tokens.values():
            if token.token_hash == token_hash:
                return token
        return None

    def mark_used(self, token_id: UUID, *, used_at: datetime) -> None:
        token = self._store.refresh_tokens.get(token_id)
        if token is not None:
            token.is_used = True
            token.used_at = used_at

    def revoke_all_for_session(
        self, session_id: UUID, *, revoked_at: datetime
    ) -> None:
        for token in self._store.refresh_tokens.values():
            if token.session_id == session_id:
                token.is_revoked = True
                token.revoked_at = revoked_at


class InMemoryAuditRepo:
    def __init__(self, store: InMemoryAuthStore) -> None:
        self._store = store

    def record(self, event: AuditEventRecord) -> AuditEventRecord:
        self._store.audit_events.append(event)
        return event
