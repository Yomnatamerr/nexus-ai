# NEXUS AI

The backend provides a FastAPI application, PostgreSQL integration, Alembic migrations and a workspace schema. A React dashboard is included. Further features are planned in [ROADMAP.md](ROADMAP.md).

## Prerequisites

Python 3.12, Node.js 22.12+ with npm, and Docker with Compose. Run backend commands from the repository root.

## Local setup

1. Create and install the Python environment.

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python -m pip install -e ".[dev]"
   ```

   For a locked installation with uv, use `uv sync --frozen --extra dev` instead. Activate the environment or use the executables in .venv/Scripts for the commands below.

2. Copy the environment template and review its local-only credentials.

   ```powershell
   Copy-Item .env.example .env
   ```

   Keep DATABASE_URL consistent with the PostgreSQL user, password, database and host port. URL-encode special characters in credentials. Settings load from the environment and the root .env file. CORS_ORIGINS may be set to a JSON array of allowed frontend origins.

3. Start PostgreSQL and apply the baseline migration.

   ```powershell
   docker compose up -d --wait postgres
   .\.venv\Scripts\alembic upgrade head
   ```

4. Start the API in a separate terminal.

   ```powershell
   .\.venv\Scripts\uvicorn nexus.main:app --reload
   ```

   Visit http://localhost:8000/docs, /health/live or /health/ready. Readiness returns 503 when PostgreSQL cannot be reached.

5. Start the frontend.

   ```powershell
   Set-Location frontend
   npm ci
   npm run dev
   ```

   Open http://localhost:5173. The Vite proxy forwards /health and /api to port 8000. To use another backend, copy frontend/.env.example to frontend/.env.local and set VITE_API_BASE_URL. Configure CORS_ORIGINS on the API if needed.

## Run with Docker

After copying .env, run `docker compose up --build -d --wait api`. Compose waits for PostgreSQL, runs migrations, then starts the API at http://localhost:8000. Use `docker compose logs migrate api` to inspect startup. The frontend can run separately with npm.

## API and security

Swagger is available at /docs and the OpenAPI schema at /openapi.json outside production. /api/v1 returns platform information. Development and test environments also expose workspace creation and lookup under /api/v1/workspaces. These routes have no authentication and are disabled in production until identity and authorization are implemented. Keep development instances on trusted networks.

## Verification

From the root:

```powershell
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\ruff check .
docker compose config --quiet
Set-Location frontend
npm run typecheck
npm run build
```

Unit tests do not require PostgreSQL. Set TEST_DATABASE_URL to a dedicated PostgreSQL psycopg URL, apply `alembic upgrade head` against that database, then run pytest to enable live readiness, migration consistency and workspace persistence tests. The persistence test creates and removes its own workspace.

Stop local services with `docker compose down`. The database volume is retained. Changes to credentials in .env do not update an existing PostgreSQL volume. For URL-sensitive container credentials, set CONTAINER_DATABASE_URL to the encoded psycopg URL using host postgres.

See [ARCHITECTURE.md](ARCHITECTURE.md) and [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md) for the planned architecture.
