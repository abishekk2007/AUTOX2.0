"""PostgreSQL repository integration bridge for `database-reports` (`f2293f1`).

This module connects `backend/app/auth/` services to the canonical SQLAlchemy
repositories in `database.repositories.auth` without requiring `database/` to be
merged into `backend-extension` prematurely.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import importlib
from typing import Any
from uuid import uuid4

from ..core.config import Settings
from .exceptions import (
    AuthConfigurationError,
    InvalidTokenError,
    RefreshTokenReplayError,
    TokenExpiredError,
)
from .interfaces import AuditEventRecord, WorkspaceContext
from .jwt import JWTService
from .passwords import PasswordService
from .rate_limit import InMemoryLoginRateLimiter, LoginRateLimiter
from .service import AuthenticationService, IssuedAuthBundle
from .tokens import generate_csrf_token, generate_opaque_token, hash_token
from .workspace import WorkspaceAuthorizationService


@dataclass(frozen=True, slots=True)
class DatabaseAuthModule:
    """Typed view of `database.repositories.auth` symbols."""

    workspace_repo_cls: type[Any]
    admin_repo_cls: type[Any]
    membership_repo_cls: type[Any]
    session_repo_cls: type[Any]
    refresh_token_repo_cls: type[Any]
    audit_repo_cls: type[Any]
    rotate_refresh_token_atomic: Callable[..., Any] | None = None
    replay_error_cls: type[Exception] | None = None
    invalid_refresh_error_cls: type[Exception] | None = None


def load_database_auth_module() -> DatabaseAuthModule:
    """Dynamically import `database.repositories.auth` when available."""
    try:
        mod = importlib.import_module("database.repositories.auth")
    except ModuleNotFoundError as exc:
        raise AuthConfigurationError(
            "PostgreSQL repository package `database.repositories.auth` is not "
            "available in this branch yet. Integrate `database-reports` first."
        ) from exc

    return DatabaseAuthModule(
        workspace_repo_cls=mod.SqlAlchemyWorkspaceRepository,
        admin_repo_cls=mod.SqlAlchemyAdministratorRepository,
        membership_repo_cls=mod.SqlAlchemyMembershipRepository,
        session_repo_cls=mod.SqlAlchemySessionRepository,
        refresh_token_repo_cls=mod.SqlAlchemyRefreshTokenRepository,
        audit_repo_cls=mod.SqlAlchemyAuditEventRepository,
        rotate_refresh_token_atomic=getattr(mod, "rotate_refresh_token_atomic", None),
        replay_error_cls=getattr(mod, "RefreshTokenReplayDetectedError", None),
        invalid_refresh_error_cls=getattr(mod, "InvalidRefreshTokenError", None),
    )


def build_jwt_service(settings: Settings) -> JWTService:
    """Construct JWTService from validated application Settings."""
    secret = (
        settings.jwt_secret_key.get_secret_value()
        if settings.jwt_secret_key is not None
        else ""
    )
    return JWTService(
        secret_key=secret,
        algorithm=settings.jwt_algorithm,
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
        access_token_expire_minutes=settings.access_token_expire_minutes,
    )


def build_password_service(settings: Settings) -> PasswordService:
    """Construct PasswordService from validated application Settings."""
    return PasswordService(min_length=settings.password_min_length)


def build_postgres_auth_services(
    db_session: Any,
    *,
    settings: Settings,
    db_manager: Any | None = None,
    rate_limiter: LoginRateLimiter | None = None,
    db_module: DatabaseAuthModule | None = None,
    token_pepper: str | None = None,
) -> tuple[AuthenticationService, WorkspaceAuthorizationService]:
    """Bind `AuthenticationService` and `WorkspaceAuthorizationService` to SQLAlchemy repos.

    When `db_manager` is supplied, `AuthenticationService.refresh()` automatically
    delegates to `rotate_refresh_with_postgres_lock(...)` so row-locked
    `SELECT ... FOR UPDATE` rotation and replay commit guarantees are active in
    the live authentication flow.
    """
    module = db_module or load_database_auth_module()
    jwt_service = build_jwt_service(settings)
    password_service = build_password_service(settings)
    limiter = rate_limiter or InMemoryLoginRateLimiter(
        max_attempts=settings.login_rate_limit_max_attempts,
        window_seconds=settings.login_rate_limit_window_seconds,
    )

    atomic_refresh_fn: Callable[..., IssuedAuthBundle] | None = None
    if db_manager is not None:

        def _atomic_refresh(
            *,
            raw_refresh_token: str,
            request_id: str | None = None,
            now: datetime | None = None,
        ) -> IssuedAuthBundle:
            return rotate_refresh_with_postgres_lock(
                db_manager=db_manager,
                settings=settings,
                raw_refresh_token=raw_refresh_token,
                request_id=request_id,
                db_module=module,
                token_pepper=token_pepper,
                now=now,
            )

        atomic_refresh_fn = _atomic_refresh

    audit_repo = module.audit_repo_cls(db_session)
    auth_service = AuthenticationService(
        admins=module.admin_repo_cls(db_session),
        workspaces=module.workspace_repo_cls(db_session),
        memberships=module.membership_repo_cls(db_session),
        sessions=module.session_repo_cls(db_session),
        refresh_tokens=module.refresh_token_repo_cls(db_session),
        audit_events=audit_repo,
        password_service=password_service,
        jwt_service=jwt_service,
        rate_limiter=limiter,
        refresh_token_expire_days=settings.refresh_token_expire_days,
        access_token_expire_minutes=settings.access_token_expire_minutes,
        token_pepper=token_pepper,
        atomic_refresh_fn=atomic_refresh_fn,
    )
    authz_service = WorkspaceAuthorizationService(audit_events=audit_repo)
    return auth_service, authz_service


def rotate_refresh_with_postgres_lock(
    *,
    db_manager: Any,
    settings: Settings,
    raw_refresh_token: str,
    request_id: str | None = None,
    db_module: DatabaseAuthModule | None = None,
    token_pepper: str | None = None,
    now: datetime | None = None,
) -> IssuedAuthBundle:
    """Delegate refresh rotation to `database.repositories.auth.rotate_refresh_token_atomic`.

    Must be called outside any outer `db_manager.session()` transaction so that
    replay-triggered session revocation commits cleanly before raising
    `RefreshTokenReplayError`.
    """
    if not raw_refresh_token:
        raise InvalidTokenError("Refresh token is missing.")

    module = db_module or load_database_auth_module()
    if module.rotate_refresh_token_atomic is None:
        raise AuthConfigurationError(
            "Database module does not expose `rotate_refresh_token_atomic`."
        )

    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    presented_hash = hash_token(raw_refresh_token, pepper=token_pepper)
    new_raw_refresh = generate_opaque_token()
    new_hash = hash_token(new_raw_refresh, pepper=token_pepper)
    new_expires_at = current + timedelta(days=settings.refresh_token_expire_days)

    replay_exc_type = module.replay_error_cls or RuntimeError
    invalid_exc_type = module.invalid_refresh_error_cls or RuntimeError
    try:
        auth_session, _ = module.rotate_refresh_token_atomic(
            db_manager,
            presented_token_hash=presented_hash,
            new_token_hash=new_hash,
            new_expires_at=new_expires_at,
            request_id=request_id,
            now=current,
        )
    except replay_exc_type as exc:
        raise RefreshTokenReplayError(
            "Refresh token replay detected; session revoked."
        ) from exc
    except invalid_exc_type as exc:
        msg = str(exc)
        if "expired" in msg.lower():
            raise TokenExpiredError("Refresh token has expired.") from exc
        raise InvalidTokenError(msg or "Refresh token is invalid.") from exc

    # Load active admin, membership, and workspace in a dedicated session
    with db_manager.session() as db_session:
        admin = module.admin_repo_cls(db_session).get_by_id(auth_session.administrator_id)
        membership = module.membership_repo_cls(db_session).get_for_admin_and_workspace(
            auth_session.administrator_id, auth_session.workspace_id
        )
        workspace = module.workspace_repo_cls(db_session).get_by_id(
            auth_session.workspace_id
        )
        inactive = (
            admin is None
            or not admin.is_active
            or membership is None
            or membership.status != "active"
            or workspace is None
            or not workspace.is_active
        )
        if inactive:
            module.session_repo_cls(db_session).revoke(
                auth_session.id,
                reason="account_or_membership_inactive",
                revoked_at=current,
            )
            module.refresh_token_repo_cls(db_session).revoke_all_for_session(
                auth_session.id, revoked_at=current
            )
            module.audit_repo_cls(db_session).record(
                AuditEventRecord(
                    id=uuid4(),
                    event_type="auth.session.revoked",
                    outcome="denied",
                    created_at=current,
                    actor_administrator_id=auth_session.administrator_id,
                    workspace_id=auth_session.workspace_id,
                    request_id=request_id,
                    metadata={"reason": "account_or_membership_inactive"},
                )
            )

    if inactive or admin is None or membership is None or workspace is None:
        raise InvalidTokenError("Administrator or workspace membership is inactive.")

    jwt_service = build_jwt_service(settings)
    access_token, _ = jwt_service.create_access_token(
        admin_id=admin.id,
        workspace_id=workspace.id,
        session_id=auth_session.id,
        role=membership.role,
        now=current,
    )
    return IssuedAuthBundle(
        access_token=access_token,
        refresh_token=new_raw_refresh,
        csrf_token=generate_csrf_token(
            signing_key=jwt_service._secret_key, session_id=auth_session.id
        ),
        expires_in=settings.access_token_expire_minutes * 60,
        context=WorkspaceContext(
            admin_id=admin.id,
            email=admin.email,
            display_name=admin.display_name,
            workspace_id=workspace.id,
            workspace_name=workspace.name,
            role=membership.role,
            session_id=auth_session.id,
        ),
    )
