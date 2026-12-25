"""FastAPI dependency wiring for database lifecycle, auth services, and workspace isolation."""

from collections.abc import Generator
import logging
from typing import Any
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from ..core.config import Settings
from .exceptions import (
    AuthConfigurationError,
    WorkspaceAccessDeniedError,
    TokenError,
)
from .interfaces import AuditEventRecord, AuditEventRepository, WorkspaceContext
from .pg_bridge import build_postgres_auth_services
from .rate_limit import InMemoryLoginRateLimiter, LoginRateLimiter
from .service import AuthenticationService
from .tokens import verify_csrf_token, verify_session_csrf_token
from .workspace import WorkspaceAuthorizationService

logger = logging.getLogger("autox.auth.deps")
_bearer_scheme = HTTPBearer(auto_error=False)


class IndependentAuditRepository:
    """Persists security audit events in an isolated transaction boundary.

    Ensures failed logins and cross-workspace access denials remain committed
    even when the main request session rolls back on an HTTP/domain exception.
    """

    def __init__(self, db_manager: Any, delegate_repo_cls: type[Any]) -> None:
        self._db_manager = db_manager
        self._delegate_repo_cls = delegate_repo_cls

    def record(self, event: AuditEventRecord) -> AuditEventRecord:
        with self._db_manager.session() as audit_session:
            return self._delegate_repo_cls(audit_session).record(event)


def create_database_manager_from_settings(settings: Settings) -> Any | None:
    """Safely initialize a `DatabaseManager` when `DATABASE_URL` is configured."""
    if settings.database_url is None:
        return None
    raw_url = settings.database_url.get_secret_value().strip()
    if not raw_url or "USER:PASSWORD@HOST" in raw_url or "CHANGE_ME" in raw_url:
        return None

    from database.config import DatabaseConfig
    from database.connection import DatabaseManager

    parsed = make_url(raw_url)
    driver = parsed.drivername
    if driver in {"postgres", "postgresql"}:
        driver = "postgresql+psycopg"
    cfg = DatabaseConfig(
        host=parsed.host or "localhost",
        port=parsed.port or 5432,
        database=parsed.database or "",
        username=parsed.username or "",
        password=parsed.password or "",
        driver=driver,
        query=dict(parsed.query),
    )
    return DatabaseManager(cfg)


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_db_manager(request: Request) -> Any:
    db_manager = getattr(request.app.state, "db_manager", None)
    if db_manager is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is unavailable.",
        )
    return db_manager


def get_rate_limiter(request: Request) -> LoginRateLimiter:
    limiter = getattr(request.app.state, "rate_limiter", None)
    if limiter is None:
        settings = get_settings_dep(request)
        limiter = InMemoryLoginRateLimiter(
            max_attempts=settings.login_rate_limit_max_attempts,
            window_seconds=settings.login_rate_limit_window_seconds,
        )
        request.app.state.rate_limiter = limiter
    return limiter


def get_db_session(request: Request) -> Generator[Any, None, None]:
    """Yield a request-scoped SQLAlchemy session that rolls back on ANY exception.

    Security audit events that must survive failed requests use
    `IndependentAuditRepository` or `rotate_refresh_token_atomic` so partial
    business writes are never committed on `AuthError` or `HTTPException`.
    """
    db_manager = get_db_manager(request)
    try:
        session = db_manager.session_factory()
    except SQLAlchemyError as exc:
        logger.error("Failed to acquire database session")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is unavailable.",
        ) from exc

    try:
        yield session
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        logger.error("Database transaction failed during request")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is unavailable.",
        ) from exc
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_auth_services(
    request: Request,
    db_session: Any = Depends(get_db_session),
) -> tuple[AuthenticationService, WorkspaceAuthorizationService]:
    """Build request-scoped `AuthenticationService` and `WorkspaceAuthorizationService`."""
    override = getattr(request.app.state, "auth_services_override", None)
    if override is not None:
        return override(db_session)

    settings = get_settings_dep(request)
    db_manager = getattr(request.app.state, "db_manager", None)
    rate_limiter = get_rate_limiter(request)
    try:
        auth_svc, authz_svc = build_postgres_auth_services(
            db_session,
            settings=settings,
            db_manager=db_manager,
            rate_limiter=rate_limiter,
        )
    except AuthConfigurationError as exc:
        logger.error("Authentication configuration error")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is not configured.",
        ) from exc

    # Use an isolated audit boundary when db_manager is active so audit events
    # persist even if the main request session rolls back on AuthError/HTTPException.
    if db_manager is not None:
        from database.repositories.auth import SqlAlchemyAuditEventRepository

        independent_audit: AuditEventRepository = IndependentAuditRepository(
            db_manager, SqlAlchemyAuditEventRepository
        )
        auth_svc._audit = independent_audit  # type: ignore[attr-defined]
        authz_svc._audit = independent_audit  # type: ignore[attr-defined]

    return auth_svc, authz_svc


def get_auth_service(
    services: tuple[AuthenticationService, WorkspaceAuthorizationService] = Depends(
        get_auth_services
    ),
) -> AuthenticationService:
    return services[0]


def get_workspace_authz_service(
    services: tuple[AuthenticationService, WorkspaceAuthorizationService] = Depends(
        get_auth_services
    ),
) -> WorkspaceAuthorizationService:
    return services[1]


def get_current_workspace_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    auth_service: AuthenticationService = Depends(get_auth_service),
) -> WorkspaceContext:
    """Validate Bearer JWT and verify active session, admin, membership, and workspace."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return auth_service.validate_access_token(credentials.credentials)
    except TokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def verify_trusted_origin(request: Request, settings: Settings) -> None:
    """Reject cookie-authenticated requests whose `Origin` is not explicitly trusted."""
    origin = request.headers.get("origin", "").strip()
    if not origin:
        return
    if origin not in settings.cors_origins:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Origin is not allowed.",
        )


def verify_csrf_protection(
    request: Request, settings: Settings, *, session_id: UUID
) -> None:
    """Enforce `X-CSRF-Token` against cookie and session-bound HMAC signature."""
    header_token = request.headers.get("x-csrf-token", "").strip()
    cookie_token = request.cookies.get(settings.csrf_cookie_name, "").strip()
    secret = (
        settings.jwt_secret_key.get_secret_value()
        if settings.jwt_secret_key is not None
        else ""
    )

    if not header_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token is missing.",
        )

    if cookie_token and not verify_csrf_token(cookie_token, header_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token mismatch.",
        )

    if not verify_session_csrf_token(
        header_token, session_id=session_id, signing_key=secret
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token is invalid for this session.",
        )


def require_workspace_access(
    target_workspace_id: Any,
    context: WorkspaceContext,
    authz: WorkspaceAuthorizationService,
    *,
    resource_type: str = "resource",
    resource_id: str | None = None,
    request_id: str | None = None,
) -> None:
    """Reusable helper for future endpoints to enforce strict workspace isolation."""
    try:
        authz.assert_workspace_access(
            context=context,
            target_workspace_id=target_workspace_id,
            resource_type=resource_type,
            resource_id=resource_id,
            request_id=request_id,
        )
    except WorkspaceAccessDeniedError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
