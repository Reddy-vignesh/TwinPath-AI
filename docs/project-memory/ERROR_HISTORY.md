# Error History & Active Incidents — Decision Twin AI (TwinPath AI)

> Tracks observed errors, root causes, attempted fixes, and preventive checks so future sessions never repeat failed actions.

---

## Active / Open Incidents (2026-12-09)

### ERR-OPEN-001 — Production Frontend/Backend Version Split (`VERIFIED`)
- **Symptom:** `https://twinpath-ai.onrender.com` serves `f669164` (`index-DgyCEST8.js` with Stage 7 `sessionState` logic), while `https://twinpath-backend.onrender.com` still serves pre-`f669164` behavior (`/api/v1/health/ready` returns the `820edfc` JSON payload with `backups`/`cache`/`ml_models`, and `OPTIONS` returns `x-render-origin-server: uvicorn` rather than `gunicorn`).
- **Impact:** Contract mismatch on auth flows (e.g., `f669164` frontend requires 6-digit `otp_code` directly in `POST /api/v1/auth/register` and removed standalone OTP verification route) and missing Stage 2–8 security/API fixes in production.
- **Root Cause:** `UNKNOWN` / `BLOCKED` pending Render dashboard inspection (possible failed auto-deploy on `main` after PR #1, disabled auto-deploy, different Render branch, or missing required prod env var / failing `alembic upgrade head`).
- **Next Step:** Inspect `twinpath-backend` service settings, deploy events, and failed deploy logs in Render Dashboard before redeploying.

### ERR-OPEN-002 — Production `GET /api/v1/careers` Returns HTTP 500 (`VERIFIED`)
- **Symptom:** `GET https://twinpath-backend.onrender.com/api/v1/careers` and `/api/v1/careers?limit=3` return HTTP `500` (`{"success":false,"message":"An internal server error occurred.","errors":[]}`).
- **Suspected Cause (`INFERRED`):** At `820edfc`, `Career` ORM model (`app/models/career.py`) lacked `short_description` / `required_education` (had `education_level_min`) and used `Float` for `median_salary_usd`, while `820edfc`'s `CareerSummaryRead` schema expected `short_description`, `required_education`, and `int` — OR production DB schema differs from `820edfc` ORM expectations.
- **Next Step:** Confirm via Render runtime logs and production DB inspection.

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
