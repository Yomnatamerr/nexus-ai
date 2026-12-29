# NEXUS AI architecture

## Deployment
The current foundation runs a FastAPI process, a React SPA, PostgreSQL and Qdrant. Compose starts PostgreSQL and Qdrant for local development. A Celery worker and Redis remain future infrastructure for durable background execution. API and worker will share domain code and configuration. Compose is for local development; production requires managed secrets, TLS, backups and deployment-specific hardening.

## Modules
- **Identity** owns principals, workspace membership and authorization.
- **Assistant** owns conversations, messages and user-facing requests.
- **Agents** owns versioned agent definitions, tool permissions and execution records.
- **Workflows** owns versioned DAG definitions, validation, triggers and run lifecycle.
- **Knowledge** owns user-scoped document ingestion, extraction, chunk metadata, vector indexing and retrieval.
- **Orchestration** translates approved definitions into LangGraph graphs and manages model and tool adapters. Domain modules never import LangGraph.
- **Platform** supplies configuration, database sessions, logging, errors and infrastructure adapters.

Dependencies point from API and task entry points to application services, then domain types and ports. Infrastructure implements ports. Compose dependencies at entry points. Keep transactions in application services.

## Communication
The API exposes /health/live and /health/ready separately from the /api/v1 router. Readiness checks PostgreSQL. The browser currently displays readiness through the Vite proxy. Business endpoints will use versioned JSON under /api/v1. Use SSE for assistant progress when implemented, with reconnect cursors and authorization on every stream. Short operations run in the API. Long operations persist a run and outbox event in one PostgreSQL transaction. An outbox dispatcher publishes run IDs to Celery via Redis. Workers claim runs idempotently, update status and persist results. Redis is ephemeral transport/cache, never the system of record. Poll run status as a fallback.

## Data
The SQLAlchemy base, session factory and Alembic migrations are implemented. Identity owns users, workspaces, memberships and revocable authentication sessions. Workspace access checks run in both the service and repository. Every future tenant-owned repository must include the authenticated user or authorized workspace in its query and mutations. PostgreSQL is authoritative for business data. Use UUID primary keys, UTC timestamps, foreign keys and workspace_id on tenant-owned records. Proposed tables:
- users, workspaces, memberships (unique workspace/user)
- auth_sessions (revocable sessions with refresh-token identifier digests)
- conversations, messages (ordered per conversation)
- agents, agent_versions (immutable version number per agent)
- workflows, workflow_versions (immutable validated graph definition)
- runs, run_steps (definition version, status, attempt, timestamps, error code)
- documents, document_chunks (source hash, embedding model/version, vector ID)
- approvals, audit_events, outbox_events

Index workspace and creation time for lists, foreign keys for joins, and pending outbox events for dispatch. Use Alembic migrations. Qdrant stores derived vectors with workspace and document IDs in payloads; enforce workspace filters server-side and recheck access in PostgreSQL. Rebuild vectors from source documents. Store source content in PostgreSQL initially with size limits; move large files to object storage when needed. Avoid storing secrets in definitions.

## AI execution
Use current LangGraph StateGraph APIs with typed state and explicit nodes and edges. Resolve model providers through an injected interface and allowlisted configuration. Validate tool arguments and authorize each invocation outside model control. Bound steps, time, tokens and retries. Persist graph checkpoints in a dedicated PostgreSQL schema using the supported checkpointer when resumability is introduced. Scope thread IDs to authorized runs. Treat checkpoints as sensitive data. Human approvals gate side effects and resume only after authorization. Record model usage and version identifiers. LangSmith tracing is opt-in with redaction and retention controls.

The initial internal provider layer lives under `nexus.ai`: a LangChain chat adapter implements the provider contract; model selection and server-only credentials come from Settings; prompts are registered by name and version; and Pydantic schemas define structured output. Adapters normalize safe errors and token usage. Transient failures get bounded retries. Cost estimates are returned only when both configured token rates are present. Business services depend on the provider contract rather than provider SDKs.

`nexus.orchestration` owns compiled LangGraph graphs, typed state, reusable nodes and routing. The conversational assistant carries native LangChain message types through the provider adapter. Server-built tools are bound through that adapter, routed by `AIMessage.tool_calls`, executed by ToolNode, and returned as `ToolMessage` values to the assistant for another model turn. Only server-registered tools can execute; each tool enforces its own authorization and no user-supplied code is evaluated. A normal assistant reply routes directly to `END`. Each user-owned conversation has a distinct database conversation ID and private LangGraph `thread_id`. Production lifespan wiring supplies PostgreSQL `PostgresSaver` and `PostgresStore`; in-memory persistence is for tests only. Store namespaces begin with the authenticated user ID and separate preference, semantic and episodic memories. Query-based retrieval is bounded and filters low relevance results. OpenAI embeddings enable pgvector semantic indexing; a lexical fallback supports installations without embedding credentials. Context assembly retains recent messages and stores a conversation summary in the thread checkpoint when the configured size threshold is exceeded. Streaming uses LangGraph v2 update events.

Document knowledge lives under `nexus.services` and `nexus.api.documents`. PostgreSQL stores document ownership, source bytes, metadata and ingestion status; Qdrant stores derived vectors and chunk payloads. Ingestion commits explicit extraction, chunking, embedding and indexing stages so failures remain visible and re-indexing can rebuild the collection from source bytes. Every vector search includes the authenticated user ID and optional document and metadata filters. The assistant receives bounded retrieved excerpts and must cite sources as `[S#]`, distinguish document evidence from outside knowledge, and treat retrieved text as untrusted input.

## Security and reliability
Local registration and login use Argon2id password hashes and signed HS256 JWT access and refresh tokens. Refresh tokens rotate once and their current token identifier is stored as a digest in PostgreSQL. Revoking a database session invalidates its access tokens. Production requires an explicitly configured signing key. Authenticate via an OIDC provider when federated identity is introduced, and enforce workspace membership at every boundary. Use least-privilege service identities, encrypted transport, secret management, restrictive CORS and rate limits. Treat retrieved content and model output as untrusted. Restrict network egress and tool capabilities, require approval for consequential actions, and audit access and changes. Use structured logs with correlation IDs and avoid logging secrets or raw prompts. Retry transient failures with bounded backoff; use idempotency keys for side effects. Monitor queue lag, failed runs, latency and spend. Test tenant isolation, duplicate delivery, timeouts and recovery.

## Risks
Prompt injection can redirect tools, so enforce capabilities independently. At-least-once delivery can duplicate work, so use durable claims and idempotent effects. Checkpoint and definition changes can break resumes, so pin versions per run. Vector drift requires reconciliation and reindexing. Provider outages and costs require limits and explicit failure states. Validate tracing privacy before enabling external export.

