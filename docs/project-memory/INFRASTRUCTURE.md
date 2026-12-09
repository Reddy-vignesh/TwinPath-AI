# Infrastructure Mapping — Decision Twin AI (TwinPath AI)

> **Last Verified:** 2026-12-09 (GitHub API, git CLI, Render public HTTP probes, local file inspection).

---

## 1. Infrastructure Topology Diagram

```mermaid
flowchart TB
    Local["Local Dev / Worktrees\n(C:/Users/vighn/Documents/mine/Decision Ai Twin\n+ project_recovery_audit worktree)\nLocalhost:5432 CLOSED | SQLite snapshots on disk"]
    GH["GitHub: Reddy-vignesh/TwinPath-AI\nmain = f669164 | staging = f669164\nGit Credential Manager verified"]
    CI["GitHub Actions (.github/workflows/ci.yml)\n5 jobs: Lint, Pytest, Frontend, PG Migrations, Docker\nLast runs on f669164: SUCCESS"]

    subgraph RenderProd["Render Production (Existing Services)"]
        RFE["twinpath-ai.onrender.com\nStatic Frontend\nVERIFIED: Serving f669164"]
        RBE["twinpath-backend.onrender.com\nPython Web Service\nVERIFIED: Serving pre-f669164 (uvicorn), /careers=500"]
    end

    subgraph RenderStage["Render Staging Blueprint (render.yaml — NOT PROVISIONED)"]
        SFE["twinpath-ai-staging\nDNS unresolved"]
        SBE["twinpath-backend-staging\nHTTP 404"]
        SDB["twinpath-db-staging\ndecisiontwin_staging (plan: free)"]
    end

    ProdDB["Production PostgreSQL\nVERIFIED connected (11.82ms via /health/ready)\nProvider (Supabase vs Render) & migration state: BLOCKED"]

    Local -->|"git push (authorized)"| GH
    GH -->|"push / PR"| CI
    GH -->|"PR #1 merged to main (2026-12-09T08:00:03Z)"| RFE
    GH -.->|"deploy mismatch / unverified branch"| RBE
    RFE -->|"HTTPS API calls\n(VITE_API_URL / default prod URL)"| RBE
    RBE -->|"DATABASE_URL (asyncpg)"| ProdDB
    SFE -.-> SBE -.-> SDB
```

---

## 2. GitHub Repository (`VERIFIED`)

| Field | Value |
|---|---|
| **Owner / Name** | `Reddy-vignesh/TwinPath-AI` |
| **Visibility / Remote** | Public (`https://github.com/Reddy-vignesh/TwinPath-AI.git`) |
| **Default Branch** | `main` (`protected: False`) |
| **Remote Branches** | `main` -> `f6691649012095163fb7808418dfe40c716dd6f9`, `staging` -> `f6691649012095163fb7808418dfe40c716dd6f9` |
| **Tags / Releases** | None |
| **Pull Requests** | PR #1 (`staging` -> `main`, `merged: True` at `2026-12-09T08:00:03Z`, merge commit `f669164`) |
| **Write Auth** | `VERIFIED` via Windows Git Credential Manager (`username=Reddy-vignesh`, `git push --dry-run` exit 0). `gh` CLI is not installed. |
| **CI Pipeline** | `.github/workflows/ci.yml` runs on `push` (`main`, `develop`, `staging`) and `pull_request` (`main`, `staging`). Latest runs `48256795061` (`main`) and `48236985246`/`48234786565` (`staging`) at `f669164` all succeeded. |

---

## 3. Render Services (`VERIFIED` via Render MCP)

- **Workspace:** `My Workspace` (`tea-d9i80od8nd3s739ehfo0`), project `My project` (`prj-d9i82nrtqb8s738h74u0`), **0** Render Postgres instances (`list_postgres_instances` empty), **0** synced Blueprints.

### Production Services

| Service | Service ID | Branch & Auto-Deploy | Build / Start / Root | Live Commit & Status (`VERIFIED`) |
|---|---|---|---|---|
| **Frontend (`twinpath-ai`)** | `srv-d9i8urvaqgkc739n7csg` (`static_site`) | `main`, `autoDeploy: yes` | `rootDir: frontend`, `npm install; npm run build`, `dist` | **`f669164`** (`dep-dccgl0uk1f9s73adr5hg`, `live` 2026-12-09T08:00:51Z) |
| **Backend (`twinpath-backend`)** | `srv-d9i8puvaqgkc739mvtq0` (`web_service`, `free`, `singapore`) | `main`, `autoDeploy: yes` | `rootDir: backend`, `pip install -r requirements.txt`, **`gunicorn app.main:app -w 2 -k uvicorn.workers.UvicornWorker -b 0.0.0.0:$PORT`**, `healthCheckPath: ""` | **`182e56b`** (`dep-daqjorh45ssc73dk4ih0`, `live` 2026-09-24T15:11:27Z). Latest `f669164` deploy (`dep-dccgl0uk1f9s73adr5l0`) **`update_failed`** (`nonZeroExit: 1` at 08:02:30Z: `Credentialed CORS requires explicit origins`). |

- **Environment Variable Inspection (`BLOCKED`):** Render MCP `list_environment_variables` returned `forbidden`; startup failure log confirms `APP_ENV=production` and `CORS_ORIGINS` contains `*`. Exact values/presence of `BREVO_API_KEY`, `SMTP_*`, `GOOGLE_CLIENT_ID`, and `VITE_API_URL` require owner confirmation in Render Dashboard.
- **Branch Safety (`VERIFIED`):** Both Render services track **`main`**. Merging into **`staging`** does **not** trigger Render production deployments.

### Render Access & MCP Compatibility (`VERIFIED`)
- **Render MCP:** Connected & operational (`https://mcp.render.com/mcp` via `~/.gemini/config/mcp_config.json`, Bearer API key). Supported read/ops tools work (`list_services`, `get_service`, `list_deploys`, `list_events`, `list_logs`), except `list_environment_variables` returns `forbidden` on current key/scope.
- **Browser Fallback:** Chrome DevTools connection to `https://dashboard.render.com` requires `chrome://inspect/#remote-debugging` (`DevToolsActivePort`).

### Staging Blueprint (`render.yaml` — `VERIFIED` in repo, **NOT PROVISIONED**)

| Blueprint Resource | Type / Plan | Configuration | Live Probe |
|---|---|---|---|
| `twinpath-backend-staging` | `web` (`runtime: python`, `plan: free`, `rootDir: backend`) | `pip install -r requirements.txt`, `python -m app.server`, `/api/v1/health/ready`, `APP_ENV=production`, `APP_DEBUG=false`, `JWT_SECRET_KEY` (generated), `DATABASE_URL` (from `twinpath-db-staging`), `CORS_ORIGINS` (`sync: false`) | HTTP `404` |
| `twinpath-ai-staging` | `web` (`runtime: static`, `rootDir: frontend`) | `npm ci && npm run build`, `staticPublishPath: dist`, `VITE_API_URL` (`sync: false`), SPA rewrite `/* -> /index.html` | DNS unresolved |
| `twinpath-db-staging` | PostgreSQL (`plan: free`) | `databaseName: decisiontwin_staging`, `user: decisiontwin_staging` | Not created |

---

## 4. Database Infrastructure Status

- **Production Database (`VERIFIED` via Supabase MCP):**
  - **Provider:** **Supabase** (`Reddy-vignesh's Org`, project **`twinpath-db`**, ref/ID `minplatrbdpehcwwngrg`, region `ap-southeast-1`, status `ACTIVE_HEALTHY`, Postgres `17.6.1.147`, host `db.minplatrbdpehcwwngrg.supabase.co`).
  - **Live Usage Evidence:** `latest_refresh_token_at = 2026-12-09 03:58:14+00`, `active_sessions = 8`, `15` users, `15` profiles, `20` active careers, `98` skills, `30` user_skills, `29` otp_verifications, `101` refresh_tokens.
  - **Render `DATABASE_URL` Link:** `INFERRED` from live activity & `/api/v1/health/ready` (`11.82ms`), awaiting Render MCP/dashboard confirmation of exact Render env var configuration.
  - **Supabase MCP Access:** `VERIFIED` and functional via installed `supabase` plugin (`supabase_mcp`).
- **Local Environment (`VERIFIED`):**
  - Root `.env` (`POSTGRES_HOST=postgres`) and `backend/.env` (`POSTGRES_HOST=localhost`) both target local PostgreSQL (`decisiontwin_db`), **not** Supabase.
  - Port `localhost:5432` is currently closed.
  - `backend/decisiontwin.db` (legacy, `58` FK violations) and `backend/decisiontwin-repaired.db` (repaired copy, `cb0432bf2701`, `0` FK violations) exist locally in `C:\Users\vighn\Documents\mine\Decision Ai Twin\backend\`.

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
