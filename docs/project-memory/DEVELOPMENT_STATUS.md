# Development Status — Decision Twin AI (TwinPath AI)

> **Last Verified:** 2026-12-09 | **Primary / Production Branch:** `main` (OTP diagnostics + `Login.tsx` UI clarity queued for deploy).

---

## 1. Eight-Stage Development Progress Table

> **Historical Note:** The pre-Dec 7, 2026 historical 8-stage plan from the lost Oct 30 conversation is **UNKNOWN** (not preserved in repo artifacts beyond router phase comments). The table below tracks the **VERIFIED 8-Stage Audit & Repair Plan** documented in `README.md` (Dec 7–9, 2026).

| Stage | Stage Name | Objective | Expected Deliverables | Completed Functionality | Remaining Functionality | Verification Evidence | Current Status | Dependencies | Next Action |
|---|---|---|---|---|---|---|---|---|---|
| **1** | Environment & Test Isolation | Reproducible Python/test isolation & safe DB startup | `.venv-stage1`, Py3.14 lockfile, isolated `conftest.py`, fail-closed DB, `.dockerignore` | All deliverables implemented & deployed in `95ed045` | None for prod runtime | `72` backend pytest tests pass; CI `48316830294` green; live container boots cleanly | **DEPLOYED AND VERIFIED** | None | Maintain lockfiles & CI canaries |
| **2** | Auth & Security | Harden OAuth, OTP, sessions, tokens & CORS | Google JWKS check, mandatory `/register` OTP, `auth_limits`, HttpOnly cookies, strict CORS | `CORS_ORIGINS=https://twinpath-ai.onrender.com`, Google Sign-In (`verified` live), `auth_limits` + RLS lockdown, `_clean_secret` + Brevo response diagnostics | Valid `BREVO_API_KEY` + verified `SMTP_FROM_EMAIL` in Render/Brevo (`401 Unauthorized` on live Brevo dispatch) | `test_auth.py` (`14`) pass; live Google OAuth, `/login`, `/guest`, `/refresh`, `/logout`, `DELETE /auth/me` pass; Brevo live dispatch `BLOCKED` (`401`) | **BLOCKED** (External Brevo `401` credential; Google/Guest/CORS live) | Stage 1 | Owner updates valid Brevo v3 key & verified `SMTP_FROM_EMAIL` in Render, then verify registration + reset OTP |
| **3** | Database Integrity | Schema alignment, FK integrity & idempotent seeding | `cb0432bf2701` migration, FK enforcement, `repair_sqlite.py`, startup seeding | `alembic_version=cb0432bf2701` & `auth_limits` live on `twinpath-db`; `normalize_asyncpg_engine_args` fixed Alembic URL coercion | None (`15` users, `0` orphans preserved) | `test_integrity.py` & `test_operations.py` pass; PG `17.12` restore/E2E & live `twinpath-db` post-check (`0` orphans) pass | **DEPLOYED AND VERIFIED** | Stages 1–2 | Refresh private backup before future schema changes |
| **4** | Recommendations & Simulator | Deterministic `216D` vectors, live index freshness & simulation diffs | Shared feature encoding, DB signature index refresh, `70/30` ranking, mutation validation | All deliverables implemented & live on `95ed045` | None | `test_recommendation_accuracy.py` (`9`) pass; live `POST /recommendations` (`10`), `POST /simulations`, `POST /career-comparison`, `POST /learning-roadmap` return `200` | **DEPLOYED AND VERIFIED** | Stage 3 | Monitor recommendation quality on real user feedback |
| **5** | Salary Predictor | Honest annual USD catalog bands without fabricated growth | Catalog range validation, neutral missing evidence, removal of 5-yr/INR projections | All deliverables implemented & live on `95ed045` | None | `test_salary_accuracy.py` (`8`) pass; live `POST /salary-predictions` returns `200` (`currency=USD`) | **DEPLOYED AND VERIFIED** | Stage 3 | Maintain honest annual USD catalog disclaimers |
| **6** | Resume & Profile Workflows | Safe PDF parsing, review-only skills, GDPR export & cascade delete | Bounded `pypdf` extraction, `409` dupes, round-trip profile fields, GDPR export | All deliverables implemented & live on `95ed045` | None | `test_resume_profile.py` (`11`) pass; live `GET`/`PATCH /profiles`, `POST /profiles/upload-resume`, `DELETE /auth/me` return `200` | **DEPLOYED AND VERIFIED** | Stages 2–3 | Monitor user resume parsing accuracy |
| **7** | Frontend Reliability & UX | Cross-session cache isolation, honest labels & responsive UI | `sessionState.ts`, `30s` timeout, responsive grids, reduced-motion, FE tests | Deployed on `twinpath-ai` at `f669164` referencing `twinpath-backend.onrender.com` | Interactive browser click-through with user OAuth/OTP | `npm test` (`3/3`), `oxlint` (`0`), `tsc` (`0`); CI `frontend-check` passes; live HTML + bundle `GET` verified | **DEPLOYED AND VERIFIED** (Core API wiring live; UI E2E interactive check optional) | Stages 2–6 | Optional interactive browser walkthrough for OTP/OAuth UI |
| **8** | Operations & Deployment Readiness | Migration-first server entrypoint, `/health/ready`, backups & CI | `app.server`, `503` readiness, `backup_service.py`, `render.yaml`, 5-job CI | `python -m app.server`, `/api/v1/health/ready`, strict CORS, Alembic URL normalization all live on `95ed045` | Decide later whether to retire `staging`/`project_recovery_audit` branches or provision `render.yaml` staging | `72` backend tests, Ruff/Black/Mypy (`95` files), CI `48316830294`, Render deploy `live`, `/health` & `/health/ready` (`200`) | **DEPLOYED AND VERIFIED** | Stages 1–7 | Maintain `main` health & periodic manual backups |

---

## 2. Verified Test & Check Results (2026-12-09)

- **Backend (`project_recovery_audit` worktree, `.venv-stage1` Python 3.14.10):**
  - `pytest -q`: **`74 passed`** (`test_auth.py` `14`, `test_integrity.py`, `test_operations.py`, `test_recommendation_accuracy.py`, `test_resume_profile.py`, `test_salary_accuracy.py`, `test_stage1_safety.py`).
  - `ruff check app/`: **`0` errors**.
  - `black --check app/ alembic/env.py`: **`96` files unchanged**.
  - `mypy app/ --ignore-missing-imports`: **`0` issues in `95` source files**.
- **Frontend (`project_recovery_audit\frontend`):**
  - `npm test` (`node --test tests/*.test.mjs`): **`3` passed, `0` failed**.
  - `npm run lint` (`oxlint`): **`0` warnings, `0` errors** (`28` files).
  - `npm run build` (`tsc -b && vite build`): **exit `0`** (`dist/assets/index-BmE0vUkS.js`).
- **GitHub Actions CI (`Reddy-vignesh/TwinPath-AI` at `95ed045`):**
  - Run `48316830294` (`staging`, promoted fast-forward to `main`): **all jobs `success`**.
- **Live Production Verification (`twinpath-ai` at `f669164` + `twinpath-backend` at `95ed045` + `twinpath-db`):**
  - `/`, `/api/v1/health`, `/api/v1/health/ready`, `/docs` (`404`), `/openapi.json` (`404`), CORS positive/negative preflight, `GET /api/v1/careers` (`200`, `20`), `GET /api/v1/skills/catalog`, `/auth/guest`, `/auth/me`, `/auth/refresh`, `/profiles`, `/profiles/upload-resume`, `/recommendations`, `/simulations`, `/salary-predictions`, `/career-comparison`, `/learning-roadmap`, `/auth/logout`, `DELETE /auth/me` (`200`), and PostgREST `anon` block (`401`) all verified live.

---

## 3. Current Immediate Priorities

1. **External Blocker (`ERR-OPEN-007`):** Owner updates `BREVO_API_KEY` (valid Brevo v3 transactional key) and `SMTP_FROM_EMAIL` (verified Brevo sender) in Render Dashboard for `twinpath-backend`.
2. Verify both **Registration OTP** (with an unregistered permanent email) and **Password Reset OTP** (with an existing registered email) end-to-end once credentials are updated.
3. Confirm with owner whether `staging` and `project_recovery_audit` branches may now be retired.
