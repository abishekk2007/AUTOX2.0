"""Server-side workspace isolation engine and reusable repository pattern."""

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Generic, Protocol, TypeVar
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .exceptions import TokenError, WorkspaceAccessDeniedError
from .interfaces import (
    AuditEventRecord,
    AuditEventRepository,
    WorkspaceContext,
)
from .service import AuthenticationService

_bearer_scheme = HTTPBearer(auto_error=False)


class WorkspaceOwned(Protocol):
    """Protocol for any domain entity owned by an isolated workspace."""

    workspace_id: UUID


TEntity = TypeVar("TEntity", bound=WorkspaceOwned)


class WorkspaceAuthorizationService:
    """Enforces strict server-side workspace boundaries and records denial audits."""

    def __init__(self, *, audit_events: AuditEventRepository) -> None:
        self._audit = audit_events

    def assert_workspace_access(
        self,
        *,
        context: WorkspaceContext,
        target_workspace_id: UUID,
        resource_type: str = "resource",
        resource_id: str | None = None,
        request_id: str | None = None,
        now: datetime | None = None,
    ) -> None:
        """Verify target resource belongs to the caller's validated workspace."""
        if context.workspace_id == target_workspace_id:
            return

        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        self._audit.record(
            AuditEventRecord(
                id=uuid4(),
                event_type="workspace.access.denied",
                outcome="denied",
                created_at=current,
                actor_administrator_id=context.admin_id,
                workspace_id=context.workspace_id,
                request_id=request_id,
                metadata={
                    "attempted_workspace_id": str(target_workspace_id),
                    "resource_type": resource_type,
                    "resource_id": resource_id,
                },
            )
        )
        raise WorkspaceAccessDeniedError(
            "Access denied for the requested workspace resource."
        )


class WorkspaceScopedRepository(Generic[TEntity]):
    """Base pattern ensuring all future module queries require a validated WorkspaceContext.

    Future employee, device, WhatsApp group, attendance, and reporting repositories
    must inherit or compose this scope guard so cross-workspace queries are impossible
    by construction.
    """

    def __init__(
        self,
        *,
        authz: WorkspaceAuthorizationService,
        resource_type: str,
    ) -> None:
        self._authz = authz
        self._resource_type = resource_type

    def ensure_owned(
        self,
        context: WorkspaceContext,
        entity: TEntity | None,
        *,
        entity_id: str | None = None,
        request_id: str | None = None,
    ) -> TEntity:
        """Verify an entity exists and belongs to the caller's workspace."""
        if entity is None:
            raise WorkspaceAccessDeniedError(
                f"{self._resource_type} was not found in the active workspace."
            )
        self._authz.assert_workspace_access(
            context=context,
            target_workspace_id=entity.workspace_id,
            resource_type=self._resource_type,
            resource_id=entity_id,
            request_id=request_id,
        )
        return entity

    @staticmethod
    def filter_for_workspace(
        context: WorkspaceContext, items: list[TEntity]
    ) -> list[TEntity]:
        """Filter any collection strictly to the caller's validated workspace."""
        return [item for item in items if item.workspace_id == context.workspace_id]


def build_workspace_context_dependency(
    get_auth_service: Callable[[Request], AuthenticationService],
) -> Callable[..., WorkspaceContext]:
    """Build a reusable FastAPI dependency that resolves validated WorkspaceContext."""

    def get_current_workspace_context(
        request: Request,
        credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    ) -> WorkspaceContext:
        if credentials is None or credentials.scheme.lower() != "bearer":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication credentials were not provided.",
            )
        auth_service = get_auth_service(request)
        try:
            return auth_service.validate_access_token(credentials.credentials)
        except TokenError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=str(exc),
            ) from exc

    return get_current_workspace_context
