"""Unit tests for the PostgreSQL repository integration bridge (`pg_bridge.py`).

Verifies compatibility with the `database-reports` (`f2293f1`) repository
signatures and `rotate_refresh_token_atomic` without requiring a live Neon DB
or merging `database-reports` into `backend-extension`.
"""

import importlib
from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from backend.app.auth.exceptions import (
    AuthConfigurationError,
    InvalidTokenError,
    RefreshTokenReplayError,
    TokenExpiredError,
)
from backend.app.auth.interfaces import (
    AuditEventRecord,
    RefreshTokenRecord,
    WorkspaceRecord,
)
from backend.app.auth.pg_bridge import (
    DatabaseAuthModule,
    build_postgres_auth_services,
    load_database_auth_module,
)
from backend.app.core.config import Settings
from backend.tests.in_memory_auth import (
    InMemoryAdminRepo,
    InMemoryAuditRepo,
    InMemoryAuthStore,
    InMemoryMembershipRepo,
    InMemoryRefreshTokenRepo,
    InMemorySessionRepo,
    InMemoryWorkspaceRepo,
)


class _ReplayDetectedStubError(RuntimeError):
    pass


class _InvalidRefreshStubError(RuntimeError):
    pass


def _make_settings() -> Settings:
    return Settings(
        _env_file=None,
        jwt_secret_key="synthetic-pg-bridge-jwt-secret-minimum-32-chars",
        jwt_algorithm="HS256",
        jwt_issuer="autox-backend-test",
        jwt_audience="autox-admin-web-test",
        access_token_expire_minutes=15,
        refresh_token_expire_days=7,
        password_min_length=12,
    )


class _StubDbManager:
    def __init__(self, store: InMemoryAuthStore) -> None:
        self._store = store
        self.committed_count = 0
        self.rolled_back_count = 0

    @contextmanager
    def session(self):
        try:
            yield self._store
            self.committed_count += 1
        except Exception:
            self.rolled_back_count += 1
            raise


def _make_db_module(store: InMemoryAuthStore, call_log: list[str]) -> DatabaseAuthModule:
    def _atomic_rotate(
        db_manager: _StubDbManager,
        *,
        presented_token_hash: str,
        new_token_hash: str,
        new_expires_at: datetime,
        request_id: str | None = None,
        now: datetime | None = None,
    ):
        call_log.append("rotate_refresh_token_atomic")
        current = now or datetime.now(timezone.utc)
        replay_detected = False

        with db_manager.session():
            found = None
            for tok in store.refresh_tokens.values():
                if tok.token_hash == presented_token_hash:
                    found = tok
                    break
            if found is None:
                raise _InvalidRefreshStubError("Refresh token not found.")

            sess = store.sessions[found.session_id]
            if found.is_used or found.is_revoked:
                sess.status = "revoked"
                sess.revoked_reason = "refresh_token_replay"
                sess.revoked_at = current
                for tok in store.refresh_tokens.values():
                    if tok.session_id == sess.id:
                        tok.is_revoked = True
                        tok.revoked_at = current
                store.audit_events.append(
                    AuditEventRecord(
                        id=uuid4(),
                        event_type="auth.session.revoked",
                        outcome="denied",
                        created_at=current,
                        actor_administrator_id=sess.administrator_id,
                        workspace_id=sess.workspace_id,
                        request_id=request_id,
                        metadata={"reason": "refresh_token_replay"},
                    )
                )
                replay_detected = True
            else:
                if found.expires_at <= current:
                    raise _InvalidRefreshStubError("Refresh token is expired.")
                found.is_used = True
                found.used_at = current
                rotated = RefreshTokenRecord(
                    id=uuid4(),
                    session_id=sess.id,
                    token_hash=new_token_hash,
                    parent_token_id=found.id,
                    expires_at=new_expires_at,
                )
                store.refresh_tokens[rotated.id] = rotated
                return sess, rotated

        if replay_detected:
            raise _ReplayDetectedStubError("Replay detected")
        raise _InvalidRefreshStubError("Unable to rotate")

    return DatabaseAuthModule(
        workspace_repo_cls=lambda _s: InMemoryWorkspaceRepo(store),
        admin_repo_cls=lambda _s: InMemoryAdminRepo(store),
        membership_repo_cls=lambda _s: InMemoryMembershipRepo(store),
        session_repo_cls=lambda _s: InMemorySessionRepo(store),
        refresh_token_repo_cls=lambda _s: InMemoryRefreshTokenRepo(store),
        audit_repo_cls=lambda _s: InMemoryAuditRepo(store),
        rotate_refresh_token_atomic=_atomic_rotate,
        replay_error_cls=_ReplayDetectedStubError,
        invalid_refresh_error_cls=_InvalidRefreshStubError,
    )


def test_load_database_auth_module_raises_clear_error_when_unmerged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When `database/` is not on PYTHONPATH, raise AuthConfigurationError."""

    def _missing_module(name: str, package: str | None = None):
        raise ModuleNotFoundError(f"No module named {name!r}", name=name)

    monkeypatch.setattr(importlib, "import_module", _missing_module)

    with pytest.raises(AuthConfigurationError):
        load_database_auth_module()


def test_load_database_auth_module_succeeds_when_merged() -> None:
    """When `database/` is available, load_database_auth_module returns all symbols."""
    db_mod = load_database_auth_module()

    assert db_mod.workspace_repo_cls is not None
    assert db_mod.admin_repo_cls is not None
    assert db_mod.membership_repo_cls is not None
    assert db_mod.session_repo_cls is not None
    assert db_mod.refresh_token_repo_cls is not None
    assert db_mod.audit_repo_cls is not None
    assert callable(db_mod.rotate_refresh_token_atomic)
    assert db_mod.replay_error_cls is not None
    assert db_mod.invalid_refresh_error_cls is not None


def test_auth_service_refresh_uses_atomic_lock_and_commits_replay_revocation() -> None:
    """AuthenticationService.refresh() delegates to atomic rotation and commits replay revocations."""
    store = InMemoryAuthStore()
    call_log: list[str] = []
    ws = WorkspaceRecord(id=uuid4(), slug="ws-pg", name="PG Bridge WS")
    store.workspaces[ws.id] = ws

    settings = _make_settings()
    db_mod = _make_db_module(store, call_log)
    db_mgr = _StubDbManager(store)

    auth_svc, authz_svc = build_postgres_auth_services(
        db_session=store,
        settings=settings,
        db_manager=db_mgr,
        db_module=db_mod,
    )
    auth_svc.provision_administrator(
        email="pgadmin@example.invalid",
        display_name="PG Admin",
        password="SyntheticPgPassword#2026",
        workspace_id=ws.id,
    )
    bundle = auth_svc.login(
        email="pgadmin@example.invalid",
        password="SyntheticPgPassword#2026",
        client_ip="198.51.100.50",
    )

    # Calling auth_svc.refresh() directly must invoke rotate_refresh_token_atomic
    rotated = auth_svc.refresh(
        raw_refresh_token=bundle.refresh_token,
        request_id="req-pg-rotate",
    )
    assert call_log == ["rotate_refresh_token_atomic"]
    assert rotated.refresh_token != bundle.refresh_token
    assert rotated.context.workspace_id == ws.id

    commits_before_replay = db_mgr.committed_count
    rollbacks_before_replay = db_mgr.rolled_back_count

    # Replay must raise RefreshTokenReplayError AND commit (not rollback) the revocation
    with pytest.raises(RefreshTokenReplayError):
        auth_svc.refresh(
            raw_refresh_token=bundle.refresh_token,
            request_id="req-pg-replay",
        )

    assert call_log == ["rotate_refresh_token_atomic", "rotate_refresh_token_atomic"]
    assert db_mgr.committed_count == commits_before_replay + 1
    assert db_mgr.rolled_back_count == rollbacks_before_replay
    assert store.sessions[bundle.context.session_id].status == "revoked"
    assert any(e.event_type == "auth.session.revoked" for e in store.audit_events)

    authz_svc.assert_workspace_access(context=rotated.context, target_workspace_id=ws.id)


def test_pg_bridge_maps_invalid_and_expired_refresh_errors() -> None:
    """Missing or expired refresh tokens map cleanly to InvalidTokenError / TokenExpiredError."""
    store = InMemoryAuthStore()
    call_log: list[str] = []
    ws = WorkspaceRecord(id=uuid4(), slug="ws-pg-2", name="PG Bridge WS 2")
    store.workspaces[ws.id] = ws
    settings = _make_settings()
    db_mod = _make_db_module(store, call_log)
    db_mgr = _StubDbManager(store)

    auth_svc, _ = build_postgres_auth_services(
        db_session=store,
        settings=settings,
        db_manager=db_mgr,
        db_module=db_mod,
    )

    with pytest.raises(InvalidTokenError):
        auth_svc.refresh(raw_refresh_token="nonexistent-token-value")

    auth_svc.provision_administrator(
        email="pgadmin2@example.invalid",
        display_name="PG Admin 2",
        password="SyntheticPgPassword#2026",
        workspace_id=ws.id,
    )
    bundle = auth_svc.login(
        email="pgadmin2@example.invalid",
        password="SyntheticPgPassword#2026",
        client_ip="198.51.100.51",
    )
    # Force expiry on stored token
    for tok in store.refresh_tokens.values():
        tok.expires_at = datetime(2020, 1, 1, tzinfo=timezone.utc)

    with pytest.raises(TokenExpiredError):
        auth_svc.refresh(raw_refresh_token=bundle.refresh_token)
