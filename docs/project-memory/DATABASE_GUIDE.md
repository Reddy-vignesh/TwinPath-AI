# Database Guide — Decision Twin AI (TwinPath AI)

> **Status:** Codebase schema, Alembic chain, local SQLite state, AND production Supabase `twinpath-db` (`minplatrbdpehcwwngrg`) schema/FK integrity **VERIFIED** on 2026-12-09. Render env var string verification remains **BLOCKED** pending Render MCP.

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

## 5. Production Supabase (`twinpath-db`, `minplatrbdpehcwwngrg`) State (`VERIFIED` 2026-12-09)

- **Engine:** PostgreSQL `17.6.1.147` (`ap-southeast-1`, `ACTIVE_HEALTHY`).
- **Tables Present (`17`):** `users` (`15`), `student_profiles` (`15`), `careers` (`20`), `skills` (`98`), `user_skills` (`30`), `interests`, `user_interests`, `academic_records`, `course_grades`, `certifications`, `projects`, `psychometric_assessments`, `refresh_tokens` (`101`), `otp_verifications` (`29`), `feedback_reports` (`0`), `audit_logs`, `behavior_events`.
- **Foreign-Key Integrity:** **`0` orphan rows** verified across `student_profiles`, `user_skills`, `user_interests`, `refresh_tokens`, `academic_records`, `course_grades`, `certifications`, `projects`, and `feedback_reports`.
- **Alembic Migration Drift (`CRITICAL`):**
  - **`alembic_version` table DOES NOT EXIST** (`has_alembic_version = false`).
  - **`auth_limits` table DOES NOT EXIST** (`has_auth_limits = false`, missing from `da28e013adc1`).
  - However, all `cb0432bf2701` columns (`careers.{short_description, job_outlook, required_education}`, `student_profiles.coding_profiles`, `user_skills.application_contexts`) and `feedback_reports` **ALREADY EXIST** (and `careers.education_level_min` is absent).
  - **Implication:** Running `alembic upgrade head` blindly on `twinpath-db` will crash in `86d7e0c72ed9` (`DuplicateTableError` on `audit_logs`). Recovery requires backing up `twinpath-db`, safely aligning `auth_limits` + stamping/upgrading `alembic_version` to `cb0432bf2701` (`da28e013adc1` -> `cb0432bf2701`).
- **Security Advisory (`CRITICAL`):** Supabase `get_advisors(security)` reports **RLS disabled (`rowsecurity = false`) on all `17` `public` tables**, exposing them via Supabase PostgREST to `anon`/`authenticated` keys if exposed. Do not blindly enable RLS without explicit policies/access plan.
- **Catalog Note:** `Startup Founder / Entrepreneur` has `salary_range_low=0, median_salary_usd=0, salary_range_high=500000` (intentionally treated as `unavailable` by `SalaryPredictor`).

---

## 6. Local Database State (`VERIFIED` 2026-12-09)

In `C:\Users\vighn\Documents\mine\Decision Ai Twin\backend\`:
- **`decisiontwin.db`** (original legacy file, preserved untouched): `17` tables, **no `alembic_version`**, **no `auth_limits`**, `20` careers, `10` skills, `5` users, `6` profiles, **`58` foreign-key violations**.
- **`decisiontwin-repaired.db`** (copy created by `repair_sqlite.py`): `19` tables, `alembic_version = cb0432bf2701`, `20` careers, `10` skills, `5` users, `5` profiles, **`0` foreign-key violations**.
- **Local PostgreSQL (`localhost:5432`):** Currently stopped (`TcpTestSucceeded: False`).

---

## 6. Production Database Safety Rules

- **NEVER** run `alembic downgrade`, `DROP TABLE`, `TRUNCATE`, or `repair_sqlite.py` against production data.
- Before applying migrations to production:
  1. Confirm provider (Supabase vs. Render PostgreSQL) and take/verify a point-in-time or logical backup.
  2. Inspect `alembic_version` and existing columns (`careers`, `student_profiles`, `auth_limits`, `otp_verifications`, `feedback_reports`).
  3. Confirm whether the DB was created via `Base.metadata.create_all()` (requiring careful schema inspection rather than blind `alembic stamp`) or via Alembic.
