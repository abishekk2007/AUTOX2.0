"""Common Pydantic schemas for root, health, and error responses."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ErrorDetail(BaseModel):
    """Structured error body."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., description="Stable machine-readable error code.")
    message: str = Field(..., description="Human-readable error summary.")
    details: Any = Field(
        default=None, description="Optional structured validation or context details."
    )
    request_id: str | None = Field(
        default=None, description="Request correlation identifier, if available."
    )


class ErrorResponse(BaseModel):
    """Top-level envelope for all API error responses."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorDetail


class RootResponse(BaseModel):
    """Response returned by GET /."""

    model_config = ConfigDict(extra="forbid")

    service: str
    version: str
    status: Literal["ok"]
    environment: str
    api_v1_prefix: str
    docs_url: str
    health_url: str


class ComponentCheck(BaseModel):
    """Status report for an individual backend component or integration."""

    model_config = ConfigDict(extra="forbid")

    status: Literal[
        "ok", "configured", "not_implemented", "not_configured", "unavailable"
    ]
    detail: str


class HealthChecks(BaseModel):
    """Explicit per-component health checks reported by /api/v1/health."""

    model_config = ConfigDict(extra="forbid")

    application: ComponentCheck
    database: ComponentCheck
    authentication: ComponentCheck
    gemini_ai: ComponentCheck
    chrome_extension: ComponentCheck


class HealthResponse(BaseModel):
    """Response returned by GET /api/v1/health."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]
    service: str
    version: str
    api_version: Literal["v1"] = "v1"
    environment: str
    timestamp: datetime
    checks: HealthChecks
