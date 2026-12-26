"""Structured API errors.

Every error response has the frozen shape::

    {"error": {"code": "<machine_code>", "message": "<human message>"}}

Services and imaging code raise :class:`ApiError`; the handlers
registered here also normalize FastAPI/Starlette's own errors
(404/405/validation) into the same shape so clients only ever parse
one format. Messages must never contain absolute paths, image data,
or user note content.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger

logger = get_logger(__name__)

# Machine codes for framework-generated HTTP errors.
_HTTP_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "too_many_requests",
    500: "internal_error",
    503: "service_unavailable",
}


class ApiError(Exception):
    """An error that maps directly onto a structured API response."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.status_code = status  # alias for HTTPException-style callers
        self.code = code
        self.message = message

    def to_payload(self) -> dict[str, dict[str, str]]:
        return {"error": {"code": self.code, "message": self.message}}


def error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def register_error_handlers(app: FastAPI) -> None:
    """Install structured handlers for ApiError and framework errors."""

    @app.exception_handler(ApiError)
    async def _api_error_handler(_request: Request, exc: ApiError) -> JSONResponse:
        if exc.status >= 500:
            logger.error("api_error", extra={"event_fields": {"code": exc.code, "status": exc.status}})
        return JSONResponse(status_code=exc.status, content=exc.to_payload())

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # Field locations only; submitted values are never echoed back.
        fields = sorted(
            {".".join(str(part) for part in err.get("loc", ()) if part != "body") for err in exc.errors()}
        )
        detail = f" Invalid fields: {', '.join(f for f in fields if f)}." if any(fields) else ""
        return error_response(422, "validation_error", f"Request validation failed.{detail}")

    @app.exception_handler(StarletteHTTPException)
    async def _http_handler(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_CODES.get(exc.status_code, "http_error")
        message = exc.detail if isinstance(exc.detail, str) and exc.detail else "Request failed."
        return error_response(exc.status_code, code, message)

    @app.exception_handler(Exception)
    async def _unhandled_handler(_request: Request, exc: Exception) -> JSONResponse:
        # Log the type only: exception text may embed paths or user data.
        logger.error(
            "unhandled_error",
            extra={"event_fields": {"error_type": type(exc).__name__}},
        )
        return error_response(500, "internal_error", "An unexpected internal error occurred.")
