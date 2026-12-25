"""AUTOX 2.0 Backend — FastAPI application entrypoint."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import Response

from .api.router import api_v1_router
from .auth.dependencies import create_database_manager_from_settings
from .auth.rate_limit import InMemoryLoginRateLimiter
from .core.config import Settings, get_settings
from .core.errors import register_exception_handlers
from .core.logging import configure_logging
from .schemas.common import RootResponse

logger = logging.getLogger("autox.app")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "Starting %s v%s (env=%s)",
            resolved_settings.app_name,
            resolved_settings.app_version,
            resolved_settings.app_env,
        )
        if getattr(app_instance.state, "db_manager", None) is None:
            try:
                app_instance.state.db_manager = create_database_manager_from_settings(
                    resolved_settings
                )
            except Exception:
                logger.warning("Database manager initialization skipped or failed.")
                app_instance.state.db_manager = None

        yield

        db_manager = getattr(app_instance.state, "db_manager", None)
        if db_manager is not None and hasattr(db_manager, "dispose"):
            db_manager.dispose()
        logger.info("Shutting down %s", resolved_settings.app_name)

    application = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        description=(
            "AUTOX 2.0 — AI-Powered Automated Attendance Management System "
            "Backend API (Team Alpha Nexus, Phase 2C)."
        ),
        debug=resolved_settings.debug,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )
    application.state.settings = resolved_settings
    application.state.db_manager = None
    application.state.rate_limiter = InMemoryLoginRateLimiter(
        max_attempts=resolved_settings.login_rate_limit_max_attempts,
        window_seconds=resolved_settings.login_rate_limit_window_seconds,
    )

    # Explicit origin CORS configuration with credentials support (never wildcard '*')
    if resolved_settings.cors_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "X-Request-ID",
                "X-CSRF-Token",
            ],
        )

    @application.middleware("http")
    async def request_id_middleware(request: Request, call_next) -> Response:
        incoming_id = request.headers.get("X-Request-ID", "").strip()
        request_id = incoming_id if 0 < len(incoming_id) <= 128 else str(uuid4())
        request.state.request_id = request_id
        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    register_exception_handlers(application)

    application.include_router(api_v1_router, prefix=resolved_settings.api_v1_prefix)

    @application.get(
        "/",
        response_model=RootResponse,
        tags=["Root"],
        summary="API service metadata",
    )
    def root() -> RootResponse:
        return RootResponse(
            service=resolved_settings.app_name,
            version=resolved_settings.app_version,
            status="ok",
            environment=resolved_settings.app_env,
            api_v1_prefix=resolved_settings.api_v1_prefix,
            docs_url="/docs",
            health_url=f"{resolved_settings.api_v1_prefix}/health",
        )

    return application


app = create_app()
