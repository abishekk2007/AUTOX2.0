"""Pydantic request and response schemas for Phase 2C authentication endpoints."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    """Administrator email and password login payload."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=256)


class AdminProfileResponse(BaseModel):
    """Authenticated administrator and server-validated workspace metadata."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    email: str
    display_name: str
    workspace_id: UUID
    workspace_name: str
    role: str


class LoginResponse(BaseModel):
    """Response returned by POST /api/v1/auth/login (no refresh token or password hash)."""

    model_config = ConfigDict(extra="forbid")

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    csrf_token: str
    admin: AdminProfileResponse


class RefreshResponse(BaseModel):
    """Response returned by POST /api/v1/auth/refresh."""

    model_config = ConfigDict(extra="forbid")

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    csrf_token: str
