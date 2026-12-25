"""Shared pytest fixtures for AUTOX 2.0 backend Phase 1 tests."""

from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel
import pytest

from backend.app.core.config import Settings, get_settings
from backend.app.main import create_app


class _SyntheticItem(BaseModel):
    count: int


@pytest.fixture
def test_settings() -> Settings:
    """Synthetic isolated settings for automated testing."""
    return Settings(
        _env_file=None,
        app_name="AUTOX 2.0 Backend Test",
        app_version="0.1.0-test",
        app_env="testing",
        debug=False,
        api_v1_prefix="/api/v1",
        log_level="WARNING",
        cors_origins=["https://frontend.example.invalid"],
        database_url=None,
        jwt_secret_key=None,
    )


@pytest.fixture
def client(test_settings: Settings) -> TestClient:
    """TestClient bound to a fresh FastAPI app with test-only diagnostic routes."""
    get_settings.cache_clear()
    app = create_app(settings=test_settings)

    # Synthetic routes strictly inside test fixtures to verify error handlers
    @app.post("/_test/validate")
    def _validate(payload: _SyntheticItem) -> dict[str, int]:
        return {"count": payload.count}

    @app.get("/_test/http-error")
    def _http_error() -> None:
        raise HTTPException(status_code=403, detail="Synthetic forbidden error")

    @app.get("/_test/crash")
    def _crash() -> None:
        raise RuntimeError("sensitive internal detail must not leak")

    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
