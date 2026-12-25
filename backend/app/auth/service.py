"""Authentication service: login, refresh rotation, logout, and provisioning."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from .exceptions import (
    InvalidCredentialsError,
    InvalidTokenError,
    RateLimitExceededError,
    RefreshTokenReplayError,
    TokenExpiredError,
)
from .interfaces import (
    AdministratorRecord,
    AdministratorRepository,
    AuditEventRecord,
    AuditEventRepository,
    AuditOutcome,
    AuthSessionRecord,
    MembershipRepository,
    RefreshTokenRecord,
    RefreshTokenRepository,
    SessionRepository,
    WorkspaceContext,
    WorkspaceMembershipRecord,
    WorkspaceRepository,
)
from .jwt import AccessTokenClaims, JWTService
from .passwords import PasswordService
from .rate_limit import InMemoryLoginRateLimiter
from .tokens import generate_csrf_token, generate_opaque_token, hash_token


@dataclass(frozen=True, slots=True)
class IssuedAuthBundle:
    """Result of a successful login or refresh operation."""

    access_token: str
    refresh_token: str
    csrf_token: str
    expires_in: int
    context: WorkspaceContext


class AuthenticationService:
    """Coordinates Argon2id verification, PyJWT issuance, refresh rotation, and audit logs."""

    def __init__(
        self,
        *,
        admins: AdministratorRepository,
        workspaces: WorkspaceRepository,
        memberships: MembershipRepository,
        sessions: SessionRepository,
        refresh_tokens: RefreshTokenRepository,
        audit_events: AuditEventRepository,
        password_service: PasswordService,
        jwt_service: JWTService,
        rate_limiter: InMemoryLoginRateLimiter,
        refresh_token_expire_days: int = 7,
        access_token_expire_minutes: int = 15,
        token_pepper: str | None = None,
        atomic_refresh_fn: Callable[..., IssuedAuthBundle] | None = None,
    ) -> None:
        self._admins = admins
        self._workspaces = workspaces
        self._memberships = memberships
        self._sessions = sessions
        self._refresh_tokens = refresh_tokens
        self._audit = audit_events
        self._passwords = password_service
        self._jwt = jwt_service
        self._rate_limiter = rate_limiter
        self._refresh_ttl = timedelta(days=refresh_token_expire_days)
        self._access_ttl_seconds = access_token_expire_minutes * 60
        self._token_pepper = token_pepper
        self._atomic_refresh_fn = atomic_refresh_fn

    def _emit_audit(
        self,
        *,
        event_type: str,
        outcome: AuditOutcome,
        now: datetime,
        actor_admin_id: UUID | None = None,
        workspace_id: UUID | None = None,
        request_id: str | None = None,
        metadata: dict | None = None,
    ) -> None:
        self._audit.record(
            AuditEventRecord(
                id=uuid4(),
                event_type=event_type,
                outcome=outcome,
                created_at=now,
                actor_administrator_id=actor_admin_id,
                workspace_id=workspace_id,
                request_id=request_id,
                metadata=dict(metadata or {}),
            )
        )

    def provision_administrator(
        self,
        *,
        email: str,
        display_name: str,
        password: str,
        workspace_id: UUID,
        role: str = "workspace_admin",
        request_id: str | None = None,
        now: datetime | None = None,
    ) -> tuple[AdministratorRecord, WorkspaceMembershipRecord]:
        """Securely provision an administrator assigned to an existing workspace."""
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        normalized_email = email.strip().lower()
        workspace = self._workspaces.get_by_id(workspace_id)
        if workspace is None or not workspace.is_active:
            raise InvalidCredentialsError("Target workspace is missing or inactive.")

        if self._admins.get_by_email(normalized_email) is not None:
            raise InvalidCredentialsError("Administrator email is already registered.")

        password_hash = self._passwords.hash_password(password)
        admin = AdministratorRecord(
            id=uuid4(),
            email=normalized_email,
            display_name=display_name.strip(),
            password_hash=password_hash,
            is_active=True,
            created_at=current,
        )
        self._admins.create(admin)

        membership = WorkspaceMembershipRecord(
            id=uuid4(),
            administrator_id=admin.id,
            workspace_id=workspace.id,
            role=role,
            status="active",
            created_at=current,
        )
        self._memberships.create(membership)

        self._emit_audit(
            event_type="admin.provisioned",
            outcome="success",
            now=current,
            actor_admin_id=admin.id,
            workspace_id=workspace.id,
            request_id=request_id,
            metadata={"role": role},
        )
        return admin, membership

    def login(
        self,
        *,
        email: str,
        password: str,
        client_ip: str = "unknown",
        request_id: str | None = None,
        now: datetime | None = None,
    ) -> IssuedAuthBundle:
        """Authenticate an administrator and create a session with rotating refresh token."""
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        normalized_email = (email or "").strip().lower()
        rate_key = f"{normalized_email}|{client_ip}"

        if self._rate_limiter.is_rate_limited(rate_key, now=current):
            self._emit_audit(
                event_type="auth.login.failed",
                outcome="denied",
                now=current,
                request_id=request_id,
                metadata={"reason": "rate_limited"},
            )
            raise RateLimitExceededError("Too many login attempts. Please try again later.")

        admin = self._admins.get_by_email(normalized_email)
        if admin is None:
            # Equalize Argon2id work to prevent timing-based account enumeration
            self._passwords.verify_dummy(password)
            self._rate_limiter.record_failure(rate_key, now=current)
            self._emit_audit(
                event_type="auth.login.failed",
                outcome="failure",
                now=current,
                request_id=request_id,
                metadata={"reason": "invalid_credentials"},
            )
            raise InvalidCredentialsError("Invalid credentials.")

        if not self._passwords.verify_password(admin.password_hash, password):
            self._rate_limiter.record_failure(rate_key, now=current)
            self._emit_audit(
                event_type="auth.login.failed",
                outcome="failure",
                now=current,
                actor_admin_id=admin.id,
                request_id=request_id,
                metadata={"reason": "invalid_credentials"},
            )
            raise InvalidCredentialsError("Invalid credentials.")

        if not admin.is_active:
            self._rate_limiter.record_failure(rate_key, now=current)
            self._emit_audit(
                event_type="auth.login.failed",
                outcome="denied",
                now=current,
                actor_admin_id=admin.id,
                request_id=request_id,
                metadata={"reason": "admin_disabled"},
            )
            raise InvalidCredentialsError("Invalid credentials.")

        membership = self._memberships.get_active_for_admin(admin.id)
        if membership is None or membership.status != "active":
            self._rate_limiter.record_failure(rate_key, now=current)
            self._emit_audit(
                event_type="auth.login.failed",
                outcome="denied",
                now=current,
                actor_admin_id=admin.id,
                request_id=request_id,
                metadata={"reason": "no_active_membership"},
            )
            raise InvalidCredentialsError("Invalid credentials.")

        workspace = self._workspaces.get_by_id(membership.workspace_id)
        if workspace is None or not workspace.is_active:
            self._rate_limiter.record_failure(rate_key, now=current)
            self._emit_audit(
                event_type="auth.login.failed",
                outcome="denied",
                now=current,
                actor_admin_id=admin.id,
                workspace_id=membership.workspace_id,
                request_id=request_id,
                metadata={"reason": "workspace_inactive"},
            )
            raise InvalidCredentialsError("Invalid credentials.")

        self._rate_limiter.reset(rate_key)

        session = AuthSessionRecord(
            id=uuid4(),
            administrator_id=admin.id,
            workspace_id=workspace.id,
            status="active",
            created_at=current,
            expires_at=current + self._refresh_ttl,
        )
        self._sessions.create(session)

        raw_refresh = generate_opaque_token()
        refresh_record = RefreshTokenRecord(
            id=uuid4(),
            session_id=session.id,
            token_hash=hash_token(raw_refresh, pepper=self._token_pepper),
            created_at=current,
            expires_at=current + self._refresh_ttl,
        )
        self._refresh_tokens.create(refresh_record)

        access_token, _ = self._jwt.create_access_token(
            admin_id=admin.id,
            workspace_id=workspace.id,
            session_id=session.id,
            role=membership.role,
            now=current,
        )
        csrf_token = generate_csrf_token(
            signing_key=self._jwt._secret_key, session_id=session.id
        )

        self._emit_audit(
            event_type="auth.login.success",
            outcome="success",
            now=current,
            actor_admin_id=admin.id,
            workspace_id=workspace.id,
            request_id=request_id,
            metadata={"session_id": str(session.id)},
        )

        return IssuedAuthBundle(
            access_token=access_token,
            refresh_token=raw_refresh,
            csrf_token=csrf_token,
            expires_in=self._access_ttl_seconds,
            context=WorkspaceContext(
                admin_id=admin.id,
                email=admin.email,
                display_name=admin.display_name,
                workspace_id=workspace.id,
                workspace_name=workspace.name,
                role=membership.role,
                session_id=session.id,
            ),
        )

    def refresh(
        self,
        *,
        raw_refresh_token: str,
        request_id: str | None = None,
        now: datetime | None = None,
    ) -> IssuedAuthBundle:
        """Rotate a valid refresh token or revoke the session family on replay."""
        if self._atomic_refresh_fn is not None:
            return self._atomic_refresh_fn(
                raw_refresh_token=raw_refresh_token,
                request_id=request_id,
                now=now,
            )

        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        if not raw_refresh_token:
            raise InvalidTokenError("Refresh token is missing.")

        token_digest = hash_token(raw_refresh_token, pepper=self._token_pepper)
        stored = self._refresh_tokens.get_by_hash(token_digest)
        if stored is None:
            raise InvalidTokenError("Refresh token is invalid.")

        session = self._sessions.get_by_id(stored.session_id)
        if session is None:
            raise InvalidTokenError("Session does not exist.")

        # Replay detection: if token was already used or revoked, revoke the whole session
        if stored.is_used or stored.is_revoked:
            self._sessions.revoke(
                session.id, reason="refresh_token_replay", revoked_at=current
            )
            self._refresh_tokens.revoke_all_for_session(session.id, revoked_at=current)
            self._emit_audit(
                event_type="auth.session.revoked",
                outcome="denied",
                now=current,
                actor_admin_id=session.administrator_id,
                workspace_id=session.workspace_id,
                request_id=request_id,
                metadata={
                    "reason": "refresh_token_replay",
                    "session_id": str(session.id),
                },
            )
            raise RefreshTokenReplayError("Refresh token replay detected; session revoked.")

        if session.status != "active":
            raise InvalidTokenError("Session is no longer active.")

        if stored.expires_at <= current or (
            session.expires_at is not None and session.expires_at <= current
        ):
            raise TokenExpiredError("Refresh token has expired.")

        admin = self._admins.get_by_id(session.administrator_id)
        membership = (
            self._memberships.get_for_admin_and_workspace(
                session.administrator_id, session.workspace_id
            )
            if admin is not None
            else None
        )
        workspace = self._workspaces.get_by_id(session.workspace_id)

        if (
            admin is None
            or not admin.is_active
            or membership is None
            or membership.status != "active"
            or workspace is None
            or not workspace.is_active
        ):
            self._sessions.revoke(
                session.id, reason="account_or_membership_inactive", revoked_at=current
            )
            self._refresh_tokens.revoke_all_for_session(session.id, revoked_at=current)
            self._emit_audit(
                event_type="auth.session.revoked",
                outcome="denied",
                now=current,
                actor_admin_id=session.administrator_id,
                workspace_id=session.workspace_id,
                request_id=request_id,
                metadata={"reason": "account_or_membership_inactive"},
            )
            raise InvalidTokenError("Administrator or workspace membership is inactive.")

        # Mark old token used and issue rotated child token
        self._refresh_tokens.mark_used(stored.id, used_at=current)
        new_raw_refresh = generate_opaque_token()
        new_refresh = RefreshTokenRecord(
            id=uuid4(),
            session_id=session.id,
            token_hash=hash_token(new_raw_refresh, pepper=self._token_pepper),
            parent_token_id=stored.id,
            created_at=current,
            expires_at=min(current + self._refresh_ttl, session.expires_at or current + self._refresh_ttl),
        )
        self._refresh_tokens.create(new_refresh)

        access_token, _ = self._jwt.create_access_token(
            admin_id=admin.id,
            workspace_id=workspace.id,
            session_id=session.id,
            role=membership.role,
            now=current,
        )
        csrf_token = generate_csrf_token(
            signing_key=self._jwt._secret_key, session_id=session.id
        )

        self._emit_audit(
            event_type="auth.refresh",
            outcome="success",
            now=current,
            actor_admin_id=admin.id,
            workspace_id=workspace.id,
            request_id=request_id,
            metadata={"session_id": str(session.id)},
        )

        return IssuedAuthBundle(
            access_token=access_token,
            refresh_token=new_raw_refresh,
            csrf_token=csrf_token,
            expires_in=self._access_ttl_seconds,
            context=WorkspaceContext(
                admin_id=admin.id,
                email=admin.email,
                display_name=admin.display_name,
                workspace_id=workspace.id,
                workspace_name=workspace.name,
                role=membership.role,
                session_id=session.id,
            ),
        )

    def logout(
        self,
        *,
        session_id: UUID,
        request_id: str | None = None,
        now: datetime | None = None,
    ) -> None:
        """Revoke an active session and all its refresh tokens."""
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        session = self._sessions.get_by_id(session_id)
        if session is None:
            raise InvalidTokenError("Session not found.")

        self._sessions.revoke(session.id, reason="logout", revoked_at=current)
        self._refresh_tokens.revoke_all_for_session(session.id, revoked_at=current)

        self._emit_audit(
            event_type="auth.logout",
            outcome="success",
            now=current,
            actor_admin_id=session.administrator_id,
            workspace_id=session.workspace_id,
            request_id=request_id,
            metadata={"session_id": str(session.id)},
        )

    def validate_access_token(
        self,
        token: str,
        *,
        now: datetime | None = None,
    ) -> WorkspaceContext:
        """Validate JWT and verify session, admin, membership, and workspace are active."""
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        claims: AccessTokenClaims = self._jwt.decode_access_token(token)

        session = self._sessions.get_by_id(claims.session_id)
        if (
            session is None
            or session.status != "active"
            or (session.expires_at is not None and session.expires_at <= current)
        ):
            raise InvalidTokenError("Session is revoked or inactive.")

        admin = self._admins.get_by_id(claims.admin_id)
        if admin is None or not admin.is_active:
            raise InvalidTokenError("Administrator account is inactive.")

        # Derive membership from DB/repository — never trust workspace_id without active membership
        membership = self._memberships.get_for_admin_and_workspace(
            admin.id, claims.workspace_id
        )
        if membership is None or membership.status != "active":
            raise InvalidTokenError("Workspace membership is revoked or missing.")

        workspace = self._workspaces.get_by_id(membership.workspace_id)
        if workspace is None or not workspace.is_active:
            raise InvalidTokenError("Workspace is inactive.")

        return WorkspaceContext(
            admin_id=admin.id,
            email=admin.email,
            display_name=admin.display_name,
            workspace_id=workspace.id,
            workspace_name=workspace.name,
            role=membership.role,
            session_id=session.id,
        )
