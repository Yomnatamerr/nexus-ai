# Technical decisions

## 001 â€” Modular monolith
Keep business capabilities in one deployable codebase. Separate API and worker processes for latency and scaling. Split services only when ownership or measured load warrants it.

## 002 â€” Storage ownership
PostgreSQL owns durable records and transactions. Redis brokers Celery tasks and holds disposable cache entries. Qdrant is a derived search index. Use an outbox to bridge database commits and task publication.

## 003 â€” Orchestration boundary
Use LangGraph StateGraph and supported checkpointers behind an orchestration interface. Use LangChain integrations for provider adapters where useful. Follow the official [Graph API](https://docs.langchain.com/oss/python/langgraph/use-graph-api) and [persistence](https://docs.langchain.com/oss/python/langgraph/persistence) documentation. Pin graph and definition versions for durable runs.

## 004 â€” Contracts and configuration
Use Pydantic v2 for boundary validation and pydantic-settings for environment configuration. Use FastAPI dependencies at the HTTP boundary and constructor injection in services. Map domain errors to stable HTTP codes and sanitized responses.

## 005 â€” Conventions
Use Python type hints, snake_case modules and functions, PascalCase classes, and Ruff formatting/linting. Use strict TypeScript, functional React components and feature folders. Keep tests alongside clear unit/integration boundaries. Use UTC and explicit IDs in API contracts. Review migrations and dependency updates in Git.

## 006 â€” Dependency management
Use Python 3.12 and Node 22.12+ as initial runtime targets. Constrain stable major versions in manifests and generate lockfiles during foundation setup. Resolve and test the complete dependency set before deployment. Pin container versions or digests in deployment environments. No provider credentials belong in source control.

## 007 â€” Local infrastructure
Compose starts PostgreSQL and Qdrant, runs migrations and starts the API. Redis and the Celery worker are deferred until durable asynchronous execution is needed. Bind published ports to loopback. Supply local credentials through .env copied from .env.example. The API runs locally with Uvicorn or in a container; worker deployment is deferred.

## 008 — Password authentication

Use Argon2id for password storage and PyJWT with a fixed HS256 algorithm, issuer and audience. Use short lived access tokens and rotating refresh tokens. Persist refresh token identifier digests and session revocation state in PostgreSQL so logout, password changes and refresh-token replay invalidate the session.

## 009 — Tenant authorization

Resolve identity from the bearer token and require an active database session on every protected request. Workspace reads and writes include membership predicates in repository queries. Services enforce role rules and repositories repeat authorization checks before mutations. Do not add tenant data endpoints until their service and repository paths preserve that scoping.

## 010 — Memory and context

Use LangGraph `PostgresSaver` for thread state and `PostgresStore` for cross-thread memory. A relational conversation row binds an authenticated user to a separate conversation ID and private graph thread ID. Store namespaces start with that user ID and then separate preference, semantic and episodic memory. Query retrieval is bounded and relevance filtered. OpenAI embedding configuration enables pgvector; without credentials the store uses a bounded lexical fallback. Persist summaries in thread checkpoints and remove older message entries after summarization.

## 011 — Document retrieval

PostgreSQL owns user-to-document relationships, source bytes, metadata and processing state. Qdrant stores only derived chunks and vectors; every search includes an authenticated-user payload filter. Keep re-indexing possible from the persisted source. Use synchronous staged ingestion at this scale, with committed status and sanitized errors; move ingestion to a durable Celery workflow if measured upload latency or throughput requires it. Return source IDs and file/page attribution with grounded assistant responses, and explicitly label claims not supported by retrieved documents.
