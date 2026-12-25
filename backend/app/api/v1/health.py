"""Health check endpoint (API v1)."""

from datetime import datetime, timezone

from fastapi import APIRouter, Request

from ...core.config import Settings
from ...schemas.common import ComponentCheck, HealthChecks, HealthResponse

router = APIRouter(tags=["Health"])


def _is_auth_configured(settings: Settings) -> bool:
    if settings.jwt_secret_key is None:
        return False
    secret = settings.jwt_secret_key.get_secret_value().strip()
    return len(secret) >= 32 and "CHANGE_ME" not in secret


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Backend health status",
    description=(
        "Reports accurate application, database readiness, and authentication "
        "configuration status without exposing credentials or internal errors."
    ),
)
def health_check(request: Request) -> HealthResponse:
    """Return accurate service availability and live PostgreSQL readiness."""
    settings: Settings = request.app.state.settings
    db_manager = getattr(request.app.state, "db_manager", None)

    if db_manager is None:
        db_check = ComponentCheck(
            status="not_configured",
            detail="Neon PostgreSQL connection is not configured.",
        )
    else:
        try:
            is_ok = bool(db_manager.check_connection())
            db_check = (
                ComponentCheck(
                    status="ok",
                    detail="PostgreSQL database connection is healthy.",
                )
                if is_ok
                else ComponentCheck(
                    status="unavailable",
                    detail="PostgreSQL database readiness check failed.",
                )
            )
        except Exception:
            # Never leak connection strings, hostnames, or raw exception details
            db_check = ComponentCheck(
                status="unavailable",
                detail="PostgreSQL database is unavailable.",
            )

    auth_check = (
        ComponentCheck(
            status="configured",
            detail="JWT and Argon2id authentication are configured.",
        )
        if _is_auth_configured(settings)
        else ComponentCheck(
            status="not_configured",
            detail="Authentication signing secret is not configured.",
        )
    )

    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        api_version="v1",
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc),
        checks=HealthChecks(
            application=ComponentCheck(
                status="ok",
                detail="FastAPI application is running.",
            ),
            database=db_check,
            authentication=auth_check,
            gemini_ai=ComponentCheck(
                status="not_implemented",
                detail="Gemini API integration is not implemented.",
            ),
            chrome_extension=ComponentCheck(
                status="not_implemented",
                detail="Chrome extension integration is not implemented.",
            ),
        ),
    )
