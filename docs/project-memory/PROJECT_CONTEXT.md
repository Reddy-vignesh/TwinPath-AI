# Project Context — Decision Twin AI (TwinPath AI)

> **Status:** VERIFIED against repository commit `f669164` on 2026-12-09.

---

## 1. Project Identity & Objective

- **Project Name:** Decision Twin AI (UI brand: **TwinPath AI — Digital Twin Career & Salary Simulator**)
- **Repository:** `https://github.com/Reddy-vignesh/TwinPath-AI`
- **Primary Objective:** Help students and early-career users make informed career decisions by building a **Digital Career Twin** from academic history, skills, interests, certifications, projects, career goals, and psychometric traits, then computing explainable career matches, skill gaps, what-if simulations, learning roadmaps, and illustrative annual USD salary bands.
- **Accuracy & Ethics Boundary:** Recommendations and salary bands are **heuristic and uncalibrated**. Never present scores, similarity values, or salary bands as guaranteed outcomes or calibrated statistical forecasts.

---

## 2. Verified Implemented Features (Commit `f669164`)

- **Authentication & Security (`backend/app/api/v1/endpoints/auth.py`, `backend/app/services/auth_service.py`):**
  - Email/password registration requiring server-side 6-digit OTP verification (`POST /api/v1/auth/send-otp` -> `POST /api/v1/auth/register`).
  - Password reset via atomic single-use OTP (`POST /api/v1/auth/reset-password`).
  - Google Sign-In verifying signed RS256 ID tokens against Google JWKS (`POST /api/v1/auth/google`).
  - Per-visitor isolated guest/demo sessions (`POST /api/v1/auth/guest`).
  - `HttpOnly` refresh token cookies (`path=/api/v1/auth`, `samesite="none"` in production, `lax` in dev) + in-memory access tokens + persistent token revocation (`refresh_tokens` table) + DB-backed rate limits (`auth_limits` table).
  - Disposable email domain blocklist + honeypot/timing bot protection (`app/core/bot_protection.py`, `app/core/disposable_email.py`).
- **Digital Twin Profile & Evidence (`profiles.py`, `skills.py`, `interests.py`, `twin_data.py`):**
  - Profile CRUD, completeness calculation (`twin_completeness_score`), coding profiles (`coding_profiles`), education level, company preference, preferred job location.
  - Skills catalog (`92` seeded skills) + user skills (`409` on duplicates, application contexts).
  - Interests, academic records + course grades, certifications, projects, psychometric assessments.
  - Server-side GDPR JSON export (`GET /api/v1/profiles/export-data`, schema `1.0-GDPR`) and cascade erasure (`DELETE /api/v1/profiles`, `DELETE /api/v1/auth/me`).
- **PDF Resume Parser (`backend/app/api/v1/endpoints/resume.py`):**
  - `POST /api/v1/profiles/upload-resume` parses text-based PDFs (`<= 10 MB`, `<= 20` pages, `<= 200,000` extracted chars, `%PDF-` magic byte check) off the event loop via `run_in_threadpool`.
  - Produces **review-only** suggestions (does not auto-save skills); explicit `/4` or `/10` GPA normalization only; no OCR.
- **Career Catalog, Recommendations, Simulator & Salary (`careers.py`, `recommendations.py`, `simulations.py`):**
  - `20` seeded active careers (`app/ml/seed_data.py`).
  - `FeatureEngineer` builds deterministic `216D` L2-normalized vectors (`app/core/constants.py`).
  - `CareerVectorStore` builds an in-memory FAISS `IndexFlatIP` index from live DB catalog rows (rebuilding automatically when catalog SHA-256 signature changes).
  - `RecommendationEngine` ranks by **`0.7 * skill_gap_match_score + 0.3 * max(0, cosine_similarity)`**, returning skill-gap diagnostics and per-feature-group explanations.
  - `WhatIfSimulator` clones profile data, applies validated mutations (`add_skill`, `upgrade_skill`, `remove_skill`, `add_certification`, `change_goal`, `update_academic`, `adjust_trait`), and computes rank/gap/vector deltas.
  - `SalaryPredictor` computes illustrative **annual USD** estimates from catalog `median_salary_usd`, `salary_range_low`, and `salary_range_high` with explicit `"unavailable"` fallback if catalog range is missing/invalid.
  - Side-by-side career comparison (`POST /api/v1/career-comparison`) and phased learning roadmap (`POST /api/v1/learning-roadmap`).
- **Admin, Analytics & Feedback (`admin.py`, `analytics.py`, `feedback.py`):**
  - Live DB role check for admin operations, user analytics, and persistent `feedback_reports`.
- **Frontend UI (`frontend/src/`):**
  - Public `/login`; protected `/dashboard`, `/profile`, `/careers`, `/recommendations`, `/twin`, `/simulation`, `/salary`.
  - Cross-account isolation via `sessionEpoch()` / `resetSessionData()` (`frontend/src/stores/sessionState.ts`), 30s Axios timeout, `navigator.locks` refresh serialization, dark/light themes, `prefers-reduced-motion` support.

---

## 3. Historical Context vs. Current Reality

- **Not Implemented / Inactive at Runtime (`VERIFIED`):**
  - **Tailwind CSS:** Listed in historical notes, but **not** installed or used (`frontend/package.json` uses custom CSS in `frontend/src/index.css`).
  - **XGBoost / Live ML Retraining:** `xgboost` and `scikit-learn` exist in `backend/requirements.txt`, but no trained XGBoost ranker or retraining loop is active (`lifespan.py` lines 102–105 are commented out; legacy `.faiss`/`.npy` files were removed from `backend/ml_models/` in `f669164`).
  - **3-Scenario Forecasting / 5-Year Salary Trajectory:** Removed/not implemented; simulator uses single-mutation-set what-if comparisons, and Stage 5 explicitly removed fabricated 5-year salary growth charts.
  - **Original Oct 30 Conversation History:** Lost prior to Dec 5, 2026 Windows reinstall; partial recovery preserved in `C:\Users\vighn\Documents\mine\Decision Ai Twin\PROJECT_MEMORY.md` (citing `TwinPath_AI_Recovery.md` and `C:\Recovered_89d191cd` MFT files).

---

## 4. Verified Technology Stack

| Layer | Technologies (`VERIFIED`) |
|---|---|
| **Frontend** | React `19.2.7`, TypeScript `~6.0.2`, Vite `8.1.1`, React Router `7.18.1`, Zustand `5.0.14`, Axios `1.18.1`, Recharts `3.9.2`, `@react-oauth/google`, `lucide-react`, `oxlint`, `node --test` |
| **Backend** | Python `3.12` (CI/Docker) / `3.14.10` (Windows `.venv-stage1`), FastAPI `>=0.115`, Gunicorn `22.0.0` + `UvicornWorker`, Pydantic v2, `pydantic-settings`, `structlog`, `httpx`, `pypdf` |
| **Database** | PostgreSQL (`asyncpg`, `statement_cache_size=0`), SQLAlchemy `2.x` async, Alembic (`cb0432bf2701`), SQLite (`aiosqlite`) dev-only fallback (`ALLOW_SQLITE_FALLBACK=true` rejected outside `development`) |
| **ML / Vector** | `numpy`, `faiss-cpu` (`IndexFlatIP`), deterministic hashing (`FeatureEngineer`), rules-based `SalaryPredictor` |
| **Auth / Crypto** | `PyJWT`, `bcrypt`, `google-auth` + Google OAuth JWKS |
| **DevOps / CI** | GitHub Actions (`.github/workflows/ci.yml`), Render (`render.yaml`), Docker / Docker Compose |
