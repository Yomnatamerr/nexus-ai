import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

logger = logging.getLogger("nexus.errors")


class AuthenticationError(Exception):
    """Authentication could not be completed."""


class AuthorizationError(Exception):
    """The authenticated user lacks permission."""


class ConflictError(Exception):
    """A resource conflicts with an existing resource."""


class NotFoundError(Exception):
    """A requested resource does not exist."""


class MemoryQuotaExceeded(Exception):
    """The authenticated user's memory quota has been reached."""


class MemoryPayloadLimitExceeded(Exception):
    """A memory's content or metadata exceeds configured limits."""


class ContextWindowExceeded(Exception):
    """Fixed prompt/tool overhead cannot fit the configured model input budget."""


class InvalidDocumentError(Exception):
    """The uploaded document cannot be accepted or extracted."""


class DocumentIndexUnavailable(Exception):
    """Document search is not configured or its vector index is unavailable."""


def error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AuthenticationError)
    async def authentication_error(request: Request, exc: AuthenticationError) -> JSONResponse:
        response = error_response(401, "unauthorized", "Invalid authentication credentials")
        response.headers["WWW-Authenticate"] = "Bearer"
        return response

    @app.exception_handler(AuthorizationError)
    async def authorization_error(request: Request, exc: AuthorizationError) -> JSONResponse:
        return error_response(403, "forbidden", "Permission denied")

    @app.exception_handler(ConflictError)
    async def conflict_error(request: Request, exc: ConflictError) -> JSONResponse:
        return error_response(409, "conflict", "Resource already exists")

    @app.exception_handler(NotFoundError)
    async def not_found(request: Request, exc: NotFoundError) -> JSONResponse:
        return error_response(404, "not_found", "Resource not found")

    @app.exception_handler(MemoryQuotaExceeded)
    async def memory_quota_error(request: Request, exc: MemoryQuotaExceeded) -> JSONResponse:
        return error_response(409, "memory_quota_exceeded", "Memory limit reached")

    @app.exception_handler(MemoryPayloadLimitExceeded)
    async def memory_payload_error(
        request: Request, exc: MemoryPayloadLimitExceeded
    ) -> JSONResponse:
        return error_response(413, "memory_payload_too_large", "Memory exceeds configured limits")

    @app.exception_handler(ContextWindowExceeded)
    async def context_window_error(request: Request, exc: ContextWindowExceeded) -> JSONResponse:
        return error_response(413, "context_window_exceeded", "Request exceeds available context")

    @app.exception_handler(InvalidDocumentError)
    async def invalid_document_error(request: Request, exc: InvalidDocumentError) -> JSONResponse:
        return error_response(422, "invalid_document", str(exc))

    @app.exception_handler(DocumentIndexUnavailable)
    async def document_index_error(request: Request, exc: DocumentIndexUnavailable) -> JSONResponse:
        return error_response(503, "document_index_unavailable", "Document search is unavailable")

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        messages = {
            404: ("not_found", "Resource not found"),
            405: ("method_not_allowed", "Method not allowed"),
            503: ("unavailable", "Service unavailable"),
        }
        code, message = messages.get(exc.status_code, ("http_error", "Request failed"))
        return error_response(exc.status_code, code, message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error_response(422, "validation_error", "Invalid request")

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled request error", extra={"error_type": type(exc).__name__})
        return error_response(500, "internal_error", "Internal server error")
