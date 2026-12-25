import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from nexus.api.auth import router as auth_router
from nexus.api.health import router as health_router
from nexus.api.users import router as users_router
from nexus.api.v1 import router as v1_router
from nexus.api.workspaces import router as workspace_router
from nexus.platform.config import Settings, get_settings
from nexus.platform.database import Database
from nexus.platform.errors import register_error_handlers
from nexus.platform.logging import configure_logging

logger = logging.getLogger("nexus.http")


def create_app(settings: Settings | None = None, database: Database | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    db = database if database is not None else Database(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info("Application started")
        try:
            yield
        finally:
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
