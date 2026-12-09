# Decision AI Twin staging handoff

Open the project root containing `render.yaml`, `backend` and `frontend`. The owner will perform the deployment. This folder was prepared locally and has no project-level Git repository yet.

## Prompt for the next IDE

> Help me stage Decision AI Twin on Render using the files in this workspace. I will perform the deployment myself. Read README.md, render.yaml, the backend startup and settings code, and the frontend API client before giving instructions. Use the existing Blueprint for the native Python API and Vite static frontend, plus a separate staging PostgreSQL database. Prepare local fixes if needed and show me the diff. Ask me for my intended private GitHub repository and branch, Render workspace, and budget before proposing account-specific steps. I will connect GitHub and enter secrets directly in Render.
>
> Check Git status and the repository root first. Help me prepare a source-only commit including migrations and lockfiles. Inspect the proposed file list for secrets, local databases, backups, dependencies and generated files before committing. Leave the push, provisioning, paid resource selection and deployment to me. Give me the dashboard steps in order, including how to select the branch, review the Blueprint preview and set the environment variables using the actual assigned hostnames.
>
> After I provide the deployed staging URLs, check liveness, database readiness, frontend routing, and the browser's API destination. Walk me through signing in with a staging test account, reloading the page, refreshing the session, and signing out. Report each result as passed, failed or untested, with evidence and the next action for each failure. Keep production data and accounts outside this exercise.

## Values for the owner

| Where | Setting | Value |
| --- | --- | --- |
| Backend | DATABASE_URL | Private staging PostgreSQL connection string using the SQLAlchemy async driver, starting with `postgresql+asyncpg://`. Preserve the encoded credentials. |
| Backend | CORS_ORIGINS | Exact HTTPS frontend origin, with no path or trailing slash |
| Backend | JWT_SECRET_KEY | Blueprint generates a signing secret. Keep it stable across redeploys. |
| Backend | APP_ENV and APP_DEBUG | Blueprint sets `production` and `false` so staging exercises production cookie and validation behavior. |
| Frontend build | VITE_API_URL | Actual staging backend HTTPS origin followed by `/api/v1`. Rebuild the frontend if this changes. |

For Google login, configure the matching frontend and backend client IDs and authorize the staging frontend origin. For email verification, configure a staging mail provider in backend secrets. Use a test mailbox for the end-to-end check.

## Verification after deployment

1. Check backend startup logs for migration and startup success. The start command runs Alembic before launching Gunicorn. Startup fills missing catalog entries.
2. Request `/api/v1/health` and `/api/v1/health/ready` on the backend. Expect HTTP 200 from both. A readiness 503 warrants checking database connectivity and startup logs.
3. Open the frontend dashboard URL in a fresh browser session. Verify the login screen loads on a direct visit and a reload. In browser network tools, confirm API calls go to the staging backend.
4. Use a staging account to verify a signed-in dashboard, session refresh and logout. Check credentialed CORS and browser cookie handling if login succeeds but refresh fails.
