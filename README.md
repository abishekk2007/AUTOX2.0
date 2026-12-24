# AUTOX 2.0

AI-Powered Automated Attendance Management System

Developed by Team Alpha Nexus.

## Development Modules

- Frontend and Gemini AI (`frontend-ai`)
- Backend and Chrome Extension (`backend-extension`)
- Database and Reporting (`database-reports`)

## Local Backend Development (Phase 1)

Use the existing `.venv` virtual environment. Port **8001** is the documented local backend development port (leaving port `8000` undisturbed).

### Start the Backend Server

From the repository root (PowerShell):

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8001 --reload
```

Or from inside `backend/`:

```powershell
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --reload
```

### Local Verification URLs

- Service metadata: `http://127.0.0.1:8001/`
- Interactive Swagger UI: `http://127.0.0.1:8001/docs`
- OpenAPI schema: `http://127.0.0.1:8001/openapi.json`
- Health endpoint: `http://127.0.0.1:8001/api/v1/health`

### Run Automated Tests

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -v
```

### Documentation

- Proposed shared API contracts (not implemented beyond Phase 1 health/root): `docs/API_CONTRACT.md`
