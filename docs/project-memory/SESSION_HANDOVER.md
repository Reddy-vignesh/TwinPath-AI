# Session Handover — Decision Twin AI (TwinPath AI)

> **Checkpoint Timestamp:** 2026-12-09 20:00 IST (`+05:30`)
> **Mode:** Debug / Blocked on External Credential (`ERR-OPEN-007`)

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
  - **Live Acceptance & Manual Testing (`VERIFIED`):**
    - Google Sign-In (`PASSED` manually by owner at `14:09:54Z`) and Guest/Profile/Resume/ML/Simulation/Salary/Comparison/Roadmap E2E (`PASSED`).
    - **Email OTP Delivery (`FAILED` — External Credential Blocker `ERR-OPEN-007`):**
      1. Live probe (`14:18:33Z`) confirmed `POST https://api.brevo.com/v3/smtp/email` returns **`401 Unauthorized`** (`503 Email delivery failed. Please retry.`) with current Render `BREVO_API_KEY`.
      2. Prior manual `14:08–14:11Z` `send-otp` attempts hit the silent ineligible early-return (`exists != (purpose == "password_reset")`) without creating OTP rows or calling Brevo, while `Login.tsx` opened the OTP modal.
    - Deployed diagnostic + UX hardening (`_clean_secret` trimming, Brevo HTTP response detail logging, ineligible-skip logging, and clearer `Login.tsx` eligibility copy).

---

## 3. Exact Next Action

Owner updates `BREVO_API_KEY` (valid Brevo v3 API key `xkeysib-...`) and `SMTP_FROM_EMAIL` (verified Brevo sender) in Render `twinpath-backend` Environment Variables, then re-verify Registration OTP (new permanent email) and Password Reset OTP (existing account email).
