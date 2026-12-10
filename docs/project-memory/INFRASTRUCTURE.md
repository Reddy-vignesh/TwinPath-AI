# Infrastructure Mapping — Decision Twin AI (TwinPath AI)

> **Last Verified:** 2026-12-09 (GitHub API, Render MCP, Supabase MCP, live HTTPS acceptance suite).

---

## 1. Infrastructure Topology Diagram

```mermaid
flowchart TB
    Local["Local Dev / Worktrees\n(main canonical baseline)\nPrivate pg_dump backups outside Git"]
    GH["GitHub: Reddy-vignesh/TwinPath-AI\nmain = staging = 95ed045+\nGit Credential Manager verified"]
    CI["GitHub Actions (.github/workflows/ci.yml)\n5 jobs: Lint, Pytest, Frontend, PG Migrations, Docker\nRun 48316830294 on 95ed045: SUCCESS"]

    subgraph RenderProd["Render Production (Live Services on main)"]
        RFE["twinpath-ai.onrender.com\nStatic Frontend\nLIVE: 530a875"]
        RBE["twinpath-backend.onrender.com\nPython Web Service (python -m app.server)\nLIVE: 95ed045 | CORS locked to frontend"]
    end

    subgraph RenderStage["Render Staging Blueprint (render.yaml — NOT PROVISIONED)"]
        SFE["twinpath-ai-staging\nNot provisioned"]
        SBE["twinpath-backend-staging\nNot provisioned"]
        SDB["twinpath-db-staging\nNot provisioned"]
    end

    ProdDB["Supabase PostgreSQL 17 (twinpath-db, ap-southeast-1)\nAlembic: cb0432bf2701 | 19/19 tables RLS locked\nAnon Data API: HTTP 401 blocked"]

    Local -->|"git push main (authorized)"| GH
    GH -->|"push / PR"| CI
    GH -->|"main autoDeploy: yes"| RFE
    GH -->|"main autoDeploy: yes"| RBE
    RFE -->|"HTTPS + HttpOnly cookie API calls"| RBE
    RBE -->|"DATABASE_URL (asyncpg pooler)"| ProdDB
    SFE -.-> SBE -.-> SDB
```

---

## 2. GitHub Repository (`VERIFIED`)

| Field | Value |
|---|---|
| **Owner / Name** | `Reddy-vignesh/TwinPath-AI` |
| **Visibility / Remote** | Public (`https://github.com/Reddy-vignesh/TwinPath-AI.git`) |
| **Default Branch** | `main` (`protected: False`, permanent primary & production branch) |
| **Remote Branches** | `main`, `staging`, `project_recovery_audit` synced at `95ed045` (+ final `docs/project-memory` commit on `main`) |
| **Tags / Releases** | None |
| **Pull Requests** | PR #1 (`staging -> main`, `f669164`), PR #2 (`project_recovery_audit -> staging`, `4754efa`) |
| **Write Auth** | `VERIFIED` via Windows Git Credential Manager (`username=Reddy-vignesh`). `gh` CLI is not installed. |
| **CI Pipeline** | `.github/workflows/ci.yml` runs on `push` (`main`, `develop`, `staging`) and `pull_request` (`main`, `staging`). Latest run `48316830294` on `95ed045` succeeded (`success`). |

---

## 3. Render Services (`VERIFIED` via Render MCP)

- **Workspace:** Owner Render workspace (`My Workspace`, `0` Render Postgres instances, `0` synced Blueprints).

### Production Services

| Service | Hostname / Type | Branch & Auto-Deploy | Build / Start / Root | Live Commit & Status (`VERIFIED`) |
|---|---|---|---|---|
| **Frontend (`twinpath-ai`)** | `https://twinpath-ai.onrender.com` (`static_site`) | `main`, `autoDeploy: yes` | `rootDir: frontend`, `npm install; npm run build`, `dist` | **`530a875`** (`live`, 2026-12-09T15:07:39Z) |
| **Backend (`twinpath-backend`)** | `https://twinpath-backend.onrender.com` (`web_service`, `free`, `singapore`) | `main`, `autoDeploy: yes` | `rootDir: backend`, `pip install -r requirements.txt`, **`python -m app.server`**, `healthCheckPath: "/api/v1/health/ready"` | **`95ed045`** (`live`, 2026-12-09T13:56:59Z). `alembic upgrade head`, `Database connection verified`, `Catalogs ready`, Gunicorn `UvicornWorker` cleanly started; `/careers` returns HTTP `200` (`20` items). |

- **Environment Variable Verification (`VERIFIED`):** Owner confirmed `DATABASE_URL`, `APP_ENV=production`, `JWT_SECRET_KEY`, `BREVO_API_KEY`, `APP_DEBUG=false` (default), and updated `CORS_ORIGINS=https://twinpath-ai.onrender.com` (verified via live CORS preflight checks; Render MCP `list_environment_variables` / `update_environment_variables` return `forbidden`).
- **Branch Safety (`VERIFIED`):** Both Render services track **`main`** (authoritative production branch). `staging` is optional and does **not** trigger Render deployments.

### Render Access & MCP Compatibility (`VERIFIED`)
- **Render MCP:** Connected & operational (`https://mcp.render.com/mcp` via `~/.gemini/config/mcp_config.json`, Bearer API key). Supported read/ops tools work (`list_services`, `get_service`, `list_deploys`, `list_events`, `list_logs`, `update_environment_variables` with `deploy: false`), except `list_environment_variables` returns `forbidden` and no `update_service` tool is exposed (`startCommand`/`healthCheckPath` changes use Render Dashboard).
- **Browser Fallback:** Chrome DevTools connection to `https://dashboard.render.com` requires `chrome://inspect/#remote-debugging` (`DevToolsActivePort`).

### Staging Blueprint (`render.yaml` — Optional / **NOT PROVISIONED**)

> Retained in the repository (`render.yaml`) strictly as an **optional, unprovisioned** Blueprint for creating an isolated staging environment on Render (`0` connected Blueprints verified via Render MCP). Production services deploy directly from `main`.

| Blueprint Resource | Type / Plan | Configuration | Live Probe |
|---|---|---|---|
| `twinpath-backend-staging` | `web` (`runtime: python`, `plan: free`, `rootDir: backend`) | `pip install -r requirements.txt`, `python -m app.server`, `/api/v1/health/ready`, `APP_ENV=production`, `APP_DEBUG=false`, `JWT_SECRET_KEY` (generated), `DATABASE_URL` (from `twinpath-db-staging`), `CORS_ORIGINS` (`sync: false`) | HTTP `404` |
| `twinpath-ai-staging` | `web` (`runtime: static`, `rootDir: frontend`) | `npm ci && npm run build`, `staticPublishPath: dist`, `VITE_API_URL` (`sync: false`), SPA rewrite `/* -> /index.html` | DNS unresolved |
| `twinpath-db-staging` | PostgreSQL (`plan: free`) | `databaseName: decisiontwin_staging`, `user: decisiontwin_staging` | Not created |

---

## 4. Database Infrastructure Status

- **Production Database (`VERIFIED` via Supabase MCP & Live Health Check):**
  - **Provider:** **Supabase** (`twinpath-db`, region `ap-southeast-1`, `ACTIVE_HEALTHY`, PostgreSQL `17.6.1.147`).
  - **Migration & Security Status:** `alembic_version = cb0432bf2701`, `auth_limits` table present, `19/19` tables RLS-enabled with `0` `anon`/`authenticated` `public` grants, PostgREST Data API returns `401`, and `15` original user accounts remain preserved with `0` orphans.
  - **Live Backend Connection (`VERIFIED`):** `GET /api/v1/health/ready` reports `status=ready`, `database.status=connected` (~`11ms`), matching `Database connection verified` in Render startup logs.
- **Local Environment (`VERIFIED`):**
  - Root `.env` (`POSTGRES_HOST=postgres`) and `backend/.env` (`POSTGRES_HOST=localhost`) both target local PostgreSQL (`decisiontwin_db`), **not** Supabase.
  - Port `localhost:5432` is currently closed.
  - Local SQLite files (`backend/decisiontwin.db` legacy with `58` FK violations, and `backend/decisiontwin-repaired.db` copy-repaired to `cb0432bf2701` with `0` FK violations) exist strictly as untracked local developer files excluded by `.gitignore`.

---

## 5. Environment Variables Inventory (Names & Exposure Only)

| Variable | Consumed By | Required in Prod | Safe for Frontend? | Purpose |
|---|---|---|---|---|
| `APP_ENV` | Backend | Yes (`production`) | No | Selects validation & cookie security (`Secure`, `SameSite=None`) |
| `APP_DEBUG` | Backend | Yes (`false`) | No | Must be `false` in production (`config.py` enforces) |
| `DATABASE_URL` | Backend | Yes | No (Secret) | `postgresql+asyncpg://...` DSN (auto-normalizes `postgres://`/`postgresql://`) |
| `ALLOW_SQLITE_FALLBACK` | Backend | Must be `false` | No | Dev-only opt-in; rejected outside `development` |
| `JWT_SECRET_KEY` | Backend | Yes (>=32 chars, non-default) | No (Secret) | HS256 JWT signing secret |
| `CORS_ORIGINS` | Backend | Yes (exact origins) | No | Comma-separated exact HTTPS origins (`*` forbidden) |
| `GOOGLE_CLIENT_ID` | Backend | If Google OAuth used | Public client ID | Server-side ID token `aud` verification |
| `BREVO_API_KEY` / `SMTP_*` | Backend | If OTP email active | No (Secret) | OTP email dispatch (`BREVO_API_KEY` preferred on cloud) |
| `UVICORN_WORKERS` | Backend | Optional (`1` default) | No | Gunicorn worker count (`server.py`) |
| `VITE_API_URL` | Frontend build | Yes for staging/custom BE | Yes (build-time) | Exact backend `/api/v1` origin baked into Vite bundle |
| `VITE_GOOGLE_CLIENT_ID` | Frontend build | If overriding default | Yes (build-time) | Must match backend `GOOGLE_CLIENT_ID` |
