# Development Status — Decision Twin AI (TwinPath AI)

## Stage 5 validation | Local candidate 5b19d14

Reran research/stage5/calibrate.py on the private PLFS 2023-24 archive.
All quarter results reproduced and all 20 career mappings matched the API lookup.
Seven groups qualify (100 total and 20 per quarter minimum). Five aligned roles
and six indirect matches show group earnings. Nine have no benchmark. Annualized
monthly earnings provide historical context only. Individual estimates remain
illustrative USD conversions. Keep microdata outside Git.

Passed 148 backend tests, Ruff, Black, mypy, 9 frontend tests, lint, production
build, 29 browser checks and isolated PostgreSQL migration and rollback checks.
Stage 4C and 5 remain local. Obtain a fresh private backup, check its checksum
and test an isolated restore before main. GitHub CI, Docker and Render checks
remain outstanding. Verify each release before advancing.

## Stage 4C follow-up review — 285cc9f

Reviewed against ddc4159. Eight failing parser regressions now pass (19/27 to 27/27).
Fixed wrapped skill context, contradictory dates, invalid annotation normalization and
false degrees from ordinary prose. Guarded session changes during bulk writes, kept
unsaved choices on invalid replacement, removed invented education defaults and
validated changed degree pairs. The reviewer confirmed the education control repair.

Exact revision passed 145 backend tests, 9 frontend tests, 28 Chrome checks with zero
page exceptions, static checks, build and two isolated PG17 migration/seed/rollback
drills. Two frozen reruns reproduced 0.9880 development, 1.0000 held-out and 0.9610
v1.2 F1. No catalog or migration changes in this follow-up. The small synthetic suite
cannot establish general accuracy. See SESSION_HANDOVER.md for pending release gates.

## Historical implementation checkpoint — Stage 4C.2

Local implementation and verification complete on impl/stage4c-resume-hardening
at ddc415926122d4664ea72e824b5be7cc68eeb781. Independent implementation assessment,
merge, deployment and live verification are pending.

- C-01–05 pair academic rows, parse month ranges, preserve unknown completion and
  restrict GPA and graduation year to the chosen degree. The M.Tech example now
  leaves the year blank instead of borrowing 2024 from B.Tech.
- C-06–08 and C-10 use bounded sections, shared exclusions, parsed social hosts
  and degree context. Grafana and Cryptography remain canonical. C-09 extends
  the existing browser checks from 15 to 26. All passed with zero page exceptions.
- Final evidence includes 134 backend and 8 frontend passes, Ruff, Black, mypy,
  Oxlint, TypeScript and Vite. PG17 upgrade inserted ten skills, preserving UUIDs.
  Rollback retained the referenced addition and removed nine unreferenced rows.
- Two synthetic runs per version. Development F1 stayed 0.9880, held-out rose
  from 0.9825 to 1.0000 after removing Communication in HO4C-04. Frozen v1.2
  stayed 0.9610. Small samples and variable latency limit generalization.
  Ambiguous layouts, geographic suffixes and unfamiliar headings still need review.
- Next gate is independent assessment of the pinned ZIP in SESSION_HANDOVER.md.
  For each verified finding, preserve a failing example, compare alternatives,
  rerun component and cross-component checks on the final revision and regenerate
  both patches and the checksum manifest. Release requires explicit owner approval.

Stage 5 is Indian salary intelligence and calibration, pending. The recovered
STAGE3_INDEPENDENT_IMPROVEMENT_PLAN.md describes six waves. It does not define
current improvement Stages 6–8. Obtain the original numbered roadmap before
assigning those stages. The older table below is a separate completed audit.

## Historical production checkpoint
> **Last Verified:** 2026-12-21 | **Primary / Production Branch:** `main` (`98d4353` deployed live on Render; rollback checkpoint `2339cf6`).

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

## 2C. Stage 4B.3–4B.6 Release Verification (`main @ 98d4353` merging `6574f0b`, 2026-12-21)

- **Selected Architecture:** `EXP-4` (`TaxonomyRegistry` + `FileBackedTaxonomyBackend`, zero DB schema changes; `EXP-2` retained on `exp/4b2-exp2` as future storage alternative).
- **Stage 4B.5 & 4B.6 Changes Deployed:** Strict Option A composite handling (`HTML/CSS=10` alone -> `0`, `HTML=8, CSS=7[, HTML/CSS=10]` -> `7`, zero vector/salary inflation from unconfirmed or redundant composites); global `any::` non-skill vector exclusion (leaving valid `Computer Networking` untouched); exact SQL/API short-query search (`?q=r -> ["R"]`, `?q=c -> ["C"]`); PostgreSQL `SELECT ... FOR UPDATE` guard against concurrent distinct-UUID alias duplicates; checksummed `< 2 KB` indexed seed manifest chunking (`manifest_id`, `chunk_index`, `chunk_total`, `manifest_sha256`, `manifest_type="catalog_skill_seed_v1"`) wired into `lifespan.py` for tamper-detecting archival & targeted rollback.
- **Verification Basis (`VERIFIED` 2026-12-21):**
  - Pre-merge candidate `6574f0b46be989e7665dfee24cc31bd3621260f9` (`tree 7c46b270b13901b2dee5c73011dea5482d8fc2f4`): `pytest` **`106 passed`**, `ruff`/`black`/`mypy` clean, isolated PG `17.12` first-startup & chunked-manifest rollback verified (`max_chunk_line_bytes=1375`, `0` writes on 2nd startup).
  - Pre-release private backup `twinpath-db-20261221-224401.dump` (`79,101` B, `SHA256=884292AC96FC498655E36F8EDBDB86F040DFC24171738559E2045458CCD29B61`) restored cleanly in isolated PG17 (`--exit-on-error`, exact `98/98` skills, `19/19` RLS, `0` grants, `0` orphans).
  - PR #4 CI run `50856959430`: **`5 / 5`** jobs passed; merged as **`98d4353867932d685265580f37e6a71bba4e8d70`**.
  - Render deploys: `twinpath-ai` (`dep-dckmh1jl550s73bdi4n0`) & `twinpath-backend` (`dep-dckmh1jl550s73bdi4eg`) both **`live` at `98d4353`** (`0` error logs since `17:58:00Z`).
  - Complete chunked production manifest archived privately (`<private-backups-dir>/stage4b6-prod-seed-manifest-20261221.json`): `1` summary + `19/19` chunks (max `1,375` B), `manifest_id=0da4d152-d7fe-4ebe-b701-f132fa5b64e9`, `manifest_sha256=3a98282a7e17fcb97c721cc6cd897494f860e613e4160e700d7fdb224d529e7a` (**verified**); exact reconciliation (`98 -> 179`, `81` inserted, `73` category updates, `0` lost UUIDs, `0` unexpected diffs).
  - Supabase `twinpath-db` post-deploy: `cb0432bf2701`, `19/19` RLS, `0` `anon`/`authenticated` grants, `20` careers, `179` verified skills, `10` users, `10` `student_profiles`, `38` `user_skills`, `2` `auth_limits`, `0` FK orphans, `0` case-insensitive dupes.
  - Read-only production HTTP probes: `/health` (`200`), `/health/ready` (`200`, `13.3 ms`), `/careers` (`200`, `20`), `/skills/catalog?limit=200` (`200`, `179/179` valid UUIDs), `?q=GCP -> ["Google Cloud"]`, `?q=r -> ["R"]`, `?q=c -> ["C"]`, `/auth/me` (`401`), `/docs` (`404`), CORS allow `200` / deny `400`, frontend bundle includes `O*NET 31.0`, `ESCO 1.2.1`, `CC BY 4.0`, `92.97`, `LPA`.

---

## 3. Current Immediate Priorities

1. Await explicit owner authorization before beginning Stage 5.
2. Optional: run an interactive live `password_reset` OTP / guest write-smoke walkthrough, audit `ALTER DEFAULT PRIVILEGES FOR ROLE supabase_admin` on `public` sequences (table grants remain `0`), and confirm retirement of merged legacy branches (`impl/stage4b-exp4-taxonomy`, `fix/stage4a-critical-correctness`, `staging`, `project_recovery_audit`).

## Stage 5B — PLFS 2023–24 local research

Run python research/stage5/plfs_2023_24.py <private-zip> locally. Survey DDI-IND-CSO-PLFS-2023-24,
MoSPI https://microdata.gov.in/NADA/index.php/catalog/213 and weighting instructions
https://microdata.gov.in/NADA/index.php/catalog/213/download/5154. Registered non-commercial
use only. Keep unit records outside Git and external services.

Verified ZIP and all four CSV dimensions. First visits only, CWS 31/71/72, positive
monthly earnings and available occupation/weight fields. 46,294 eligible of 46,364.
Combined multiplier divided by 100 for NSS=NSC or 200 otherwise, then by NO_QTR.
Weighted empirical quartiles. Exploratory minimum 100 observations. Code 251
(n=1,039) has monthly INR quartiles 38,400 / 48,000 / 65,000. Unweighted median 45,000.
No repeat visits pooled. No role-specific, fresher, annual CTC or current-market
inference. Next verify mappings, sampling uncertainty and external comparability.
No user-facing salary changes or production use authorized by this research.

## Stage 5C–5D | Local occupation mapping and calibration experiment

All 20 seed careers reviewed by duties. research/stage5/careers.csv assigns 19 primary
NCO-2015 groups (10 distinct) and excludes founder equity income. Alternatives flag
ambiguity and are never substituted to increase coverage. Sources include DGE NCO
2015 volume I (https://dge.gov.in/dge/sites/default/files/2023-07/National_Classification_of_Occupations_Vol_I-2015.pdf)
and MoSPI PLFS 2023–24 (https://microdata.gov.in/NADA/index.php/catalog/213).
Run python research/stage5/calibrate.py <private-zip> for local aggregate JSON.

Exploratory thresholds chosen before scoring were 100 observations overall and 20
per quarter. Seven groups passed (3,184 observations). Eleven titles share these
benchmarks. Groups 212, 252 and 264 failed the screen. Four quarter holdouts used
the other three quarters for fitting. Pooled median uses all eligible salaried
occupations. Blend uses 75% group and 25% pooled. Equal-group average weighted
monthly absolute errors were INR 22,999 pooled, 14,517 group and 15,074 blended.
The group method won 19/28 folds and had lowest combined error in each group.
Two identical result hashes. Prefer group median for descriptive research only.
No individual or role labels, longitudinal forecast, survey-design uncertainty
intervals or fresher validation. Next validate mappings and role-specific sources
before integration. No production use of restricted survey records.
