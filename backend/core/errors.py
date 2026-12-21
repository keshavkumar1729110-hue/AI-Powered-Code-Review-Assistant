"""Uniform API response envelopes, exception hierarchy, and FastAPI handlers."""

from datetime import UTC, datetime
from typing import Any, Generic, TypeVar

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.core.logging import get_logger, request_id_ctx

logger = get_logger(__name__)
T = TypeVar("T")


class MetaEnvelope(BaseModel):
    request_id: str = Field(default_factory=lambda: request_id_ctx.get())
    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    pagination: dict[str, Any] | None = None


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Any | None = None


class ApiResponse(BaseModel, Generic[T]):
    data: T | None = None
    meta: MetaEnvelope = Field(default_factory=MetaEnvelope)
    error: ErrorDetail | None = None


def success_response(data: Any, pagination: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build a uniform JSON envelope matching Blueprint Section 5."""
    return {
        "data": data,
        "meta": {
            "request_id": request_id_ctx.get(),
            "timestamp": datetime.now(UTC).isoformat(),
            "pagination": pagination,
        },
        "error": None,
    }


def error_response(
    code: str,
    message: str,
    status_code: int,
    details: Any | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "data": None,
            "meta": {
                "request_id": request_id_ctx.get(),
                "timestamp": datetime.now(UTC).isoformat(),
                "pagination": None,
            },
            "error": {
                "code": code,
                "message": message,
                "details": details,
            },
        },
    )


class AppError(Exception):
    """Base application error converted to structured JSON responses."""

    status_code: int = 400
    code: str = "app_error"

    def __init__(self, message: str, details: Any | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class BadRequestError(AppError):
    status_code = 400
    code = "bad_request"


class AuthenticationError(AppError):
    status_code = 401
    code = "authentication_failed"


class AuthorizationError(AppError):
    status_code = 403
    code = "forbidden"


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class RateLimitError(AppError):
    status_code = 429
    code = "rate_limit_exceeded"

    def __init__(
        self,
        message: str = "Too many requests. Please try again later.",
        retry_after: int | None = None,
        details: Any | None = None,
    ) -> None:
        super().__init__(message, details=details)
        self.retry_after = retry_after


class ServiceUnavailableError(AppError):
    status_code = 503
    code = "service_unavailable"


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers on the FastAPI application."""

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        resp = error_response(exc.code, exc.message, exc.status_code, exc.details)
        if isinstance(exc, RateLimitError) and exc.retry_after is not None:
            resp.headers["Retry-After"] = str(max(1, exc.retry_after))
        return resp

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return error_response(
            "validation_error",
            "Request validation failed.",
            422,
            exc.errors(),
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(_request: Request, exc: HTTPException) -> JSONResponse:
        return error_response(
            "http_error",
            str(exc.detail),
            exc.status_code,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled application error", extra={"extra_data": {"error": str(exc)}})
        return error_response(
            "internal_server_error",
            "An unexpected internal error occurred.",
            500,
        )
