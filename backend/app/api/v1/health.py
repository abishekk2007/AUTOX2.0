"""Health check endpoint (API v1)."""

from datetime import datetime, timezone

from fastapi import APIRouter, Request

from ...core.config import Settings
from ...schemas.common import ComponentCheck, HealthChecks, HealthResponse

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Backend health status",
    description=(
        "Reports FastAPI application availability only. External integrations "
        "(Neon PostgreSQL, Gemini API, and Chrome extension) are explicitly "
        "marked as not implemented in Phase 1."
    ),
)
def health_check(request: Request) -> HealthResponse:
    """Return accurate Phase 1 service availability without false connectivity claims."""
    settings: Settings = request.app.state.settings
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
            database=ComponentCheck(
                status="not_implemented",
                detail="Neon PostgreSQL connectivity check is not implemented in Phase 1.",
            ),
            gemini_ai=ComponentCheck(
                status="not_implemented",
                detail="Gemini API connectivity check is not implemented in Phase 1.",
            ),
            chrome_extension=ComponentCheck(
                status="not_implemented",
                detail="Chrome extension connectivity tracking is not implemented in Phase 1.",
            ),
        ),
    )
