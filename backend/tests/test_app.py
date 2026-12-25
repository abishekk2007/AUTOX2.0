"""Automated Phase 1 tests covering startup, endpoints, schemas, config, and errors."""

from datetime import datetime

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from backend.app.core.config import Settings, get_settings
from backend.app.main import app as default_app
from backend.app.schemas.common import ErrorResponse, HealthResponse, RootResponse


def test_default_app_startup_and_docs() -> None:
    """Default app initializes cleanly and serves OpenAPI and Swagger UI."""
    with TestClient(default_app) as test_client:
        docs_resp = test_client.get("/docs")
        assert docs_resp.status_code == 200
        assert "swagger" in docs_resp.text.lower()

        openapi_resp = test_client.get("/openapi.json")
        assert openapi_resp.status_code == 200
        schema = openapi_resp.json()
        assert schema["info"]["title"] == "AUTOX 2.0 Backend"
        assert "/" in schema["paths"]
        assert "/api/v1/health" in schema["paths"]


def test_root_endpoint_schema(client: TestClient) -> None:
    """GET / returns valid RootResponse metadata and request correlation ID."""
    response = client.get("/", headers={"X-Request-ID": "req-synthetic-001"})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req-synthetic-001"

    parsed = RootResponse.model_validate(response.json())
    assert parsed.service == "AUTOX 2.0 Backend Test"
    assert parsed.version == "0.1.0-test"
    assert parsed.status == "ok"
    assert parsed.environment == "testing"
    assert parsed.api_v1_prefix == "/api/v1"
    assert parsed.docs_url == "/docs"
    assert parsed.health_url == "/api/v1/health"


def test_health_endpoint_honest_reporting(client: TestClient) -> None:
    """GET /api/v1/health reports app ok without claiming external connectivity."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert "X-Request-ID" in response.headers

    parsed = HealthResponse.model_validate(response.json())
    assert parsed.status == "ok"
    assert parsed.service == "AUTOX 2.0 Backend Test"
    assert parsed.version == "0.1.0-test"
    assert parsed.api_version == "v1"
    assert parsed.environment == "testing"
    assert isinstance(parsed.timestamp, datetime)
    assert parsed.timestamp.tzinfo is not None

    # External checks must NOT falsely claim connectivity when unconfigured
    assert parsed.checks.application.status == "ok"
    assert parsed.checks.database.status == "not_configured"
    assert parsed.checks.authentication.status == "not_configured"
    assert parsed.checks.gemini_ai.status == "not_implemented"
    assert parsed.checks.chrome_extension.status == "not_implemented"


def test_environment_config_parsing_and_secret_masking() -> None:
    """Settings parses comma/JSON lists, normalizes values, and masks secrets."""
    csv_settings = Settings(
        _env_file=None,
        cors_origins="https://a.example.invalid, https://b.example.invalid ",
        api_v1_prefix="/api/v1/",
        log_level="debug",
        database_url="postgresql+psycopg://user:supersecret@host/db",
        gemini_api_key="AIzaSyntheticTestKey",
    )
    assert csv_settings.cors_origins == [
        "https://a.example.invalid",
        "https://b.example.invalid",
    ]
    assert csv_settings.api_v1_prefix == "/api/v1"
    assert csv_settings.log_level == "DEBUG"
    assert "supersecret" not in str(csv_settings.database_url)
    assert "AIzaSyntheticTestKey" not in str(csv_settings.gemini_api_key)

    json_settings = Settings(
        _env_file=None,
        cors_origins='["https://one.example.invalid", "https://two.example.invalid"]',
    )
    assert json_settings.cors_origins == [
        "https://one.example.invalid",
        "https://two.example.invalid",
    ]

    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="invalid-env")  # type: ignore[arg-type]

    get_settings.cache_clear()
    assert isinstance(get_settings(), Settings)


def test_cors_allowed_and_disallowed_origins(client: TestClient) -> None:
    """CORS allows only configured origins."""
    allowed = client.get(
        "/api/v1/health",
        headers={"Origin": "https://frontend.example.invalid"},
    )
    assert allowed.status_code == 200
    assert (
        allowed.headers.get("access-control-allow-origin")
        == "https://frontend.example.invalid"
    )

    disallowed = client.get(
        "/api/v1/health",
        headers={"Origin": "https://untrusted.example.invalid"},
    )
    assert disallowed.status_code == 200
    assert "access-control-allow-origin" not in disallowed.headers


def test_error_handling_404_405_403(client: TestClient) -> None:
    """HTTP errors return structured ErrorResponse JSON."""
    not_found = client.get("/api/v1/does-not-exist")
    assert not_found.status_code == 404
    err_404 = ErrorResponse.model_validate(not_found.json())
    assert err_404.error.code == "NOT_FOUND"
    assert err_404.error.request_id is not None

    method_not_allowed = client.delete("/api/v1/health")
    assert method_not_allowed.status_code == 405
    err_405 = ErrorResponse.model_validate(method_not_allowed.json())
    assert err_405.error.code == "METHOD_NOT_ALLOWED"

    forbidden = client.get("/_test/http-error")
    assert forbidden.status_code == 403
    err_403 = ErrorResponse.model_validate(forbidden.json())
    assert err_403.error.code == "FORBIDDEN"
    assert err_403.error.message == "Synthetic forbidden error"


def test_error_handling_validation_422(client: TestClient) -> None:
    """Request validation failures return structured 422 ErrorResponse."""
    resp = client.post("/_test/validate", json={"count": "not-an-integer"})
    assert resp.status_code == 422
    parsed = ErrorResponse.model_validate(resp.json())
    assert parsed.error.code == "VALIDATION_ERROR"
    assert parsed.error.message == "Request validation failed."
    assert isinstance(parsed.error.details, list)
    assert len(parsed.error.details) == 1
    assert parsed.error.details[0]["loc"] == ["body", "count"]


def test_error_handling_unhandled_500_does_not_leak(client: TestClient) -> None:
    """Unhandled exceptions return generic 500 JSON without leaking details."""
    resp = client.get("/_test/crash")
    assert resp.status_code == 500
    parsed = ErrorResponse.model_validate(resp.json())
    assert parsed.error.code == "INTERNAL_SERVER_ERROR"
    assert "sensitive internal detail" not in parsed.error.message
    assert parsed.error.request_id is not None
