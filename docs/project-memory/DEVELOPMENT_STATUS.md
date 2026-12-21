# Development Status — Decision Twin AI (TwinPath AI)

> **Last Verified:** 2026-12-10 | **Primary / Production Branch:** `main` (`2339cf6` deployed live on Render; rollback checkpoint `567a8ae`).

---

## 1. Eight-Stage Development Progress Table

> **Historical Note:** The pre-Dec 7, 2026 historical 8-stage plan from the lost Oct 30 conversation is **UNKNOWN** (not preserved in repo artifacts beyond router phase comments). The table below tracks the **VERIFIED 8-Stage Audit & Repair Plan** documented in `README.md` (Dec 7–9, 2026).

| Stage | Stage Name | Objective | Expected Deliverables | Completed Functionality | Remaining Functionality | Verification Evidence | Current Status | Dependencies | Next Action |
|---|---|---|---|---|---|---|---|---|---|
| **1** | Environment & Test Isolation | Reproducible Python/test isolation & safe DB startup | `.venv-stage1`, Py3.14 lockfile, isolated `conftest.py`, fail-closed DB, `.dockerignore` | All deliverables implemented & deployed (`530a875`) | None for prod runtime | `74` backend pytest tests pass; CI `48323479202` green; live container boots cleanly | **DEPLOYED AND VERIFIED** | None | Maintain lockfiles & CI canaries |
| **2** | Auth & Security | Harden OAuth, OTP, sessions, tokens & CORS | Google JWKS check, mandatory `/register` OTP, `auth_limits`, HttpOnly cookies, strict CORS | `CORS_ORIGINS`, Google Sign-In, `auth_limits` + RLS lockdown, Brevo v3 OTP dispatch + registration (`201 Created` live) | Live interactive `password_reset` OTP E2E not yet executed in production (`pytest` + shared Brevo transport verified) | `test_auth.py` (`14`) pass; live Google OAuth, registration OTP inbox delivery (`201 Created`), `/login`, `/guest`, `/refresh`, `/logout`, `DELETE /auth/me`, PostgREST `401` pass | **DEPLOYED AND VERIFIED** (Core + Registration OTP + Google; live reset-OTP E2E untested) | Stage 1 | Execute an interactive `password_reset` OTP check on next manual UI pass |
| **3** | Database Integrity | Schema alignment, FK integrity & idempotent seeding | `cb0432bf2701` migration, FK enforcement, `repair_sqlite.py`, startup seeding | `alembic_version=cb0432bf2701` & `auth_limits` live on `twinpath-db`; `normalize_asyncpg_engine_args` active | None | `test_integrity.py` & `test_operations.py` pass; PG `17.12` restore/E2E & live `twinpath-db` checks (`0` orphans) pass | **DEPLOYED AND VERIFIED** | Stages 1–2 | Refresh private backup before future schema changes |
| **4** | Recommendations & Simulator | Deterministic `216D` vectors, live index freshness & simulation diffs | Shared feature encoding, DB signature index refresh, `70/30` ranking, mutation validation | All deliverables implemented & live on `530a875` | None | `test_recommendation_accuracy.py` (`9`) pass; live `POST /recommendations`, `POST /simulations`, `POST /career-comparison`, `POST /learning-roadmap` return `200` | **DEPLOYED AND VERIFIED** | Stage 3 | Monitor recommendation quality on user feedback |
| **5** | Salary Predictor | Honest annual USD catalog bands without fabricated growth | Catalog range validation, neutral missing evidence, removal of 5-yr/INR projections | All deliverables implemented & live on `530a875` | None | `test_salary_accuracy.py` (`8`) pass; live `POST /salary-predictions` returns `200` (`currency=USD`) | **DEPLOYED AND VERIFIED** | Stage 3 | Maintain honest annual USD catalog disclaimers |
| **6** | Resume & Profile Workflows | Safe PDF parsing, review-only skills, GDPR export & cascade delete | Bounded `pypdf` extraction, `409` dupes, round-trip profile fields, GDPR export | All deliverables implemented & live on `530a875` | None | `test_resume_profile.py` (`11`) pass; live `GET`/`PATCH /profiles`, `POST /profiles/upload-resume`, `DELETE /auth/me` return `200` | **DEPLOYED AND VERIFIED** | Stages 2–3 | Monitor user resume parsing accuracy |
| **7** | Frontend Reliability & UX | Cross-session cache isolation, honest labels & responsive UI | `sessionState.ts`, `30s` timeout, responsive grids, reduced-motion, FE tests | Deployed on `twinpath-ai` at `530a875` (includes updated OTP eligibility UI copy) | Live UI click-through of `password_reset` screen optional | `npm test` (`3/3`), `oxlint` (`0`), `vite build` (`0`); live `twinpath-ai` `GET /` `200` & interactive Google/Registration flows passed | **DEPLOYED AND VERIFIED** | Stages 2–6 | Optional interactive `password_reset` UI walkthrough |
| **8** | Operations & Deployment Readiness | Migration-first server entrypoint, `/health/ready`, backups & CI | `app.server`, `503` readiness, `backup_service.py`, `render.yaml`, 5-job CI | `python -m app.server`, `/api/v1/health/ready`, strict CORS, Alembic URL normalization, Brevo delivery all live on `530a875` | Decide later whether to retire `staging`/`project_recovery_audit` branches or provision `render.yaml` staging | `74` backend tests, Ruff/Black/Mypy (`95` files), CI `48323479202`, both Render services `live` at `530a875`, `/health/ready` (`200`) | **DEPLOYED AND VERIFIED** | Stages 1–7 | Maintain `main` health & periodic manual backups |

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
- **GitHub Actions CI (`Reddy-vignesh/TwinPath-AI` at `530a875`):**
  - Run `48323479202` (`main`) and `48323479224` (`staging`): **all jobs `success`**.
- **Live Production Verification (`twinpath-ai` at `530a875` + `twinpath-backend` at `530a875` + `twinpath-db`):**
  - `/`, `/api/v1/health`, `/api/v1/health/ready` (`200`), `/docs` (`404`), `/openapi.json` (`404`), CORS positive/negative preflight, `GET /api/v1/careers` (`200`, `20`), `GET /api/v1/skills/catalog`, Google Sign-In, Registration OTP (`Brevo 201 Created` + OTP consumed + user registered), `/auth/guest`, `/auth/me`, `/auth/refresh`, `/profiles`, `/profiles/upload-resume`, `/recommendations`, `/simulations`, `/salary-predictions`, `/career-comparison`, `/learning-roadmap`, `/auth/logout`, `DELETE /auth/me` (`200`), and PostgREST `anon` block (`401`) all verified live. Live interactive `password_reset` OTP E2E not yet executed in production (`test_auth.py` + shared Brevo transport verified).

## 2B. Stage 4A Release Verification (`main @ 2339cf6` merging `addf0e1`, 2026-12-10)

- **Scope:** Repaired benchmark integrity (`BASELINE-V0-VALIDATED` / `STAGE4A-FIXED` artifacts stored outside tracked repo) and released three correctness fixes without mutating ML algorithms, DB schemas, or user records:
  - **Fix A (Skill Catalog UUIDs, Scaling & Concurrency):** `GET /api/v1/skills/catalog` supports `offset` + `limit` (`1..500`, ordered by `Skill.name`) and `profileStore.ts` pages beyond `500` entries; `Profile.tsx` replaced hardcoded `'1'..'46'` IDs with backend UUIDs, surfaced `catalogError` alerts, and added inline `PATCH /skills/{id}` editing; `TwinDataService.add_skill` catches `IntegrityError` via savepoints (`409 Conflict`). Live production `/skills/catalog` now returns all `98` valid RFC-4122 UUIDs consistently across paginated slices.
  - **Fix B (INR `₹ LPA` Salary Display):** Added centralized `frontend/src/utils/currency.ts` (`INR LPA = USD * 92.97 / 100000`, Federal Reserve H.10 `https://www.federalreserve.gov/releases/h10/`, dated `2026-12-04`) visibly disclosed across `Dashboard`, `CareerExplorer`, `Recommendations`, `SalaryPredictions`, and `Simulator` with unverified-market legacy provenance wording, replacing invalid `USD / 10000` math.
  - **Fix C (Unsupported UI Claims & Hygiene):** Removed static fabricated metrics (`"95% vector accuracy"`, `"+14.2% salary trajectory gain"`, `"Monte Carlo Sandbox Ready"`, `"~3%"`, `"U.S. USD"`, fake GitHub/LinkedIn skill verification/scraping claims) across modals and pages; promoted sanitized `frontend/tests/e2e_browser_cdp.py`.
- **Pre- & Post-Merge Verification:** Executed SQLite `pytest` (`80 passed`, `75%` branch+stmt coverage), `ruff`/`black`/`mypy` (`0` issues), isolated PostgreSQL `17.12` compatibility/concurrency/savepoint-recovery suite (`7 / 7 passed`), frontend `npm test` (`8 passed`), `oxlint` (`0`), `tsc`, `vite build`, `STAGE4A-FIXED` ASGI HTTP benchmark, `14 / 14` isolated Chrome CDP E2E tests, PR #3 CI (`5 / 5`), `main @ 2339cf6` CI (`5 / 5`), Render `twinpath-ai` & `twinpath-backend` `live` (`2339cf6`), Supabase `twinpath-db` (`cb0432bf2701`, `19/19` RLS, `anon_auth_grant_count = 0`, `0` FK orphans), and read-only production HTTP probes (`98/98` catalog UUIDs, `401` fail-closed auth & PostgREST, `404` docs, CORS `200`/`400`).

## 2C. Stage 4B.3 & 4B.4 Implementation Candidate (`impl/stage4b-exp4-taxonomy`, NOT YET MERGED)

- **Selected Architecture:** `EXP-4` (`TaxonomyRegistry` + `FileBackedTaxonomyBackend`, zero DB schema changes; `EXP-2` retained on `exp/4b2-exp2` as future storage alternative).
- **Implemented Hardening:** Failing-before -> passing-after `backend/tests/test_stage4b_taxonomy.py` (`22` tests); conservative flagged-concept exclusion (`0` proficiency, excluded from numeric scoring & roadmaps); Option A composite handling (no `composite // 2` credit, deduplication across vector/gap/salary); precompiled regex caching; short-query alias fix (`?q=r`); canonical duplicate `409` guard in `TwinDataService.add_skill`; single-pass `skill_gap_analyzer.analyze` in `RecommendationEngine.recommend`; UI display of flagged requirements, confirmation hints, and CC BY 4.0 attribution (`O*NET 31.0`, `ESCO v1.2.1`).
- **Local Verification Results:** Backend `pytest` `102 passed`, `ruff` `0` errors, `black --check` `97` unchanged, `mypy` `0` issues (`96` files); Frontend `npm test` `8 passed`, `oxlint` `0`, `tsc -b && vite build` exit `0`; Headless Chrome CDP E2E **`15 / 15` passed** (`0` JS page errors); Isolated PostgreSQL `17.12` verification passed (`alembic=cb0432bf2701`, `19/19` RLS, `0` grants, `0` orphans, `81` inserted / `0` idempotent restarts 2–3, `180` total, `0` UUID mismatches, custom skills intact, rollback drill preserved post-deploy custom skill & `6` `user_skills`); 5-round interleaved perf (`150` samples/endpoint/variant) within `+25%` budget on all 4 endpoints (`upload_resume -34.79%`, `recommendations -49.64%`, `simulations -36.60%`, `skills_catalog +18.00%`; peak RSS `149.66 MB`).
- **Production Impact:** **Zero** (`main` untouched at `2d8606b`; live Render services remain `2339cf6`).

---

## 3. Current Immediate Priorities

1. Submit `TwinPath_AI_Stage_4B_Implementation_Review.zip` for independent supervisor review and obtain explicit owner authorization before merging `impl/stage4b-exp4-taxonomy` into `main` (which triggers automatic Render production deployments).
2. Follow the prepared pre-release private `pg_dump` backup, catalog snapshot, idempotent seeding, and separate data rollback procedure during authorized rollout.
3. Optional: execute live interactive `password_reset` OTP UI check and confirm retirement of merged legacy branches (`fix/stage4a-critical-correctness`, `staging`, `project_recovery_audit`).
