# Decision Twin AI

> An AI-Powered Career Intelligence Platform

Decision Twin AI creates a **Digital Career Twin** profile from academic history, skills, interests, certifications, projects, career goals, psychometric traits, and logged behavioral events to provide **explainable, heuristic career matching, skill-gap diagnostics, what-if simulations, and illustrative annual USD salary bands**. *(Recommendations and salary estimates are heuristic and uncalibrated, and no automated online retraining loop is active.)*

## Architecture

```
Frontend (React/TypeScript)
    ↓
REST API (/api/v1)
    ↓
FastAPI (async)
    ↓
Service Layer → Repository Layer → SQLAlchemy ORM → PostgreSQL
    ↓
Feature Engineering (216D) → Vector Retrieval (FAISS) → Heuristic Skill-Gap + Similarity Ranking
    ↓
Recommendation + Explanation Engine → JSON Response
```

## Tech Stack

| Layer | Technology |
|-------|-----------|
| **Backend** | Python 3.12+, FastAPI, Uvicorn, SQLAlchemy 2.x (async), Pydantic v2 |
| **Database** | PostgreSQL 17 (production) / PostgreSQL 16 (Docker Compose), Alembic migrations |
| **Auth** | JWT (PyJWT), bcrypt, Google OAuth JWKS, OTP verification |
| **Frontend** | React 19, TypeScript, Vite, Zustand, Custom CSS themes |
| **ML** | FAISS (`IndexFlatIP`), NumPy, deterministic 216D feature hashing & rules-based salary estimation (`xgboost`, `scikit-learn`, `pandas`, and `joblib` remain inactive in `requirements.txt` for future modeling; `SHAP` is not used) |
| **DevOps** | Docker, Docker Compose, GitHub Actions |

## Quick Start

### Prerequisites

- Docker & Docker Compose
- Python 3.12+ (for local development)
- Node.js 22.12+ (for frontend development)

### 1. Clone & Configure

```bash
git clone <repository-url>
cd "Decision Ai Twin"
cp .env.example .env
# Edit .env with your settings (especially JWT_SECRET_KEY)
```

### 2. Start with Docker Compose

```bash
# Production mode
docker-compose up -d

# Development mode (with hot reload)
docker-compose -f docker-compose.yml -f docker-compose.dev.yml up
```

### 3. Run Migrations

```bash
# Inside the backend container
docker-compose exec backend alembic upgrade head
```

### 4. Verify

```bash
# Health check
curl http://localhost:8000/api/v1/health

# API documentation
open http://localhost:8000/docs
```

### Local Development (without Docker)

```bash
# Backend
cd backend
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -r requirements-dev.txt
uvicorn app.main:app --reload

# Frontend (Phase 4)
cd frontend
npm install
npm run dev
```

### Windows setup and Stage 1 verification

The working Windows environment is `backend/.venv-stage1` (Python 3.14).
The older `.venv` and `venv` folders reference a removed Python installation;
they are preserved but are not used by `start.bat`. From the project root:

```powershell
python -m venv backend/.venv-stage1
.\backend\.venv-stage1\Scripts\python.exe -m pip install -r backend/requirements-windows-py314.lock.txt
cd backend
.\.venv-stage1\Scripts\python.exe -m pytest
```

Use the explicit interpreter path; activation is not required. Linux CI and
Docker continue to use Python 3.12 and their existing requirements files. The
lock file records the verified Windows Python 3.14 dependency versions. The
tests use a fresh temporary SQLite
database per test, ignore application database settings, and never drop tables
in an external database. They do not yet cover PostgreSQL integration or all
application features.

Database connection failures now stop startup by default. If you intentionally
want the local SQLite fallback for development, set `APP_ENV=development` and
`ALLOW_SQLITE_FALLBACK=true` in `backend/.env` or the shell environment.
Testing and production reject that fallback flag. Leave it disabled when
verifying PostgreSQL connectivity. Existing `.env` files and databases are not
modified by this change.

Docker uses `backend/` as its context. Its allowlist excludes local secrets,
databases, backups, virtual environments, and generated model artifacts.
Runtime settings must be supplied using environment variables or Compose.
CI builds the image with private-file canaries and checks that they are absent.

```powershell
# Frontend verification (from the project root)
cd frontend
npm.cmd run lint
npm.cmd run build
```

### Stage 2 authentication rollout

Deploy the frontend and backend together. On an Alembic-managed database at
revision `4c63d255c171`, run `alembic upgrade head` from `backend/` before
starting the new backend. Revision `da28e013adc1` adds shared authentication
limits and creates the OTP table if missing. For a database created directly
from ORM metadata, check its schema and migration history before upgrading.
Do not stamp an unknown database. Existing sessions require a fresh sign-in.

- Configure Brevo or SMTP for registration and recovery. Codes are never
  returned in API responses. Submit the six-digit `otp_code` with
  `POST /api/v1/auth/register`. The standalone verification route was removed.
- Google sign-in accepts a signed ID token. Set `GOOGLE_CLIENT_ID` and
  `VITE_GOOGLE_CLIENT_ID` to the same OAuth client if overriding the default.
  Gmail and verified Google Workspace accounts can use Google sign-in.
  Legacy unverified accounts reclaimed via Google require password reset
  before using password login.
- Set `CORS_ORIGINS` to the exact browser origins. Production refresh cookies
  require HTTPS. Prefer a same-site API deployment where browsers restrict
  third-party cookies. Refresh tokens are delivered only by HttpOnly cookie.
- Each showcase login creates an independent sample account. These accounts
  persist until deleted. Plan retention before public rollout.

### Stage 3 database repair

UUID storage is consistent and SQLite foreign keys are enforced. Career fields
match the API and seed data. Revision `cb0432bf2701` adds missing profile,
skill, career and feedback fields. The legacy education field is preserved
and copied into `required_education`.

An Alembic-managed PostgreSQL database can be upgraded with
`alembic upgrade head` after backup (verified against CI PostgreSQL 16 and
production Supabase PostgreSQL 17). The initial migration also supports fresh SQLite databases.

For the legacy SQLite database, run the copy-only repair from `backend/`,
choosing an output filename that does not exist.

```powershell
.\.venv-stage1\Scripts\python.exe repair_sqlite.py decisiontwin.db decisiontwin-repaired.db
```

The source is opened read-only. The output is migrated from scratch, UUIDs are
normalized, and identical duplicate profiles and matching child records are
consolidated. Conflicting data, unknown columns, or unresolved references stop
the repair and remove the incomplete output. Review the repaired copy before
changing `DATABASE_URL` to use it. The original is never replaced.

Catalog seeding fills missing entries on startup, preserving existing IDs and
nonempty fields unless an administrator explicitly requests overwrite. Startup
fails if seeding fails. The standalone seed scripts share this implementation
and are safe to import.

### Stage 4 recommendation behavior

Recommendations use a heuristic ranking score of 70% skill coverage and 30%
vector similarity. These weights are not calibrated probabilities or evidence
of career outcomes. Similarity remains a separate diagnostic value.

Feature hashes are deterministic. Student and career vectors share the same
encoding path and skill-category mapping. Partial skill proficiency contributes
to coverage, and missing requirements do not imply a perfect match. Simulation
summaries distinguish rank improvements from declines and count only resolved
skill gaps as closed.

The application reads the active catalog to detect changes and reuses the
in-memory index when unchanged. Legacy on-disk indexes are not loaded by the
request path. This retains a database read per request and should be profiled
before scaling to large catalogs. Live PostgreSQL and browser workflow
verification remain part of the final project verification.

## API Endpoints

### Authentication
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/auth/register` | Register new user |
| POST | `/api/v1/auth/login` | Login with credentials |
| POST | `/api/v1/auth/refresh` | Refresh access token |
| POST | `/api/v1/auth/logout` | Revoke refresh token |
| GET | `/api/v1/auth/me` | Get current user |

### Health
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/health` | Liveness probe |
| GET | `/api/v1/health/ready` | Readiness probe |

## Project Structure

```
Decision Ai Twin/
├── backend/
│   ├── app/
│   │   ├── api/v1/endpoints/   # REST endpoints
│   │   ├── core/               # Security, middleware, exceptions
│   │   ├── db/                 # Database session management
│   │   ├── models/             # SQLAlchemy ORM models
│   │   ├── schemas/            # Pydantic validation schemas
│   │   ├── repositories/       # Data access layer
│   │   ├── services/           # Business logic layer
│   │   └── ml/                 # ML pipeline (Phase 3)
│   ├── alembic/                # Database migrations
│   └── tests/                  # Test suite
├── frontend/                   # React app (Phase 4)
├── docs/project-memory/        # Persistent project & architecture documentation
├── AGENTS.md                   # Permanent agent & repository hygiene instructions
├── render.yaml                 # Optional unprovisioned Render staging Blueprint
├── docker-compose.yml
└── docker-compose.dev.yml
```

## Development

### Code Quality

```bash
cd backend
ruff check app/               # Linting
black --check app/             # Formatting
mypy app/                      # Type checking
pytest                         # Tests
```

## License

MIT


## Salary estimate limitations (Stage 5)

Salary amounts are annual USD from the career catalog, not INR or Indian CTC.
The default recommendation path reloads complete active career records; invalid,
missing, or inactive requested IDs fail explicitly. Missing or inconsistent salary
ranges yield an unavailable result with the same response fields.

Estimates use bounded profile factors and neutral scores for missing evidence.
Certifications match by name; relevant skill experience uses the maximum reported
value as a proxy, not a sum of overlapping years. GPA assumes the profile's 0–10
scale. Catalog demand is not applied as a second salary multiplier. Data quality
means evidence coverage, not predictive accuracy. The estimate band is heuristic,
not a statistical confidence interval. No live market feed or calibration dataset
is integrated. The UI no longer invents five-year salary growth or presents saved
profile salaries as the result of hypothetical skill changes.


## Resume and profile repairs (Stage 6)

PDF uploads produce unverified suggestions; they do not save skills. The UI fills
empty fields, preserves existing entries, and requires an explicit proficiency
choice and Add action for each detected skill. Duplicate skill creation returns
409 rather than overwriting proficiency. Self-reported links and context are not
proof of skill verification or a reason to mark a skill primary.

The parser reads at most 10 MB plus a size-check byte, accepts at most 20 pages
and 200,000 extracted characters, and runs extraction in a worker thread. Encrypted,
malformed, and textless PDFs receive generic client errors. These limits do not
provide a hard CPU or memory sandbox: PDF decompression happens before the decoded
content size can be checked. Process isolation remains an operational hardening
item. OCR and layout-aware extraction are not implemented. GPA is normalized only
when an explicit /4 or /10 scale appears. All suggestions still need human review.

Create and update share profile validation, including HTTP(S) URL checks. Coding
profiles, education level, company preference and preferred job location now round
trip through the API. Unknown profile fields fail explicitly instead of disappearing.
Skill application contexts are persisted separately from the short source label.
Exports include profile child records and course grades and no longer fall back to
an incomplete browser snapshot. Profile erasure uses the existing cascade service.
Account name and profile saves remain separate requests, so a failure can produce
a partial save; errors are shown to the user.

Stage 6 validation: all 60 backend regression tests passed after approval access
was restored. Frontend production build and targeted backend lint checks passed.

## Interface reliability (Stage 7)

Session changes reset profile, skills, recommendations, simulations and salary
stores. Outstanding requests cannot repopulate a later session, and old 401s
cannot replay under a different account. API calls have a 30-second timeout.
Failed recommendation/simulation requests clear obsolete results. Simulations
consume complete recommendation objects rather than summaries.

Recommendation cards label the bounded heuristic ranking score rather than
presenting cosine similarity as a match probability. Dashboard placeholder
leadership/domain percentages were removed and salary exports use annual USD.
Major page grids collapse on narrow screens, keyboard focus is visible, and
reduced-motion preferences suppress animations. Google Sign-In, email OTP registration, and core API endpoints are verified live in production; full end-to-end UI accessibility and visual interaction audits remain part of the planned audit.

Stage 7 checks: frontend production build and lint passed, and three Node tests
exercise actual stores with a mocked network boundary: clearing session caches,
ignoring late responses across accounts, and preserving simulation details.
Run them with `cd frontend` then `npm test`.


## Deployment and operations repairs (Stage 8)

`python -m app.server` runs Alembic migrations once, then replaces the entry process
with Gunicorn. Set `UVICORN_WORKERS` explicitly when increasing workers (default 1).
Coordinate migrations as a separate release step before scaling to multiple
container replicas. Compose requires `POSTGRES_PASSWORD` and `JWT_SECRET_KEY`,
does not publish the production database port, and builds the database URL from
escaped components. Development publishes PostgreSQL on loopback only. Native
hosting (`twinpath-ai` and `twinpath-backend` on Render) deploys automatically from `main` using the same startup path and readiness URL.

Liveness is `/api/v1/health`. Readiness is `/api/v1/health/ready`; it bounds the
DB probe and returns HTTP 503 on failure without exposing exception details.
It does not claim that ML calibration or backups are healthy.

SQLite backups are explicit: from backend, run
`python -m app.services.backup_service` with the intended DATABASE_URL and
BACKUP_DIRECTORY. Schedule one external invocation, not one per web worker.
The command requires an existing file-based SQLite database, uses a read-only
source connection and SQLite online backup, checks integrity, publishes a gzip
snapshot atomically, and retains seven snapshots per source database. The files
contain private data: store them on protected persistent storage. PostgreSQL
backup scheduling and restore verification must be configured with the database
operator; the application does not assume provider snapshots are enabled.

### Final local verification

All 66 backend tests and 3 frontend store tests passed. Ruff reported zero findings.
Black formatting and strict mypy checks passed across all 95 backend application files.
Frontend lint, TypeScript compilation, and the Vite production build passed.

A fresh SQLite database migrated to head and seeded 20 careers and 92 skills.
The live readiness endpoint returned HTTP 200. Headless Chrome loaded the production
frontend and rendered the login page when an anonymous visitor opened the dashboard.
The browser smoke test covered that route only. The test suite covers authenticated
API and store behavior separately.

A subsequent local PostgreSQL 16.16 smoke test ran the migration twice against
a fresh database and verified the seeded catalog of 20 careers and 92 skills.
For production deployment, operational procedures, and optional staging blueprint (`render.yaml`) setup, follow [DEPLOYMENT_RUNBOOK.md](docs/project-memory/DEPLOYMENT_RUNBOOK.md).
