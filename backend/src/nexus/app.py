import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from qdrant_client import QdrantClient

from nexus.api.auth import router as auth_router
from nexus.api.conversations import router as conversations_router
from nexus.api.documents import router as documents_router
from nexus.api.health import router as health_router
from nexus.api.memory import router as memory_router
from nexus.api.users import router as users_router
from nexus.api.v1 import router as v1_router
from nexus.api.workspaces import router as workspace_router
from nexus.orchestration.persistence import postgres_graph_resources
from nexus.platform.config import Settings, get_settings
from nexus.platform.database import Database
from nexus.platform.errors import DocumentIndexUnavailable, register_error_handlers
from nexus.platform.logging import configure_logging
from nexus.services.document_index import (
    DocumentRetriever,
    QdrantVectorIndex,
    build_embedding_provider,
)

logger = logging.getLogger("nexus.http")


def create_app(settings: Settings | None = None, database: Database | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    db = database if database is not None else Database(settings)
    qdrant_client = None
    vector_index = None
    document_embeddings = None
    document_retriever = None
    if settings.environment != "test":
        qdrant_client = QdrantClient(
            url=settings.qdrant_url,
            check_compatibility=False,
            api_key=(
                settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None
            ),
        )
        vector_index = QdrantVectorIndex(
            qdrant_client, settings.qdrant_collection, settings.document_embedding_dimensions
        )
        try:
            document_embeddings = build_embedding_provider(settings)
            document_retriever = DocumentRetriever(document_embeddings, vector_index)
        except DocumentIndexUnavailable:
            logger.info("Document embeddings are not configured")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info("Application started")
        try:
            if settings.environment == "test":
                app.state.graph_checkpointer = InMemorySaver()
                app.state.memory_store = InMemoryStore()
                app.state.semantic_memory_enabled = False
                yield
            elif not db.is_ready():
                logger.warning("PostgreSQL graph persistence is unavailable")
                yield
            else:
                with postgres_graph_resources(settings) as (checkpointer, store, semantic_enabled):
                    app.state.graph_checkpointer = checkpointer
                    app.state.memory_store = store
                    app.state.semantic_memory_enabled = semantic_enabled
                    yield
        finally:
            if qdrant_client is not None:
                qdrant_client.close()
            db.close()
            logger.info("Application stopped")

    docs_enabled = settings.environment != "production"
    app = FastAPI(
        title="NEXUS AI",
        version="0.1.0",
        description="NEXUS AI platform API",
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    app.state.database = db
    app.state.settings = settings
    app.state.graph_checkpointer = None
    app.state.memory_store = None
    app.state.semantic_memory_enabled = False
    app.state.qdrant_client = qdrant_client
    app.state.document_vector_index = vector_index
    app.state.document_embeddings = document_embeddings
    app.state.document_retriever = document_retriever
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(v1_router)
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(users_router, prefix="/api/v1")
    app.include_router(workspace_router, prefix="/api/v1")
    app.include_router(memory_router, prefix="/api/v1")
    app.include_router(documents_router, prefix="/api/v1")
    app.include_router(conversations_router, prefix="/api/v1")

    @app.middleware("http")
    async def log_request(request: Request, call_next):
        request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "Request completed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
            },
        )
        return response

    return app
