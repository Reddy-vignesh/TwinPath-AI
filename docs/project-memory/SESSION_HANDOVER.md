# Session Handover — Decision Twin AI (TwinPath AI)

> **Checkpoint Timestamp:** 2026-12-09 19:35 IST (`+05:30`)
> **Mode:** Maintenance / Continue (`main` is canonical production & development baseline)

---

## 1. Current Git & Workspace State (`VERIFIED`)

- **GitHub Repository:** `https://github.com/Reddy-vignesh/TwinPath-AI` (Public)
  - **`main` (Permanent Primary & Production Branch):** Contains recovered backend fixes (`95ed045` + final `docs/project-memory` update) and full persistent project memory (`AGENTS.md` + 9 `docs/project-memory/*.md`).
  - **`staging` & `project_recovery_audit`:** Retained intact pending explicit owner approval to retire/delete.
  - **GitHub Write Auth:** `VERIFIED` via Windows Git Credential Manager.

---

## 2. Live Production, Render & Supabase State (`VERIFIED` 2026-12-09)

- **Render Production (`twinpath-ai` & `twinpath-backend`):**
  - `twinpath-ai` (`https://twinpath-ai.onrender.com`): `branch=main`, `autoDeploy=yes`, **LIVE at `f669164`** (`frontend/` unchanged since `f669164`).
  - `twinpath-backend` (`https://twinpath-backend.onrender.com`): `branch=main`, `autoDeploy=yes`, `startCommand=python -m app.server`, `healthCheckPath=/api/v1/health/ready`, `CORS_ORIGINS=https://twinpath-ai.onrender.com`, **LIVE at `95ed045`** (after fixing `alembic/env.py` `asyncpg` numeric URL query parsing via `normalize_asyncpg_engine_args`).
- **Supabase Production Database (`twinpath-db`, PostgreSQL `17.6.1.147`):**
  - **Alembic & Tables:** `alembic_version = cb0432bf2701`; `auth_limits` (`ix_auth_limits_until`) created; all `19` `public` tables present.
  - **Security Lockdown:** `anon` and `authenticated` privileges revoked across all `public` tables/sequences/functions + `postgres` `public` default privileges; default-deny RLS enabled on `19/19` tables (`0` `rls_disabled_in_public` security advisor lints); PostgREST REST probes return `HTTP 401` (`42501: permission denied`).
  - **Data & Backups:** Original user records (`15` users, `15` profiles, `20` careers, `98` skills, `30` user_skills, `101` refresh_tokens, `29` otp_verifications, `0` orphans) preserved untouched. Private `pg_dump` archive retained outside Git (`C:\Users\vighn\TwinPath-Backups\`).
- **Live Production Acceptance Suite (`VERIFIED`):**
  - `GET /` (frontend SPA), `/docs` & `/openapi.json` disabled (`404`), `/api/v1/health` (`200`), `/api/v1/health/ready` (`200`), CORS preflight positive (`https://twinpath-ai.onrender.com`) & negative (`https://evil.example.com`), `GET /api/v1/careers` (`200`, `20` items), `GET /api/v1/skills/catalog` (`200`), isolated guest lifecycle (`/auth/guest`, `/auth/me`, `/auth/refresh`, `/profiles`, `/profiles/upload-resume`, `/recommendations`, `/simulations`, `/salary-predictions`, `/career-comparison`, `/learning-roadmap`, `/auth/logout` + post-logout `401`), and `DELETE /api/v1/auth/me` (`200`) all passed with ephemeral test user cleaned up.
  - **Untested Interactive Flows:** Live registration OTP inbox delivery via Brevo and interactive Google Sign-In OAuth consent in a live user browser (negative validation routes verified `HTTP 422`/`401` without HTTP `500`).

---

## 3. Exact Next Action

On next `"continue"` or new feature request: read `AGENTS.md`, fetch `origin/main`, optionally verify real-inbox OTP signup / Google OAuth sign-in interactively if desired, or proceed with authorized development tasks directly from `main`.
