r"""Guarded live FastAPI-to-PostgreSQL integration tests for Phase 2C.

SAFETY GUARD:
These tests perform real database writes (provisioning, login sessions,
refresh rotation, replay revocation, and audit logging). They are SKIPPED
by default and NEVER read `.env` so they cannot accidentally touch the
shared `autox2_dev` database.

To execute against an authorized disposable `phase2c-http-testing` DB:
  Load `.env.test` (setting `AUTOX_ALLOW_LIVE_AUTH_HTTP_DB_TESTS=1`,
  `AUTOX_TEST_DATABASE_URL`, and `AUTOX_EXPECTED_TEST_DB_HOST`), then run:
  .\.venv\Scripts\python.exe -m pytest tests/test_http_postgresql_e2e.py -v
"""

from concurrent.futures import ThreadPoolExecutor
import os
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, status
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from backend.app.auth.dependencies import (
    get_current_workspace_context,
    get_db_session,
    get_workspace_authz_service,
    require_workspace_access,
)
from backend.app.auth.interfaces import WorkspaceContext, WorkspaceRecord
from backend.app.auth.pg_bridge import build_postgres_auth_services
from backend.app.auth.workspace import WorkspaceAuthorizationService
from backend.app.core.config import Settings
from backend.app.main import create_app
from database.config import DatabaseConfig
from database.connection import DatabaseManager
from database.models.auth import AuditEvent, AuthenticationSession, Workspace
from database.repositories.auth import SqlAlchemyWorkspaceRepository

_LIVE_FLAG = os.getenv("AUTOX_ALLOW_LIVE_AUTH_HTTP_DB_TESTS") == "1"
_TEST_DB_URL = os.getenv("AUTOX_TEST_DATABASE_URL", "").strip()
_EXPECTED_HOST = os.getenv("AUTOX_EXPECTED_TEST_DB_HOST", "").strip()

pytestmark = pytest.mark.skipif(
    not (_LIVE_FLAG and _TEST_DB_URL and _EXPECTED_HOST),
    reason=(
        "Guarded live HTTP-to-PostgreSQL tests require AUTOX_ALLOW_LIVE_AUTH_HTTP_DB_TESTS=1, "
        "explicit AUTOX_TEST_DATABASE_URL, and verified AUTOX_EXPECTED_TEST_DB_HOST."
    ),
)

_ORIGIN = "https://app.example.invalid"
_SECRET = "synthetic-live-e2e-jwt-secret-key-min-32-chars"


def _build_verified_test_db_config() -> DatabaseConfig:
    """Build DatabaseConfig strictly from AUTOX_TEST_DATABASE_URL after host verification."""
    parsed = make_url(_TEST_DB_URL)
    if not parsed.host or parsed.host != _EXPECTED_HOST:
        raise RuntimeError(
            "Database isolation check failed: AUTOX_TEST_DATABASE_URL host does not "
            "match verified AUTOX_EXPECTED_TEST_DB_HOST."
        )
    driver = parsed.drivername
    if driver in {"postgres", "postgresql"}:
        driver = "postgresql+psycopg"
    return DatabaseConfig(
        host=parsed.host,
        port=parsed.port or 5432,
        database=parsed.database or "",
        username=parsed.username or "",
        password=parsed.password or "",
        driver=driver,
        query=dict(parsed.query),
    )


@pytest.fixture
def live_http_env():
    """Wire FastAPI app to the verified disposable PostgreSQL database."""
    cfg = _build_verified_test_db_config()
    db_mgr = DatabaseManager(cfg)
    settings = Settings(
        _env_file=None,
        app_env="testing",
        log_level="WARNING",
        cors_origins=[_ORIGIN],
        jwt_secret_key=_SECRET,
        database_url=cfg.build_url().render_as_string(hide_password=False),
        refresh_cookie_secure=True,
        refresh_cookie_samesite="lax",
    )

    ws1_id, ws2_id = uuid4(), uuid4()
    admin1_email = f"e2e-admin1-{ws1_id.hex[:6]}@example.invalid"
    admin2_email = f"e2e-admin2-{ws2_id.hex[:6]}@example.invalid"
    with db_mgr.session() as db_session:
        ws_repo = SqlAlchemyWorkspaceRepository(db_session)
        ws_repo.create(WorkspaceRecord(id=ws1_id, slug=f"e2e-1-{ws1_id.hex[:6]}", name="E2E WS 1"))
        ws_repo.create(WorkspaceRecord(id=ws2_id, slug=f"e2e-2-{ws2_id.hex[:6]}", name="E2E WS 2"))
        auth_svc, _ = build_postgres_auth_services(
            db_session, settings=settings, db_manager=db_mgr
        )
        admin1, _ = auth_svc.provision_administrator(
            email=admin1_email,
            display_name="E2E Admin 1",
            password="SyntheticLivePass#2026",
            workspace_id=ws1_id,
        )
        admin2, _ = auth_svc.provision_administrator(
            email=admin2_email,
            display_name="E2E Admin 2",
            password="SyntheticLivePass#2026",
            workspace_id=ws2_id,
        )

    app = create_app(settings=settings)
    app.state.db_manager = db_mgr

    @app.get("/_e2e/workspaces/{workspace_id}")
    def _ws_guard(
        workspace_id: str,
        ctx: WorkspaceContext = Depends(get_current_workspace_context),
        authz: WorkspaceAuthorizationService = Depends(get_workspace_authz_service),
    ):
        require_workspace_access(UUID(workspace_id), ctx, authz, resource_type="e2e")
        return {"workspace_id": str(ctx.workspace_id)}

    @app.post("/_e2e/partial-rollback/{slug}")
    def _partial_rollback(slug: str, db=Depends(get_db_session)):
        db.add(Workspace(id=uuid4(), slug=slug, name="Should Roll Back"))
        db.flush()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Simulated error")

    with TestClient(app, base_url="https://testserver") as client:
        yield {
            "client": client,
            "app": app,
            "db_mgr": db_mgr,
            "ws1_id": ws1_id,
            "ws2_id": ws2_id,
            "admin1_id": admin1.id,
            "admin2_id": admin2.id,
            "admin1_email": admin1_email,
            "admin2_email": admin2_email,
        }
    db_mgr.dispose()


def test_live_pg_login_me_csrf_concurrent_replay_and_isolation(live_http_env) -> None:
    """Full live FastAPI-to-PostgreSQL login, CSRF, concurrent refresh, replay & isolation."""
    client: TestClient = live_http_env["client"]
    db_mgr: DatabaseManager = live_http_env["db_mgr"]
    ws1_id = str(live_http_env["ws1_id"])
    ws2_id = str(live_http_env["ws2_id"])

    # Unsuccessful login persists auth.login.failed in PostgreSQL
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": live_http_env["admin1_email"], "password": "WrongPassword#123"},
        headers={"Origin": _ORIGIN},
    )
    assert bad_login.status_code == 401
    with db_mgr.session() as db_session:
        failed_audits = (
            db_session.execute(
                select(AuditEvent).where(
                    AuditEvent.actor_administrator_id == live_http_env["admin1_id"],
                    AuditEvent.event_type == "auth.login.failed",
                )
            )
            .scalars()
            .all()
        )
        assert len(failed_audits) >= 1

    # Successful login for Admin 1 & Admin 2
    login_r1 = client.post(
        "/api/v1/auth/login",
        json={"email": live_http_env["admin1_email"], "password": "SyntheticLivePass#2026"},
        headers={"Origin": _ORIGIN},
    )
    assert login_r1.status_code == 200
    access1 = login_r1.json()["access_token"]
    csrf1 = login_r1.json()["csrf_token"]
    initial_refresh1 = client.cookies.get("autox_refresh_token")

    with TestClient(live_http_env["app"], base_url="https://testserver") as c2:
        login_r2 = c2.post(
            "/api/v1/auth/login",
            json={"email": live_http_env["admin2_email"], "password": "SyntheticLivePass#2026"},
            headers={"Origin": _ORIGIN},
        )
        assert login_r2.status_code == 200
        csrf2 = login_r2.json()["csrf_token"]

    # /me verified against live PostgreSQL session
    me_r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access1}"})
    assert me_r.status_code == 200
    assert me_r.json()["workspace_id"] == ws1_id

    # Cross-workspace denial + independent audit persistence
    assert (
        client.get(
            f"/_e2e/workspaces/{ws1_id}", headers={"Authorization": f"Bearer {access1}"}
        ).status_code
        == 200
    )
    assert (
        client.get(
            f"/_e2e/workspaces/{ws2_id}", headers={"Authorization": f"Bearer {access1}"}
        ).status_code
        == 403
    )
    with db_mgr.session() as db_session:
        denied_audits = (
            db_session.execute(
                select(AuditEvent).where(
                    AuditEvent.actor_administrator_id == live_http_env["admin1_id"],
                    AuditEvent.event_type == "workspace.access.denied",
                )
            )
            .scalars()
            .all()
        )
        assert len(denied_audits) >= 1

    # Cross-session CSRF token rejected (403)
    client.cookies.set("autox_csrf_token", csrf2)
    assert (
        client.post(
            "/api/v1/auth/refresh",
            headers={"Origin": _ORIGIN, "X-CSRF-Token": csrf2},
        ).status_code
        == 403
    )

    # Concurrent refresh race -> 1 succeeds (200), 1 triggers replay revocation (401)
    def _race():
        with TestClient(live_http_env["app"], base_url="https://testserver") as c:
            c.cookies.set("autox_refresh_token", initial_refresh1)
            c.cookies.set("autox_csrf_token", csrf1)
            return c.post(
                "/api/v1/auth/refresh",
                headers={"Origin": _ORIGIN, "X-CSRF-Token": csrf1},
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted([pool.submit(_race).result().status_code for _ in range(2)])
    assert results == [200, 401]

    # Session is persistently revoked in PostgreSQL after replay
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access1}"}).status_code
        == 401
    )
    with db_mgr.session() as db_session:
        sessions = (
            db_session.execute(
                select(AuthenticationSession).where(
                    AuthenticationSession.administrator_id == live_http_env["admin1_id"]
                )
            )
            .scalars()
            .all()
        )
        assert any(s.status == "revoked" and s.revoked_reason == "refresh_token_replay" for s in sessions)


def test_live_pg_logout_and_partial_rollback_and_db_failure(live_http_env) -> None:
    """Verify logout revocation, partial rollback on HTTPException, and 503 DB failure."""
    client: TestClient = live_http_env["client"]
    db_mgr: DatabaseManager = live_http_env["db_mgr"]

    # Partial write + HTTPException must roll back in PostgreSQL
    rollback_slug = f"rollback-{uuid4().hex[:8]}"
    rb_resp = client.post(f"/_e2e/partial-rollback/{rollback_slug}")
    assert rb_resp.status_code == 400
    with db_mgr.session() as db_session:
        found = db_session.execute(
            select(Workspace).where(Workspace.slug == rollback_slug)
        ).scalar_one_or_none()
        assert found is None

    # Login -> Refresh -> Logout
    login_r = client.post(
        "/api/v1/auth/login",
        json={"email": live_http_env["admin2_email"], "password": "SyntheticLivePass#2026"},
        headers={"Origin": _ORIGIN},
    )
    assert login_r.status_code == 200
    csrf = login_r.json()["csrf_token"]

    ref_r = client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": _ORIGIN, "X-CSRF-Token": csrf},
    )
    assert ref_r.status_code == 200
    new_access = ref_r.json()["access_token"]
    new_csrf = ref_r.json()["csrf_token"]

    logout_r = client.post(
        "/api/v1/auth/logout",
        headers={
            "Origin": _ORIGIN,
            "Authorization": f"Bearer {new_access}",
            "X-CSRF-Token": new_csrf,
        },
    )
    assert logout_r.status_code == 204
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_access}"}).status_code
        == 401
    )

    # DB failure handling (503)
    class _DownDb:
        def session_factory(self):
            raise OperationalError("SELECT 1", {}, Exception("simulated outage"))

    live_http_env["app"].state.db_manager = _DownDb()
    fail_r = client.post(
        "/api/v1/auth/login",
        json={"email": live_http_env["admin2_email"], "password": "SyntheticLivePass#2026"},
        headers={"Origin": _ORIGIN},
    )
    assert fail_r.status_code == 503
