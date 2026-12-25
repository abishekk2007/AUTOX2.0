# AUTOX 2.0 — Frontend Authentication Integration Guide (`frontend-ai`)

> **Status:** Provisional implementation on `integration-phase2` — **awaiting `frontend-ai` sign-off** on deployment topology and session-restoration behavior.

---

## 1. Implemented Authentication Endpoints

| Method | Path | Purpose | Auth |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/auth/login` | Authenticate admin, set `HttpOnly` refresh cookie + CSRF cookie, return short-lived access JWT | Public (rate-limited `429`) |
| `POST` | `/api/v1/auth/refresh` | Validate refresh cookie + `X-CSRF-Token` + `Origin`, rotate atomically, issue new access JWT & cookies | Refresh Cookie + CSRF |
| `POST` | `/api/v1/auth/logout` | Validate `Origin` + `X-CSRF-Token` + session, revoke session & tokens, clear cookies (`204 No Content`) | Bearer / Cookie + CSRF |
| `GET` | `/api/v1/auth/me` | Validate Bearer JWT against live DB session/admin/membership; return admin + workspace metadata | Bearer JWT |

All auth responses include `Cache-Control: no-store, no-cache, must-revalidate` and `Pragma: no-cache`.

---

## 2. Request & Response Schemas

### `POST /api/v1/auth/login`
- **Request:** `{ "email": "admin@example.invalid", "password": "<secret>" }`
- **Response (`200 OK`):**
  ```json
  {
    "access_token": "<jwt>",
    "token_type": "bearer",
    "expires_in": 900,
    "csrf_token": "<session_bound_hmac_token>",
    "admin": {
      "id": "<uuid>",
      "email": "admin@example.invalid",
      "display_name": "Admin Name",
      "workspace_id": "<uuid>",
      "workspace_name": "Workspace Name",
      "role": "workspace_admin"
    }
  }
  ```

### `POST /api/v1/auth/refresh`
- **Request:** Empty body; sends `autox_refresh_token` (`HttpOnly` cookie) + `X-CSRF-Token` header.
- **Response (`200 OK`):** `{ "access_token": "<jwt>", "token_type": "bearer", "expires_in": 900, "csrf_token": "<new_token>" }`

### `GET /api/v1/auth/me`
- **Response (`200 OK`):** Returns the `admin` object shown above.

---

## 3. Authentication Error Codes

All errors follow `{ "error": { "code": "...", "message": "...", "details": ..., "request_id": "..." } }`:
- `401 UNAUTHORIZED` — Invalid credentials, expired/tampered/revoked JWT, missing refresh cookie, or refresh replay.
- `403 FORBIDDEN` — Missing/invalid/cross-session `X-CSRF-Token`, untrusted `Origin`, or cross-workspace access.
- `422 VALIDATION_ERROR` — Malformed request payload.
- `429 TOO_MANY_REQUESTS` — Login rate limit exceeded.
- `503 SERVICE_UNAVAILABLE` — Database or auth configuration unavailable.

---

## 4. Cookie, CSRF & CORS Requirements

- **Cookies set by backend:**
  - `autox_refresh_token`: `HttpOnly=True`, `Secure=True` (prod HTTPS), `SameSite=lax` (default), `Path=/api/v1/auth`, `Max-Age=604800` (7 days). Never readable by JavaScript.
  - `autox_csrf_token`: `HttpOnly=False`, `Secure=True`, `SameSite=lax`, `Path=/`. Signature is **cryptographically bound to `session_id`**.
- **Required Frontend Headers & Fetch Config:**
  - Protected API calls: `Authorization: Bearer <access_token>` (kept in React memory only — **never** `localStorage` or `sessionStorage`).
  - `/login`, `/refresh`, `/logout`: must include `credentials: "include"`.
  - `/refresh`, `/logout`: must send `X-CSRF-Token: <csrf_token>`.
- **CORS:** `allow_credentials=True` with explicit `CORS_ORIGINS` (wildcard `*` is rejected).

---

## 5. Session Restoration & Concurrent Refresh Coordination

- **On Page Reload:**
  1. React starts with `access_token = null`.
  2. Read `autox_csrf_token` from `document.cookie` (works cleanly under a **same-origin API reverse proxy**).
  3. Call `POST /api/v1/auth/refresh` with `credentials: "include"` and `X-CSRF-Token`.
  4. On `200 OK`, store `access_token` and `csrf_token` in memory; on `401`, redirect to login.
- **Concurrent Refresh Prevention (Important):**
  - Refresh tokens are **single-use**. If two parallel API requests fail with `401` and both call `/refresh` simultaneously, the second call triggers **replay detection and revokes the entire session**.
  - **Frontend requirement:** Implement a single in-flight refresh promise (`refreshInFlightPromise`) in the API client so concurrent `401` responses await the same `/refresh` call.

---

## 6. Recommended Deployment Topology (Pending `frontend-ai` Approval)

- **Recommended (Preferred): Same-Origin API Reverse Proxy** (Vercel `rewrites` `/api/*` → Railway backend URL).
  - Eliminates cross-site / third-party cookie blocking in Safari, Firefox, and Brave, allows `document.cookie` access for `autox_csrf_token` on reload, and works with `SameSite=Lax; Secure`.
- **Alternative:** Same-site custom domains (`app.<domain>` + `api.<domain>`) — requires `Domain=.<domain>` or proxy if `document.cookie` must be shared across subdomains.
- **Cross-site `*.vercel.app` ↔ `*.up.railway.app` is NOT recommended** (third-party cookies blocked by modern browsers and `document.cookie` cannot read cross-origin CSRF cookies on reload).
- **Rate Limiting Note:** Backend currently uses `InMemoryLoginRateLimiter` (development/single-process only). Production multi-replica Railway deployment requires a shared Redis or PostgreSQL rate-limiter implementation.
