"""Automated unit & security tests for Phase 2 auth and workspace isolation.

All tests run against synthetic data and in-memory repository test doubles.
PostgreSQL-backed integration tests remain pending until an isolated test DB
is available.
"""

from datetime import datetime, timedelta, timezone
import json
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
import jwt
import pytest

from backend.app.auth.exceptions import (
    AuthConfigurationError,
    InvalidCredentialsError,
    InvalidTokenError,
    PasswordPolicyError,
    RateLimitExceededError,
    RefreshTokenReplayError,
    TokenExpiredError,
    WorkspaceAccessDeniedError,
)
from backend.app.auth.interfaces import WorkspaceContext, WorkspaceRecord
from backend.app.auth.jwt import JWTService
from backend.app.auth.passwords import PasswordService
from backend.app.auth.rate_limit import InMemoryLoginRateLimiter
from backend.app.auth.service import AuthenticationService
from backend.app.auth.tokens import generate_csrf_token, verify_csrf_token
from backend.app.auth.workspace import (
    WorkspaceAuthorizationService,
    WorkspaceScopedRepository,
    build_workspace_context_dependency,
)
from backend.tests.in_memory_auth import (
    InMemoryAdminRepo,
    InMemoryAuditRepo,
    InMemoryAuthStore,
    InMemoryMembershipRepo,
    InMemoryRefreshTokenRepo,
    InMemorySessionRepo,
    InMemoryWorkspaceRepo,
    SyntheticWorkspaceResource,
)

SYNTHETIC_JWT_SECRET = "synthetic-test-jwt-secret-key-minimum-32-chars"
SYNTHETIC_PASSWORD_1 = "SyntheticPass#Alpha2026"
SYNTHETIC_PASSWORD_2 = "SyntheticPass#Beta2026"


@pytest.fixture
def auth_harness():
    """Create isolated synthetic workspaces, admins, services, and in-memory store."""
    store = InMemoryAuthStore()
    ws_repo = InMemoryWorkspaceRepo(store)
    admin_repo = InMemoryAdminRepo(store)
    membership_repo = InMemoryMembershipRepo(store)
    session_repo = InMemorySessionRepo(store)
    refresh_repo = InMemoryRefreshTokenRepo(store)
    audit_repo = InMemoryAuditRepo(store)

    ws1 = WorkspaceRecord(
        id=uuid4(),
        slug="synthetic-ws-1",
        name="Synthetic Workspace 1",
    )
    ws2 = WorkspaceRecord(
        id=uuid4(),
        slug="synthetic-ws-2",
        name="Synthetic Workspace 2",
    )
    ws_repo.create(ws1)
    ws_repo.create(ws2)

    password_service = PasswordService(
        min_length=12, time_cost=1, memory_cost=8192, parallelism=1
    )
    jwt_service = JWTService(
        secret_key=SYNTHETIC_JWT_SECRET,
        algorithm="HS256",
        issuer="autox-backend-test",
        audience="autox-admin-web-test",
        access_token_expire_minutes=15,
    )
    rate_limiter = InMemoryLoginRateLimiter(max_attempts=3, window_seconds=300)

    auth_service = AuthenticationService(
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
        token_pepper="synthetic-pepper",
    )
    authz_service = WorkspaceAuthorizationService(audit_events=audit_repo)

    admin1, mem1 = auth_service.provision_administrator(
        email="admin1@example.invalid",
        display_name="Synthetic Admin 1",
        password=SYNTHETIC_PASSWORD_1,
        workspace_id=ws1.id,
        request_id="req-prov-1",
    )
    admin2, mem2 = auth_service.provision_administrator(
        email="admin2@example.invalid",
        display_name="Synthetic Admin 2",
        password=SYNTHETIC_PASSWORD_2,
        workspace_id=ws2.id,
        request_id="req-prov-2",
    )

    return {
        "store": store,
        "ws1": ws1,
        "ws2": ws2,
        "admin1": admin1,
        "admin2": admin2,
        "mem1": mem1,
        "mem2": mem2,
        "password_service": password_service,
        "jwt_service": jwt_service,
        "rate_limiter": rate_limiter,
        "auth_service": auth_service,
        "authz_service": authz_service,
    }


def test_password_hashing_argon2id_and_policy() -> None:
    svc = PasswordService(min_length=12, time_cost=1, memory_cost=8192, parallelism=1)
    hashed = svc.hash_password(SYNTHETIC_PASSWORD_1)
    assert hashed.startswith("$argon2id$")
    assert SYNTHETIC_PASSWORD_1 not in hashed
    assert svc.verify_password(hashed, SYNTHETIC_PASSWORD_1) is True
    assert svc.verify_password(hashed, "WrongPassword#123") is False

    with pytest.raises(PasswordPolicyError):
        svc.hash_password("short#1")
    with pytest.raises(PasswordPolicyError):
        svc.hash_password("onlyletterswithoutnumbers")
    with pytest.raises(PasswordPolicyError):
        svc.hash_password("            ")


def test_jwt_config_rejects_weak_secret_or_unsupported_alg() -> None:
    with pytest.raises(AuthConfigurationError):
        JWTService(secret_key="too-short")
    with pytest.raises(AuthConfigurationError):
        JWTService(secret_key=SYNTHETIC_JWT_SECRET, algorithm="none")


def test_csrf_token_verification() -> None:
    token = generate_csrf_token()
    assert verify_csrf_token(token, token) is True
    assert verify_csrf_token(token, "wrong-token") is False
    assert verify_csrf_token(token, None) is False


def test_successful_login_and_no_secret_leakage_in_audit(auth_harness) -> None:
    auth_service: AuthenticationService = auth_harness["auth_service"]
    store: InMemoryAuthStore = auth_harness["store"]

    bundle = auth_service.login(
        email="ADMIN1@EXAMPLE.INVALID",
        password=SYNTHETIC_PASSWORD_1,
        client_ip="198.51.100.10",
        request_id="req-login-1",
    )
    assert bundle.access_token
    assert bundle.refresh_token
    assert bundle.csrf_token
    assert bundle.context.workspace_id == auth_harness["ws1"].id

    # Verify stored refresh token is hashed, not plaintext
    stored_tokens = list(store.refresh_tokens.values())
    assert len(stored_tokens) == 1
    assert stored_tokens[0].token_hash != bundle.refresh_token

    # Verify audit log does not leak password, JWT, or refresh token
    serialized_audit = json.dumps(
        [{"type": e.event_type, "meta": e.metadata} for e in store.audit_events]
    )
    assert SYNTHETIC_PASSWORD_1 not in serialized_audit
    assert bundle.access_token not in serialized_audit
    assert bundle.refresh_token not in serialized_audit
    assert any(e.event_type == "auth.login.success" for e in store.audit_events)


def test_incorrect_password_and_unknown_admin_identical_error(auth_harness) -> None:
    auth_service: AuthenticationService = auth_harness["auth_service"]

    with pytest.raises(InvalidCredentialsError) as wrong_pw:
        auth_service.login(
            email="admin1@example.invalid",
            password="WrongSyntheticPassword#99",
            client_ip="198.51.100.11",
        )
    with pytest.raises(InvalidCredentialsError) as unknown_user:
        auth_service.login(
            email="nonexistent@example.invalid",
            password="WrongSyntheticPassword#99",
            client_ip="198.51.100.11",
        )
    # Generic error message prevents administrator account enumeration
    assert str(wrong_pw.value) == str(unknown_user.value) == "Invalid credentials."


def test_disabled_admin_rejected(auth_harness) -> None:
    auth_service: AuthenticationService = auth_harness["auth_service"]
    auth_harness["admin1"].is_active = False

    with pytest.raises(InvalidCredentialsError):
        auth_service.login(
            email="admin1@example.invalid",
            password=SYNTHETIC_PASSWORD_1,
            client_ip="198.51.100.12",
        )


def test_token_validation_missing_invalid_expired_tampered(auth_harness) -> None:
    auth_service: AuthenticationService = auth_harness["auth_service"]
    jwt_service: JWTService = auth_harness["jwt_service"]

    bundle = auth_service.login(
        email="admin1@example.invalid",
        password=SYNTHETIC_PASSWORD_1,
        client_ip="198.51.100.13",
    )

    with pytest.raises(InvalidTokenError):
        auth_service.validate_access_token("")
    with pytest.raises(InvalidTokenError):
        auth_service.validate_access_token("not.a.jwt")

    # Tampered signature
    parts = bundle.access_token.split(".")
    tampered = f"{parts[0]}.{parts[1]}.tamperedSignature123"
    with pytest.raises(InvalidTokenError):
        auth_service.validate_access_token(tampered)

    # Expired token
    past = datetime.now(timezone.utc) - timedelta(minutes=30)
    expired_token, _ = jwt_service.create_access_token(
        admin_id=auth_harness["admin1"].id,
        workspace_id=auth_harness["ws1"].id,
        session_id=bundle.context.session_id,
        now=past,
    )
    with pytest.raises(TokenExpiredError):
        auth_service.validate_access_token(expired_token)

    # Wrong issuer / audience
    wrong_iss = jwt.encode(
        {
            "sub": str(auth_harness["admin1"].id),
            "ws_id": str(auth_harness["ws1"].id),
            "sid": str(bundle.context.session_id),
            "role": "workspace_admin",
            "typ": "access",
            "jti": str(uuid4()),
            "iss": "rogue-issuer",
            "aud": "autox-admin-web-test",
            "iat": int(datetime.now(timezone.utc).timestamp()),
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp()),
        },
        SYNTHETIC_JWT_SECRET,
        algorithm="HS256",
    )
    with pytest.raises(InvalidTokenError):
        auth_service.validate_access_token(wrong_iss)


def test_refresh_rotation_and_replay_revokes_session(auth_harness) -> None:
    auth_service: AuthenticationService = auth_harness["auth_service"]
    store: InMemoryAuthStore = auth_harness["store"]

    login_bundle = auth_service.login(
        email="admin1@example.invalid",
        password=SYNTHETIC_PASSWORD_1,
        client_ip="198.51.100.14",
    )
    rotated_bundle = auth_service.refresh(
        raw_refresh_token=login_bundle.refresh_token,
        request_id="req-refresh-1",
    )
    assert rotated_bundle.refresh_token != login_bundle.refresh_token
    assert rotated_bundle.context.workspace_id == auth_harness["ws1"].id

    # Replaying the already-used original refresh token must revoke the whole session
    with pytest.raises(RefreshTokenReplayError):
        auth_service.refresh(
            raw_refresh_token=login_bundle.refresh_token,
            request_id="req-replay",
        )

    # Even the newly rotated token and access token must now be invalid
    with pytest.raises(RefreshTokenReplayError):
        auth_service.refresh(raw_refresh_token=rotated_bundle.refresh_token)
    with pytest.raises(InvalidTokenError):
        auth_service.validate_access_token(rotated_bundle.access_token)
    assert any(e.event_type == "auth.session.revoked" for e in store.audit_events)


def test_logout_revokes_session_and_tokens(auth_harness) -> None:
    auth_service: AuthenticationService = auth_harness["auth_service"]

    bundle = auth_service.login(
        email="admin1@example.invalid",
        password=SYNTHETIC_PASSWORD_1,
        client_ip="198.51.100.15",
    )
    auth_service.logout(session_id=bundle.context.session_id, request_id="req-logout")

    with pytest.raises(InvalidTokenError):
        auth_service.validate_access_token(bundle.access_token)
    with pytest.raises(RefreshTokenReplayError):
        auth_service.refresh(raw_refresh_token=bundle.refresh_token)


def test_login_rate_limiting(auth_harness) -> None:
    auth_service: AuthenticationService = auth_harness["auth_service"]
    now = datetime.now(timezone.utc)

    for i in range(3):
        with pytest.raises(InvalidCredentialsError):
            auth_service.login(
                email="admin1@example.invalid",
                password="WrongPassword#123",
                client_ip="198.51.100.16",
                now=now + timedelta(seconds=i),
            )

    with pytest.raises(RateLimitExceededError):
        auth_service.login(
            email="admin1@example.invalid",
            password=SYNTHETIC_PASSWORD_1,
            client_ip="198.51.100.16",
            now=now + timedelta(seconds=10),
        )


def test_workspace_isolation_and_cross_workspace_denial(auth_harness) -> None:
    auth_service: AuthenticationService = auth_harness["auth_service"]
    authz: WorkspaceAuthorizationService = auth_harness["authz_service"]
    store: InMemoryAuthStore = auth_harness["store"]

    b1 = auth_service.login(
        email="admin1@example.invalid",
        password=SYNTHETIC_PASSWORD_1,
        client_ip="198.51.100.20",
    )
    b2 = auth_service.login(
        email="admin2@example.invalid",
        password=SYNTHETIC_PASSWORD_2,
        client_ip="198.51.100.21",
    )

    repo = WorkspaceScopedRepository[SyntheticWorkspaceResource](
        authz=authz, resource_type="attendance_record"
    )
    res_ws1 = SyntheticWorkspaceResource(
        id=uuid4(), workspace_id=auth_harness["ws1"].id, label="WS1 Synthetic"
    )
    res_ws2 = SyntheticWorkspaceResource(
        id=uuid4(), workspace_id=auth_harness["ws2"].id, label="WS2 Synthetic"
    )

    # Admin 1 -> WS1 OK; Admin 2 -> WS2 OK
    assert repo.ensure_owned(b1.context, res_ws1, entity_id=str(res_ws1.id)) is res_ws1
    assert repo.ensure_owned(b2.context, res_ws2, entity_id=str(res_ws2.id)) is res_ws2

    # Admin 1 -> WS2 DENIED; Admin 2 -> WS1 DENIED
    with pytest.raises(WorkspaceAccessDeniedError):
        repo.ensure_owned(
            b1.context, res_ws2, entity_id=str(res_ws2.id), request_id="req-idor-1"
        )
    with pytest.raises(WorkspaceAccessDeniedError):
        repo.ensure_owned(
            b2.context, res_ws1, entity_id=str(res_ws1.id), request_id="req-idor-2"
        )

    assert repo.filter_for_workspace(b1.context, [res_ws1, res_ws2]) == [res_ws1]
    assert repo.filter_for_workspace(b2.context, [res_ws1, res_ws2]) == [res_ws2]

    denial_events = [
        e for e in store.audit_events if e.event_type == "workspace.access.denied"
    ]
    assert len(denial_events) == 2


def test_manipulated_workspace_id_in_jwt_and_revoked_membership(auth_harness) -> None:
    auth_service: AuthenticationService = auth_harness["auth_service"]
    jwt_service: JWTService = auth_harness["jwt_service"]

    bundle = auth_service.login(
        email="admin1@example.invalid",
        password=SYNTHETIC_PASSWORD_1,
        client_ip="198.51.100.22",
    )

    # Token claiming admin1 belongs to ws2 must be rejected by server-side membership check
    forged_ws_token, _ = jwt_service.create_access_token(
        admin_id=auth_harness["admin1"].id,
        workspace_id=auth_harness["ws2"].id,
        session_id=bundle.context.session_id,
    )
    with pytest.raises(InvalidTokenError):
        auth_service.validate_access_token(forged_ws_token)

    # Revoking admin1's membership blocks both access validation and refresh
    auth_harness["mem1"].status = "revoked"
    with pytest.raises(InvalidTokenError):
        auth_service.validate_access_token(bundle.access_token)
    with pytest.raises(InvalidTokenError):
        auth_service.refresh(raw_refresh_token=bundle.refresh_token)


def test_fastapi_workspace_dependency_missing_and_valid_tokens(auth_harness) -> None:
    auth_service: AuthenticationService = auth_harness["auth_service"]
    dep = build_workspace_context_dependency(lambda _req: auth_service)

    test_app = FastAPI()

    @test_app.get("/_test/me")
    def _me(ctx: WorkspaceContext = Depends(dep)) -> dict[str, str]:
        return {"admin_id": str(ctx.admin_id), "workspace_id": str(ctx.workspace_id)}

    bundle = auth_service.login(
        email="admin1@example.invalid",
        password=SYNTHETIC_PASSWORD_1,
        client_ip="198.51.100.23",
    )

    with TestClient(test_app) as client:
        missing_resp = client.get("/_test/me")
        assert missing_resp.status_code == 401

        ok_resp = client.get(
            "/_test/me", headers={"Authorization": f"Bearer {bundle.access_token}"}
        )
        assert ok_resp.status_code == 200
        assert ok_resp.json()["workspace_id"] == str(auth_harness["ws1"].id)
