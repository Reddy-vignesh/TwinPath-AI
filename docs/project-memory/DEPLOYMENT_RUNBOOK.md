# Deployment Runbook — Decision Twin AI (TwinPath AI)

> **Status:** Local, CI, and live Render + Supabase production deployment runbook **VERIFIED END-TO-END** on `95ed045` (2026-12-09).

---

## 1. Pre-Deployment Verification Checklist (Local + CI)

Before pushing changes intended for staging or production:

1. **Backend Checks (`backend/`):**
   ```powershell
   $env:APP_ENV = "testing"
   $env:JWT_SECRET_KEY = "test-secret-key-minimum-32-characters-long-for-ci"
   .\.venv-stage1\Scripts\python.exe -m pytest -q
   .\.venv-stage1\Scripts\python.exe -m ruff check app/
   .\.venv-stage1\Scripts\python.exe -m black --check app/ alembic/env.py
   .\.venv-stage1\Scripts\python.exe -m mypy app/ --ignore-missing-imports
   ```
2. **Frontend Checks (`frontend/`):**
   ```powershell
   npm.cmd test
   npm.cmd run lint
   npx tsc -b --noEmit
   npm.cmd run build
   ```
3. **Database Compatibility Check:**
   - Review any new models vs. `backend/alembic/versions/`.
   - Confirm `alembic upgrade head` is idempotent and non-destructive on existing rows.
   - Verify backup availability on the target database before applying production migrations.
4. **Secret & Bundle Hygiene:**
   - Confirm `git status` / `git diff` contains no `.env`, `*.db`, `*.db.gz`, or credentials.
5. **CI Confirmation (`.github/workflows/ci.yml`):**
   - Push to `staging` (or feature branch -> PR to `staging`) and confirm all 5 GitHub Actions jobs pass:
     - `Backend Lint & Type Check`
     - `Backend Tests`
     - `Frontend Lint and Production Build`
     - `PostgreSQL migration smoke test` (runs `alembic upgrade head` twice + `scripts/check_postgres.py`)
     - `Docker Build` (includes `.env`/`.db` canary leak check)

---

## 2. Branch & Release Promotion Strategy

- **`main` branch (Primary & Production):** Canonical source of truth for all code, migrations, tests, and project memory. Both `twinpath-ai` and `twinpath-backend` on Render auto-deploy on commits to `main`.
- **Routine Workflow:** Fetch/branch or work against `main`, run all local checks (`pytest`, `ruff`, `black`, `mypy`, `npm test`, `npm run lint`, `tsc`, `npm run build`), update `docs/project-memory/*`, commit & push/merge verified changes to `main` (when deployment is authorized), monitor Render deployment, and verify production health & smoke tests.
- **Optional Isolation:** Use temporary feature branches or local worktrees for risky or multi-step changes; `staging` is optional and not required for routine tasks.
- **Never push untested/experimental code directly to `main`**, and always verify DB backup + Alembic compatibility before deploying schema changes.

---

## 3. Render Build & Start Commands (`render.yaml` Reference)

### Backend (`rootDir: backend`)
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `python -m app.server`
  - Executes `python -m alembic upgrade head` once (`check=True`), then `os.execvp` into Gunicorn (`app.main:app`, `--worker-class uvicorn.workers.UvicornWorker`, `--workers ${UVICORN_WORKERS:-1}`, `--timeout 120`, `--graceful-timeout 30`).
- **Health Check Path:** `/api/v1/health/ready`
- **Critical Production Env Vars:**
  - `APP_ENV=production`
  - `APP_DEBUG=false`
  - `JWT_SECRET_KEY` (stable >=32 chars, non-default)
  - `DATABASE_URL` (`postgresql+asyncpg://...` or `postgres://`/`postgresql://` normalized by `config.py`)
  - `CORS_ORIGINS` (exact HTTPS frontend origin, no path, no trailing slash, no `*`)
  - `BREVO_API_KEY` or `SMTP_*` (for registration/password-reset OTP emails)
  - `GOOGLE_CLIENT_ID` (if overriding default)

### Frontend (`rootDir: frontend`)
- **Build Command:** `npm ci && npm run build`
- **Publish Directory:** `dist`
- **Rewrite Rule:** `/* -> /index.html` (SPA routing)
- **Build-Time Env Vars:**
  - `VITE_API_URL` = exact backend HTTPS origin + `/api/v1` (requires rebuild if changed)
  - `VITE_GOOGLE_CLIENT_ID` (must match backend `GOOGLE_CLIENT_ID`)
- **Optional Blueprint (`render.yaml`):** Defines an unprovisioned Render staging stack (`twinpath-backend-staging`, `twinpath-ai-staging`, `twinpath-db-staging`) if isolated cloud staging is needed later.

---

## 4. Post-Deployment Verification Smoke Suite

After Render reports a live deployment (never assume push = deployed):

1. Confirm Render deployment record shows the **target commit SHA** and `Live` status.
2. Check startup logs for `alembic upgrade head` completion, `Database connection verified`, and `Catalogs ready`.
3. `GET /api/v1/health` -> HTTP `200`.
4. `GET /api/v1/health/ready` -> HTTP `200`, `data.status == "ready"`, `data.checks.database.status == "connected"`.
5. `GET /api/v1/careers` -> HTTP `200` returning `20` seeded career items (`VERIFIED` live).
6. `OPTIONS /api/v1/careers` with `Origin: <frontend-origin>` -> `access-control-allow-origin` matches exact frontend origin and `access-control-allow-credentials: true`.
7. Browser E2E using an isolated test account (never modify real user records):
   - Direct load & reload on `/login` and `/dashboard`
   - Register/OTP or Guest login -> reload persistence (`/auth/refresh` cookie)
   - Profile edit/save -> reload
   - PDF resume upload (review-only suggestions)
   - Recommendations, What-If Simulator, Annual USD Salary Estimates, Learning Roadmap, Career Comparison
   - Logout & protected route redirect

---

## 5. Rollback Procedure

- **Application Code Rollback:** Use Render Dashboard **Deployments -> Rollback to prior verified deploy** (or revert the offending commit on GitHub and redeploy).
- **Database Rollback Warning:** Rolling back application code does **not** roll back Alembic migrations.
  - Note: Migration `cb0432bf2701` has a no-op `downgrade()`, and `da28e013adc1` preserves `otp_verifications` on downgrade.
  - Always take a DB snapshot/backup before applying new schema migrations; restore from DB snapshot or write an explicit forward-fix migration if a schema change breaks production.
