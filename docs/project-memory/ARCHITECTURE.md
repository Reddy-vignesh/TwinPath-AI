# Application Architecture — Decision Twin AI (TwinPath AI)

> **Status:** VERIFIED locally on branch `impl/stage4b-exp4-taxonomy` (based on `exp/4b2-exp4` @ `761bfd6`, off `main` @ `2d8606b`; live production remains `2339cf6`).

---

## 1. High-Level System Architecture

```
Browser (React 19 + TypeScript + Vite SPA)
  └─ frontend/src/api/client.ts (Axios, withCredentials=true, 30s timeout, sessionEpoch guard)
       │
       ▼ HTTPS JSON (/api/v1)
FastAPI Application (backend/app/main.py -> create_app())
  ├─ Middleware Stack (backend/app/core/middleware.py)
  │    CORS -> Timing -> HTTPS Redirect & CSRF Origin & Security Headers -> Correlation ID -> In-Memory Rate Limiter
  ├─ Lifespan (backend/app/lifespan.py)
  │    Verify DB (fail-closed outside dev fallback) -> Seed 20 Careers & 92 Skills -> Load Disposable Email Blocklist
  ├─ API Routers (backend/app/api/v1/router.py, 15 routers)
  ├─ Service Layer (backend/app/services/)
  ├─ Repository Layer (backend/app/repositories/) -> Async SQLAlchemy (backend/app/db/session.py)
  └─ ML / Intelligence Layer (backend/app/ml/) -> 216D FeatureEngineer -> FAISS IndexFlatIP -> SkillGap -> Simulator / SalaryPredictor
```

---

## 2. Backend Module Map (`backend/app/`)

### Entry Points & Config
- `server.py`: Production/container entry point. Runs `alembic upgrade head`, then `os.execvp` into Gunicorn (`UvicornWorker`, default `1` worker, `--timeout 120`, `--graceful-timeout 30`).
- `main.py`: FastAPI factory (`create_app()`). Disables `/docs`, `/redoc`, `/openapi.json` when `app_env != "development"`. Exposes root keep-alive `/health` and `/api/health`.
- `config.py`: `Settings` (Pydantic BaseSettings). Normalizes `postgres://` and `postgresql://` -> `postgresql+asyncpg://`. `model_post_init` forbids `CORS_ORIGINS=*`, forbids `ALLOW_SQLITE_FALLBACK=true` outside `development`, forbids `APP_DEBUG=true` in `production`, and rejects default `postgres_password` or default `jwt_secret_key` in `production`.
- `lifespan.py`: Verifies DB connectivity (`SELECT 1`), falls back to `./decisiontwin.db` ONLY if `APP_ENV=development` and `ALLOW_SQLITE_FALLBACK=true`, then runs idempotent `seed_careers` and `seed_skills` inside a transaction.

### Core (`app/core/`)
- `constants.py`: `TOTAL_FEATURE_DIM = 216` (`FEATURE_GROUP_RANGES`), `RECOMMENDATION_WEIGHTS`, enums (`UserRole`, `SkillCategory`, `InterestCategory`, `CareerCategory`, `BehaviorEventType`, `AssessmentType`), validation bounds.
- `security.py`: `bcrypt` password hashing/verification, HS256 JWT access/refresh token creation/decoding (`ver: 2` refresh tokens), `get_current_user` dependency.
- `middleware.py`: Strict `CORSMiddleware` from `cors_origin_list`, CSRF `Origin` validation on `POST`/`PUT`/`PATCH`/`DELETE`, CSP/HSTS/`X-Frame-Options: DENY`/`X-Content-Type-Options: nosniff`, `X-Correlation-ID`, per-IP `InMemoryRateLimiter` (note: per-process only).
- `bot_protection.py` & `disposable_email.py`: Honeypot/form-timing checks and disposable domain filtering.
- `cache.py`, `exceptions.py`, `logging_config.py`, `response.py`: Standardized `{success, message, data}` / `{success, message, errors}` envelope, `catalog_cache` in-memory TTL cache, `structlog` logging.

### API v1 Endpoints (`app/api/v1/endpoints/`)
Aggregated under `/api/v1` in `app/api/v1/router.py`:
1. `health.py`: `GET /health` (liveness), `GET /health/ready` (readiness with 3s DB timeout, returns `503` on failure).
2. `auth.py`: `/auth/google`, `/auth/register`, `/auth/login`, `/auth/guest`, `/auth/send-otp`, `/auth/reset-password`, `/auth/refresh`, `/auth/logout`, `/auth/me` (GET/PATCH/DELETE).
3. `profiles.py`: `POST/GET/PATCH/DELETE /profiles`, `GET /profiles/completeness`, `GET /profiles/export-data` (GDPR JSON export).
4. `resume.py`: `POST /profiles/upload-resume` (PDF upload & extraction in threadpool).
5. `skills.py`: `GET/POST /skills/catalog`, `GET/POST /skills`, `PATCH/DELETE /skills/{skill_id}`.
6. `interests.py`: Interest catalog & user interest CRUD.
7. `twin_data.py`: `academics_router`, `certifications_router`, `projects_router`.
8. `careers.py`: `GET /careers`, `GET /careers/{career_id}`, admin `POST /careers`, `PATCH /careers/{career_id}`.
9. `recommendations.py`: `POST /recommendations`, `GET /recommendations/quick`, admin `POST /recommendations/rebuild-index`.
10. `simulations.py`: `POST /simulations`, `POST /salary-predictions`, `POST /career-comparison`, `POST /learning-roadmap`.
11. `admin.py`, `analytics.py`, `feedback.py`: Admin management (live DB role verification), behavior/analytics, feedback reports.

### ML & Intelligence Pipeline (`app/ml/` & `app/services/`)
- **ML & Intelligence Pipeline (`app/ml/` & `app/services/`):**
  - `taxonomy_registry.py` + `taxonomy_data.json`: Shared canonical `TaxonomyRegistry` (`FileBackedTaxonomyBackend`, `174` canonical skills + `6` legacy showcase composites, `36` context-gated aliases, `21` typed relations, `1` qualification definition) with precompiled regex caches (`@lru_cache`).
  - Conservative semantic rules (Stage 4B.5 strict Option A): `7` flagged ambiguous/non-skill preferred concepts (`CFA`, `Compliance`, `Industry Expertise`, `Networking`, `Programming`, `Publishing`, `Simulation` — `8` career-skill pairs) receive `0` proficiency and are excluded from numeric denominators, roadmaps, and salary experience; globally flagged `any::` non-skill concepts are also excluded from student 216D vectors (without suppressing career-scoped valid skills like `Computer Networking`). Strict Option A composite handling returns `0` confirmed effective proficiency for composite-only and partial-component profiles (`composite_confirmation_required` / `partial_composite_unconfirmed`), requires all constituent skills (`min(levels)`), prevents redundant composite records from inflating proficiency/vector/salary/ranking scores, and preserves original recorded values in DB and `skill_gap` metadata.
  - Catalog search (`SkillCatalogRepository.search`): exact match for short queries (`< 3` chars, e.g., `?q=r -> ["R"]`, `?q=c -> ["C"]`) matching `TaxonomyRegistry.matching_canonical_names_for_query`; alias + substring search for `>= 3` chars (e.g., `?q=GCP -> ["Google Cloud"]`).
  - Seed rollback safety (`seed_skills_with_report` in `app/db/catalog.py` + `lifespan.py`): emits explicit non-PII manifest (`inserted_skill_ids`, `inserted_skill_names`, `updated_categories`) enabling targeted data rollback with table locks and dynamic FK checks without deleting referenced or independently added verified rows.
  - Concurrency guard (`TwinDataService.add_skill`): acquires `SELECT ... FOR UPDATE` on `student_profiles` row in PostgreSQL before canonical alias duplicate checks so concurrent inserts of distinct legacy catalog UUIDs resolving to the same canonical skill serialize safely (`201` + `409`).
- **Singleton Index (`recommendation_service.py`):** `ensure_index_built(session)` queries active `Career` rows ordered by `Career.id`, hashes the canonical JSON **and** `get_taxonomy_registry().version_hash` into a SHA-256 signature under `_index_lock`, and rebuilds the in-memory `CareerVectorStore` (`IndexFlatIP`) whenever the DB catalog or taxonomy bundle changes.
- **216D Vector Layout (`feature_engineering.py`):**
  - `[0:32]` Academic (`32D`)
  - `[32:96]` Skill (`64D`)
  - `[96:120]` Interest (`24D`)
  - `[120:136]` Career goal (`16D`)
  - `[136:156]` Project (`20D`)
  - `[156:168]` Certification (`12D`)
  - `[168:186]` Behavior (`18D`)
  - `[186:206]` Psychometric (`20D`)
  - `[206:216]` Resume placeholder (`10D`, zeros)
  - Both student profiles and career definitions share `FeatureEngineer.build_vector()` + L2 normalization.
- **Ranking (`recommender.py`):** `ranking_score = 0.7 * skill_gap.match_score + 0.3 * max(0, similarity_score)` sorted descending, tie-broken by `career_id`.
- **Simulation (`simulator.py`):** Deep-copies profile, applies mutations, compares baseline vs. simulated top-K, counts rank deltas and closed skill gaps (`skill_gaps_closed`), and diffs vector groups.
- **Salary (`salary_predictor.py`):** Transparent weighted composite (`skill_match: 0.30`, `education: 0.20`, `experience: 0.20`, `certifications: 0.10`, `gpa: 0.10` — `market_adjustment` excluded to avoid double-counting catalog demand) mapped across catalog `[salary_range_low, median_salary_usd, salary_range_high]` in annual USD.

---

## 3. Frontend Module Map (`frontend/src/`)

- **Routing (`App.tsx`):** On mount, calls `useAuthStore.refresh()` before rendering routes.
  - Public: `/login` (`Login.tsx`)
  - Protected (`ProtectedRoute` -> `AppShell`): `/dashboard`, `/profile`, `/careers`, `/recommendations`, `/twin`, `/simulation`, `/salary`
- **API Client (`api/client.ts`):**
  - Base URL: `import.meta.env.VITE_API_URL` -> `/api/v1` on localhost -> `https://twinpath-backend.onrender.com/api/v1` fallback.
  - Attaches `sessionEpoch()` to every request; discards stale responses if epoch changes (login/logout/account switch).
  - Auto-retries non-`/auth/*` 401s once via `useAuthStore.refresh()` serialized with `navigator.locks.request('twinpath-refresh', ...)`.
- **State Stores (`stores/`):**
  - `sessionState.ts`: Global `epoch` counter & `onSessionReset` registry.
  - `authStore.ts`: In-memory `accessToken` only (purges legacy `localStorage['auth-storage']`).
  - `profileStore.ts`, `twinStore.ts`, `themeStore.ts`: Register reset callbacks with `onSessionReset`.
