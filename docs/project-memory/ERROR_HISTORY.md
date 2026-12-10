# Error History & Active Incidents — Decision Twin AI (TwinPath AI)

> Tracks observed errors, root causes, attempted fixes, and preventive checks so future sessions never repeat failed actions.

---

## Active / Monitored Operational Notes (2026-12-09)

### ERR-OPEN-003 — Render Free-Tier Cold-Start vs. 30s Frontend Timeout (`VERIFIED`)
- **Symptom:** Cold-starting free-tier `twinpath-backend` after spin-down can exceed `15s`–`30s` (a prior sleeping probe took >15s and succeeded once awake).
- **Mitigation Risk:** `frontend/src/api/client.ts` sets `timeout: 30000` (30s); initial page load after spin-down may require retry or warm-up on Render free tier.

### ERR-OPEN-004 — Browser Automation Blocked on Local Chrome (`VERIFIED`)
- **Symptom:** Chrome DevTools MCP browser subagent cannot attach when local Chrome lacks `DevToolsActivePort` (`chrome://inspect/#remote-debugging`).
- **Impact:** Use Render MCP (`mcp.render.com`), Supabase MCP (`supabase_mcp`), or interactive manual user verification for browser-only OAuth/dashboard flows.

---

## Resolved on Branch `fix/stage4a-critical-correctness` (2026-12-10 — Pending `main` Merge / Production Deploy)

| ID | Issue | Root Cause | Resolution (`VERIFIED` in Stage 4A tests on local branch) |
|---|---|---|---|
| **ERR-STAGE4A-001** | Catalog skill selection failed (`422`), `GET /skills/catalog` truncated (`20` / `500`), & concurrent duplicates risked `500` | `Profile.tsx` hardcoded numeric `'1'..'46'` IDs; `GET /skills/catalog` inherited `limit=20` without `offset`; `TwinDataService.add_skill` lacked `IntegrityError` savepoint handling | Added `offset`/`limit` (`1..500`) + `Skill.name` ordering on `GET /skills/catalog`, multi-page `fetchFullSkillCatalog()`, savepoint `IntegrityError -> 409 Conflict` in `add_skill`, `catalogError` alert banner, RFC-4122 UUID check, and `PATCH /skills/{id}` edit UI |
| **ERR-STAGE4A-002** | Broken USD-to-INR salary display (`USD / 10000`), USD primary display, & unverified U.S. phrasing | `SalaryPredictions.tsx` divided USD by `10000`; sibling pages showed raw USD without provenance or implied U.S. origin | Created `frontend/src/utils/currency.ts` (`USD * 92.97 / 100000`, Federal Reserve H.10 `2026-12-04`) describing legacy USD-denominated salary estimates with unverified market provenance across all 5 salary views |
| **ERR-STAGE4A-003** | Fabricated metrics & unimplemented skill verification UI claims | Static placeholder copy in `NotificationsModal.tsx`, `Dashboard.tsx`, `Profile.tsx`, `LegalModal.tsx`, `ProjectInfoModal.tsx`, `TwinVisualizer.tsx` | Replaced fabricated claims (`"95% vector accuracy"`, `"+14.2% salary trajectory gain"`, `"Monte Carlo Sandbox Ready"`, fake GitHub/LinkedIn scraping) with real profile/simulation state & fixed stale `LegalModal` tab sync / `twinpath_theme` key / `<Link>` navigation |

---

## Resolved Production Recovery Incidents (`VERIFIED` Resolved 2026-12-09)

| ID | Issue | Root Cause | Resolution (`VERIFIED` in `95ed045` / Supabase / Render) |
|---|---|---|---|
| **ERR-OPEN-001** | Production FE (`f669164`) / BE (`182e56b`) version split | `twinpath-backend` `CORS_ORIGINS=*` failed `f669164` strict CORS startup check, plus stale `startCommand`/`healthCheckPath` | Owner updated `startCommand=python -m app.server`, `healthCheckPath=/api/v1/health/ready`, and `CORS_ORIGINS=https://twinpath-ai.onrender.com`; `95ed045` deployed `live` |
| **ERR-OPEN-002** | Production `GET /api/v1/careers` returned HTTP `500` | Degraded `182e56b` ORM queried missing column `careers.education_level_min` | Resolved automatically once `twinpath-backend` reached `95ed045`; `GET /api/v1/careers` now returns HTTP `200` (`20` items) |
| **ERR-OPEN-005** | Missing `alembic_version` & `auth_limits` in `twinpath-db` | `twinpath-db` (`17` tables) had `cb0432bf2701` schema columns but no `alembic_version` or `auth_limits` | Backed up `twinpath-db`, tested on PG `17.12`, applied transactional migration creating `alembic_version` (`cb0432bf2701`) and `auth_limits` (`ix_auth_limits_until`) |
| **ERR-OPEN-006** | RLS disabled & open `anon`/`authenticated` grants on `17` `public` tables | Default Supabase schema grants allowed PostgREST Data API access (`rowsecurity = false`) | Revoked `anon`/`authenticated` privileges on `public` tables/sequences/functions + `postgres` default privileges; enabled default-deny RLS on all `19/19` tables; verified PostgREST returns `401` |
| **ERR-HIST-006** | `alembic upgrade head` failed on Render (`TypeError: '<' not supported between 'str' and 'int'`) | `DATABASE_URL` passed numeric asyncpg query parameters (such as `?statement_cache_size=0`) as strings; `session.py` overrode `connect_args`, whereas `alembic/env.py` did not | Added `normalize_asyncpg_engine_args` in `backend/app/db/session.py`, wired it into `alembic/env.py` & `session.py`, added unit test in `test_operations.py` (`95ed045`) |
| **ERR-OPEN-007** | Email OTP delivery failed in production (`401 Unauthorized` & silent ineligible skips) | Legacy `BREVO_API_KEY` returned `Key not found`, fresh key hit Brevo `Authorized IPs` (`401` on `74.220.52.69`), and ineligible `send-otp` attempts skipped dispatch silently while UI opened OTP modal | Deployed `530a875` (`_clean_secret`, Brevo HTTP error detail & skip logging, `Login.tsx` eligibility copy); owner configured valid `xkeysib-...` key, verified `SMTP_FROM_EMAIL`, and updated Brevo Authorized IPs. Verified live Brevo `201 Created` & completed user registrations (`16:51`–`16:56Z`) |

---

## Resolved Historical Issues (Recovered from Code/Git/Docs)

| ID | Issue | Root Cause | Resolution (`VERIFIED` in `f669164` / commits) |
|---|---|---|---|
| **ERR-HIST-001** | `decisiontwin.db` had `58` foreign-key violations & missing migrations | Legacy schema created/mutated without `PRAGMA foreign_keys=ON` or `cb0432bf2701` | Added `repair_sqlite.py` (copy-only, produced `decisiontwin-repaired.db` with `0` FK violations) & `2026_12_08_catalog_integrity.py` |
| **ERR-HIST-002** | LinkedIn regex `bad character range` in resume parser | Unescaped hyphen in character class (`[a-zA-Z0-9_-%]`) | Commit `9bcad66` escaped hyphen (`[a-zA-Z0-9_\-%]+`) |
| **ERR-HIST-003** | Skill deletion & auto-resolution failures | Case-sensitive skill lookup / missing catalog insertion | Commits `b034755`–`40ebd1d` normalized case-insensitive skill lookup & delete pipeline |
| **ERR-HIST-004** | Cross-account UI state bleed & late 401 replay | Shared Zustand caches without session epoch invalidation | Stage 7 (`frontend/src/stores/sessionState.ts`) added `sessionEpoch()` & `onSessionReset()` |
| **ERR-HIST-005** | PostgreSQL cloud snapshot false warning | Backup service warned on non-SQLite DSNs | Commit `7b6eef1` & `backup_service.py` clarified SQLite-only CLI behavior |
