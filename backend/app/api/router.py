"""Top-level API router registration."""

from fastapi import APIRouter

from .v1 import health

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
