"""Custom exception hierarchy used by routes and services.

Routes never construct `HTTPException` directly. They raise one of
these typed errors, and a single FastAPI exception handler converts
them into `ErrorResponse` JSON with the matching status code.

LLM-domain exceptions (timeout, provider down, output) live in
`bot050.llm.errors`; this module provides their HTTP status-code
markers plus `register_error_handlers(app)` to attach the FastAPI
exception handlers that translate them into the same `ErrorResponse`
envelope (502/503/504 respectively).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi.responses import JSONResponse

from bot050.api.dependencies import get_request_id
from bot050.api.middleware import HEADER_NAME_STR
from bot050.api.schemas.common import ErrorResponse
from bot050.llm.errors import LLMOutputError, LLMProviderDownError, LLMTimeoutError

if TYPE_CHECKING:
    from fastapi import FastAPI
    from starlette.requests import Request


class BOT050Error(Exception):
    """Base class for application-defined errors carried into HTTP responses.

    Subclasses pin a default `status_code`; `error_code` is the
    machine-readable token the frontend switches on.
    """

    status_code: int = 500

    def __init__(
        self,
        error_code: str,
        message: str,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.details: dict[str, Any] = details or {}


class NotFoundError(BOT050Error):
    status_code = 404


class ConflictError(BOT050Error):
    status_code = 409


class BadRequestError(BOT050Error):
    status_code = 400


class UnauthorizedError(BOT050Error):
    status_code = 401


class NotImplementedStub(BOT050Error):  # noqa: N818 — name pinned by API contract
    status_code = 501


class PayloadTooLargeError(BOT050Error):
    """Upload exceeds the configured max_upload_bytes (Sec-2)."""

    status_code = 413


class InternalError(BOT050Error):
    status_code = 500


class ServiceUnavailableError(BOT050Error):
    """An external dependency required to fulfil the request is missing
    or unhealthy (e.g. LibreOffice for the PDF export pipeline)."""

    status_code = 503


# --- LLM-domain HTTP markers -------------------------------------------------
# These classes pin the status-code/error-code mapping for the LLM family.
# Routes do NOT raise them — they raise the underlying domain exceptions
# from `bot050.llm.errors`. The handlers registered below translate.


class LLMTimeoutHTTPError(Exception):  # noqa: N818 — HTTP status marker
    status_code = 504
    error_code = "LLM_TIMEOUT"


class LLMUpstreamHTTPError(Exception):  # noqa: N818 — HTTP status marker
    status_code = 503
    error_code = "LLM_PROVIDER_DOWN"


class LLMOutputHTTPError(Exception):  # noqa: N818 — HTTP status marker
    status_code = 502
    error_code = "LLM_OUTPUT_ERROR"


def register_error_handlers(app: FastAPI) -> None:
    """Register LLM-domain exception → HTTP envelope mappings.

    Existing handlers in `api/main.py` continue to handle BOT050Error /
    RequestValidationError / Exception families; this adds the LLM
    family on top so routes that propagate `LLMTimeoutError` etc. land
    on 504/503/502 instead of the generic 500 fallback.
    """

    def _envelope(
        request: Request,
        *,
        status_code: int,
        error_code: str,
        message: str,
        details: dict[str, Any],
    ) -> JSONResponse:
        rid = get_request_id(request)
        body = ErrorResponse(
            error_code=error_code,
            message=message,
            details=details,
            request_id=rid,
        )
        return JSONResponse(
            status_code=status_code,
            content=body.model_dump(),
            headers={HEADER_NAME_STR: rid},
        )

    @app.exception_handler(LLMTimeoutError)
    async def _h_timeout(request: Request, exc: LLMTimeoutError) -> JSONResponse:
        return _envelope(
            request,
            status_code=LLMTimeoutHTTPError.status_code,
            error_code=LLMTimeoutHTTPError.error_code,
            message=str(exc),
            details={"seconds": exc.seconds},
        )

    @app.exception_handler(LLMProviderDownError)
    async def _h_down(request: Request, exc: LLMProviderDownError) -> JSONResponse:
        return _envelope(
            request,
            status_code=LLMUpstreamHTTPError.status_code,
            error_code=LLMUpstreamHTTPError.error_code,
            message=str(exc),
            details={},
        )

    @app.exception_handler(LLMOutputError)
    async def _h_output(request: Request, exc: LLMOutputError) -> JSONResponse:
        return _envelope(
            request,
            status_code=LLMOutputHTTPError.status_code,
            error_code=LLMOutputHTTPError.error_code,
            message=str(exc),
            details={"attempts": exc.attempts},
        )
