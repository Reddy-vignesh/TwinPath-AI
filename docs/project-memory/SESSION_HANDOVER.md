# Session Handover — Decision Twin AI (TwinPath AI)

> **Checkpoint Timestamp:** 2026-12-09 22:32 IST (`+05:30`)
> **Mode:** Normal Development / Maintenance (`main` is canonical production & development baseline)

---

## 1. Current Git & Workspace State (`VERIFIED`)

- **GitHub Repository:** `https://github.com/Reddy-vignesh/TwinPath-AI` (Public)
  - **`main` (Permanent Primary & Production Branch):** Hosts deployed runtime `530a875` plus finalized persistent project memory (`AGENTS.md` + 9 `docs/project-memory/*.md`).
  - **`staging` & `project_recovery_audit`:** Retained intact pending explicit owner approval to retire/delete.
  - **GitHub Write Auth:** `VERIFIED` via Windows Git Credential Manager.

---

## 2. Live Production, Render & Supabase State (`VERIFIED` 2026-12-09)

- **Render Production (`twinpath-ai` & `twinpath-backend`):**
  - `twinpath-ai` (`https://twinpath-ai.onrender.com`): `branch=main`, `autoDeploy=yes`, **LIVE at `530a875`** (`HTTP 200`).
  - `twinpath-backend` (`https://twinpath-backend.onrender.com`): `branch=main`, `autoDeploy=yes`, `startCommand=python -m app.server`, `healthCheckPath=/api/v1/health/ready`, `CORS_ORIGINS=https://twinpath-ai.onrender.com`, **LIVE at `530a875`** (`database: connected`).
- **Supabase Production Database (`twinpath-db`, PostgreSQL `17.6.1.147`):**
  - **Alembic & Tables:** `alembic_version = cb0432bf2701`; `auth_limits` (`ix_auth_limits_until`) created; all `19` `public` tables present.
  - **Security Lockdown:** `anon` and `authenticated` privileges revoked across all `public` tables/sequences/functions + `postgres` `public` default privileges; default-deny RLS enabled on `19/19` tables (`0` `rls_disabled_in_public` security advisor lints); PostgREST REST probes return `HTTP 401` (`42501: permission denied`). Private `pg_dump` backup retained outside Git (`C:\Users\vighn\TwinPath-Backups\`).
- **Live Acceptance & Manual Verification (`VERIFIED`):**
  - **Brevo OTP & Registration (`PASSED`):** After owner configured a valid `xkeysib-...` key, verified `SMTP_FROM_EMAIL`, and updated Brevo Authorized IPs, live logs confirmed `POST https://api.brevo.com/v3/smtp/email` returned **`HTTP/1.1 201 Created`** (`"Brevo API Email sent successfully"` at `16:51:22Z`, `16:54:41Z`, `16:56:30Z`) and `3` end-to-end user registrations completed (`is_used = true` in `otp_verifications`).
  - **Google Sign-In & Core E2E (`PASSED`):** Live Google Sign-In (`14:09:54Z`), `/api/v1/health/ready` (`200`), `GET /api/v1/careers` (`200`, `20` items), CORS preflight, and Guest/Profile/Resume/Recommendations/Simulations/Salary/Comparison/Roadmap/Logout/`DELETE /auth/me` all passed.
  - **Untested Interactive Flow:** Live `password_reset` (`Forgot Password`) UI E2E was not yet triggered in production (`recent_otps` only shows `registration`; the underlying `send_otp` -> Brevo `/v3/smtp/email` transport is verified live and `test_auth.py` covers `reset-password` locally).

---

## 3. Exact Next Action

Project recovery is complete. Resume future feature development, bug fixes, or optional `Forgot Password` UI verification directly from `main` using `AGENTS.md` and `docs/project-memory/*`.
