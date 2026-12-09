# Session Handover — Decision Twin AI (TwinPath AI)

> **Checkpoint Timestamp:** 2026-12-09 15:52 IST (`+05:30`)
> **Mode:** Recovery & Infrastructure Access Setup (No code/DB/deployment mutations performed)

---

## 1. Current Git & Workspace State (`VERIFIED`)

- **GitHub Repository:** `https://github.com/Reddy-vignesh/TwinPath-AI` (Public)
  - **`main` (Permanent Primary & Production Branch):** `f669164` (authoritative source of truth for code, migrations, tests, and canonical project memory once recovery consolidation merges).
  - **`staging` (Optional Integration Branch):** `ab093e1` (`4` commits ahead of `main` containing `AGENTS.md` + `docs/project-memory/*.md`, retained until consolidation & production recovery are verified).
  - **`project_recovery_audit`:** Synced with `staging`, updating docs for permanent `main`-first workflow and sanitized public-repo hygiene.
  - **GitHub Write Auth:** `VERIFIED` via Windows Git Credential Manager.

---

## 2. Live Production, Render & Supabase Verification Summary (`VERIFIED`)

- **Render MCP:** **Connected & Operational** (`0` Render Postgres instances; `list_environment_variables` returns `forbidden`).
  - `twinpath-ai` (`https://twinpath-ai.onrender.com`): `branch=main`, `autoDeploy=yes`, **LIVE at `f669164`**.
  - `twinpath-backend` (`https://twinpath-backend.onrender.com`): `branch=main`, `autoDeploy=yes`, `startCommand=gunicorn app.main:app -w 2 -k uvicorn.workers.UvicornWorker -b 0.0.0.0:$PORT`, `healthCheckPath=""`, **LIVE at degraded `182e56b`** (`/api/v1/careers` returns `500` due to missing `careers.education_level_min`; not a functional rollback target). Latest `f669164` deploy **`update_failed`** (`ValidationError: Credentialed CORS requires explicit origins` — `CORS_ORIGINS` contains `*`).
- **Supabase `twinpath-db` (Postgres `17.6.1.147`, `ap-southeast-1`):**
  - Full 17-table schema/index/FK validation against `f669164` ORM passed (`0` missing indexes, `0` FK diffs, `0` orphans; missing `auth_limits` & `alembic_version`; `careers.market_demand` `varchar(20)` vs `50` with max 6-char values `high`/`medium`).
  - Isolated SQLite replica migration test (`stamp 4c63d255c171` -> `upgrade head` x2) succeeded (`19` tables, `cb0432bf2701`, preserved sample rows, `0` FK errors).
  - Security: `PostgREST 14.5` active; `anon`/`authenticated` have `USAGE` on `public`, `ALL` grants on all `17` tables, and `pg_default_acl` auto-grants on new tables, with `rowsecurity=false`; `postgres` has `rolbypassrls=true`.

---

## 3. Current Blockers

1. **Owner Dashboard Verification & Approval Required** before executing production DB backup/migration, Supabase default-deny RLS/revoke lockdown, Render configuration updates (`CORS_ORIGINS`, `startCommand`, `healthCheckPath`), consolidation of `staging` -> `main`, and production verification.
2. **Render Env Var Verification (`list_environment_variables` `forbidden`):** Owner must verify in Render Dashboard that `DATABASE_URL` points to `twinpath-db` (`postgresql+asyncpg://...`), `APP_ENV=production`, `APP_DEBUG=false`, `JWT_SECRET_KEY` (non-default, preserve existing), `BREVO_API_KEY` (or `SMTP_*`), and `GOOGLE_CLIENT_ID` are set.
3. **Backup Verification:** Owner must verify/export a backup in Supabase Dashboard (`twinpath-db -> Database -> Backups`) before any DB DDL.

---

## 4. Exact Next Action

Await owner confirmation of Supabase backup, Render env var verification + `startCommand`/`healthCheckPath` save-without-deploy, and explicit recovery approval; then execute DB migration + security remediation, set `CORS_ORIGINS=https://twinpath-ai.onrender.com`, merge `staging` -> `main` (triggering `twinpath-backend` deploy), and run all acceptance checks.
