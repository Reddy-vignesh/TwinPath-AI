# Error History & Active Incidents — Decision Twin AI (TwinPath AI)

> Tracks observed errors, root causes, attempted fixes, and preventive checks so future sessions never repeat failed actions.

---

## Active / Open Incidents (2026-12-09)

### ERR-OPEN-001 — Production Frontend/Backend Version Split (`VERIFIED` Root Cause)
- **Symptom:** `https://twinpath-ai.onrender.com` serves `f669164` (`dep-dccgl0uk1f9s73adr5hg`, live), while `https://twinpath-backend.onrender.com` still serves `182e56b` (`dep-daqjorh45ssc73dk4ih0`, deployed 2026-09-24).
- **Verified Root Cause (`VERIFIED` via Render deploy `dep-dccgl0uk1f9s73adr5l0` logs):**
  - When PR #1 merged `f669164` into `main` on `2026-12-09T08:00:03Z`, Render built `f669164` cleanly (`08:01:29Z`), then crashed on startup (`08:02:23Z`, `nonZeroExit: 1`) with:
    `pydantic_core._pydantic_core.ValidationError: Value error, Credentialed CORS requires explicit origins.`
  - Render's `CORS_ORIGINS` env var on `twinpath-backend` contains wildcard `*`, which `f669164`'s `config.py` rejects (`*` forbidden with credentialed CORS). Render therefore kept `182e56b` live.
  - Additionally, `twinpath-backend` still has `startCommand = gunicorn app.main:app -w 2 -k uvicorn.workers.UvicornWorker -b 0.0.0.0:$PORT` and `healthCheckPath = ""`, rather than `python -m app.server` (1 worker + `alembic upgrade head`) and `/api/v1/health/ready`.
- **Next Step:** After owner approves recovery plan, replace `CORS_ORIGINS` on Render with exact origins (`https://twinpath-ai.onrender.com`), align `twinpath-db` Alembic state (`ERR-OPEN-005`), update `startCommand` to `python -m app.server` & `healthCheckPath` to `/api/v1/health/ready`, and redeploy.

### ERR-OPEN-002 — Production `GET /api/v1/careers` Returns HTTP 500 (`VERIFIED` Root Cause)
- **Symptom:** `GET https://twinpath-backend.onrender.com/api/v1/careers` returns HTTP `500`.
- **Verified Root Cause (`VERIFIED` via Render runtime log `2026-12-09T10:05:26Z`):**
  `sqlalchemy.exc.ProgrammingError: <class 'asyncpg.exceptions.UndefinedColumnError'>: column careers.education_level_min does not exist`
  (`182e56b` `Career` ORM queries `education_level_min`, whereas `twinpath-db` already has `required_education`, `short_description`, `job_outlook`).
- **Next Step:** Resolved automatically once `twinpath-backend` deploys `f669164` after `ERR-OPEN-001` & `ERR-OPEN-005` fixes.

### ERR-OPEN-005 — Missing `alembic_version` & `auth_limits` in Production `twinpath-db` (`VERIFIED`)
- **Symptom:** Supabase `twinpath-db` (`minplatrbdpehcwwngrg`) has `17` tables (including `cb0432bf2701` columns and `feedback_reports`), but `has_alembic_version = false` and `has_auth_limits = false`.
- **Impact:**
  1. Running `python -m app.server` (`alembic upgrade head`) directly on `f669164` will execute `86d7e0c72ed9` (`CREATE TABLE audit_logs...`) and fail with `DuplicateTableError`.
  2. `f669164` auth routes (`/auth/send-otp`, `/auth/register`, `/auth/reset-password`) require `auth_limits`.
- **Planned Safe Fix (Pending User Approval + Render Verification):** Take pre-migration backup/export, apply `da28e013adc1` (`auth_limits`) cleanly (or run `cb0432bf2701` idempotently) and stamp `alembic_version` to `cb0432bf2701` before starting `f669164`.

### ERR-OPEN-006 — RLS Disabled on All 17 `public` Tables in Supabase (`VERIFIED`)
- **Symptom:** Supabase Security Advisor (`rls_disabled_in_public`) flags all `17` `public` tables with `rowsecurity = false`.
- **Impact:** Any holder of the Supabase `anon` key could query/modify `public` tables via Supabase PostgREST Data API unless RLS (or schema exposure restriction) is configured.
- **Next Step:** Decide with owner whether to revoke `anon`/`authenticated` grants or enable RLS (backend connects via privileged Postgres DSN).

### ERR-OPEN-003 — Render Free-Tier Cold-Start vs. 30s Frontend Timeout (`VERIFIED`)
- **Symptom:** First probe to `twinpath-backend.onrender.com/api/v1/health` timed out at `15s`, succeeding on a `65s` probe once woken.
- **Risk:** `frontend/src/api/client.ts` sets `timeout: 30000` (30s); cold-starting free-tier requests may time out on initial page load.

### ERR-OPEN-004 — Browser Automation Blocked on Local Chrome (`VERIFIED`)
- **Symptom:** Browser subagent failed with `Could not find DevToolsActivePort for chrome at C:\Users\vighn\AppData\Local\Google\Chrome\User Data\DevToolsActivePort (ENOENT)`.
- **Impact:** Cannot automatically inspect authenticated Render/Supabase browser tabs until Chrome remote debugging is enabled or official tokens/plugins are configured.

---

## Resolved Historical Issues (Recovered from Code/Git/Docs)

| ID | Issue | Root Cause | Resolution (`VERIFIED` in `f669164` / commits) |
|---|---|---|---|
| **ERR-HIST-001** | `decisiontwin.db` had `58` foreign-key violations & missing migrations | Legacy schema created/mutated without `PRAGMA foreign_keys=ON` or `cb0432bf2701` | Added `repair_sqlite.py` (copy-only, produced `decisiontwin-repaired.db` with `0` FK violations) & `2026_12_08_catalog_integrity.py` |
| **ERR-HIST-002** | LinkedIn regex `bad character range` in resume parser | Unescaped hyphen in character class (`[a-zA-Z0-9_-%]`) | Commit `9bcad66` escaped hyphen (`[a-zA-Z0-9_\-%]+`) |
| **ERR-HIST-003** | Skill deletion & auto-resolution failures | Case-sensitive skill lookup / missing catalog insertion | Commits `b034755`–`40ebd1d` normalized case-insensitive skill lookup & delete pipeline |
| **ERR-HIST-004** | Cross-account UI state bleed & late 401 replay | Shared Zustand caches without session epoch invalidation | Stage 7 (`frontend/src/stores/sessionState.ts`) added `sessionEpoch()` & `onSessionReset()` |
| **ERR-HIST-005** | PostgreSQL cloud snapshot false warning | Backup service warned on non-SQLite DSNs | Commit `7b6eef1` & `backup_service.py` clarified SQLite-only CLI behavior |
