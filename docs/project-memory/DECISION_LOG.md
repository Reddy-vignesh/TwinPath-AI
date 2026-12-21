# Decision Log — Decision Twin AI (TwinPath AI)

> Records verified architectural, security, ML, database, and operational decisions so future sessions do not re-litigate or break them.

---

## DL-001 — In-Memory Dynamic FAISS Career Index (Stage 4)
- **Decision:** Build the FAISS `IndexFlatIP` index dynamically in memory from active `careers` DB rows, detecting catalog mutations via SHA-256 signature (`recommendation_service.py`), rather than loading static `.faiss`/`.npy` files from `backend/ml_models/`.
- **Rationale:** Prevents stale vector indexes and missing-career drift when catalog rows or seeding change.
- **Implication:** Retains a lightweight DB query per request for signature verification; legacy `.faiss`/`.npy` binary artifacts were removed in `f669164`.

## DL-002 — Heuristic Ranking & Uncalibrated Annual USD Salary Bands (Stages 4–5)
- **Decision:** Rank recommendations via `0.7 * skill_gap.match_score + 0.3 * max(0, cosine_similarity)`. Estimate salaries strictly in annual USD using catalog `[salary_range_low, median_salary_usd, salary_range_high]` with neutral `0.5` scores for missing evidence and explicit `"unavailable"` responses for invalid ranges.
- **Rationale:** Removes fabricated 5-year salary projections, invalid INR conversions, and misleading "probability" framing without real calibration datasets.
- **Implication:** `xgboost` and `scikit-learn` remain in `requirements.txt` unused at runtime until a calibrated training pipeline is explicitly built.

## DL-003 — Review-Only PDF Resume Parsing (Stage 6)
- **Decision:** `POST /api/v1/profiles/upload-resume` parses text PDFs (`<=10 MB`, `<=20` pages, `<=200k` chars) in a worker thread and returns suggestions for user review without auto-writing skills; duplicate skill additions return HTTP `409`.
- **Rationale:** Prevents unverified extracted tokens from silently polluting a user's profile at arbitrary proficiency levels.

## DL-004 — HttpOnly Refresh Cookies + In-Memory Access Tokens + Session Epoch Guard (Stages 2 & 7)
- **Decision:** Store access tokens only in Zustand memory (`authStore.ts`), deliver refresh tokens via `HttpOnly` cookies (`path=/api/v1/auth`, `samesite="none"` in production), serialize refresh calls with `navigator.locks`, and discard stale in-flight Axios responses when `sessionEpoch()` increments.
- **Rationale:** Eliminates `localStorage` token exposure and cross-account data bleed during fast account/guest switching.

## DL-005 — Fail-Closed Database Startup & Copy-Only SQLite Repair (Stages 1 & 3)
- **Decision:** Disallow SQLite fallback outside explicit `APP_ENV=development` + `ALLOW_SQLITE_FALLBACK=true`. Repair legacy SQLite databases only by creating a separate repaired copy (`repair_sqlite.py`).
- **Rationale:** Prevents production from silently booting against an ephemeral empty SQLite file and preserves original local data (`decisiontwin.db`).

## DL-006 — Migration-First Gunicorn Entrypoint (`app.server`) (Stage 8)
- **Decision:** Start container/Render web services via `python -m app.server`, which runs `alembic upgrade head` once before replacing the process with Gunicorn (`UvicornWorker`, default `1` worker).
- **Rationale:** Ensures schema migrations and single-worker in-memory rate limiter/cache state stay consistent unless multi-worker coordination is deliberately configured.

## DL-007 — Permanent Documentation Structure & Recovery Reconciliation (2026-12-09)
- **Decision:** Establish `AGENTS.md` + `docs/project-memory/*.md` as the canonical persistent memory inside Git, preserving useful context from untracked `PROJECT_MEMORY.md`, `STAGING_HANDOFF.md`, and `README.md` while correcting `PROJECT_MEMORY.md`'s outdated claim that `main` remained at `820edfc`.
- **Rationale:** Prevents context loss across sessions while ensuring Git/Render reality overrides stale handoff notes.

## DL-008 — Permanent `main`-First Branch & Deployment Strategy (2026-12-09)
- **Decision:** Adopt `main` as the permanent authoritative branch for all source code, migrations, configurations, tests, persistent project memory, and Render automatic production deployments. `staging` is optional and retained only until consolidation and production recovery are verified (not deleted without owner approval).
- **Rationale:** Both `twinpath-ai` and `twinpath-backend` on Render already auto-deploy from `main` (`render.yaml` staging services are unprovisioned), so maintaining `main` as the single canonical baseline eliminates branch drift while using temporary branches/worktrees only for risky changes.

## DL-009 — Default-Deny Supabase PostgREST Lockdown (`VERIFIED` Applied 2026-12-09)
- **Decision:** Revoke `anon` and `authenticated` privileges (including `postgres` schema `public` `ALTER DEFAULT PRIVILEGES`) on `public` tables/sequences/functions and enable default-deny Row Level Security (`ENABLE ROW LEVEL SECURITY` with zero permissive public policies) on all `19` `twinpath-db` `public` tables, while FastAPI/Alembic continue connecting via `postgres` (`rolbypassrls = true`).
- **Rationale:** `PostgREST` is active on `twinpath-db` and the frontend has no direct Supabase client dependency, so default-deny blocks unauthorized Data API access (`HTTP 401`) to `users`, `refresh_tokens`, `otp_verifications`, and `student_profiles` without breaking FastAPI. Never restore insecure grants or disable RLS as a rollback step.

## DL-010 — Shared Asyncpg Numeric Query Normalization (`session.py` & `alembic/env.py`, 2026-12-09)
- **Decision:** Coerce numeric `asyncpg` URL query parameters (`statement_cache_size`, `max_cached_statement_lifetime`, `max_cacheable_statement_size`, `timeout`, `command_timeout`) into typed `connect_args` inside `normalize_asyncpg_engine_args` (`backend/app/db/session.py`) and invoke it from both `get_engine()` and `backend/alembic/env.py`, defaulting `statement_cache_size=0` for PgBouncer compatibility.
- **Rationale:** Render's `DATABASE_URL` passed `statement_cache_size` as a string query parameter, which SQLAlchemy left unparsed in `alembic/env.py`, causing `asyncpg` startup failure (`TypeError: '<' not supported between 'str' and 'int'`). Sharing one helper guarantees identical engine configuration during `alembic upgrade head` and Gunicorn runtime.

## DL-011 — Repository Hygiene Consolidation & Asset Deduplication (2026-12-10)
- **Decision:** Remove confirmed obsolete/unreferenced files (`STAGING_HANDOFF.md` after consolidating its URL note into `DEPLOYMENT_RUNBOOK.md` and archiving a local copy outside Git, `frontend/README.md`, `frontend/public/icons.svg`, `frontend/src/assets/hero.png`, `frontend/public/custom-bg.jpg`, `frontend/src/assets/custom-bg.jpg`, `backend/alembic/versions/.keep`) and eliminate duplicate `frontend/public/{login-bg,main-bg}.jpg` copies by keeping the bundled `frontend/src/assets/` versions and updating `.rain-bg-container` in `frontend/src/index.css` to reference `./assets/login-bg.jpg`. Retain `render.yaml` as an optional unprovisioned staging Blueprint and retain inactive ML packages in `requirements.txt` untouched while documenting their inactive runtime status.
- **Rationale:** Reduces tracked repository payload by ~594 KB (`190 -> 181` files), avoids shipping duplicate background images into Vite `dist/`, removes unimplemented Tailwind/XGBoost claims from `README.md`, removes local machine-specific paths from public docs, and enforces a permanent Repository Hygiene Policy in `AGENTS.md`.

## DL-012 — Authoritative Backend Skill Catalog, Pagination & Concurrency Guard (Stage 4A Fix A, 2026-12-10)
- **Decision:** Delete hardcoded `MASTER_SKILLS_CATALOG` (`'1'..'46'`) in `frontend/src/pages/Profile.tsx`; fetch the full catalog via `GET /api/v1/skills/catalog` (`limit` `Query(200, ge=1, le=500)`, `offset` `Query(0, ge=0)`, ordered by `Skill.name`) and page past `500` entries inside `profileStore.ts`; validate RFC-4122 UUIDs before network submission; preserve custom skill creation when `skill_id` is omitted; wire inline proficiency updates (`PATCH /skills/{id}`); surface `catalogError` immediately; and wrap concurrent custom `Skill` / `UserSkill` writes in `TwinDataService.add_skill` inside `begin_nested()` savepoints so unique-constraint races return `409 Conflict` rather than `500`.
- **Rationale:** Hardcoded numeric strings caused `HTTP 422`, `limit=20` hid `72` of `92` seeded skills, `500`-item cap risked losing tail skills on growth, and concurrent duplicate `POST /skills` requests otherwise hit unhandled `IntegrityError`.

## DL-013 — Centralized Dated USD-to-INR `₹ LPA` Conversion & Provenance (Stage 4A Fix B, 2026-12-10)
- **Decision:** Standardize visible user-facing annual salaries on INR (`₹ LPA`) via `frontend/src/utils/currency.ts` using `INR LPA = USD * ratePerUsd / 100000` with explicit fixed-rate provenance (`Federal Reserve Statistical Release H.10`, `https://www.federalreserve.gov/releases/h10/`, India noon buying rate `92.97 INR/USD` dated `2026-12-04`, plus static `refreshPolicy`) describing the underlying amounts accurately as **legacy USD-denominated salary estimates with unverified market provenance** (never claiming U.S. geographical provenance), displayed visibly across `Dashboard`, `CareerExplorer`, `Recommendations`, `SalaryPredictions`, and `Simulator`, returning `'Salary unavailable'` when values or rate are invalid, while leaving backend USD datasets and ML algorithms untouched pending future Indian market calibration.
- **Rationale:** Replaces invalid `USD / 10000` scaling and exposes unverified geographic currency provenance transparently without fabricating Indian market salary surveys or requiring paid FX APIs.

## DL-014 — Removal of Unsupported UI Accuracy & Verification Claims & Sanitized E2E Runner (Stage 4A Fix C, 2026-12-10)
- **Decision:** Remove fabricated metrics and unimplemented capability claims (`"95% vector accuracy"`, `"+14.2% salary trajectory gain"`, `"Live Indian tech CTC benchmarks"`, `"Monte Carlo Sandbox Ready"`, `"~3%"`, `"U.S. USD"`, and fake GitHub/LinkedIn skill verification/scraping claims) across `NotificationsModal`, `Dashboard`, `Profile`, `LegalModal`, `ProjectInfoModal`, `CareerExplorer`, and `TwinVisualizer`, deriving notices dynamically from stores. Additionally preserve the zero-dependency, machine-independent Chrome CDP E2E runner permanently as `frontend/tests/e2e_browser_cdp.py` (`--repo-root`, `--python`, `--chrome`, `--out`) outside the default `npm test` CI command.
- **Rationale:** Ensures every UI statement matches verified backend behavior while retaining reproducible 14-scenario browser verification under Repository Hygiene compliance (zero local paths, credentials, or production data).

## DL-015 — Selected Taxonomy Architecture: Shared Canonical `TaxonomyRegistry` (`EXP-4`, Stage 4B.3/4B.4, 2026-12-10)
- **Decision:** Adopt `EXP-4` (`backend/app/ml/taxonomy_registry.py` + declarative `taxonomy_data.json` via `TaxonomyBackend` Protocol) with **zero database schema migrations** rather than `EXP-2` normalized relational tables (retained on `exp/4b2-exp2` as a future storage option) or `EXP-3` full ESCO transformer embeddings (rejected for Render 512 MB RAM budget). Enforce conservative semantic rules:
  1. All `7` flagged preferred concepts (`CFA`, `Compliance`, `Industry Expertise`, `Networking`, `Programming`, `Publishing`, `Simulation` — `8` career-skill pairs) receive `0` proficiency, are excluded from numeric scoring denominators and learning roadmaps, and surface explicitly in `flagged_requirements` / `scoring_notes` / UI badges.
  2. **Option A composite handling:** Eliminate `composite // 2` inferred proficiency inheritance; owning a composite or only one component of `HTML/CSS` yields `0` verified proficiency with `requires_confirmation: true`, while holding both composite and atomic components deduplicates cleanly across `FeatureEngineer`, `SkillGapAnalyzer`, and `SalaryPredictor`.
  3. **Precompiled regex caches & strict short-query alias matching:** Cache compiled surface/keyword/qualification regexes via `@lru_cache` and restrict partial alias search to queries `>= 3` chars (exact match for shorter aliases like `r`).
  4. **CC BY 4.0 Attribution:** Disclose O\*NET 31.0 and ESCO v1.2.1 attribution inside `ProjectInfoModal.tsx` without implying USDOL/EC endorsement or independent validation of manually curated career/salary profiles.
- **Rationale:** Achieves identical accuracy and coverage to `EXP-2` with zero DB migration risk, zero dual-persistence hazards, zero new RLS tables, preserved legacy `skills.id` UUIDs, and an isolated pluggable `TaxonomyBackend` path if admin CRUD tables are needed later.

## DL-016 — Stage 4B.5 Strict Option A Composites, SQL Short-Query Parity, Seed Manifest & PG Concurrency Lock (2026-12-21)
- **Decision:** Close the final four supervisor audit gaps on `impl/stage4b-exp4-taxonomy` without changing the approved `EXP-4` architecture or DB schema:
  1. **Strict Option A Composites & Global Flagged Vector Exclusion:** `effective_user_level()` returns `0` for composite-only (`HTML/CSS=10` alone -> `composite_confirmation_required`) and partial-component profiles; `HTML=8, CSS=7` and `HTML=8, CSS=7, HTML/CSS=10` both strictly return `7` (`all_components_met`). `SalaryPredictor` excludes composite-only/redundant `years_experience`. `FeatureEngineer._encode_skills()` excludes unconfirmed composite records and globally flagged `any::` non-skill concepts (leaving valid technical skills like `Computer Networking` untouched). Original recorded values stay preserved in DB and `skill_gap` evidence fields.
  2. **Consistent Short-Query Search (`SkillCatalogRepository.search`):** Queries `< 3` chars enforce exact match on both SQL `Skill.name` and taxonomy aliases (`?q=r -> ["R"]`, `?q=c -> ["C"]`), eliminating 94-item substring noise.
  3. **Canonical Alias UUID Race Guard (`TwinDataService.add_skill`):** Lock parent `student_profiles` row via `SELECT ... FOR UPDATE` on PostgreSQL before canonical duplicate checks so two distinct legacy UUIDs resolving to the same canonical name serialize cleanly (`201` + `409`).
  4. **Explicit Seed Manifest & Hardened Data Rollback (`catalog.py` + `lifespan.py`):** Emit `inserted_skill_ids` and `updated_categories` (`old_category -> new_category`) on startup; rollback locks `skills`/`user_skills` (`SHARE ROW EXCLUSIVE`), restores only exact updated rows, and deletes only explicitly recorded unreferenced Stage 4B UUIDs checked dynamically against `pg_constraint` FKs — preserving post-deploy custom skills, referenced seeded skills, and independently created verified entries.
- **Rationale:** Guarantees mathematical consistency of Option A across all 9 modules, removes indirect vector/salary inflation, prevents concurrent UUID alias races, and ensures safe reversible production data seeding without schema migrations.

## DL-017 — Checksummed `< 2 KB` Indexed Seed Manifest Chunking (Stage 4B.6, 2026-12-21)
- **Decision:** Split startup `seed_skills_with_report()` change manifests in `backend/app/db/catalog.py` + `backend/app/lifespan.py` into 1 summary line + indexed base64 JSON chunks strictly `< 2 KB` per log line, carrying `manifest_id`, `chunk_index`, `chunk_total`, `manifest_sha256`, and `manifest_type="catalog_skill_seed_v1"`, verified via `reconstruct_seed_manifest()` (rejecting missing, duplicate, out-of-order/mixed `manifest_id`, invalid base64, and SHA-256 mismatches).
- **Rationale:** Single-line JSON seed manifests reached ~14.6 KB and risked platform log truncation. Chunking eliminates single-line truncation risk (production max chunk `1,375` B across `19` chunks) while explicitly acknowledging that chunking does not guarantee log delivery — every production deployment must retrieve, reconstruct, and verify `manifest_sha256` before declaring manifest archival complete.
