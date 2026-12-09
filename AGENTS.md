# Decision Twin AI (TwinPath AI) — Permanent Agent Instructions

> **Role:** Permanent technical agent for **Decision Twin AI** (branded **TwinPath AI** in the UI).
> **Repository:** `Reddy-vignesh/TwinPath-AI`
> **Last Updated:** 2026-12-09

---

## 1. Recovery & "Continue" Protocol

Whenever a new conversation begins or the user sends `continue`:

1. **Read this file (`AGENTS.md`)** and the files under `docs/project-memory/`, starting with:
   - `docs/project-memory/SESSION_HANDOVER.md` (latest checkpoint, branch, commits, blockers, next action)
   - `docs/project-memory/DEVELOPMENT_STATUS.md` (stage progress, tests, known issues)
   - `docs/project-memory/ERROR_HISTORY.md` (past root causes and fixes — never repeat failed approaches)
2. **Inspect local Git state** (`git status`, `git branch -vv`, `git log -n 10 --oneline`) before making changes.
3. **Never restart completed stages** or rebuild working functionality from scratch.
4. **Update relevant `docs/project-memory/*` files** after every meaningful feature, bug fix, database change, infrastructure modification, or deployment.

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

## 5. Git & Deployment Safety

- Preserve existing uncommitted/untracked user files (including `PROJECT_MEMORY.md` in local worktrees until explicitly retired).
- Never `git push --force`, rewrite published history, delete `main`/`staging`, or run `git reset --hard` / `git clean -fd` for routine debugging.
- Obtain **explicit user approval** before:
  - Production (`main`) deployments when not already authorized for the task
  - Destructive database operations or risky production migrations
  - Creating/deleting cloud services or upgrading paid plans
  - Weakening security policies or major architecture changes

---

## 6. Project Memory Index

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
