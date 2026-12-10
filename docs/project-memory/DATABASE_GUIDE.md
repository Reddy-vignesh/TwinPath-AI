# Database Guide — Decision Twin AI (TwinPath AI)

> **Status:** Production Supabase `twinpath-db` migration (`cb0432bf2701`), default-deny RLS lockdown, private logical backup, and live FastAPI `95ed045` verification **VERIFIED** on 2026-12-09.

---

## 1. Database Engine & Connection Management (`backend/app/db/session.py`, `config.py`)

- **Production Target:** PostgreSQL 17 (`twinpath-db`) via `asyncpg` (`postgresql+asyncpg://...`).
  - `config.py` (`database_dsn`) automatically converts `postgres://` and `postgresql://` URLs to `postgresql+asyncpg://`.
  - `session.py` (`normalize_asyncpg_engine_args`) coerces numeric `asyncpg` URL query parameters (`statement_cache_size`, `max_cached_statement_lifetime`, `max_cacheable_statement_size`, `timeout`, `command_timeout`) into typed `connect_args` and defaults `statement_cache_size=0` for PgBouncer compatibility; both `session.py` (`pool_size=20`, `max_overflow=10`, `pool_pre_ping=True`, `pool_recycle=3600`) and `alembic/env.py` share this helper.
- **Fail-Closed Startup (`lifespan.py`):**
  - On startup, runs `SELECT 1`. If DB is unreachable, startup **aborts** unless `APP_ENV == "development"` **and** `ALLOW_SQLITE_FALLBACK=true`.
  - Testing and production explicitly reject `ALLOW_SQLITE_FALLBACK=true`.
- **SQLite Enforcement:** `sqlite_engine()` registers `PRAGMA foreign_keys=ON` on every connection.

---

## 2. Schema Inventory (18 Application Tables + `alembic_version`)

| Table | Purpose / Key Relationships |
|---|---|
| `users` | Auth accounts (`email` unique, `hashed_password`, `first_name`, `last_name`, `role`, `is_active`, `email_verified`, `last_login_at`) |
| `refresh_tokens` | Single-use JWT refresh rotation (`user_id` FK -> `users.id` CASCADE, `token_jti` unique, `is_revoked`, `expires_at`) |
| `otp_verifications` | Registration & password-reset OTPs (`email`, `otp_code`, `purpose`, `is_used`, `expires_at`) |
| `auth_limits` | DB-backed auth rate limits (`key` PK, `attempts`, `until`) — added in `da28e013adc1` |
| `student_profiles` | Central Digital Twin (`user_id` unique FK -> `users.id` CASCADE, academics, career goals, coding profiles, completeness score) |
| `skills` | Skill taxonomy catalog (`name` unique, `category`, `is_verified`) — `92` seeded skills |
| `user_skills` | Profile skills (`profile_id` FK, `skill_id` FK, unique `(profile_id, skill_id)`, `proficiency_level`, `application_contexts`) |
| `interests` / `user_interests` | Interest taxonomy & profile links (`profile_id` FK, `interest_id` FK, unique `(profile_id, interest_id)`) |
| `academic_records` / `course_grades` | Degrees/GPAs (`profile_id` FK) and courses (`academic_record_id` FK) |
| `certifications` | Credentials (`profile_id` FK) |
| `projects` | Student projects (`profile_id` FK, `technologies` JSON/ARRAY) |
| `psychometric_assessments` | Big Five / trait scores (`profile_id` FK) |
| `careers` | Master career catalog (`title` unique, salary ranges, `required_skills`, `preferred_skills`, `required_education`, `is_active`) — `20` seeded careers |
| `feedback_reports` | User feedback/bug reports (`user_id` FK `SET NULL`) — added in `cb0432bf2701` |
| `audit_logs` | Security/action audit trail |
| `behavior_events` | User interaction telemetry |

---

## 3. Alembic Migration Chain (`backend/alembic/versions/`)

1. **`86d7e0c72ed9`** (`2026_07_19_1218_86d7e0c72ed9_initial_migration.py`) — Initial core tables (repaired/aligned in `f669164` for SQLite + Postgres compatibility).
2. **`4c63d255c171`** (`2026_07_19_1229_4c63d255c171_initial_migration.py`) — Empty stamp revision (`down_revision = '86d7e0c72ed9'`).
3. **`da28e013adc1`** (`2026_12_08_auth_limits.py`) — Adds `auth_limits` and creates `otp_verifications` if missing. (`downgrade()` drops `auth_limits` only; preserves `otp_verifications`).
4. **`cb0432bf2701`** (`2026_12_08_catalog_integrity.py`, **HEAD**) — Adds `student_profiles` extended fields (`coding_profiles`, `education_level`, `company_type`, `preferred_job_location`, etc.), `user_skills.application_contexts`, `careers.{short_description, job_outlook, required_education}` (backfilling `required_education` from `education_level_min`), and creates `feedback_reports` if missing. (`downgrade()` is a safe no-op).

---

## 4. Catalog Seeding & Startup Behavior (`backend/app/db/catalog.py`)

- Every backend startup runs `seed_careers(session)` (`20` careers, deterministic `uuid5(NAMESPACE_DNS, title)`) and `seed_skills(session)` (`92` skills).
- **Important:** Seeding is idempotent (`on_conflict_do_nothing`, fills `None` fields without overwriting non-empty admin edits unless `overwrite=True`), **and** `python -m app.server` runs `alembic upgrade head` automatically before Gunicorn starts.
- Treat deploying/starting an updated backend as a **database-mutating operation**; verify DB backup and migration compatibility beforehand.

---

## 5. Production Supabase (`twinpath-db`) State (`VERIFIED` Applied 2026-12-09)

- **Engine:** PostgreSQL `17.6.1.147` (`ap-southeast-1`, `ACTIVE_HEALTHY`).
- **Migration & Schema State (`VERIFIED`):**
  - Executed `align_alembic_and_auth_limits`: created `public.alembic_version`, created `public.auth_limits` (`ix_auth_limits_until`), verified all `cb0432bf2701` postconditions, and aligned `alembic_version = cb0432bf2701`.
  - All `19` `public` tables present (`17` prior + `auth_limits` + `alembic_version`); `careers.market_demand` remains `varchar(20)` in DB (`<=6`-char observed values); **0 missing indexes**, **0 orphan FK rows**, and original data preserved (`15` users, `15` profiles, `20` careers, `98` skills, `30` user_skills, `101` refresh_tokens, `29` otp_verifications, `0` feedback_reports).
- **Isolated Migration & Restoration Test (`VERIFIED` on Real PostgreSQL `17.12`):**
  - Created manual `pg_dump` custom archive stored in a private backup directory outside Git, restored it into an isolated local PostgreSQL `17.12` cluster (`twinpath_restore_test`), tested `alembic stamp 4c63d255c171 -> upgrade head` (×2), RLS/REVOKE lockdown, and full FastAPI E2E with `100%` data preservation before touching production.
- **Security Posture (`VERIFIED` Hardened 2026-12-09):**
  - Executed `lockdown_public_rls_and_grants`: revoked `anon`/`authenticated` grants across all `public` tables/sequences/functions + `postgres` `public` default privileges and enabled default-deny RLS on all `19/19` `public` tables (`0` remaining `anon`/`authenticated` `public` grants; `0` `rls_disabled_in_public` advisor lints).
  - Live Supabase PostgREST Data API requests with both publishable and legacy `anon` keys returned `HTTP 401` (`42501: permission denied`).
  - FastAPI & `alembic` connect via `postgres` (`rolbypassrls = true`) and verified full production read/write operations at commit `95ed045`.
- **Backup Policy (Free Plan):** Supabase Free Plan lacks automated backups; take a fresh manual `pg_dump` via the local backup script outside Git prior to any future DDL/migration.
- **Catalog Note:** `Startup Founder / Entrepreneur` has `salary_range_low=0, median_salary_usd=0, salary_range_high=500000` (intentionally treated as `unavailable` by `SalaryPredictor`).

---

## 6. Local Database State (`VERIFIED` 2026-12-09)

In the developer's local backend workspace (untracked and excluded by `.gitignore`):
- **`decisiontwin.db`** (original legacy file, preserved untouched): `17` tables, **no `alembic_version`**, **no `auth_limits`**, `20` careers, `10` skills, `5` users, `6` profiles, **`58` foreign-key violations**.
- **`decisiontwin-repaired.db`** (copy created by `repair_sqlite.py`): `19` tables, `alembic_version = cb0432bf2701`, `20` careers, `10` skills, `5` users, `5` profiles, **`0` foreign-key violations**.
- **Local PostgreSQL (`localhost:5432`):** Currently stopped (`TcpTestSucceeded: False`).

---

## 7. Production Database Safety Rules

- **NEVER** run `alembic downgrade`, `DROP TABLE`, `TRUNCATE`, or `repair_sqlite.py` against production data.
- Before applying migrations to production:
  1. Confirm provider (Supabase vs. Render PostgreSQL) and take/verify a point-in-time or logical backup.
  2. Inspect `alembic_version` and existing columns (`careers`, `student_profiles`, `auth_limits`, `otp_verifications`, `feedback_reports`).
  3. Confirm whether the DB was created via `Base.metadata.create_all()` (requiring careful schema inspection rather than blind `alembic stamp`) or via Alembic.
