"""Actual PostgreSQL integration tests for Phase 2 authentication foundation."""

from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from argon2 import PasswordHasher, Type
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from database.config import load_database_config
from database.connection import DatabaseConnectionError, DatabaseManager
from database.repositories import (
    AdministratorRecord,
    AuditEventRecord,
    AuthSessionRecord,
    InvalidRefreshTokenError,
    RefreshTokenRecord,
    RefreshTokenReplayDetectedError,
    SqlAlchemyAdministratorRepository,
    SqlAlchemyAuditEventRepository,
    SqlAlchemyMembershipRepository,
    SqlAlchemyRefreshTokenRepository,
    SqlAlchemySessionRepository,
    SqlAlchemyWorkspaceRepository,
    WorkspaceMembershipRecord,
    WorkspaceRecord,
    rotate_refresh_token_atomic,
)
from database.seeds.provision_synthetic_admins import (
    provision_synthetic_workspaces_and_admins,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _sha256_hex(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@pytest.fixture(scope="module")
def pg_manager() -> DatabaseManager:
    env_file = PROJECT_ROOT / ".env"
    if not env_file.is_file():
        pytest.fail(".env must be configured for PostgreSQL integration tests.")
    cfg = load_database_config(env_path=env_file)
    manager = DatabaseManager(cfg)
    assert manager.check_connection() is True
    yield manager
    manager.dispose()


@pytest.fixture(autouse=True)
def clean_auth_tables(pg_manager: DatabaseManager) -> None:
    """Keep each PostgreSQL integration test isolated without dropping schema."""
    yield
    with pg_manager.session() as session:
        session.execute(text("DELETE FROM audit_events"))
        session.execute(text("DELETE FROM refresh_tokens"))
        session.execute(text("DELETE FROM authentication_sessions"))
        session.execute(text("DELETE FROM workspace_memberships"))
        session.execute(text("DELETE FROM administrators"))
        session.execute(text("DELETE FROM workspaces"))


def test_alembic_upgrade_downgrade_and_tables_created(pg_manager: DatabaseManager) -> None:
    alembic_cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    command.downgrade(alembic_cfg, "base")
    inspector_after_down = inspect(pg_manager.engine)
    assert "administrators" not in inspector_after_down.get_table_names()

    command.upgrade(alembic_cfg, "head")
    inspector_after_up = inspect(pg_manager.engine)
    expected_tables = {
        "administrators",
        "workspaces",
        "workspace_memberships",
        "authentication_sessions",
        "refresh_tokens",
        "audit_events",
    }
    assert expected_tables.issubset(set(inspector_after_up.get_table_names()))


def test_uuid_fk_and_unique_constraints(pg_manager: DatabaseManager) -> None:
    now = datetime.now(timezone.utc)
    ws_id = uuid4()
    admin_id = uuid4()

    with pg_manager.session() as session:
        ws_repo = SqlAlchemyWorkspaceRepository(session)
        admin_repo = SqlAlchemyAdministratorRepository(session)
        mem_repo = SqlAlchemyMembershipRepository(session)

        ws_repo.create(WorkspaceRecord(id=ws_id, slug="ws-unique-test", name="WS Unique", created_at=now))
        admin_repo.create(
            AdministratorRecord(
                id=admin_id,
                email="unique-admin@example.invalid",
                display_name="Unique Admin",
                password_hash="argon2id-placeholder-hash",
                created_at=now,
            )
        )
        mem_repo.create(
            WorkspaceMembershipRecord(
                id=uuid4(),
                administrator_id=admin_id,
                workspace_id=ws_id,
                created_at=now,
            )
        )

    # Case-insensitive email uniqueness (uq_administrators_email_lower)
    with pytest.raises(DatabaseConnectionError) as exc_info:
        with pg_manager.session() as session:
            SqlAlchemyAdministratorRepository(session).create(
                AdministratorRecord(
                    id=uuid4(),
                    email="UNIQUE-ADMIN@example.invalid",
                    display_name="Duplicate Case",
                    password_hash="argon2id-placeholder-hash",
                    created_at=now,
                )
            )
    assert isinstance(exc_info.value.__cause__, IntegrityError)

    # Foreign key enforcement on nonexistent workspace_id
    with pytest.raises(DatabaseConnectionError) as exc_info:
        with pg_manager.session() as session:
            SqlAlchemyMembershipRepository(session).create(
                WorkspaceMembershipRecord(
                    id=uuid4(),
                    administrator_id=admin_id,
                    workspace_id=uuid4(),
                    created_at=now,
                )
            )
    assert isinstance(exc_info.value.__cause__, IntegrityError)

    # Single active membership per admin (uq_active_membership_per_admin)
    ws2_id = uuid4()
    with pg_manager.session() as session:
        SqlAlchemyWorkspaceRepository(session).create(
            WorkspaceRecord(id=ws2_id, slug="ws-second", name="WS Second", created_at=now)
        )
    with pytest.raises(DatabaseConnectionError) as exc_info:
        with pg_manager.session() as session:
            SqlAlchemyMembershipRepository(session).create(
                WorkspaceMembershipRecord(
                    id=uuid4(),
                    administrator_id=admin_id,
                    workspace_id=ws2_id,
                    status="active",
                    created_at=now,
                )
            )
    assert isinstance(exc_info.value.__cause__, IntegrityError)


def test_workspace_isolation_disabled_admin_and_revocation(pg_manager: DatabaseManager) -> None:
    now = datetime.now(timezone.utc)
    provisioned = provision_synthetic_workspaces_and_admins(pg_manager)
    (ws_a, admin_a, mem_a), (ws_b, admin_b, mem_b) = provisioned

    # Cross-workspace access prevention
    with pg_manager.session() as session:
        mem_repo = SqlAlchemyMembershipRepository(session)
        assert mem_repo.get_for_admin_and_workspace(admin_a.id, ws_a.id) is not None
        assert mem_repo.get_for_admin_and_workspace(admin_a.id, ws_b.id) is None
        assert mem_repo.get_for_admin_and_workspace(admin_b.id, ws_a.id) is None

    # Disabled admin flag & membership revocation
    with pg_manager.session() as session:
        session.execute(
            text("UPDATE administrators SET is_active = FALSE WHERE id = :aid"),
            {"aid": admin_a.id},
        )
        SqlAlchemyMembershipRepository(session).revoke(mem_a.id, revoked_at=now)

    with pg_manager.session() as session:
        admin_loaded = SqlAlchemyAdministratorRepository(session).get_by_id(admin_a.id)
        assert admin_loaded is not None
        assert admin_loaded.is_active is False
        assert SqlAlchemyMembershipRepository(session).get_active_for_admin(admin_a.id) is None

    # Session revocation
    sess_id = uuid4()
    with pg_manager.session() as session:
        SqlAlchemySessionRepository(session).create(
            AuthSessionRecord(
                id=sess_id,
                administrator_id=admin_b.id,
                workspace_id=ws_b.id,
                expires_at=now + timedelta(hours=2),
                created_at=now,
            )
        )
        SqlAlchemySessionRepository(session).revoke(sess_id, reason="logout", revoked_at=now)

    with pg_manager.session() as session:
        sess_loaded = SqlAlchemySessionRepository(session).get_by_id(sess_id)
        assert sess_loaded is not None
        assert sess_loaded.status == "revoked"
        assert sess_loaded.revoked_reason == "logout"


def test_concurrent_refresh_rotation_and_replay_detection(pg_manager: DatabaseManager) -> None:
    now = datetime.now(timezone.utc)
    (_, admin_a, _) = provision_synthetic_workspaces_and_admins(pg_manager)[0]

    with pg_manager.session() as session:
        mem = SqlAlchemyMembershipRepository(session).get_active_for_admin(admin_a.id)
        assert mem is not None
        ws_id = mem.workspace_id

    session_id = uuid4()
    initial_digest = _sha256_hex("initial-opaque-token-1")
    with pg_manager.session() as session:
        SqlAlchemySessionRepository(session).create(
            AuthSessionRecord(
                id=session_id,
                administrator_id=admin_a.id,
                workspace_id=ws_id,
                expires_at=now + timedelta(days=7),
                created_at=now,
            )
        )
        SqlAlchemyRefreshTokenRepository(session).create(
            RefreshTokenRecord(
                id=uuid4(),
                session_id=session_id,
                token_hash=initial_digest,
                expires_at=now + timedelta(days=7),
                created_at=now,
            )
        )

    def _attempt_rotate(new_raw: str) -> str:
        try:
            _, rotated = rotate_refresh_token_atomic(
                pg_manager,
                presented_token_hash=initial_digest,
                new_token_hash=_sha256_hex(new_raw),
                new_expires_at=now + timedelta(days=7),
                now=now,
            )
            return f"rotated:{rotated.id}"
        except RefreshTokenReplayDetectedError:
            return "replay_detected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_attempt_rotate, ["rotated-token-a", "rotated-token-b"]))

    assert sorted(results)[0] == "replay_detected"
    assert sorted(results)[1].startswith("rotated:")

    # Verify the replay handler committed session & token family revocation
    with pg_manager.session() as session:
        sess_after = SqlAlchemySessionRepository(session).get_by_id(session_id)
        assert sess_after is not None
        assert sess_after.status == "revoked"
        assert sess_after.revoked_reason == "refresh_token_replay"

        revoked_count = session.execute(
            text("SELECT COUNT(*) FROM refresh_tokens WHERE session_id = :sid AND is_revoked = TRUE"),
            {"sid": session_id},
        ).scalar_one()
        assert revoked_count == 2

        audit_count = session.execute(
            text("SELECT COUNT(*) FROM audit_events WHERE event_type = 'auth.session.revoked'"),
        ).scalar_one()
        assert audit_count == 1


def test_transaction_rollback_and_synthetic_argon2_verification(pg_manager: DatabaseManager) -> None:
    now = datetime.now(timezone.utc)
    ws_id = uuid4()

    with pytest.raises(RuntimeError, match="forced_failure"):
        with pg_manager.session() as session:
            SqlAlchemyWorkspaceRepository(session).create(
                WorkspaceRecord(id=ws_id, slug="rollback-ws", name="Rollback WS", created_at=now)
            )
            raise RuntimeError("forced_failure")

    with pg_manager.session() as session:
        assert SqlAlchemyWorkspaceRepository(session).get_by_id(ws_id) is None

    # Verify synthetic provisioning produces valid Argon2id hashes
    provisioned = provision_synthetic_workspaces_and_admins(
        pg_manager,
        alpha_password="Alpha-Synthetic-2026!",
        beta_password="Beta-Synthetic-2026!",
    )
    hasher = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=1, hash_len=32, salt_len=16, type=Type.ID)
    (_, admin_a, _), (_, admin_b, _) = provisioned
    assert hasher.verify(admin_a.password_hash, "Alpha-Synthetic-2026!") is True
    assert hasher.verify(admin_b.password_hash, "Beta-Synthetic-2026!") is True


def test_cross_workspace_session_and_token_lineage_constraints(pg_manager: DatabaseManager) -> None:
    now = datetime.now(timezone.utc)
    (ws_a, admin_a, _), (ws_b, admin_b, _) = provision_synthetic_workspaces_and_admins(pg_manager)

    # 1. Cross-workspace session creation must be rejected by composite FK
    with pytest.raises(DatabaseConnectionError) as exc_info:
        with pg_manager.session() as session:
            SqlAlchemySessionRepository(session).create(
                AuthSessionRecord(
                    id=uuid4(),
                    administrator_id=admin_a.id,
                    workspace_id=ws_b.id,
                    expires_at=now + timedelta(hours=1),
                    created_at=now,
                )
            )
    assert isinstance(exc_info.value.__cause__, IntegrityError)

    # 2. Prevent multiple child tokens from same parent_token_id & cross-session parent
    sess_a_id = uuid4()
    sess_b_id = uuid4()
    parent_id = uuid4()
    with pg_manager.session() as session:
        sess_repo = SqlAlchemySessionRepository(session)
        tok_repo = SqlAlchemyRefreshTokenRepository(session)
        sess_repo.create(
            AuthSessionRecord(
                id=sess_a_id,
                administrator_id=admin_a.id,
                workspace_id=ws_a.id,
                expires_at=now + timedelta(hours=1),
                created_at=now,
            )
        )
        sess_repo.create(
            AuthSessionRecord(
                id=sess_b_id,
                administrator_id=admin_b.id,
                workspace_id=ws_b.id,
                expires_at=now + timedelta(hours=1),
                created_at=now,
            )
        )
        tok_repo.create(
            RefreshTokenRecord(
                id=parent_id,
                session_id=sess_a_id,
                token_hash=_sha256_hex("parent-token"),
                expires_at=now + timedelta(hours=1),
                created_at=now,
            )
        )
        tok_repo.create(
            RefreshTokenRecord(
                id=uuid4(),
                session_id=sess_a_id,
                token_hash=_sha256_hex("child-token-1"),
                parent_token_id=parent_id,
                expires_at=now + timedelta(hours=1),
                created_at=now,
            )
        )

    # Second child from same parent_token_id must fail (uq_refresh_tokens_parent_token_id)
    with pytest.raises(DatabaseConnectionError) as exc_info:
        with pg_manager.session() as session:
            SqlAlchemyRefreshTokenRepository(session).create(
                RefreshTokenRecord(
                    id=uuid4(),
                    session_id=sess_a_id,
                    token_hash=_sha256_hex("child-token-2"),
                    parent_token_id=parent_id,
                    expires_at=now + timedelta(hours=1),
                    created_at=now,
                )
            )
    assert isinstance(exc_info.value.__cause__, IntegrityError)

    # Child in different session referencing parent_id must fail (fk_refresh_tokens_parent_same_session)
    with pytest.raises(DatabaseConnectionError) as exc_info:
        with pg_manager.session() as session:
            SqlAlchemyRefreshTokenRepository(session).create(
                RefreshTokenRecord(
                    id=uuid4(),
                    session_id=sess_b_id,
                    token_hash=_sha256_hex("cross-session-child"),
                    parent_token_id=parent_id,
                    expires_at=now + timedelta(hours=1),
                    created_at=now,
                )
            )
    assert isinstance(exc_info.value.__cause__, IntegrityError)


def test_expired_session_and_expired_token_rejected(pg_manager: DatabaseManager) -> None:
    now = datetime.now(timezone.utc)
    (ws_a, admin_a, _) = provision_synthetic_workspaces_and_admins(pg_manager)[0]
    expired_sess_id = uuid4()
    expired_tok_hash = _sha256_hex("expired-tok")

    with pg_manager.session() as session:
        SqlAlchemySessionRepository(session).create(
            AuthSessionRecord(
                id=expired_sess_id,
                administrator_id=admin_a.id,
                workspace_id=ws_a.id,
                expires_at=now - timedelta(minutes=5),
                created_at=now - timedelta(hours=1),
            )
        )
        SqlAlchemyRefreshTokenRepository(session).create(
            RefreshTokenRecord(
                id=uuid4(),
                session_id=expired_sess_id,
                token_hash=expired_tok_hash,
                expires_at=now - timedelta(minutes=5),
                created_at=now - timedelta(hours=1),
            )
        )

    with pytest.raises(InvalidRefreshTokenError):
        rotate_refresh_token_atomic(
            pg_manager,
            presented_token_hash=expired_tok_hash,
            new_token_hash=_sha256_hex("new-tok"),
            new_expires_at=now + timedelta(days=7),
            now=now,
        )


def test_backend_auth_service_pg_bridge_end_to_end(pg_manager: DatabaseManager) -> None:
    """Verify AuthenticationService + WorkspaceAuthorizationService live against Neon PostgreSQL."""
    from backend.app.auth.exceptions import (
        RefreshTokenReplayError,
        WorkspaceAccessDeniedError,
    )
    from backend.app.auth.pg_bridge import build_postgres_auth_services
    from backend.app.core.config import Settings

    settings = Settings(
        _env_file=None,
        jwt_secret_key="synthetic-live-pg-bridge-jwt-secret-min-32-chars",
        jwt_algorithm="HS256",
        jwt_issuer="autox-backend-test",
        jwt_audience="autox-admin-web-test",
        access_token_expire_minutes=15,
        refresh_token_expire_days=7,
        password_min_length=12,
    )
    ws_alpha_id = uuid4()
    ws_beta_id = uuid4()

    with pg_manager.session() as session:
        ws_repo = SqlAlchemyWorkspaceRepository(session)
        ws_repo.create(WorkspaceRecord(id=ws_alpha_id, slug=f"alpha-{ws_alpha_id.hex[:8]}", name="Alpha Live WS"))
        ws_repo.create(WorkspaceRecord(id=ws_beta_id, slug=f"beta-{ws_beta_id.hex[:8]}", name="Beta Live WS"))

        auth_svc, authz_svc = build_postgres_auth_services(
            db_session=session,
            settings=settings,
            db_manager=pg_manager,
        )
        auth_svc.provision_administrator(
            email="live-bridge-admin@example.invalid",
            display_name="Live Bridge Admin",
            password="SyntheticLivePgPassword#2026",
            workspace_id=ws_alpha_id,
        )
        bundle = auth_svc.login(
            email="live-bridge-admin@example.invalid",
            password="SyntheticLivePgPassword#2026",
            client_ip="198.51.100.77",
            request_id="req-live-login",
        )
        authz_svc.assert_workspace_access(
            context=bundle.context,
            target_workspace_id=ws_alpha_id,
            request_id="req-live-ws-ok",
        )
        with pytest.raises(WorkspaceAccessDeniedError):
            authz_svc.assert_workspace_access(
                context=bundle.context,
                target_workspace_id=ws_beta_id,
                request_id="req-live-ws-deny",
            )

    # Verify session persisted in PostgreSQL
    with pg_manager.session() as session:
        persisted_sess = SqlAlchemySessionRepository(session).get_by_id(bundle.context.session_id)
        assert persisted_sess is not None
        assert persisted_sess.status == "active"
        assert persisted_sess.workspace_id == ws_alpha_id

    # Atomic refresh via AuthenticationService.refresh() outside outer session
    with pg_manager.session() as session:
        auth_svc, _ = build_postgres_auth_services(
            db_session=session,
            settings=settings,
            db_manager=pg_manager,
        )
        rotated = auth_svc.refresh(
            raw_refresh_token=bundle.refresh_token,
            request_id="req-live-rotate",
        )
        assert rotated.refresh_token != bundle.refresh_token
        assert rotated.context.session_id == bundle.context.session_id
        assert rotated.context.workspace_id == ws_alpha_id

        # Replay with old token must raise RefreshTokenReplayError and commit revocation
        with pytest.raises(RefreshTokenReplayError):
            auth_svc.refresh(
                raw_refresh_token=bundle.refresh_token,
                request_id="req-live-replay",
            )

    # Verify session revocation & audit persistence committed in PostgreSQL
    with pg_manager.session() as session:
        revoked_sess = SqlAlchemySessionRepository(session).get_by_id(bundle.context.session_id)
        assert revoked_sess is not None
        assert revoked_sess.status == "revoked"
        assert revoked_sess.revoked_reason == "refresh_token_replay"
        audit_types = [
            row[0]
            for row in session.execute(
                text("SELECT event_type FROM audit_events WHERE workspace_id = :ws_id"),
                {"ws_id": ws_alpha_id},
            ).fetchall()
        ]
        assert "auth.session.revoked" in audit_types
