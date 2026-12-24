"""Provision two synthetic administrators in isolated workspaces (development/test only)."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from uuid import uuid4

from argon2 import PasswordHasher, Type

from database.connection import DatabaseManager, get_db_manager
from database.repositories import (
    AdministratorRecord,
    AuditEventRecord,
    SqlAlchemyAdministratorRepository,
    SqlAlchemyAuditEventRepository,
    SqlAlchemyMembershipRepository,
    SqlAlchemyWorkspaceRepository,
    WorkspaceMembershipRecord,
    WorkspaceRecord,
)

SYNTHETIC_WORKSPACES = (
    ("workspace-alpha", "TRR Workspace Alpha (Synthetic)"),
    ("workspace-beta", "TRR Workspace Beta (Synthetic)"),
)

SYNTHETIC_ADMINS = (
    ("admin-alpha@example.invalid", "Synthetic Admin Alpha", "workspace-alpha"),
    ("admin-beta@example.invalid", "Synthetic Admin Beta", "workspace-beta"),
)


def _build_argon2id_hasher() -> PasswordHasher:
    """Match backend/app/auth/passwords.py Argon2id parameters."""
    return PasswordHasher(
        time_cost=2,
        memory_cost=65536,
        parallelism=1,
        hash_len=32,
        salt_len=16,
        type=Type.ID,
    )


def provision_synthetic_workspaces_and_admins(
    db_manager: DatabaseManager,
    *,
    alpha_password: str | None = None,
    beta_password: str | None = None,
) -> list[tuple[WorkspaceRecord, AdministratorRecord, WorkspaceMembershipRecord]]:
    """Idempotently provision two synthetic workspaces and administrators."""
    hasher = _build_argon2id_hasher()
    pw_alpha = alpha_password or os.getenv("SYNTHETIC_ADMIN_ALPHA_PASSWORD", "Alpha-Synthetic-2026!")
    pw_beta = beta_password or os.getenv("SYNTHETIC_ADMIN_BETA_PASSWORD", "Beta-Synthetic-2026!")
    passwords = {"workspace-alpha": pw_alpha, "workspace-beta": pw_beta}

    now = datetime.now(timezone.utc)
    provisioned: list[tuple[WorkspaceRecord, AdministratorRecord, WorkspaceMembershipRecord]] = []

    with db_manager.session() as session:
        ws_repo = SqlAlchemyWorkspaceRepository(session)
        admin_repo = SqlAlchemyAdministratorRepository(session)
        mem_repo = SqlAlchemyMembershipRepository(session)
        audit_repo = SqlAlchemyAuditEventRepository(session)

        workspaces_by_slug: dict[str, WorkspaceRecord] = {}
        for slug, name in SYNTHETIC_WORKSPACES:
            existing_ws = ws_repo.get_by_slug(slug)
            if existing_ws is None:
                existing_ws = ws_repo.create(
                    WorkspaceRecord(
                        id=uuid4(),
                        slug=slug,
                        name=name,
                        timezone="Asia/Kolkata",
                        is_active=True,
                        created_at=now,
                    )
                )
            workspaces_by_slug[slug] = existing_ws

        for email, display_name, ws_slug in SYNTHETIC_ADMINS:
            ws = workspaces_by_slug[ws_slug]
            admin = admin_repo.get_by_email(email)
            if admin is None:
                admin = admin_repo.create(
                    AdministratorRecord(
                        id=uuid4(),
                        email=email,
                        display_name=display_name,
                        password_hash=hasher.hash(passwords[ws_slug]),
                        is_active=True,
                        created_at=now,
                    )
                )

            membership = mem_repo.get_for_admin_and_workspace(admin.id, ws.id)
            if membership is None:
                membership = mem_repo.create(
                    WorkspaceMembershipRecord(
                        id=uuid4(),
                        administrator_id=admin.id,
                        workspace_id=ws.id,
                        role="workspace_admin",
                        status="active",
                        created_at=now,
                    )
                )
                audit_repo.record(
                    AuditEventRecord(
                        id=uuid4(),
                        event_type="admin.provisioned",
                        outcome="success",
                        created_at=now,
                        actor_administrator_id=admin.id,
                        workspace_id=ws.id,
                        metadata={"role": "workspace_admin", "synthetic": True},
                    )
                )
            provisioned.append((ws, admin, membership))

    return provisioned


if __name__ == "__main__":
    manager = get_db_manager()
    try:
        items = provision_synthetic_workspaces_and_admins(manager)
        for ws, admin, membership in items:
            print(f"Provisioned: workspace={ws.slug} ({ws.id}), admin={admin.email} ({admin.id}), role={membership.role}")
    finally:
        manager.dispose()
