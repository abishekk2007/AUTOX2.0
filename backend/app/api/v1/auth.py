"""Live Phase 2C authentication endpoints (/api/v1/auth/*)."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import SQLAlchemyError

from ...auth.dependencies import (
    get_auth_service,
    get_current_workspace_context,
    get_db_manager,
    get_settings_dep,
    verify_csrf_protection,
    verify_trusted_origin,
)
from ...auth.exceptions import (
    AuthConfigurationError,
    InvalidCredentialsError,
    InvalidTokenError,
    RateLimitExceededError,
    RefreshTokenReplayError,
    TokenError,
)
from ...auth.interfaces import WorkspaceContext
from ...auth.pg_bridge import rotate_refresh_with_postgres_lock
from ...auth.service import AuthenticationService, IssuedAuthBundle
from ...auth.tokens import hash_token
from ...core.config import Settings
from ...schemas.auth import (
    AdminProfileResponse,
    LoginRequest,
    LoginResponse,
    RefreshResponse,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])
_bearer_scheme = HTTPBearer(auto_error=False)


def _apply_no_store_headers(response: Response) -> None:
    """Prevent intermediaries and browsers from caching token-bearing responses."""
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    response.headers["Pragma"] = "no-cache"


def _set_auth_cookies(
    response: Response,
    *,
    settings: Settings,
    refresh_token: str,
    csrf_token: str,
) -> None:
    """Attach HttpOnly refresh cookie and readable double-submit CSRF cookie."""
    auth_cookie_path = f"{settings.api_v1_prefix}/auth"
    max_age_seconds = settings.refresh_token_expire_days * 86400

    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=refresh_token,
        max_age=max_age_seconds,
        path=auth_cookie_path,
        secure=settings.refresh_cookie_secure,
        httponly=True,
        samesite=settings.refresh_cookie_samesite,
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        max_age=max_age_seconds,
        path="/",
        secure=settings.refresh_cookie_secure,
        httponly=False,
        samesite=settings.refresh_cookie_samesite,
    )


def _clear_auth_cookies(response: Response, *, settings: Settings) -> None:
    """Clear refresh and CSRF cookies using matching security attributes."""
    auth_cookie_path = f"{settings.api_v1_prefix}/auth"
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=auth_cookie_path,
        secure=settings.refresh_cookie_secure,
        httponly=True,
        samesite=settings.refresh_cookie_samesite,
    )
    response.delete_cookie(
        key=settings.csrf_cookie_name,
        path="/",
        secure=settings.refresh_cookie_secure,
        httponly=False,
        samesite=settings.refresh_cookie_samesite,
    )


def _resolve_session_id_for_refresh(
    request: Request, *, raw_refresh: str
) -> UUID | None:
    """Look up the `session_id` bound to `raw_refresh` without mutating state."""
    lookup_override = getattr(request.app.state, "refresh_session_lookup_override", None)
    if lookup_override is not None:
        return lookup_override(raw_refresh)

    db_manager = get_db_manager(request)
    from database.repositories.auth import SqlAlchemyRefreshTokenRepository

    with db_manager.session() as db_session:
        stored = SqlAlchemyRefreshTokenRepository(db_session).get_by_hash(
            hash_token(raw_refresh)
        )
        return stored.session_id if stored is not None else None


@router.post(
    "/login",
    response_model=LoginResponse,
    summary="Administrator login",
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings_dep),
    auth_service: AuthenticationService = Depends(get_auth_service),
) -> LoginResponse:
    """Authenticate an administrator, set HttpOnly refresh cookie, and issue access JWT."""
    verify_trusted_origin(request, settings)
    client_ip = request.client.host if request.client else "unknown"
    request_id = getattr(request.state, "request_id", None)

    try:
        bundle = auth_service.login(
            email=payload.email,
            password=payload.password,
            client_ip=client_ip,
            request_id=request_id,
        )
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    _apply_no_store_headers(response)
    _set_auth_cookies(
        response,
        settings=settings,
        refresh_token=bundle.refresh_token,
        csrf_token=bundle.csrf_token,
    )
    return LoginResponse(
        access_token=bundle.access_token,
        expires_in=bundle.expires_in,
        csrf_token=bundle.csrf_token,
        admin=AdminProfileResponse(
            id=bundle.context.admin_id,
            email=bundle.context.email,
            display_name=bundle.context.display_name,
            workspace_id=bundle.context.workspace_id,
            workspace_name=bundle.context.workspace_name,
            role=bundle.context.role,
        ),
    )


@router.post(
    "/refresh",
    response_model=RefreshResponse,
    summary="Rotate refresh token and issue new access JWT",
)
def refresh_session(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings_dep),
) -> RefreshResponse:
    """Validate HttpOnly refresh cookie, session-bound CSRF, and Origin, then rotate atomically."""
    verify_trusted_origin(request, settings)

    raw_refresh = request.cookies.get(settings.refresh_cookie_name, "").strip()
    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token cookie is missing.",
        )

    try:
        session_id = _resolve_session_id_for_refresh(request, raw_refresh=raw_refresh)
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is unavailable.",
        ) from exc

    if session_id is None:
        _clear_auth_cookies(response, settings=settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is invalid.",
        )

    verify_csrf_protection(request, settings, session_id=session_id)
    request_id = getattr(request.state, "request_id", None)

    try:
        refresh_override = getattr(request.app.state, "atomic_refresh_override", None)
        if refresh_override is not None:
            bundle: IssuedAuthBundle = refresh_override(
                raw_refresh_token=raw_refresh,
                request_id=request_id,
            )
        else:
            db_manager = get_db_manager(request)
            bundle = rotate_refresh_with_postgres_lock(
                db_manager=db_manager,
                settings=settings,
                raw_refresh_token=raw_refresh,
                request_id=request_id,
            )
    except RefreshTokenReplayError as exc:
        _clear_auth_cookies(response, settings=settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
    except TokenError as exc:
        _clear_auth_cookies(response, settings=settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
    except AuthConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is not configured.",
        ) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is unavailable.",
        ) from exc

    _apply_no_store_headers(response)
    _set_auth_cookies(
        response,
        settings=settings,
        refresh_token=bundle.refresh_token,
        csrf_token=bundle.csrf_token,
    )
    return RefreshResponse(
        access_token=bundle.access_token,
        expires_in=bundle.expires_in,
        csrf_token=bundle.csrf_token,
    )


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke active session and clear refresh cookie",
)
def logout(
    request: Request,
    settings: Settings = Depends(get_settings_dep),
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    auth_service: AuthenticationService = Depends(get_auth_service),
) -> Response:
    """Revoke current session and refresh tokens, then clear auth cookies."""
    verify_trusted_origin(request, settings)

    request_id = getattr(request.state, "request_id", None)
    session_id: UUID | None = None

    if credentials is not None and credentials.scheme.lower() == "bearer":
        try:
            ctx = auth_service.validate_access_token(credentials.credentials)
            session_id = ctx.session_id
        except TokenError:
            session_id = None

    if session_id is None:
        raw_refresh = request.cookies.get(settings.refresh_cookie_name, "").strip()
        if raw_refresh:
            stored = auth_service._refresh_tokens.get_by_hash(hash_token(raw_refresh))
            if stored is not None:
                session_id = stored.session_id

    if session_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No active authentication session found.",
        )

    verify_csrf_protection(request, settings, session_id=session_id)

    try:
        auth_service.logout(session_id=session_id, request_id=request_id)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    out = Response(status_code=status.HTTP_204_NO_CONTENT)
    _apply_no_store_headers(out)
    _clear_auth_cookies(out, settings=settings)
    return out


@router.get(
    "/me",
    response_model=AdminProfileResponse,
    summary="Get authenticated administrator profile and workspace",
)
def get_me(
    response: Response,
    context: WorkspaceContext = Depends(get_current_workspace_context),
) -> AdminProfileResponse:
    """Return current administrator profile and server-derived workspace metadata."""
    _apply_no_store_headers(response)
    return AdminProfileResponse(
        id=context.admin_id,
        email=context.email,
        display_name=context.display_name,
        workspace_id=context.workspace_id,
        workspace_name=context.workspace_name,
        role=context.role,
    )
