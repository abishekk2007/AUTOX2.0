# AUTOX 2.0 — Proposed Phase 2 Database Schema & Ownership Boundaries

> **STATUS: PROPOSED — PENDING `database-reports` APPROVAL**
>
> This document defines the proposed six-table authentication, workspace isolation, and security audit schema for Neon PostgreSQL.
> No canonical Alembic migrations have been created in `backend-extension` yet to avoid competing with `database-reports` schema ownership.

---

## 1. Ownership Boundaries

| Area | Owner Branch | Scope |
| :--- | :--- | :--- |
| **Canonical PostgreSQL DDL & Alembic Migrations** | `database-reports` | `alembic.ini`, `alembic/versions/*`, table/index/constraint definitions, migration review |
| **Auth & Workspace Application Logic** | `backend-extension` | Argon2id hashing, PyJWT access tokens, rotating refresh tokens, workspace-scoped repository enforcement, audit event emission |
| **Frontend Session & Token Handling** | `frontend-ai` | In-memory access token state, `credentials: "include"` fetch config, `X-CSRF-Token` header |

---

## 2. Shared Conventions

- **Primary Keys:** `UUID` (generated via `uuid.uuid4()` or PostgreSQL `gen_random_uuid()`).
- **Timestamps:** `TIMESTAMPTZ` stored in UTC (`timezone=True` in SQLAlchemy).
- **Soft Disable / Revocation:** Administrators, workspaces, memberships, and sessions are disabled/revoked via explicit status/boolean flags and timestamps rather than destructive deletes.
- **No Plaintext Secrets:** `password_hash` stores Argon2id PHC strings; `refresh_tokens.token_hash` stores keyed/hex SHA-256 hashes; `audit_events.metadata_json` must never store passwords, raw tokens, or connection strings.

---

## 3. Proposed Tables

### 3.1 `workspaces`
Represents the two isolated administrator workspaces.

| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY` | Workspace identifier |
| `slug` | `VARCHAR(64)` | `UNIQUE NOT NULL` | Stable URL/system slug (e.g. `workspace-a`) |
| `name` | `VARCHAR(128)` | `NOT NULL` | Display name |
| `timezone` | `VARCHAR(64)` | `NOT NULL DEFAULT 'Asia/Kolkata'` | Workspace local reporting timezone |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | Inactive workspaces reject all access |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |

### 3.2 `administrators`
Stores administrator accounts (no public registration; provisioned securely via CLI/admin script).

| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY` | Administrator identifier |
| `email` | `VARCHAR(255)` | `UNIQUE NOT NULL` | Normalized lowercase email |
| `display_name` | `VARCHAR(128)` | `NOT NULL` | Human-readable name |
| `password_hash` | `TEXT` | `NOT NULL` | Argon2id hash |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT TRUE` | Disabled admins cannot login or refresh |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |

- **Index:** `CREATE UNIQUE INDEX uq_administrators_email_lower ON administrators (LOWER(email));`

### 3.3 `workspace_memberships`
Binds an administrator to their assigned isolated workspace.

| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY` | Membership identifier |
| `administrator_id` | `UUID` | `NOT NULL REFERENCES administrators(id) ON DELETE RESTRICT` | FK |
| `workspace_id` | `UUID` | `NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT` | FK |
| `role` | `VARCHAR(32)` | `NOT NULL DEFAULT 'workspace_admin'` | Explicit role |
| `status` | `VARCHAR(16)` | `NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'revoked'))` | Revoked memberships are rejected |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |
| `revoked_at` | `TIMESTAMPTZ` | `NULL` | Set on revocation |

- **Constraints:**
  - `UNIQUE (administrator_id, workspace_id)`
  - Partial unique index (enforces 1 active workspace per admin): `CREATE UNIQUE INDEX uq_active_membership_per_admin ON workspace_memberships (administrator_id) WHERE status = 'active';`

### 3.4 `authentication_sessions`
Tracks active and revoked administrator login sessions.

| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY` | Session ID (`sid` claim in JWT) |
| `administrator_id` | `UUID` | `NOT NULL REFERENCES administrators(id) ON DELETE RESTRICT` | FK |
| `workspace_id` | `UUID` | `NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT` | FK |
| `status` | `VARCHAR(16)` | `NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'revoked', 'expired'))` | Session state |
| `revoked_reason` | `VARCHAR(128)` | `NULL` | e.g. `logout`, `refresh_token_replay`, `admin_disabled` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | Absolute session expiry |
| `revoked_at` | `TIMESTAMPTZ` | `NULL` | UTC |

- **Index:** `(administrator_id, status)`, `(workspace_id, status)`

### 3.5 `refresh_tokens`
Stores hashed rotating refresh tokens bound to an `authentication_session`.

| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY` | Token record ID |
| `session_id` | `UUID` | `NOT NULL REFERENCES authentication_sessions(id) ON DELETE CASCADE` | FK |
| `token_hash` | `CHAR(64)` | `UNIQUE NOT NULL` | Hex SHA-256 / HMAC-SHA256 digest |
| `parent_token_id` | `UUID` | `NULL REFERENCES refresh_tokens(id) ON DELETE SET NULL` | Rotation lineage |
| `is_used` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Set `TRUE` once rotated |
| `is_revoked` | `BOOLEAN` | `NOT NULL DEFAULT FALSE` | Set `TRUE` on logout/replay |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | UTC |
| `used_at` | `TIMESTAMPTZ` | `NULL` | UTC |
| `revoked_at` | `TIMESTAMPTZ` | `NULL` | UTC |

- **Concurrency Note for Phase 2 DB Integration (Required Transaction Boundaries):**
  Refresh token rotation **must** execute inside an explicit database transaction with pessimistic row locking:
  1. `BEGIN` transaction.
  2. `SELECT ... FROM refresh_tokens WHERE token_hash = :digest FOR UPDATE;` (locks the presented token row).
  3. `SELECT ... FROM authentication_sessions WHERE id = :session_id FOR UPDATE;` (locks the parent session row).
  4. **If `is_used = TRUE` or `is_revoked = TRUE` (Replay Detected):**
     - `UPDATE authentication_sessions SET status = 'revoked', revoked_reason = 'refresh_token_replay', revoked_at = now()`
     - `UPDATE refresh_tokens SET is_revoked = TRUE, revoked_at = now() WHERE session_id = :session_id`
     - `INSERT INTO audit_events (...)` (`auth.session.revoked`)
     - **`COMMIT`** (so the revocation persists even though the HTTP request returns `401 UNAUTHORIZED`) and raise `RefreshTokenReplayError`.
  5. **If valid & unused:**
     - `UPDATE refresh_tokens SET is_used = TRUE, used_at = now() WHERE id = :token_id`
     - `INSERT INTO refresh_tokens (...)` (new rotated child token with `parent_token_id = :token_id`)
     - `INSERT INTO audit_events (...)` (`auth.refresh`)
     - **`COMMIT`** and return the newly issued token bundle.
  - **Concurrency Guarantee:** Two simultaneous `/refresh` requests with the same token serialize on `FOR UPDATE`. The first request commits the rotation; the second observes `is_used = TRUE`, immediately revokes the entire session family, commits the revocation, and fails with `401`.

### 3.6 `audit_events`
Append-only security audit log.

| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY` | Audit event ID |
| `actor_administrator_id` | `UUID` | `NULL REFERENCES administrators(id) ON DELETE SET NULL` | Null for unknown email login attempts |
| `workspace_id` | `UUID` | `NULL REFERENCES workspaces(id) ON DELETE SET NULL` | Target or actor workspace |
| `event_type` | `VARCHAR(64)` | `NOT NULL` | `auth.login.success`, `auth.login.failed`, `auth.refresh`, `auth.logout`, `auth.session.revoked`, `workspace.access.denied`, `admin.provisioned` |
| `outcome` | `VARCHAR(16)` | `NOT NULL CHECK (outcome IN ('success', 'denied', 'failure'))` | Event outcome |
| `request_id` | `VARCHAR(128)` | `NULL` | Correlation ID from `X-Request-ID` |
| `metadata_json` | `JSONB` | `NOT NULL DEFAULT '{}'::jsonb` | Safe non-secret context only (maps to `AuditEventRecord.metadata` in Python to avoid SQLAlchemy's reserved `Base.metadata` name) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |

- **Index:** `(workspace_id, created_at DESC)`, `(event_type, created_at DESC)`

---

## 4. Entity Relationship Summary

```text
workspaces (1) ───< workspace_memberships >─── (1) administrators
    │                                                  │
    └───────────< authentication_sessions >────────────┘
                          │
                          └───< refresh_tokens (parent_token_id self-ref)
```

All future domain tables (`employees`, `whatsapp_groups`, `devices`, `captured_messages`, `attendance_records`, `reports`) must include `workspace_id UUID NOT NULL REFERENCES workspaces(id)` and enforce workspace-scoped queries.

---

## 5. Python Repository Interfaces & Transaction Semantics

The canonical persistence layer implemented by `database-reports` must satisfy the Python `Protocol` interfaces defined in `backend/app/auth/interfaces.py`:

| Repository Protocol | Method Signature | Expected Return | Notes |
| :--- | :--- | :--- | :--- |
| `AdministratorRepository` | `get_by_id(admin_id: UUID)` | `AdministratorRecord \| None` | Exact UUID match |
| `AdministratorRepository` | `get_by_email(normalized_email: str)` | `AdministratorRecord \| None` | Lowercase trimmed email (`uq_administrators_email_lower`) |
| `AdministratorRepository` | `create(admin: AdministratorRecord)` | `AdministratorRecord` | Persists Argon2id `password_hash`; raises on duplicate email |
| `WorkspaceRepository` | `get_by_id(workspace_id: UUID)` | `WorkspaceRecord \| None` | Exact UUID match |
| `WorkspaceRepository` | `create(workspace: WorkspaceRecord)` | `WorkspaceRecord` | Unique `slug` |
| `MembershipRepository` | `get_active_for_admin(admin_id: UUID)` | `WorkspaceMembershipRecord \| None` | Filters `status = 'active'` |
| `MembershipRepository` | `get_for_admin_and_workspace(admin_id: UUID, workspace_id: UUID)` | `WorkspaceMembershipRecord \| None` | Used for server-side workspace validation |
| `MembershipRepository` | `create(membership: WorkspaceMembershipRecord)` | `WorkspaceMembershipRecord` | Enforces `uq_active_membership_per_admin` |
| `MembershipRepository` | `revoke(membership_id: UUID, *, revoked_at: datetime)` | `None` | Sets `status = 'revoked'` and `revoked_at` |
| `SessionRepository` | `create(session: AuthSessionRecord)` | `AuthSessionRecord` | Creates active session |
| `SessionRepository` | `get_by_id(session_id: UUID)` | `AuthSessionRecord \| None` | Exact UUID match |
| `SessionRepository` | `revoke(session_id: UUID, *, reason: str, revoked_at: datetime)` | `None` | Sets `status = 'revoked'`, `revoked_reason`, `revoked_at` |
| `RefreshTokenRepository` | `create(token: RefreshTokenRecord)` | `RefreshTokenRecord` | Stores `token_hash` (never plaintext) |
| `RefreshTokenRepository` | `get_by_hash(token_hash: str)` | `RefreshTokenRecord \| None` | Lookup by SHA-256/HMAC digest |
| `RefreshTokenRepository` | `mark_used(token_id: UUID, *, used_at: datetime)` | `None` | Sets `is_used = TRUE`, `used_at` |
| `RefreshTokenRepository` | `revoke_all_for_session(session_id: UUID, *, revoked_at: datetime)` | `None` | Bulk-revokes all tokens for `session_id` |
| `AuditEventRepository` | `record(event: AuditEventRecord)` | `AuditEventRecord` | Append-only insert; maps `event.metadata` → `metadata_json` |

### Atomic Transaction & Commit Rules

- **Login (`AuthenticationService.login`):** Session creation, initial refresh token insert, and `auth.login.success` audit insert should commit atomically in a single transaction (failed logins commit `auth.login.failed` independently).
- **Refresh & Replay Revocation (`AuthenticationService.refresh`):** Must run inside an explicit transaction with `FOR UPDATE` locking on `refresh_tokens` and `authentication_sessions`. On replay detection, session revocation, bulk token revocation, and `auth.session.revoked` audit insert **must commit** before returning `401` to the caller.
- **Logout (`AuthenticationService.logout`):** Session revocation, bulk token revocation, and `auth.logout` audit insert commit atomically.
- **Schema/ORM Note:** PostgreSQL columns `updated_at` on `workspaces` and `administrators` are DB/ORM-managed `TIMESTAMPTZ NOT NULL DEFAULT now()`.
