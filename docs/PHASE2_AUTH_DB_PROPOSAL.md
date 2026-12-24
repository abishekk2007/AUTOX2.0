# AUTOX 2.0 — Phase 2 Proposed Auth & Database Coordination (REQUIRES APPROVAL)

> **STATUS: PROPOSED — NOT IMPLEMENTED**
>
> This document records the conflicts and missing decisions identified during **Phase 2 Task 1 (Existing Code Inspection)** and proposes the exact contract updates required before any Phase 2 authentication endpoints, workspace isolation code, or Alembic migrations are implemented.
>
> **Do not implement Phase 2 interfaces or database migrations until approved by `frontend-ai`, `database-reports`, and the project lead.**

---

## 1. Conflicts & Missing Decisions Found in Task 1

1. **Unapproved Shared Contracts:**
   - `docs/API_CONTRACT.md` is still marked `PROPOSED — NOT IMPLEMENTED`.
   - `origin/database-reports` and `origin/frontend-ai` currently contain only `README.md` (commit `faf9c61`), with no approved API or schema specifications.
2. **Refresh Token Transport Conflict (`API_CONTRACT.md` vs. Phase 2 Security Requirements):**
   - `docs/API_CONTRACT.md` Section 1 currently shows `"refresh_token"` returned in the JSON body of `POST /api/v1/auth/login` and implicitly sent in the request body of `POST /api/v1/auth/refresh`.
   - Phase 2 requires: *"Prefer secure HttpOnly cookies for refresh tokens where deployment topology permits. Include appropriate Secure, SameSite, CORS and CSRF protections. Do not store long-lived authentication tokens in browser localStorage."*
   - **Resolution needed from `frontend-ai`:** Confirm cross-origin cookie behavior between Vercel (frontend) and Railway (backend) — specifically `HttpOnly; Secure; SameSite=None` (or `Lax` if same-site) + `allow_credentials=True` on explicit `CORS_ORIGINS` + double-submit/header CSRF protection on `/api/v1/auth/refresh` and `/api/v1/auth/logout`.
3. **Identifier Format Conflict (`API_CONTRACT.md` vs. Phase 2 DB Schema):**
   - `docs/API_CONTRACT.md` examples use prefixed string IDs (`adm_01HQ...`, `ws_01HQ...`).
   - Phase 2 Task 2 specifies **UUID identifiers** across all authentication and workspace tables.
   - **Resolution needed from `database-reports` & `frontend-ai`:** Standardize on UUIDv4 strings in JSON responses and `UUID` primary/foreign keys in PostgreSQL.
4. **Health Endpoint Schema Expansion (`GET /api/v1/health`):**
   - Phase 1 reports `database`, `gemini_ai`, and `chrome_extension` as `not_implemented`.
   - Phase 2 Task 7 adds:
     - `application`: `ok`
     - `database`: `connected` | `unavailable` | `not_configured`
     - `authentication`: `configured` | `not_configured`
     - `gemini_ai`: `not_implemented`
     - `chrome_extension`: `not_implemented`
   - **Resolution needed:** Approve adding `authentication` and the new `database` statuses to `HealthChecks` in `docs/API_CONTRACT.md`.
5. **Missing Environment & Dependency Prerequisites:**
   - **Isolated PostgreSQL Test Database:** No `.env` or test `DATABASE_URL` is configured locally.
   - **Python Packages (not yet in `.venv`):** `alembic`, an Argon2id library (`argon2-cffi` or `pwdlib[argon2]`), and a JWT library (`PyJWT`).

---

## 2. Proposed Updates to `docs/API_CONTRACT.md` (Section 1 — Auth)

### `POST /api/v1/auth/login`
- **Request:** `{ "email": "admin-alpha@example.invalid", "password": "<secret>" }`
- **Response (`200 OK`):**
  - Sets `Set-Cookie: autox_refresh_token=<opaque_token>; HttpOnly; Secure; SameSite=None; Path=/api/v1/auth; Max-Age=...`
  - Returns short-lived access token in JSON (held in memory by React, never `localStorage`):
    ```json
    {
      "access_token": "<jwt>",
      "token_type": "bearer",
      "expires_in": 900,
      "csrf_token": "<csrf_token>",
      "admin": {
        "id": "00000000-0000-4000-8000-000000000001",
        "email": "admin-alpha@example.invalid",
        "display_name": "Synthetic Admin A",
        "workspace_id": "00000000-0000-4000-8000-000000000101",
        "workspace_name": "TRR Workspace A (Synthetic)",
        "role": "workspace_admin"
      }
    }
    ```
  - Invalid password, unknown email, disabled admin, or revoked membership all return `401 UNAUTHORIZED` with generic message `"Invalid credentials."` (no account enumeration).
  - Exceeding login rate limit returns `429 TOO_MANY_REQUESTS`.

### `POST /api/v1/auth/refresh`
- Reads `autox_refresh_token` from `HttpOnly` cookie and validates `X-CSRF-Token` header + `Origin`.
- Rotates the refresh token (revokes old token, issues new `Set-Cookie`) and returns a new short-lived `access_token`.
- Replay of an already-rotated/revoked refresh token revokes the entire `authentication_session` family and returns `401 UNAUTHORIZED`.

### `POST /api/v1/auth/logout`
- Requires valid `Authorization: Bearer <access_token>` (and/or refresh cookie + CSRF header).
- Revokes the active `authentication_session` and all associated `refresh_tokens`, clears the refresh cookie, and returns `204 No Content` (or `200 OK`).

### `GET /api/v1/auth/me`
- Requires valid `Authorization: Bearer <access_token>`.
- Re-validates active administrator and active workspace membership in DB and returns `admin` + `workspace` metadata.

---

## 3. Proposed Database Entities for `database-reports` Approval

All tables use `UUID` primary keys, explicit foreign keys, unique constraints, and `TIMESTAMPTZ` UTC timestamps:

1. **`workspaces`**
   - `id` (UUID PK), `slug` (TEXT UNIQUE NOT NULL), `name` (TEXT NOT NULL), `timezone` (TEXT NOT NULL DEFAULT `'Asia/Kolkata'`), `is_active` (BOOLEAN NOT NULL DEFAULT `true`), `created_at`, `updated_at`.
2. **`administrators`**
   - `id` (UUID PK), `email` (CITEXT/TEXT UNIQUE NOT NULL), `display_name` (TEXT NOT NULL), `password_hash` (TEXT NOT NULL — Argon2id), `is_active` (BOOLEAN NOT NULL DEFAULT `true`), `created_at`, `updated_at`.
3. **`workspace_memberships`**
   - `id` (UUID PK), `administrator_id` (UUID FK -> `administrators.id`), `workspace_id` (UUID FK -> `workspaces.id`), `role` (TEXT NOT NULL DEFAULT `'workspace_admin'`), `status` (TEXT NOT NULL DEFAULT `'active'` — `'active' | 'revoked'`), `created_at`, `revoked_at` (nullable).
   - Unique constraints: `(administrator_id, workspace_id)` and single-active-workspace enforcement per Phase 2 policy (if 1:1 admin-to-workspace is required, unique index on `administrator_id` where `status = 'active'`).
4. **`authentication_sessions`**
   - `id` (UUID PK), `administrator_id` (UUID FK), `workspace_id` (UUID FK), `status` (TEXT NOT NULL — `'active' | 'revoked' | 'expired'`), `revoked_reason` (TEXT nullable), `created_at`, `expires_at`, `revoked_at` (nullable).
5. **`refresh_tokens`**
   - `id` (UUID PK), `session_id` (UUID FK -> `authentication_sessions.id`), `token_hash` (TEXT UNIQUE NOT NULL — SHA-256/HMAC of opaque token), `parent_token_id` (UUID nullable FK -> `refresh_tokens.id`), `is_used` (BOOLEAN NOT NULL DEFAULT `false`), `is_revoked` (BOOLEAN NOT NULL DEFAULT `false`), `created_at`, `expires_at`, `used_at` (nullable), `revoked_at` (nullable).
6. **`audit_events`**
   - `id` (UUID PK), `actor_administrator_id` (UUID nullable FK), `workspace_id` (UUID nullable FK), `event_type` (TEXT NOT NULL — e.g. `auth.login.success`, `auth.login.failed`, `auth.refresh`, `auth.logout`, `auth.session.revoked`, `workspace.access.denied`, `admin.provisioned`), `request_id` (TEXT nullable), `outcome` (TEXT NOT NULL — `'success' | 'denied' | 'failure'`), `metadata_json` (JSONB NOT NULL DEFAULT `'{}'` — never stores passwords, tokens, or DB credentials), `created_at`.

---

## 4. Deployment Topology, Cross-Site Cookies & Production Rate Limiting

### 4.1 Cross-Site Cookie Limitations (`*.vercel.app` ↔ `*.up.railway.app`)
- Hosting the frontend on `*.vercel.app` and the backend on `*.up.railway.app` places them on **different eTLD+1 sites** (cross-site / third-party context):
  - `SameSite=Lax` cookies are **not sent** on cross-site `fetch()` POST requests (`/api/v1/auth/refresh`, `/api/v1/auth/logout`).
  - `SameSite=None; Secure` cookies are increasingly blocked or partitioned by Safari ITP, Firefox Enhanced Tracking Protection, Brave, and Chrome third-party cookie restrictions.
- **Recommended Production Options (for `frontend-ai` & deployment sign-off):**
  1. **Option A — Same-Site Custom Domains (Recommended):** Serve frontend on `app.<domain>` (Vercel) and backend on `api.<domain>` (Railway). Both share the same eTLD+1 (`<domain>`), making the refresh cookie **first-party / same-site** (`HttpOnly; Secure; SameSite=Lax`).
  2. **Option B — Same-Origin Reverse Proxy (Recommended for preview/no-custom-domain):** Proxy `/api/*` through Vercel `rewrites` to the Railway backend. The browser talks strictly to a single origin (`SameSite=Lax; Secure; HttpOnly`, no third-party cookie restrictions).

### 4.2 CSRF Token Binding Requirement
- When HTTP routes `/api/v1/auth/refresh` and `/api/v1/auth/logout` are wired, the CSRF token must be **bound to the session/cookie** (either an HMAC-signed CSRF token bound to `session_id` verified against `X-CSRF-Token`, or a `SameSite` readable `autox_csrf_token` double-submit cookie compared in constant time against `X-CSRF-Token` plus `Origin` header validation).

### 4.3 Production Login Rate Limiting
- `InMemoryLoginRateLimiter` in `backend/app/auth/rate_limit.py` is **development and single-process testing only** — state is lost on restart and not shared across multiple Railway workers/replicas.
- **Production Proposal:** Implement the `LoginRateLimiter` protocol backed by a shared store (Redis atomic sliding window / token bucket, or a PostgreSQL rate-limit counter table keyed by hashed email + IP).

---

## 5. Approval & Unblock Checklist

Before Phase 2 implementation begins, please confirm:
- [ ] **`frontend-ai` & `database-reports` sign-off** on the proposed auth contract (`HttpOnly` cookie + CSRF + UUIDs + updated `/api/v1/health` schema) and the 6-table schema ownership boundary.
- [ ] **Dependency approval** to install `alembic`, `argon2-cffi` (or `pwdlib[argon2]`), and `PyJWT` in `.venv` and update `backend/requirements.txt`.
- [ ] **Isolated PostgreSQL test database** `DATABASE_URL` (non-production) available for Alembic migration and cross-workspace security integration tests.
