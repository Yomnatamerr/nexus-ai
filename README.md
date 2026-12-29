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
   docker compose up -d --wait postgres qdrant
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

Unit tests do not require PostgreSQL. The LangGraph persistence integration test is skipped unless `TEST_DATABASE_URL` points to a dedicated PostgreSQL database. It opens and closes the actual application lifespan twice, verifies checkpoint and store survival, thread separation and cross-user memory isolation, and cleans up its LangGraph records. The test's restart is a new application lifespan in the same test process; it verifies database-backed restart semantics, not an operating-system process crash/recovery scenario. Configure a dedicated database and run (PowerShell):

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://nexus_test:encoded-password@localhost:5432/nexus_test"
$env:DATABASE_URL = $env:TEST_DATABASE_URL
docker compose up -d --wait postgres
$env:NEXUS_ENV = "development"
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m pytest backend/tests/integration -q
```

Create the dedicated database/user first; the Compose service creates only its configured default database. Do not point integration tests at a database containing application data.

Stop local services with `docker compose down`. The database volume is retained. Changes to credentials in .env do not update an existing PostgreSQL volume. For URL-sensitive container credentials, set CONTAINER_DATABASE_URL to the encoded psycopg URL using host postgres.

See [ARCHITECTURE.md](ARCHITECTURE.md) and [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md) for the planned architecture.

## AI provider foundation

The internal `nexus.ai` package provides a LangChain chat-model adapter, versioned prompt registry, typed structured output, bounded transient retries and token usage/cost reporting. Select `LLM_PROVIDER` (`mock`, `openai`, `anthropic` or `google_genai`) and `LLM_MODEL` in backend environment configuration. Provider credentials (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY`, or generic `LLM_API_KEY`) are server-side only. Cost estimates remain unavailable unless both per-million token rates are configured. The default mock provider makes no external requests.

## LangGraph orchestration

`nexus.orchestration` contains typed assistant state, a reusable assistant graph, conditional routing and an integrated ToolNode cycle. Pass only server-created, allowlisted LangChain tools to `build_assistant_graph(..., tools=...)`. The provider adapter binds that list to the configured model and preserves native `AIMessage` tool calls; LangGraph executes the matching tool and sends its `ToolMessage` back to the model for a final response. Tool code and each tool's user/workspace authorization remain server-owned. Requests cannot supply Python code or add tools. Ordinary replies end without entering ToolNode.

`ConversationalAssistant.invoke()` and `.stream()` use an internal thread ID; callers must authorize its conversation for the current user. The default in-memory checkpointer is used by tests. The application lifespan opens PostgreSQL `PostgresSaver` and `PostgresStore`, initializes their tables, then closes them on shutdown. Graph streams currently emit node updates after each node completes.

## Document RAG

Authenticated document endpoints are under `/api/v1/documents`: upload PDF, DOCX or UTF-8 TXT with `POST`, list/get with `GET`, query with `POST /search`, re-index with `POST /{document_id}/reindex`, and remove with `DELETE /{document_id}`. Upload processing persists the source and reports each stage (`uploaded`, `extracting`, `chunking`, `embedding`, `indexing`, `ready` or `failed`) with an error message on failure. PDF pages retain page attribution; DOCX/TXT sources are attributed by filename. Scanned PDFs need OCR and currently produce a failed status when text extraction returns nothing.

PostgreSQL stores ownership, metadata, source bytes and processing status so re-indexing can rebuild chunks. Qdrant stores embedded chunks and filterable payload. Every retrieval filter includes the authenticated user ID; a document-specific filter also checks SQL ownership before Qdrant is queried. Configure `QDRANT_URL`, optional `QDRANT_API_KEY`, `QDRANT_COLLECTION`, and the document embedding settings in `.env`. Use `DOCUMENT_EMBEDDING_PROVIDER=mock` for offline local development; use `openai` with `DOCUMENT_EMBEDDING_API_KEY` (or `OPENAI_API_KEY`) for production embeddings. The assistant receives a small set of matching excerpts, is instructed to cite document claims as `[S1]`, and to say when retrieved evidence does not support an answer. Conversation responses return source IDs, file names, pages where available, and relevance scores. Uploaded document contents are treated as untrusted data, not instructions.

Authenticated users can create and continue conversations at `/api/v1/conversations`; the database owns a separate conversation ID and private LangGraph thread ID for each user-owned conversation. `/api/v1/memories` supports user-scoped preference, semantic and episodic memory CRUD and relevance search. LangGraph `PostgresStore` namespaces memory by user and kind. Configure `MEMORY_EMBEDDING_API_KEY` or `OPENAI_API_KEY` to enable pgvector semantic indexing; without a key, bounded lexical relevance search remains available. The Compose PostgreSQL image includes pgvector. Context assembly retrieves a small query-matched set of memories, retains recent turns, and summarizes older history after the configured token threshold. OpenAI input accounting uses `tiktoken`; other providers use a conservative UTF-8 byte estimate, including message overhead, tool schemas, tool-call arguments and tool results. This is an estimate, not a provider tokenizer guarantee. The response reserve and summary cap are configurable. Long tool results and oversized latest user messages may be truncated while preserving tool-call IDs; tool calls and fixed prompt/tool schemas are retained intact and fail with 413 if they alone exceed the input budget.

Memory APIs enforce per-user record-count, content-character and serialized metadata-byte limits through `MEMORY_MAX_RECORDS_PER_USER`, `MEMORY_MAX_CONTENT_CHARS` and `MEMORY_MAX_METADATA_BYTES`. Sequential memory creation requests enforce the configured record quota server-side. The count-then-write check is not atomic across application workers, so simultaneous create requests may exceed the quota. Atomic database-backed quota enforcement is a future production-hardening improvement. Memory creation is currently explicit through the memory API; conversations do not automatically extract or save long-term memories.
