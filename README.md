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
   If port 5432 is already in use, choose a free POSTGRES_HOST_PORT and update the port in DATABASE_URL to match.

3. Start PostgreSQL and apply all pending migrations.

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

## Authentication and access

Swagger is available at /docs and the OpenAPI schema at /openapi.json outside production. Register with POST /api/v1/auth/register, log in with POST /api/v1/auth/login, rotate refresh tokens with POST /api/v1/auth/refresh, and revoke the current session with POST /api/v1/auth/logout. Send access tokens as `Authorization: Bearer <token>`. The API stores Argon2id password hashes and only a digest of the current refresh token ID. Access tokens expire after 15 minutes. Refresh tokens rotate on use and last 30 days.

Use GET or PATCH /api/v1/users/me for the signed-in profile. Use POST, PATCH and DELETE under /api/v1/workspaces/{workspace_id}/members for role-controlled member management. Changing a password revokes every session. Workspace routes require authentication and return data only for workspaces where the caller has a membership. Owners and admins can manage members according to their role. The first account that creates a workspace becomes its owner.

Set NEXUS_JWT_SECRET to a cryptographically random value of at least 32 characters in production. When omitted, the API generates a development key at startup. Changing that key invalidates all tokens. Use HTTPS and an edge rate limit for registration and login in deployed environments. Email verification, password recovery and MFA need a configured identity or email provider and are not part of this phase.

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

## AI provider foundation

The internal `nexus.ai` package provides a LangChain chat-model adapter, versioned prompt registry, typed structured output, bounded transient retries and token usage/cost reporting. Select `LLM_PROVIDER` (`mock`, `openai`, `anthropic` or `google_genai`) and `LLM_MODEL` in backend environment configuration. Provider credentials (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY`, or generic `LLM_API_KEY`) are server-side only. Cost estimates remain unavailable unless both per-million token rates are configured. The default mock provider makes no external requests.

## LangGraph orchestration

`nexus.orchestration` contains typed assistant state, a reusable assistant graph, conditional routing and an integrated ToolNode cycle. Pass only server-created, allowlisted LangChain tools to `build_assistant_graph(..., tools=...)`. The provider adapter binds that list to the configured model and preserves native `AIMessage` tool calls; LangGraph executes the matching tool and sends its `ToolMessage` back to the model for a final response. Tool code and each tool's user/workspace authorization remain server-owned. Requests cannot supply Python code or add tools. Ordinary replies end without entering ToolNode.

`ConversationalAssistant.invoke()` and `.stream()` require a caller-supplied thread ID; the caller must authorize it for the current user. The default in-memory checkpointer is for development/tests. For persistent state, keep `postgres_checkpointer(settings)` open for the application lifespan and pass its saver to `build_assistant_graph()`. The saver initializes its checkpoint tables in PostgreSQL. Graph streams currently emit node updates after each node completes.
