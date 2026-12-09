# Error History & Active Incidents — Decision Twin AI (TwinPath AI)

> Tracks observed errors, root causes, attempted fixes, and preventive checks so future sessions never repeat failed actions.

---

## Active / Monitored Operational Notes (2026-12-09)

### ERR-OPEN-007 — Production Email OTP Delivery Blocked (`VERIFIED` Root Cause & External Blocker)
- **Symptom:** Manual production testing confirmed Google Sign-In succeeded, while Email OTP emails were not received.
- **Verified Root Causes (`VERIFIED` via Render logs & `twinpath-db` evidence on 2026-12-09):**
  1. **Brevo API `401 Unauthorized`:** Sending a non-intrusive probe to an eligible registration address (`POST /api/v1/auth/send-otp`) triggered `POST https://api.brevo.com/v3/smtp/email` -> **`HTTP/1.1 401 Unauthorized`** (`14:18:33Z`), causing `503 Email delivery failed. Please retry.`. Render's `BREVO_API_KEY` is expired, revoked, mistyped/quoted, or not a Brevo v3 API key (`xkeysib-...`), and `SMTP_FROM_EMAIL` must also match a verified Brevo sender (`noreply@twinpath.com` fallback is unverified).
  2. **Ineligible account state silent skip + misleading modal text:** All `4` manual `14:08–14:11Z` `send-otp` attempts incremented `auth_limits` (`send`) without inserting `otp_verifications` or calling `send_email` because `exists != (purpose == "password_reset")` returned `200` silently (e.g., attempting Registration with an already-registered/Google email, or Forgot Password with an unknown email), while `Login.tsx` still displayed `"We sent a 6-digit code to ..."`.
- **Code Mitigation Applied:** `_clean_secret` strips whitespace/quotes from `BREVO_API_KEY` and `SMTP_FROM_EMAIL`, `auth.py` logs Brevo HTTP error bodies and ineligible skip reasons (without PII/secrets), and `Login.tsx` displays accurate eligibility/Spam instructions.
- **Remaining External Blocker:** Owner must generate/verify a valid Brevo v3 API key + verified sender email (`SMTP_FROM_EMAIL`) in Brevo & Render Dashboard, then re-test live registration & password-reset OTP.

### ERR-OPEN-003 — Render Free-Tier Cold-Start vs. 30s Frontend Timeout (`VERIFIED`)
- **Symptom:** Cold-starting free-tier `twinpath-backend` after spin-down can exceed `15s`–`30s` (a prior sleeping probe took >15s and succeeded once awake).
- **Mitigation Risk:** `frontend/src/api/client.ts` sets `timeout: 30000` (30s); initial page load after spin-down may require retry or warm-up on Render free tier.

### ERR-OPEN-004 — Browser Automation Blocked on Local Chrome (`VERIFIED`)
- **Symptom:** Chrome DevTools MCP browser subagent cannot attach when local Chrome lacks `DevToolsActivePort` (`chrome://inspect/#remote-debugging`).
- **Impact:** Use Render MCP (`mcp.render.com`), Supabase MCP (`supabase_mcp`), or interactive manual user verification for browser-only OAuth/dashboard flows.

---

## Resolved Production Recovery Incidents (`VERIFIED` Resolved 2026-12-09)

| ID | Issue | Root Cause | Resolution (`VERIFIED` in `95ed045` / Supabase / Render) |
|---|---|---|---|
| **ERR-OPEN-001** | Production FE (`f669164`) / BE (`182e56b`) version split | `twinpath-backend` `CORS_ORIGINS=*` failed `f669164` strict CORS startup check, plus stale `startCommand`/`healthCheckPath` | Owner updated `startCommand=python -m app.server`, `healthCheckPath=/api/v1/health/ready`, and `CORS_ORIGINS=https://twinpath-ai.onrender.com`; `95ed045` deployed `live` |
| **ERR-OPEN-002** | Production `GET /api/v1/careers` returned HTTP `500` | Degraded `182e56b` ORM queried missing column `careers.education_level_min` | Resolved automatically once `twinpath-backend` reached `95ed045`; `GET /api/v1/careers` now returns HTTP `200` (`20` items) |
| **ERR-OPEN-005** | Missing `alembic_version` & `auth_limits` in `twinpath-db` | `twinpath-db` (`17` tables) had `cb0432bf2701` schema columns but no `alembic_version` or `auth_limits` | Backed up `twinpath-db`, tested on PG `17.12`, applied transactional migration creating `alembic_version` (`cb0432bf2701`) and `auth_limits` (`ix_auth_limits_until`) |
| **ERR-OPEN-006** | RLS disabled & open `anon`/`authenticated` grants on `17` `public` tables | Default Supabase schema grants allowed PostgREST Data API access (`rowsecurity = false`) | Revoked `anon`/`authenticated` privileges on `public` tables/sequences/functions + `postgres` default privileges; enabled default-deny RLS on all `19/19` tables; verified PostgREST returns `401` |
| **ERR-HIST-006** | `alembic upgrade head` failed on Render (`TypeError: '<' not supported between 'str' and 'int'`) | `DATABASE_URL` passed numeric asyncpg query parameters (such as `?statement_cache_size=0`) as strings; `session.py` overrode `connect_args`, whereas `alembic/env.py` did not | Added `normalize_asyncpg_engine_args` in `backend/app/db/session.py`, wired it into `alembic/env.py` & `session.py`, added unit test in `test_operations.py` (`95ed045`) |

---

## Resolved Historical Issues (Recovered from Code/Git/Docs)

| ID | Issue | Root Cause | Resolution (`VERIFIED` in `f669164` / commits) |
|---|---|---|---|
| **ERR-HIST-001** | `decisiontwin.db` had `58` foreign-key violations & missing migrations | Legacy schema created/mutated without `PRAGMA foreign_keys=ON` or `cb0432bf2701` | Added `repair_sqlite.py` (copy-only, produced `decisiontwin-repaired.db` with `0` FK violations) & `2026_12_08_catalog_integrity.py` |
| **ERR-HIST-002** | LinkedIn regex `bad character range` in resume parser | Unescaped hyphen in character class (`[a-zA-Z0-9_-%]`) | Commit `9bcad66` escaped hyphen (`[a-zA-Z0-9_\-%]+`) |
| **ERR-HIST-003** | Skill deletion & auto-resolution failures | Case-sensitive skill lookup / missing catalog insertion | Commits `b034755`–`40ebd1d` normalized case-insensitive skill lookup & delete pipeline |
| **ERR-HIST-004** | Cross-account UI state bleed & late 401 replay | Shared Zustand caches without session epoch invalidation | Stage 7 (`frontend/src/stores/sessionState.ts`) added `sessionEpoch()` & `onSessionReset()` |
| **ERR-HIST-005** | PostgreSQL cloud snapshot false warning | Backup service warned on non-SQLite DSNs | Commit `7b6eef1` & `backup_service.py` clarified SQLite-only CLI behavior |
