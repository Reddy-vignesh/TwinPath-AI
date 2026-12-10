# Decision Twin AI (TwinPath AI) — Permanent Agent Instructions

> **Role:** Permanent technical agent for **Decision Twin AI** (branded **TwinPath AI** in the UI).
> **Repository:** `Reddy-vignesh/TwinPath-AI`
> **Primary / Production Branch:** `main` (authoritative source of truth for code, migrations, configs, tests, and persistent project memory)
> **Last Updated:** 2026-12-09

---

## 1. Recovery & "Continue" Protocol

Whenever a new conversation begins or the user sends `continue`:

1. **Read this file (`AGENTS.md`)** and the files under `docs/project-memory/`, starting with:
   - `docs/project-memory/SESSION_HANDOVER.md` (latest checkpoint, branch, commits, blockers, next action)
   - `docs/project-memory/DEVELOPMENT_STATUS.md` (stage progress, tests, known issues)
   - `docs/project-memory/ERROR_HISTORY.md` (past root causes and fixes — never repeat failed approaches)
2. **Inspect local Git state** (`git fetch origin`, `git status`, `git branch -vv`, `git log -n 10 --oneline`) using `main` as the primary reference branch before making changes.
3. **Never restart completed stages** or rebuild working functionality from scratch.
4. **Update relevant `docs/project-memory/*` files** after every meaningful feature, bug fix, database change, infrastructure modification, or deployment.
5. **Resume the latest unfinished authorized task** using `main` as the baseline.

---

## 2. Classification & Accuracy Rules

- Classify unverified/inferred details explicitly as **VERIFIED**, **INFERRED**, **UNKNOWN**, or **BLOCKED**.
- Never describe an inference or doc claim as verified without checking code, Git, CI, DB, or live runtime output.
- Never claim a deployment succeeded merely because `git push` succeeded — verify Render deployment status, logs, `/api/v1/health/ready`, and runtime behavior.
- Never report tests or linters as passing unless actually executed after the final edit.

---

## 3. Security & Secret Hygiene

- **NEVER** print, commit, log, or paste secrets into documentation, commits, or responses:
  - `DATABASE_URL` credentials / DB passwords
  - `JWT_SECRET_KEY`
  - `BREVO_API_KEY`, `SMTP_PASSWORD`
  - Supabase service-role keys, Render API keys, GitHub PATs
- Keep `.env` and `backend/.env` out of Git (`.gitignore`) and out of Docker images (`backend/.dockerignore`).
- Keep `.env.example` synchronized with variable names and safe placeholders only.
- Never weaken CORS (`CORS_ORIGINS=*` is forbidden), JWT verification, OTP enforcement, CSRF origin checks, or rate limiting.
- Never present heuristic career scores or uncalibrated USD salary bands as guaranteed predictions.

---

## 4. Coding, Testing & Verification Standards

### Backend (`backend/`)
- **Windows local interpreter:** `backend/.venv-stage1/Scripts/python.exe` (Python 3.14, lockfile `backend/requirements-windows-py314.lock.txt`).
- **CI / Docker Python:** `3.12` (`backend/requirements.txt`, `backend/requirements-dev.txt`).
- **Required checks before commit/push:**
  - `pytest` (isolated per-test SQLite fixtures in `backend/tests/conftest.py`)
  - `ruff check app/`
  - `black --check app/`
  - `mypy app/ --ignore-missing-imports`
- **Database safety:** Never drop tables, reset production data, or run unreviewed migrations. Always verify migration compatibility (`alembic upgrade head`), backup availability, and rollback strategy first.

### Frontend (`frontend/`)
- **Required checks before commit/push:**
  - `npm test` (`node --test tests/*.test.mjs`)
  - `npm run lint` (`oxlint`)
  - `npx tsc -b --noEmit`
  - `npm run build` (`tsc -b && vite build`)

---

## 5. Branch Strategy, Git & Deployment Workflow

- **Authoritative Primary & Production Branch (`main`):**
  - `main` is the canonical source of truth for frontend, backend, ML modules, Alembic migrations, deployment/app configs, tests, and `AGENTS.md` + `docs/project-memory/*`.
  - Both Render production services (`twinpath-ai` and `twinpath-backend`) deploy automatically from `main`. Treat pushing/merging to `main` as a **production deployment**.
  - `staging` is optional and is **not** the default destination for routine work. Use temporary feature branches or isolated local worktrees only when warranted for complex or risky changes.
  - Never push unfinished, experimental, or untested code directly to `main`.
- **Standard Routine Workflow (13 Steps):**
  1. Read `AGENTS.md` and relevant `docs/project-memory/*` files.
  2. Fetch and inspect the latest `main` branch.
  3. Preserve existing local changes (including untracked `PROJECT_MEMORY.md` in local worktrees until explicitly retired).
  4. Implement the requested changes.
  5. Run relevant tests, linters, typechecks, and builds.
  6. Fix discovered errors.
  7. Review the complete code difference.
  8. Update `docs/project-memory/*`.
  9. Create meaningful Git commits.
  10. Push or merge verified changes into `main` when deployment is authorized.
  11. Monitor automatic Render deployments (`list_deploys`, `get_deploy`, `list_logs`).
  12. Verify production functionality (`/api/v1/health/ready` and runtime smoke checks).
  13. Record the final deployment results in `docs/project-memory/*`.
- **Safety Gates:**
  - Never `git push --force`, rewrite published history, delete branches (`main`, `staging`, `project_recovery_audit`) without approval, or run `git reset --hard` / `git clean -fd` for routine debugging.
  - Obtain **explicit user approval** before:
    - Destructive database operations or high-risk production migrations (all DB changes require compatibility checks & verified backups/recovery plans first)
    - Creating/deleting cloud services or upgrading paid plans
    - Weakening security policies or major architecture changes

---

## 6. Permanent Repository Hygiene Policy

All future changes on `main` must uphold these rules:

- Commit source code, automated tests, Alembic migrations, configuration templates (`.env.example`), required runtime assets, and dependency lockfiles (`package-lock.json`, `requirements*.txt`).
- Maintain accurate documentation aligned with actual runtime code; do not introduce claims for unimplemented libraries or inactive ML pipelines.
- **Never** commit secrets, credentials, production database dumps/records, private recovery reports, or local machine paths.
- **Never** commit generated artifacts (`dist/`, `node_modules/`, `.venv*/`, `__pycache__/`, `*.db`, `*.dump`, `*.log`, coverage outputs) or unreferenced template boilerplate.
- Always inspect `git status` and `git diff --staged` before committing; **never** use indiscriminate `git add .`.
- Verify all static and dynamic references (Python/TS imports, CSS URLs, Dockerfiles, Compose, CI workflows, docs) before removing or moving any tracked file.
- Keep `.gitignore` accurate and scoped cleanly; remember `.gitignore` does not untrack already-committed files (use targeted `git rm --cached`).
- Preserve local reproducibility (`requirements*.txt`, `package-lock.json`, isolated tests) and keep `main` as the single canonical production and documentation branch.

---

## 7. Project Memory Index

| File | Purpose |
|---|---|
| `docs/project-memory/PROJECT_CONTEXT.md` | Objectives, implemented vs. historical features, verified tech stack, boundaries |
| `docs/project-memory/ARCHITECTURE.md` | Verified module architecture, API routers, ML pipeline, frontend routes |
| `docs/project-memory/INFRASTRUCTURE.md` | GitHub, CI, Render, and database infrastructure mapping + Mermaid diagram |
| `docs/project-memory/DEPLOYMENT_RUNBOOK.md` | Build, start, migration, verification, and rollback procedures |
| `docs/project-memory/DATABASE_GUIDE.md` | ORM models, Alembic migrations, SQLite vs. PostgreSQL rules, integrity notes |
| `docs/project-memory/DEVELOPMENT_STATUS.md` | 8-stage audit/repair status, verification runs, active priorities |
| `docs/project-memory/DECISION_LOG.md` | Architectural and operational decisions with rationale |
| `docs/project-memory/ERROR_HISTORY.md` | Observed errors, root causes, fixes, and open production defects |
| `docs/project-memory/SESSION_HANDOVER.md` | Latest verified checkpoint, branch/commit state, blockers, exact next step |
