"""HTTP, cookie, CSRF, CORS, concurrency, and error-handling tests for Phase 2C auth APIs.

All write-based tests run against isolated synthetic in-memory repositories and
protocol stubs so the shared Neon development database is never modified.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import threading
from uuid import uuid4

from fastapi import Depends, HTTPException, status
from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from sqlalchemy.exc import OperationalError

from backend.app.auth.dependencies import (
    get_current_workspace_context,
    get_workspace_authz_service,
    require_workspace_access,
)
from backend.app.auth.exceptions import InvalidCredentialsError, RefreshTokenReplayError
from backend.app.auth.interfaces import WorkspaceContext, WorkspaceRecord
from backend.app.auth.jwt import JWTService
from backend.app.auth.passwords import PasswordService
from backend.app.auth.rate_limit import InMemoryLoginRateLimiter
from backend.app.auth.service import AuthenticationService
from backend.app.auth.tokens import hash_token
from backend.app.auth.workspace import WorkspaceAuthorizationService
from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.tests.in_memory_auth import (
    InMemoryAdminRepo,
    InMemoryAuditRepo,
    InMemoryAuthStore,
    InMemoryMembershipRepo,
    InMemoryRefreshTokenRepo,
    InMemorySessionRepo,
    InMemoryWorkspaceRepo,
)

SYNTHETIC_JWT_SECRET = "synthetic-http-test-jwt-secret-key-min-32-chars"
SYNTHETIC_PASS_1 = "SyntheticHttpPass#Alpha2026"
SYNTHETIC_PASS_2 = "SyntheticHttpPass#Beta2026"
ALLOWED_ORIGIN = "https://app.example.invalid"
UNTRUSTED_ORIGIN = "https://evil.example.invalid"


@pytest.fixture
def http_auth_env():
    """Create a FastAPI app wired to isolated synthetic repositories with locking."""
    store = InMemoryAuthStore()
    ws_repo = InMemoryWorkspaceRepo(store)
    admin_repo = InMemoryAdminRepo(store)
    membership_repo = InMemoryMembershipRepo(store)
    session_repo = InMemorySessionRepo(store)
    refresh_repo = InMemoryRefreshTokenRepo(store)
    audit_repo = InMemoryAuditRepo(store)

    ws1 = WorkspaceRecord(id=uuid4(), slug="http-ws-1", name="HTTP Workspace 1")
    ws2 = WorkspaceRecord(id=uuid4(), slug="http-ws-2", name="HTTP Workspace 2")
    ws_repo.create(ws1)
    ws_repo.create(ws2)

    settings = Settings(
        _env_file=None,
        app_env="testing",
        log_level="WARNING",
        cors_origins=[ALLOWED_ORIGIN],
        jwt_secret_key=SYNTHETIC_JWT_SECRET,
        jwt_algorithm="HS256",
        jwt_issuer="autox-backend-http-test",
        jwt_audience="autox-admin-web-http-test",
        access_token_expire_minutes=15,
        refresh_token_expire_days=7,
        refresh_cookie_secure=True,
        refresh_cookie_samesite="lax",
        password_min_length=12,
        login_rate_limit_max_attempts=3,
        login_rate_limit_window_seconds=300,
    )

    password_service = PasswordService(
        min_length=12, time_cost=1, memory_cost=8192, parallelism=1
    )
    jwt_service = JWTService(
        secret_key=SYNTHETIC_JWT_SECRET,
        algorithm="HS256",
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
        access_token_expire_minutes=15,
    )
    rate_limiter = InMemoryLoginRateLimiter(max_attempts=3, window_seconds=300)
    lock = threading.Lock()

    def _build_auth_service() -> AuthenticationService:
        return AuthenticationService(
            admins=admin_repo,
            workspaces=ws_repo,
            memberships=membership_repo,
            sessions=session_repo,
            refresh_tokens=refresh_repo,
            audit_events=audit_repo,
            password_service=password_service,
            jwt_service=jwt_service,
            rate_limiter=rate_limiter,
            refresh_token_expire_days=7,
            access_token_expire_minutes=15,
        )

    auth_service = _build_auth_service()
    authz_service = WorkspaceAuthorizationService(audit_events=audit_repo)

    admin1, mem1 = auth_service.provision_administrator(
        email="http-admin1@example.invalid",
        display_name="HTTP Admin 1",
        password=SYNTHETIC_PASS_1,
        workspace_id=ws1.id,
    )
    admin2, mem2 = auth_service.provision_administrator(
        email="http-admin2@example.invalid",
        display_name="HTTP Admin 2",
        password=SYNTHETIC_PASS_2,
        workspace_id=ws2.id,
    )

    app = create_app(settings=settings)
    app.state.rate_limiter = rate_limiter
    app.state.auth_services_override = lambda _db: (auth_service, authz_service)

    def _atomic_refresh_locked(*, raw_refresh_token: str, request_id: str | None = None):
        with lock:
            return auth_service.refresh(
                raw_refresh_token=raw_refresh_token, request_id=request_id
            )

    app.state.atomic_refresh_override = _atomic_refresh_locked

    def _lookup_session(raw_refresh: str):
        stored = refresh_repo.get_by_hash(hash_token(raw_refresh))
        return stored.session_id if stored is not None else None

    app.state.refresh_session_lookup_override = _lookup_session

    # Bypass real DB session acquisition for isolated HTTP unit tests
    from backend.app.auth import dependencies as auth_deps

    def _fake_db_session():
        yield store

    app.dependency_overrides[auth_deps.get_db_session] = _fake_db_session

    # Test-only workspace-protected route verifying Task 4 isolation
    @app.get("/_test/workspaces/{workspace_id}/items")
    def _workspace_items(
        workspace_id: str,
        context: WorkspaceContext = Depends(get_current_workspace_context),
        authz: WorkspaceAuthorizationService = Depends(get_workspace_authz_service),
    ) -> dict[str, str]:
        from uuid import UUID

        require_workspace_access(
            UUID(workspace_id),
            context,
            authz,
            resource_type="synthetic_item",
            resource_id=workspace_id,
        )
        return {"workspace_id": str(context.workspace_id)}

    with TestClient(app, base_url="https://testserver") as client:
        yield {
            "client": client,
            "app": app,
            "store": store,
            "settings": settings,
            "ws1": ws1,
            "ws2": ws2,
            "admin1": admin1,
            "admin2": admin2,
            "mem1": mem1,
            "mem2": mem2,
            "jwt_service": jwt_service,
            "auth_service": auth_service,
        }


def test_login_sets_secure_httponly_cookie_and_hides_secrets(http_auth_env) -> None:
    client: TestClient = http_auth_env["client"]
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "http-admin1@example.invalid", "password": SYNTHETIC_PASS_1},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "access_token" in body
    assert "csrf_token" in body
    assert "refresh_token" not in body
    assert "password_hash" not in body["admin"]
    assert body["admin"]["workspace_id"] == str(http_auth_env["ws1"].id)

    set_cookies = resp.headers.get_list("set-cookie")
    refresh_cookie_hdr = [c for c in set_cookies if "autox_refresh_token=" in c][0]
    assert "HttpOnly" in refresh_cookie_hdr
    assert "Secure" in refresh_cookie_hdr
    assert "SameSite=lax" in refresh_cookie_hdr
    assert "Path=/api/v1/auth" in refresh_cookie_hdr
    assert "no-store" in resp.headers.get("cache-control", "")
    assert resp.headers.get("pragma") == "no-cache"


def test_login_invalid_credentials_and_disabled_admin(http_auth_env) -> None:
    client: TestClient = http_auth_env["client"]
    store: InMemoryAuthStore = http_auth_env["store"]

    bad_pw = client.post(
        "/api/v1/auth/login",
        json={"email": "http-admin1@example.invalid", "password": "WrongPassword#123"},
    )
    unknown = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.invalid", "password": "WrongPassword#123"},
    )
    assert bad_pw.status_code == 401
    assert unknown.status_code == 401
    assert bad_pw.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert any(e.event_type == "auth.login.failed" for e in store.audit_events)

    http_auth_env["admin2"].is_active = False
    disabled = client.post(
        "/api/v1/auth/login",
        json={"email": "http-admin2@example.invalid", "password": SYNTHETIC_PASS_2},
    )
    assert disabled.status_code == 401


def test_login_rate_limiting_returns_429(http_auth_env) -> None:
    client: TestClient = http_auth_env["client"]
    for _ in range(3):
        r = client.post(
            "/api/v1/auth/login",
            json={"email": "http-admin1@example.invalid", "password": "WrongPassword#123"},
        )
        assert r.status_code == 401

    limited = client.post(
        "/api/v1/auth/login",
        json={"email": "http-admin1@example.invalid", "password": SYNTHETIC_PASS_1},
    )
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "TOO_MANY_REQUESTS"


def test_refresh_csrf_and_untrusted_origin_rejected(http_auth_env) -> None:
    client: TestClient = http_auth_env["client"]
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "http-admin1@example.invalid", "password": SYNTHETIC_PASS_1},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    csrf = login_resp.json()["csrf_token"]

    # Missing CSRF header -> 403
    no_csrf = client.post("/api/v1/auth/refresh", headers={"Origin": ALLOWED_ORIGIN})
    assert no_csrf.status_code == 403

    # Mismatched CSRF -> 403
    bad_csrf = client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": "forged.csrf"},
    )
    assert bad_csrf.status_code == 403

    # Untrusted Origin -> 403
    bad_origin = client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": UNTRUSTED_ORIGIN, "X-CSRF-Token": csrf},
    )
    assert bad_origin.status_code == 403

    # Untrusted Origin on login -> 403
    bad_login_origin = client.post(
        "/api/v1/auth/login",
        json={"email": "http-admin1@example.invalid", "password": SYNTHETIC_PASS_1},
        headers={"Origin": UNTRUSTED_ORIGIN},
    )
    assert bad_login_origin.status_code == 403


def test_session_restoration_after_reload_and_me_endpoint(http_auth_env) -> None:
    client: TestClient = http_auth_env["client"]
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "http-admin1@example.invalid", "password": SYNTHETIC_PASS_1},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    csrf_cookie = client.cookies.get("autox_csrf_token")
    assert csrf_cookie

    # Simulate page reload: in-memory access token discarded; restore via cookie + CSRF
    refresh_resp = client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf_cookie},
    )
    assert refresh_resp.status_code == 200
    assert "no-store" in refresh_resp.headers.get("cache-control", "")
    new_access = refresh_resp.json()["access_token"]

    me_resp = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {new_access}"}
    )
    assert me_resp.status_code == 200
    assert "no-store" in me_resp.headers.get("cache-control", "")
    assert me_resp.json()["workspace_id"] == str(http_auth_env["ws1"].id)


def test_cross_session_csrf_token_rejected(http_auth_env) -> None:
    """A valid HMAC-signed CSRF token from Session B must be rejected on Session A."""
    with TestClient(http_auth_env["app"], base_url="https://testserver") as client_a:
        client_a.post(
            "/api/v1/auth/login",
            json={"email": "http-admin1@example.invalid", "password": SYNTHETIC_PASS_1},
            headers={"Origin": ALLOWED_ORIGIN},
        )
        with TestClient(http_auth_env["app"], base_url="https://testserver") as client_b:
            resp_b = client_b.post(
                "/api/v1/auth/login",
                json={"email": "http-admin2@example.invalid", "password": SYNTHETIC_PASS_2},
                headers={"Origin": ALLOWED_ORIGIN},
            )
            csrf_b = resp_b.json()["csrf_token"]

        # Present Session B's CSRF token against Session A's refresh cookie
        client_a.cookies.set("autox_csrf_token", csrf_b)
        cross_csrf = client_a.post(
            "/api/v1/auth/refresh",
            headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": csrf_b},
        )
        assert cross_csrf.status_code == 403


def test_get_db_session_rolls_back_partial_writes_on_auth_or_http_error() -> None:
    """Partial DB writes must roll back when AuthError or HTTPException is raised."""
    from backend.app.auth.dependencies import get_db_session

    class _SpySession:
        def __init__(self) -> None:
            self.committed = 0
            self.rolled_back = 0
            self.closed = 0
            self.pending_writes: list[str] = []

        def commit(self) -> None:
            self.committed += 1

        def rollback(self) -> None:
            self.rolled_back += 1
            self.pending_writes.clear()

        def close(self) -> None:
            self.closed += 1

    class _SpyManager:
        def __init__(self) -> None:
            self.last_session: _SpySession | None = None

        def session_factory(self) -> _SpySession:
            self.last_session = _SpySession()
            return self.last_session

    app = create_app(settings=Settings(_env_file=None, app_env="testing"))
    spy_mgr = _SpyManager()
    app.state.db_manager = spy_mgr

    @app.get("/_test/partial-auth-fail")
    def _partial_auth_fail(db=_Depends_placeholder if False else Depends(get_db_session)):
        db.pending_writes.append("partial_row")
        raise InvalidCredentialsError("Simulated auth failure")

    @app.get("/_test/partial-http-fail")
    def _partial_http_fail(db=Depends(get_db_session)):
        db.pending_writes.append("partial_row")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Denied")

    with TestClient(app, raise_server_exceptions=False) as client:
        r1 = client.get("/_test/partial-auth-fail")
        assert r1.status_code == 500
        assert spy_mgr.last_session is not None
        assert spy_mgr.last_session.committed == 0
        assert spy_mgr.last_session.rolled_back == 1
        assert spy_mgr.last_session.pending_writes == []

        r2 = client.get("/_test/partial-http-fail")
        assert r2.status_code == 403
        assert spy_mgr.last_session.committed == 0
        assert spy_mgr.last_session.rolled_back == 1
        assert spy_mgr.last_session.pending_writes == []


def test_replay_detection_and_concurrent_refresh_revokes_session(http_auth_env) -> None:
    client: TestClient = http_auth_env["client"]
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "http-admin1@example.invalid", "password": SYNTHETIC_PASS_1},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    access_token = login_resp.json()["access_token"]
    initial_refresh = client.cookies.get("autox_refresh_token")
    initial_csrf = login_resp.json()["csrf_token"]

    # Concurrent refresh race with identical initial token
    def _do_refresh():
        with TestClient(http_auth_env["app"]) as c:
            c.cookies.set("autox_refresh_token", initial_refresh)
            c.cookies.set("autox_csrf_token", initial_csrf)
            return c.post(
                "/api/v1/auth/refresh",
                headers={"Origin": ALLOWED_ORIGIN, "X-CSRF-Token": initial_csrf},
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        r1, r2 = [f.result() for f in (pool.submit(_do_refresh), pool.submit(_do_refresh))]

    statuses = sorted([r1.status_code, r2.status_code])
    assert statuses == [200, 401]

    # Because replay occurred on the losing concurrent call, session is now revoked
    me_after = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"}
    )
    assert me_after.status_code == 401


def test_logout_revokes_session_and_clears_cookies(http_auth_env) -> None:
    client: TestClient = http_auth_env["client"]
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "http-admin1@example.invalid", "password": SYNTHETIC_PASS_1},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    access = login_resp.json()["access_token"]
    csrf = login_resp.json()["csrf_token"]

    logout_resp = client.post(
        "/api/v1/auth/logout",
        headers={
            "Origin": ALLOWED_ORIGIN,
            "Authorization": f"Bearer {access}",
            "X-CSRF-Token": csrf,
        },
    )
    assert logout_resp.status_code == 204
    set_cookies = " ".join(logout_resp.headers.get_list("set-cookie"))
    assert "autox_refresh_token=" in set_cookies

    me_after = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"}
    )
    assert me_after.status_code == 401


def test_http_cross_workspace_access_denied_and_audited(http_auth_env) -> None:
    client: TestClient = http_auth_env["client"]
    store: InMemoryAuthStore = http_auth_env["store"]
    ws1_id = str(http_auth_env["ws1"].id)
    ws2_id = str(http_auth_env["ws2"].id)

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "http-admin1@example.invalid", "password": SYNTHETIC_PASS_1},
    )
    access = login_resp.json()["access_token"]

    ok_resp = client.get(
        f"/_test/workspaces/{ws1_id}/items",
        headers={"Authorization": f"Bearer {access}"},
    )
    assert ok_resp.status_code == 200

    denied_resp = client.get(
        f"/_test/workspaces/{ws2_id}/items",
        headers={"Authorization": f"Bearer {access}"},
    )
    assert denied_resp.status_code == 403
    assert any(e.event_type == "workspace.access.denied" for e in store.audit_events)


def test_jwt_expiration_and_revoked_membership_on_me(http_auth_env) -> None:
    client: TestClient = http_auth_env["client"]
    jwt_service: JWTService = http_auth_env["jwt_service"]

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "http-admin1@example.invalid", "password": SYNTHETIC_PASS_1},
    )
    access = login_resp.json()["access_token"]
    claims = jwt_service.decode_access_token(access)

    expired_token, _ = jwt_service.create_access_token(
        admin_id=claims.admin_id,
        workspace_id=claims.workspace_id,
        session_id=claims.session_id,
        now=datetime.now(timezone.utc) - timedelta(minutes=30),
    )
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"}
        ).status_code
        == 401
    )

    http_auth_env["mem1"].status = "revoked"
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"}
        ).status_code
        == 401
    )


def test_cors_preflight_credentials_and_wildcard_rejected(http_auth_env) -> None:
    client: TestClient = http_auth_env["client"]
    preflight = client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": ALLOWED_ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type,X-CSRF-Token",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == ALLOWED_ORIGIN
    assert preflight.headers.get("access-control-allow-credentials") == "true"

    with pytest.raises(ValidationError):
        Settings(_env_file=None, cors_origins=["*"])


def test_database_failure_returns_503_and_health_reports_accurately() -> None:
    settings = Settings(
        _env_file=None,
        app_env="testing",
        log_level="WARNING",
        jwt_secret_key=SYNTHETIC_JWT_SECRET,
    )
    app = create_app(settings=settings)

    class _FailingDbManager:
        def session_factory(self):
            raise OperationalError("SELECT 1", {}, Exception("db-secret-host-123"))

        def check_connection(self):
            raise OperationalError("SELECT 1", {}, Exception("db-secret-host-123"))

    app.state.db_manager = _FailingDbManager()

    with TestClient(app, base_url="https://testserver") as client:
        # Health reports unavailable without leaking exception/hostname details
        health = client.get("/api/v1/health")
        assert health.status_code == 200
        hbody = health.json()
        assert hbody["checks"]["database"]["status"] == "unavailable"
        assert "db-secret-host-123" not in hbody["checks"]["database"]["detail"]
        assert hbody["checks"]["authentication"]["status"] == "configured"

        # Auth endpoint maps DB outage to 503 cleanly
        login_fail = client.post(
            "/api/v1/auth/login",
            json={"email": "admin@example.invalid", "password": SYNTHETIC_PASS_1},
        )
        assert login_fail.status_code == 503
        assert login_fail.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
        assert "db-secret-host-123" not in login_fail.json()["error"]["message"]
