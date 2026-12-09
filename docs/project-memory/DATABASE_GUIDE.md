# Database Guide — Decision Twin AI (TwinPath AI)

> **Status:** Codebase schema, Alembic chain, local SQLite state, AND production Supabase `twinpath-db` schema/FK/grant audit **VERIFIED** on 2026-12-09. Render `DATABASE_URL` confirmation & backup export remain pending before recovery execution.

---

## 1. Database Engine & Connection Management (`backend/app/db/session.py`, `config.py`)

- **Production Target:** PostgreSQL 16 via `asyncpg` (`postgresql+asyncpg://...`).
  - `config.py` (`database_dsn`) automatically converts `postgres://` and `postgresql://` URLs to `postgresql+asyncpg://`.
  - `session.py` sets `connect_args={"statement_cache_size": 0}` on asyncpg engines for Supabase PgBouncer transaction-pooler compatibility, with `pool_size=20`, `max_overflow=10`, `pool_pre_ping=True`, `pool_recycle=3600`.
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

## 5. Production Supabase (`twinpath-db`) State (`VERIFIED` 2026-12-09)

- **Engine:** PostgreSQL `17.6.1.147` (`ap-southeast-1`, `ACTIVE_HEALTHY`).
- **Tables Present (`17`):** `users` (`15`), `student_profiles` (`15`), `careers` (`20`), `skills` (`98`), `user_skills` (`30`), `interests`, `user_interests`, `academic_records`, `course_grades`, `certifications`, `projects`, `psychometric_assessments`, `refresh_tokens` (`101`), `otp_verifications` (`29`), `feedback_reports` (`0`), `audit_logs`, `behavior_events`.
- **Full Schema & Constraint Validation (`VERIFIED`):**
  - Diffed all `18` ORM tables, columns, nullability, varchar lengths, indexes, and foreign-key `ON DELETE` rules against `f669164` SQLAlchemy metadata.
  - **Result:** Missing table = `auth_limits` (`da28e013adc1`) and `alembic_version`; `careers.market_demand` is `varchar(20)` in DB vs `String(50)` in ORM (observed values: `high`, `medium`, max 6 chars); **0 missing indexes**, **0 FK constraint/delete-rule discrepancies**, **0 orphan FK rows**.
- **Isolated Migration & Restoration Test (`VERIFIED` on Real PostgreSQL `17.12`):**
  - Created a manual `pg_dump` custom archive backup of `twinpath-db` (`public` schema) stored outside Git (`C:\Users\vighn\TwinPath-Backups\`, never committed), and restored it cleanly into an isolated local PostgreSQL `17.12` cluster (`twinpath_restore_test`: `17` tables, `60` indexes, `12` FKs, `238` `anon`/`authenticated` grants, `15` users, `15` profiles, `20` careers, `98` skills).
  - Executed `alembic stamp 4c63d255c171` → `alembic upgrade head` (×2 idempotency) directly against PostgreSQL `17.12`: reached `cb0432bf2701` (`auth_limits` + `ix_auth_limits_until` created, `19` total tables).
  - Applied `REVOKE ALL` (`TABLES`, `SEQUENCES`, `FUNCTIONS`, `ALTER DEFAULT PRIVILEGES`) + `ENABLE ROW LEVEL SECURITY` on all `19` tables (`0` remaining `anon`/`authenticated` grants, `19/19` RLS enabled, all `SET ROLE anon`/`authenticated` checks returned `permission denied`).
  - Verified full FastAPI `APP_ENV=production` lifespan + endpoint E2E (`/health`, `/health/ready`, `/careers` returning `20`, guest auth/recommendations/simulation/salary/compare/roadmap/cleanup) against the hardened PostgreSQL `17.12` DB, with `100%` pre/post user-record digest preservation (`82ff7c5ac2f74f5a839abad10fc9bd36`).
- **Security Posture (`VERIFIED`):**
  - `PostgREST 14.5` is active; `anon` and `authenticated` currently have `USAGE` on schema `public` and `SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER` on all `17` `public` tables with `rowsecurity = false`. `public` has `0` views, `0` matviews, `0` functions, and `0` sequences.
  - `pg_default_acl` in `public` (for `postgres` and `supabase_admin`) automatically grants table/sequence/function privileges to `anon` and `authenticated` on new objects unless revoked.
  - `postgres` role (used by FastAPI/Alembic) has `rolbypassrls = true`, while `anon`/`authenticated` have `rolbypassrls = false`. Revoking `anon`/`authenticated` `public` privileges + altering default privileges + enabling RLS (default-deny, no permissive public policies) secures PostgREST without affecting FastAPI.
- **Backup Status (`UNKNOWN` via MCP):** `list_branches` returned `[]`; automated Supabase backup/PITR availability is not visible via MCP and must be verified/exported in Supabase Dashboard (`Database -> Backups`) before production DDL.
- **Catalog Note:** `Startup Founder / Entrepreneur` has `salary_range_low=0, median_salary_usd=0, salary_range_high=500000` (intentionally treated as `unavailable` by `SalaryPredictor`).

---

## 6. Local Database State (`VERIFIED` 2026-12-09)

In `C:\Users\vighn\Documents\mine\Decision Ai Twin\backend\`:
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
