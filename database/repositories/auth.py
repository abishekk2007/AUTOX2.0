"""SQLAlchemy PostgreSQL repository implementations for Phase 2 authentication."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from database.connection import DatabaseManager
from database.models.auth import (
    Administrator,
    AuditEvent,
    AuthenticationSession,
    RefreshToken,
    Workspace,
    WorkspaceMembership,
)
from database.repositories.records import (
    AdministratorRecord,
    AuditEventRecord,
    AuthSessionRecord,
    RefreshTokenRecord,
    WorkspaceMembershipRecord,
    WorkspaceRecord,
)


class RefreshTokenReplayDetectedError(RuntimeError):
    """Raised when a used or revoked refresh token is presented (session family revoked)."""


class InvalidRefreshTokenError(RuntimeError):
    """Raised when a refresh token is missing, expired, or belongs to an inactive session."""


def _to_workspace_record(row: Workspace) -> WorkspaceRecord:
    return WorkspaceRecord(
        id=row.id,
        slug=row.slug,
        name=row.name,
        timezone=row.timezone,
        is_active=row.is_active,
        created_at=row.created_at,
    )


def _to_admin_record(row: Administrator) -> AdministratorRecord:
    return AdministratorRecord(
        id=row.id,
        email=row.email,
        display_name=row.display_name,
        password_hash=row.password_hash,
        is_active=row.is_active,
        created_at=row.created_at,
    )


def _to_membership_record(row: WorkspaceMembership) -> WorkspaceMembershipRecord:
    return WorkspaceMembershipRecord(
        id=row.id,
        administrator_id=row.administrator_id,
        workspace_id=row.workspace_id,
        role=row.role,
        status=row.status,  # type: ignore[arg-type]
        created_at=row.created_at,
        revoked_at=row.revoked_at,
    )


def _to_session_record(row: AuthenticationSession) -> AuthSessionRecord:
    return AuthSessionRecord(
        id=row.id,
        administrator_id=row.administrator_id,
        workspace_id=row.workspace_id,
        status=row.status,  # type: ignore[arg-type]
        created_at=row.created_at,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
        revoked_reason=row.revoked_reason,
    )


def _to_refresh_token_record(row: RefreshToken) -> RefreshTokenRecord:
    return RefreshTokenRecord(
        id=row.id,
        session_id=row.session_id,
        token_hash=row.token_hash,
        expires_at=row.expires_at,
        parent_token_id=row.parent_token_id,
        is_used=row.is_used,
        is_revoked=row.is_revoked,
        created_at=row.created_at,
        used_at=row.used_at,
        revoked_at=row.revoked_at,
    )


def _to_audit_record(row: AuditEvent) -> AuditEventRecord:
    return AuditEventRecord(
        id=row.id,
        event_type=row.event_type,
        outcome=row.outcome,  # type: ignore[arg-type]
        created_at=row.created_at,
        actor_administrator_id=row.actor_administrator_id,
        workspace_id=row.workspace_id,
        request_id=row.request_id,
        metadata=dict(row.metadata_json or {}),
    )


class SqlAlchemyWorkspaceRepository:
    """PostgreSQL repository for isolated workspaces."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, workspace_id: UUID) -> WorkspaceRecord | None:
        row = self._session.get(Workspace, workspace_id)
        return _to_workspace_record(row) if row is not None else None

    def get_by_slug(self, slug: str) -> WorkspaceRecord | None:
        stmt = select(Workspace).where(Workspace.slug == slug)
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_workspace_record(row) if row is not None else None

    def create(self, workspace: Any) -> WorkspaceRecord:
        row = Workspace(
            id=workspace.id,
            slug=workspace.slug,
            name=workspace.name,
            timezone=workspace.timezone,
            is_active=workspace.is_active,
        )
        if workspace.created_at is not None:
            row.created_at = workspace.created_at
        self._session.add(row)
        self._session.flush()
        return _to_workspace_record(row)


class SqlAlchemyAdministratorRepository:
    """PostgreSQL repository for administrator accounts."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, admin_id: UUID) -> AdministratorRecord | None:
        row = self._session.get(Administrator, admin_id)
        return _to_admin_record(row) if row is not None else None

    def get_by_email(self, normalized_email: str) -> AdministratorRecord | None:
        cleaned = normalized_email.strip().lower()
        stmt = select(Administrator).where(func.lower(Administrator.email) == cleaned)
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_admin_record(row) if row is not None else None

    def create(self, admin: Any) -> AdministratorRecord:
        row = Administrator(
            id=admin.id,
            email=admin.email.strip().lower(),
            display_name=admin.display_name,
            password_hash=admin.password_hash,
            is_active=admin.is_active,
        )
        if admin.created_at is not None:
            row.created_at = admin.created_at
        self._session.add(row)
        self._session.flush()
        return _to_admin_record(row)


class SqlAlchemyMembershipRepository:
    """PostgreSQL repository for administrator-workspace memberships."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_active_for_admin(self, admin_id: UUID) -> WorkspaceMembershipRecord | None:
        stmt = select(WorkspaceMembership).where(
            WorkspaceMembership.administrator_id == admin_id,
            WorkspaceMembership.status == "active",
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_membership_record(row) if row is not None else None

    def get_for_admin_and_workspace(
        self, admin_id: UUID, workspace_id: UUID
    ) -> WorkspaceMembershipRecord | None:
        stmt = select(WorkspaceMembership).where(
            WorkspaceMembership.administrator_id == admin_id,
            WorkspaceMembership.workspace_id == workspace_id,
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_membership_record(row) if row is not None else None

    def create(self, membership: Any) -> WorkspaceMembershipRecord:
        row = WorkspaceMembership(
            id=membership.id,
            administrator_id=membership.administrator_id,
            workspace_id=membership.workspace_id,
            role=membership.role,
            status=membership.status,
            revoked_at=membership.revoked_at,
        )
        if membership.created_at is not None:
            row.created_at = membership.created_at
        self._session.add(row)
        self._session.flush()
        return _to_membership_record(row)

    def revoke(self, membership_id: UUID, *, revoked_at: datetime) -> None:
        stmt = (
            update(WorkspaceMembership)
            .where(WorkspaceMembership.id == membership_id)
            .values(status="revoked", revoked_at=revoked_at)
        )
        self._session.execute(stmt)
        self._session.flush()


class SqlAlchemySessionRepository:
    """PostgreSQL repository for authentication sessions."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, session_record: Any) -> AuthSessionRecord:
        row = AuthenticationSession(
            id=session_record.id,
            administrator_id=session_record.administrator_id,
            workspace_id=session_record.workspace_id,
            status=session_record.status,
            expires_at=session_record.expires_at,
            revoked_at=session_record.revoked_at,
            revoked_reason=session_record.revoked_reason,
        )
        if session_record.created_at is not None:
            row.created_at = session_record.created_at
        self._session.add(row)
        self._session.flush()
        return _to_session_record(row)

    def get_by_id(
        self, session_id: UUID, *, for_update: bool = False
    ) -> AuthSessionRecord | None:
        stmt = select(AuthenticationSession).where(AuthenticationSession.id == session_id)
        if for_update:
            stmt = stmt.with_for_update()
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_session_record(row) if row is not None else None

    def revoke(self, session_id: UUID, *, reason: str, revoked_at: datetime) -> None:
        stmt = (
            update(AuthenticationSession)
            .where(AuthenticationSession.id == session_id)
            .values(status="revoked", revoked_reason=reason, revoked_at=revoked_at)
        )
        self._session.execute(stmt)
        self._session.flush()


class SqlAlchemyRefreshTokenRepository:
    """PostgreSQL repository for hashed rotating refresh tokens."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create(self, token: Any) -> RefreshTokenRecord:
        row = RefreshToken(
            id=token.id,
            session_id=token.session_id,
            token_hash=token.token_hash,
            parent_token_id=token.parent_token_id,
            is_used=token.is_used,
            is_revoked=token.is_revoked,
            expires_at=token.expires_at,
            used_at=token.used_at,
            revoked_at=token.revoked_at,
        )
        if token.created_at is not None:
            row.created_at = token.created_at
        self._session.add(row)
        self._session.flush()
        return _to_refresh_token_record(row)

    def get_by_hash(
        self, token_hash: str, *, for_update: bool = False
    ) -> RefreshTokenRecord | None:
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        if for_update:
            stmt = stmt.with_for_update()
        row = self._session.execute(stmt).scalar_one_or_none()
        return _to_refresh_token_record(row) if row is not None else None

    def mark_used(self, token_id: UUID, *, used_at: datetime) -> None:
        stmt = (
            update(RefreshToken)
            .where(RefreshToken.id == token_id)
            .values(is_used=True, used_at=used_at)
        )
        self._session.execute(stmt)
        self._session.flush()

    def revoke_all_for_session(self, session_id: UUID, *, revoked_at: datetime) -> None:
        stmt = (
            update(RefreshToken)
            .where(RefreshToken.session_id == session_id)
            .values(is_revoked=True, revoked_at=revoked_at)
        )
        self._session.execute(stmt)
        self._session.flush()


class SqlAlchemyAuditEventRepository:
    """Append-only PostgreSQL repository for security audit events."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def record(self, event: Any) -> AuditEventRecord:
        row = AuditEvent(
            id=event.id,
            actor_administrator_id=event.actor_administrator_id,
            workspace_id=event.workspace_id,
            event_type=event.event_type,
            outcome=event.outcome,
            request_id=event.request_id,
            metadata_json=dict(event.metadata or {}),
            created_at=event.created_at,
        )
        self._session.add(row)
        self._session.flush()
        return _to_audit_record(row)


def rotate_refresh_token_atomic(
    db_manager: DatabaseManager,
    *,
    presented_token_hash: str,
    new_token_hash: str,
    new_expires_at: datetime,
    request_id: str | None = None,
    now: datetime | None = None,
) -> tuple[AuthSessionRecord, RefreshTokenRecord]:
    """Atomically rotate a refresh token with SELECT ... FOR UPDATE locking.

    On replay detection (is_used or is_revoked), revokes the session and all
    its refresh tokens, logs an audit event, commits the revocation, and
    raises RefreshTokenReplayDetectedError.
    """
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    replay_detected = False

    with db_manager.session() as db_session:
        token_repo = SqlAlchemyRefreshTokenRepository(db_session)
        session_repo = SqlAlchemySessionRepository(db_session)
        audit_repo = SqlAlchemyAuditEventRepository(db_session)

        stored = token_repo.get_by_hash(presented_token_hash, for_update=True)
        if stored is None:
            raise InvalidRefreshTokenError("Refresh token not found.")

        auth_session = session_repo.get_by_id(stored.session_id, for_update=True)
        if auth_session is None:
            raise InvalidRefreshTokenError("Parent authentication session not found.")

        if stored.is_used or stored.is_revoked:
            session_repo.revoke(
                auth_session.id,
                reason="refresh_token_replay",
                revoked_at=current,
            )
            token_repo.revoke_all_for_session(auth_session.id, revoked_at=current)
            audit_repo.record(
                AuditEventRecord(
                    id=uuid4(),
                    event_type="auth.session.revoked",
                    outcome="denied",
                    created_at=current,
                    actor_administrator_id=auth_session.administrator_id,
                    workspace_id=auth_session.workspace_id,
                    request_id=request_id,
                    metadata={
                        "reason": "refresh_token_replay",
                        "session_id": str(auth_session.id),
                    },
                )
            )
            replay_detected = True
        else:
            if auth_session.status != "active" or (
                auth_session.expires_at is not None and auth_session.expires_at <= current
            ):
                raise InvalidRefreshTokenError("Authentication session is inactive or expired.")
            if stored.expires_at <= current:
                raise InvalidRefreshTokenError("Refresh token is expired.")

            token_repo.mark_used(stored.id, used_at=current)
            rotated = token_repo.create(
                RefreshTokenRecord(
                    id=uuid4(),
                    session_id=auth_session.id,
                    token_hash=new_token_hash,
                    parent_token_id=stored.id,
                    created_at=current,
                    expires_at=min(new_expires_at, auth_session.expires_at or new_expires_at),
                )
            )
            audit_repo.record(
                AuditEventRecord(
                    id=uuid4(),
                    event_type="auth.refresh",
                    outcome="success",
                    created_at=current,
                    actor_administrator_id=auth_session.administrator_id,
                    workspace_id=auth_session.workspace_id,
                    request_id=request_id,
                    metadata={"session_id": str(auth_session.id)},
                )
            )
            return auth_session, rotated

    if replay_detected:
        raise RefreshTokenReplayDetectedError(
            "Refresh token replay detected; session family has been revoked."
        )

    raise InvalidRefreshTokenError("Unable to rotate refresh token.")
