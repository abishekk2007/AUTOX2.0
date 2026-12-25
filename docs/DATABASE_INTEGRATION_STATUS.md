# AUTOX 2.0 — Database Integration & Pre-Merge Plan (`backend-extension` ↔ `database-reports`)

> **Backend Commit:** `19939be4c0c04c3fd635be0122f9af9ed08c67c9` (`backend-extension`)
> **Database Reference Commit:** `f2293f1c83106672493532001a70cdcb78dbd7ed` (`database-reports`, Alembic `580f4111339c`)

---

## 1. Repository & Atomic Refresh Compatibility

- **Domain Records & Protocols:** `database/repositories/records.py` and `database/repositories/auth.py` match `backend/app/auth/interfaces.py` across all 6 entities.
- **Live Flow Atomic Wiring (`backend/app/auth/pg_bridge.py` + `service.py`):**
  - `build_postgres_auth_services(db_session, settings=..., db_manager=...)` binds `AuthenticationService._atomic_refresh_fn` to `rotate_refresh_with_postgres_lock(...)`, which delegates directly to `database.repositories.auth.rotate_refresh_token_atomic(...)`.
  - **Commit Guarantee:** `rotate_refresh_with_postgres_lock(...)` executes `rotate_refresh_token_atomic(...)` outside any outer `db_manager.session()` transaction. On replay, `rotate_refresh_token_atomic` commits the session revocation and `auth.session.revoked` audit record *before* raising `RefreshTokenReplayDetectedError`, which `pg_bridge` maps to `RefreshTokenReplayError` without rolling back the revocation.

---

## 2. Unified Database Configuration Proposal (Task 2)

| Setting | Canonical (`DATABASE_URL`) | Alternative (`DB_*`) |
| :--- | :--- | :--- |
| **Usage** | Preferred for Neon cloud, Railway, and unified backend config | Optional local fallback (`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_SSLMODE`) |
| **Driver** | Normalized to `postgresql+psycopg` | `postgresql+psycopg` |
| **TLS / Neon** | `?sslmode=require` (or `verify-full`) in `DATABASE_URL` | `DB_SSLMODE=require` passed as `query={"sslmode": ...}` |

### Required Validation Rules (for `integration-phase2`)
1. **Reject Ambiguity:** If `DATABASE_URL` is non-empty **and** any of `DB_HOST`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` is also explicitly set, raise `DatabaseConfigurationError` rather than silently ignoring `DB_*`.
2. **Reject Placeholders:** Reject `CHANGE_ME_LOCAL_DB_PASSWORD`, `USER`, `PASSWORD`, or `HOST` placeholders in either mode.
3. **Secret Hygiene:** Always use SQLAlchemy `URL.create(...)` / `make_url(...)` and `masked_url()` (`hide_password=True`); never log raw `DATABASE_URL` or `DB_PASSWORD`.

---

## 3. Dependency Alignment Report (Task 3)

Comparison of `backend/requirements.txt` (`backend-extension`) vs root `requirements.txt` (`database-reports`):

| Category | Packages | Status |
| :--- | :--- | :--- |
| **Shared & Exact Version Match** | `alembic==1.20.1`, `argon2-cffi==25.1.0`, `argon2-cffi-bindings==26.2.0`, `cffi==2.1.1`, `colorama==0.4.6`, `iniconfig==2.3.1`, `Mako==1.4.3`, `MarkupSafe==3.0.4`, `packaging==26.4`, `pluggy==1.7.0`, `psycopg==3.3.11`, `psycopg-binary==3.3.11`, `pycparser==3.12`, `Pygments==2.21.1`, `pytest==9.2.0`, `python-dotenv==1.2.4`, `SQLAlchemy==2.1.10`, `typing_extensions==4.16.0`, `tzdata==2026.6` | **19 packages — 100% identical versions** |
| **Backend-only (Web/JWT/Config)** | `fastapi==0.168.4`, `pydantic==2.14.4`, `pydantic-settings==2.16.4`, `PyJWT==2.15.1`, `uvicorn==0.58.0`, `starlette==1.11.2`, `httpx==0.29.0`, `anyio==4.16.0`, `annotated-doc`, `annotated-types`, `certifi`, `click`, `h11`, `httpcore`, `httptools`, `idna`, `opentelemetry-api`, `pydantic_core`, `PyYAML`, `typing-inspection`, `watchfiles`, `websockets` | Compatible; no conflicts |
| **Database/Reports-only** | `openpyxl==3.1.5`, `et_xmlfile==2.0.0` | Compatible; needed for Excel mapping/reporting |
| **Version Conflicts** | **None** | Zero conflicts |

**Recommended Canonical Management:** On `integration-phase2`, maintain one unified `requirements.txt` (or `backend/requirements.txt` + `-r` reference) combining both sets with zero upgrades, while preserving `database-reports` root `requirements.txt` until team consolidation.

---

## 4. `integration-phase2` Branch & Merge Conflict Plan (Task 4)

> **Do NOT create, merge, or push `integration-phase2` until project lead approves.**

Suggested safe workflow (from `19939be` + `f2293f1`):
```powershell
git checkout -b integration-phase2 origin/backend-extension
git merge --no-commit --no-ff origin/database-reports
```

| File | Conflict Risk | Resolution Plan |
| :--- | :--- | :--- |
| `.gitignore` | **High (Both modified)** | Union both: keep `backend-extension` root-anchored `/reports/`, `/logs/`, `/uploads/`, `/captured_messages/` (so `backend/app/reports/` stays trackable) + `database-reports` `/reports/output/`, `/reports/generated/`, `secrets/`, `.mypy_cache/`, `.ruff_cache/`, `*.pdf` (or `/reports/*.pdf`). |
| `.env.example` | **High (Both modified)** | Merge `backend-extension` app/JWT/cookie/rate-limit settings with `database-reports` `DB_POOL_*` and `REPORTS_OUTPUT_DIR`; document `DATABASE_URL` as canonical with `DB_*` optional fallback. |
| `README.md` | **Low (Only `backend-extension` modified)** | Keep `backend-extension` startup docs (port `8001`) and add `database-reports` Alembic/DB test commands. |
| `requirements.txt` vs `backend/requirements.txt` | **None (Different paths)** | Keep both during transition or add `openpyxl==3.1.5` & `et_xmlfile==2.0.0` to `backend/requirements.txt` if running from a single venv. |
| `backend/app/core/config.py` & `database/config.py` | **None (Different paths)** | Add mutual-exclusion validation if both `DATABASE_URL` and `DB_*` are set. |
| `docs/` | **None (Different filenames)** | Keep `API_CONTRACT.md`, `DATABASE_SCHEMA_PROPOSAL.md`, `PHASE2_AUTH_DB_PROPOSAL.md`, `DATABASE_INTEGRATION_STATUS.md`, and `database_setup.md`. |
| `backend/tests/` vs `tests/` | **None (Different directories)** | Run `pytest backend/tests tests -v` on `integration-phase2` (isolated local PostgreSQL required for `tests/`). |

---

## 5. Actual PostgreSQL Integration Test Plan (Task 5 — PENDING EXECUTION)

To be executed on `integration-phase2` against an **isolated local PostgreSQL** database (before Neon cloud provisioning):
1. `SELECT 1` live PostgreSQL connectivity & `/api/v1/health` DB readiness check.
2. `alembic upgrade head` (`e140262d4afd` → `580f4111339c`) verifying all 6 tables, constraints, and indexes.
3. Administrator provisioning + Argon2id verification + login + `authentication_sessions` persistence.
4. PyJWT access token validation against live persisted session, admin, and membership rows.
5. Atomic refresh token rotation (`auth_service.refresh(...)` → `rotate_refresh_token_atomic` with `SELECT ... FOR UPDATE`).
6. Concurrent refresh race test (2 threads presenting the same refresh token simultaneously: 1 succeeds, 1 triggers `RefreshTokenReplayError` and revokes the session family).
7. Replay detection & logout session revocation persisted across transactions.
8. Transaction rollback on simulated mid-operation failure.
9. Cross-workspace access denial (Admin 1 ↔ Workspace 2) + `audit_events` persistence.
10. Database unavailability handling (`503 SERVICE_UNAVAILABLE` / `DatabaseConnectionError` without credential leakage).
