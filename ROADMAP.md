# Implementation roadmap

1. **Foundation** — FastAPI, settings, health checks, structured logs, centralized errors, React and Docker setup are implemented.
2. **Persistence and identity** — PostgreSQL migrations, users, memberships, registration, password login, JWT sessions, profiles, RBAC and workspace isolation are implemented. OIDC integration remains future work.
3. **Assistant and memory** — Conversation APIs, configurable provider layer, tool-calling LangGraph assistant, PostgreSQL thread checkpoints, user-scoped LangGraph memory store, context retrieval and summarization are implemented. Semantic pgvector indexing requires backend embedding credentials; lexical retrieval is available without them.
4. **Durable execution** â€” Add run records, transactional outbox, dispatcher and Celery worker. Test duplicate delivery, retries, cancellation and recovery.
5. **Agent management** â€” Version definitions, validate tools and enforce permissions and approvals. Add audit and API/UI management.
6. **Knowledge** — PDF, DOCX and TXT ingestion, staged processing, Qdrant semantic retrieval, metadata filtering, document ownership, source attribution, deletion and re-indexing are implemented. OCR for scanned PDFs remains future work.
7. **Workflows** â€” Validate DAGs, execute versioned definitions and support triggers and approval resumes. Test failure paths and version compatibility.
8. **Operational readiness** â€” Add LangSmith redaction controls, metrics, budgets, load tests, backup/restore drills and hardened deployment manifests.

## Next phase

Implement durable workflow execution with run records, a transactional outbox and Celery workers.
