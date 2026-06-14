"""FastAPI app factory.

Lifespan order:
  1. Run pending migrations (forward-only, idempotent — see M1).
  2. Open a shared DuckDB connection and stash it on `app.state.db`.
  3. yield (app serves requests).
  4. On shutdown, close the connection.

A single connection per process is correct for DuckDB's local single-
file model. Tests can either override the `get_conn` dependency or
inspect `app.state.db` directly.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from bot050.api._auth import ApiAuthMiddleware
from bot050.api.dependencies import get_request_id
from bot050.api.errors import BOT050Error, InternalError, register_error_handlers
from bot050.api.middleware import HEADER_NAME_STR, RequestIDMiddleware
from bot050.api.routes import actor_types as actor_types_routes
from bot050.api.routes import agent as agent_routes
from bot050.api.routes import attachments as attachments_routes
from bot050.api.routes import auth as auth_routes
from bot050.api.routes import config as config_routes
from bot050.api.routes import documents as documents_routes
from bot050.api.routes import entities as entities_routes
from bot050.api.routes import evidence_facts as evidence_facts_routes
from bot050.api.routes import groups as groups_routes
from bot050.api.routes import health as health_routes
from bot050.api.routes import ingestion as ingestion_routes
from bot050.api.routes import issue_exports as issue_exports_routes
from bot050.api.routes import issues as issues_routes
from bot050.api.routes import narratives as narratives_routes
from bot050.api.routes import relations as relations_routes
from bot050.api.routes import revisions as revisions_routes
from bot050.api.routes import scene_memory as scene_memory_routes
from bot050.api.routes import scenes as scenes_routes
from bot050.api.schemas.common import ErrorResponse
from bot050.api.user_db import close_all_user_connections
from bot050.config import get_settings
from bot050.persistence.db import connect, ensure_parent_dir
from bot050.persistence.migrations import migrate
from bot050.persistence.registry_migrate import migrate_registry

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from starlette.requests import Request

VERSION = "0.0.1"

_log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    from pathlib import Path

    settings = get_settings()
    if settings.jwt_secret:
        reg_path = Path(settings.registry_db_path)
        ensure_parent_dir(reg_path)
        migrate_registry(reg_path)
        app.state.registry_conn = connect(str(reg_path))
        Path(settings.user_data_dir).mkdir(parents=True, exist_ok=True)
    else:
        app.state.registry_conn = None

    migrate(settings.db_path)
    conn = connect(settings.db_path)
    app.state.db = conn
    try:
        yield
    finally:
        close_all_user_connections(app)
        reg = getattr(app.state, "registry_conn", None)
        if reg is not None:
            reg.close()
        current = getattr(app.state, "db", conn)
        current.close()


_DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    "http://localhost:5174",
    "http://127.0.0.1:5174",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)


def _resolve_cors_origins(raw: str | None) -> list[str]:
    if raw is None:
        return list(_DEFAULT_CORS_ORIGINS)
    # Comma-separated list, whitespace-tolerant; empty entries dropped.
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def create_app() -> FastAPI:
    settings = get_settings()
    openapi_kwargs: dict[str, str | None] = (
        {}
        if settings.enable_openapi
        else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    )
    app = FastAPI(
        title="BOT050",
        version=VERSION,
        lifespan=lifespan,
        **openapi_kwargs,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_resolve_cors_origins(settings.cors_origins),
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )
    # ApiAuthMiddleware sits BELOW CORSMiddleware so OPTIONS preflight
    # is short-circuited by CORS before the gate sees it. RequestIDMiddleware
    # sits below so it stamps the request id even on auth-rejected
    # responses (the gate writes its own 401 with a fresh id when the
    # request hasn't reached the middleware yet).
    app.add_middleware(
        ApiAuthMiddleware,
        jwt_secret=settings.jwt_secret,
        expected_token=settings.api_token,
    )
    app.add_middleware(RequestIDMiddleware)
    _register_error_handlers(app)
    register_error_handlers(app)
    app.include_router(health_routes.router)
    app.include_router(auth_routes.router)
    app.include_router(config_routes.router)
    app.include_router(scenes_routes.router)
    app.include_router(entities_routes.router)
    app.include_router(relations_routes.router)
    app.include_router(groups_routes.router)
    app.include_router(narratives_routes.router)
    app.include_router(documents_routes.router)
    app.include_router(evidence_facts_routes.router)
    app.include_router(actor_types_routes.router)
    app.include_router(ingestion_routes.router)
    # Order matters: /api/issues/export is a static path that would be
    # shadowed by /api/issues/{issue_id} if the issues router were
    # registered first.
    app.include_router(issue_exports_routes.router)
    app.include_router(issues_routes.router)
    app.include_router(agent_routes.router)
    app.include_router(attachments_routes.router)
    app.include_router(scene_memory_routes.router)
    app.include_router(revisions_routes.router)
    app.include_router(revisions_routes.commits_router)

    return app


def _register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(BOT050Error)
    async def _bot050_handler(request: Request, exc: BOT050Error) -> JSONResponse:
        rid = get_request_id(request)
        body = ErrorResponse(
            error_code=exc.error_code,
            message=exc.message,
            details=exc.details,
            request_id=rid,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=body.model_dump(),
            headers={HEADER_NAME_STR: rid},
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        rid = get_request_id(request)
        # Pydantic v2 puts the raw `ValueError` instance under `ctx.error`
        # for value-error validators. That is not JSON-serializable, so
        # drop the `ctx` key per error dict — the user-facing fields
        # (`type`, `loc`, `msg`, `input`) remain.
        sanitized = [{k: v for k, v in err.items() if k != "ctx"} for err in exc.errors()]
        body = ErrorResponse(
            error_code="VALIDATION_ERROR",
            message="request validation failed",
            details={"errors": sanitized},
            request_id=rid,
        )
        return JSONResponse(
            status_code=422,
            content=body.model_dump(),
            headers={HEADER_NAME_STR: rid},
        )

    @app.exception_handler(Exception)
    async def _fallback_handler(request: Request, exc: Exception) -> JSONResponse:
        _log.exception("unhandled exception", exc_info=exc)
        e = InternalError("INTERNAL_SERVER_ERROR", "internal server error")
        rid = get_request_id(request)
        body = ErrorResponse(
            error_code=e.error_code,
            message=e.message,
            details={},
            request_id=rid,
        )
        # Stamp X-Request-ID directly on the response: the Exception
        # handler is invoked by Starlette's ServerErrorMiddleware, which
        # sits OUTSIDE RequestIDMiddleware in the stack, so the response
        # bypasses our middleware's header-injection step.
        return JSONResponse(
            status_code=500,
            content=body.model_dump(),
            headers={HEADER_NAME_STR: rid},
        )


app = create_app()
