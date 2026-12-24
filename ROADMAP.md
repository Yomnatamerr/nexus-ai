# Implementation roadmap

1. **Foundation** â€” Add FastAPI app factory, typed settings, health endpoints, structured errors/logging and pytest smoke tests. Add React/Vite entry point and CI checks. Establish dependency locks.
2. **Persistence and identity** â€” Add OIDC validation and workspace authorization tests. The initial identity schema and migrations are in place.
3. **Assistant** â€” Implement conversation APIs and provider interface. Add a bounded LangGraph assistant, streaming and fake-provider tests.
4. **Durable execution** â€” Add run records, transactional outbox, dispatcher and Celery worker. Test duplicate delivery, retries, cancellation and recovery.
5. **Agent management** â€” Version definitions, validate tools and enforce permissions and approvals. Add audit and API/UI management.
6. **Knowledge** â€” Add ingestion, chunking, Qdrant retrieval and tenant filtering. Test deletion and reindexing.
7. **Workflows** â€” Validate DAGs, execute versioned definitions and support triggers and approval resumes. Test failure paths and version compatibility.
8. **Operational readiness** â€” Add LangSmith redaction controls, metrics, budgets, load tests, backup/restore drills and hardened deployment manifests.

## Next phase

Implement authentication and workspace authorization after approval.
