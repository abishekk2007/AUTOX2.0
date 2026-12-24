# AUTOX 2.0 — Database & Reports Setup Guide

**Module:** Database & Reports (`database-reports` branch)

**Team:** Team Alpha Nexus

**Stack:** Python 3.12.10 · PostgreSQL 19.0 · SQLAlchemy 2.1.10 · psycopg 3.3.11 · Alembic 1.20.1 · openpyxl 3.1.5

---

## 1. Proposed Directory Structure

```text
AUTOX2.0-Database/
├── .env.example                 # Template environment variables (safe to commit)
├── .gitignore                   # Excludes .venv, .env, caches, logs, employee data, reports
├── README.md                    # Project overview
├── requirements.txt             # Shared Python dependencies (coordinate changes with backend)
├── docs/
│   └── database_setup.md        # Setup & backend coordination documentation
├── database/
│   ├── __init__.py              # Public exports for database config & connection helpers
│   ├── config.py                # Environment-based DatabaseConfig loader & validation
│   ├── connection.py            # Pooled SQLAlchemy Engine, Session context manager & health check
│   ├── models/                  # [Phase 2] SQLAlchemy ORM models (16 tables)
│   ├── migrations/              # [Phase 2] Alembic migration scripts
│   └── seeds/                   # [Phase 2] Reference / development seed scripts
├── reports/
│   ├── __init__.py              # Reports package root
│   ├── generators/              # [Phase 3+] Attendance & analytics report generators
│   └── templates/               # [Phase 3+] Excel / report templates
└── tests/
    ├── __init__.py
    └── test_database_connection.py  # Unit & live PostgreSQL connectivity tests
```

---

## 2. Local Environment Setup

1. **Activate the virtual environment** (PowerShell):
   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```
2. **Create `.env` from `.env.example`**:
   ```powershell
   Copy-Item .env.example .env
   ```
   Update `DB_PASSWORD` in `.env` with your local PostgreSQL password for user `autox_dev` on database `autox_v2_dev`.
3. **Verify PostgreSQL connectivity**:
   ```powershell
   .\.venv\Scripts\python.exe -c "from database import check_database_connection; print('SELECT 1 OK:', check_database_connection())"
   ```
4. **Run automated tests**:
   ```powershell
   .\.venv\Scripts\pytest.exe -v
   ```

---

## 3. Backend Team Coordination Notes

To avoid merge conflicts and dependency drift across `database-reports` and `backend-extension`:

- **Shared `requirements.txt`:** Do not overwrite `requirements.txt` unilaterally. Current pinned versions used by Database & Reports:
  - `SQLAlchemy==2.1.10`
  - `psycopg==3.3.11` & `psycopg-binary==3.3.11`
  - `alembic==1.20.1`
  - `python-dotenv==1.2.4`
  - `openpyxl==3.1.5`
  - `pytest==9.2.0`
- **Database Access Contract:** Backend services can import `get_db_session` or `DatabaseManager` from `database` (`database.connection`), using the same `DB_*` environment variables defined in `.env.example`.
- **Schema Ownership:** The 16 production tables and Alembic migrations will be implemented under `database/models/` and `database/migrations/` in **Phase 2** after Phase 1 sign-off.
