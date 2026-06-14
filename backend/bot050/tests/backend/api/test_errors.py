"""Tests for the ErrorResponse schema and the BOT050Error hierarchy."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import FastAPI

from bot050.api.errors import (
    BOT050Error,
    ConflictError,
    LLMOutputHTTPError,
    LLMTimeoutHTTPError,
    LLMUpstreamHTTPError,
    NotFoundError,
    NotImplementedStub,
    register_error_handlers,
)
from bot050.api.schemas.common import ErrorResponse
from bot050.llm.errors import LLMOutputError, LLMProviderDownError, LLMTimeoutError

if TYPE_CHECKING:
    from collections.abc import Callable


def test_error_response_serializes_required_fields() -> None:
    e = ErrorResponse(
        error_code="ENTITY_NOT_FOUND",
        message="entity 'x' not found",
        request_id="req_abc",
    )
    payload = e.model_dump()
    assert payload["error_code"] == "ENTITY_NOT_FOUND"
    assert payload["message"] == "entity 'x' not found"
    assert payload["request_id"] == "req_abc"
    assert payload["details"] == {}


def test_error_response_carries_details() -> None:
    e = ErrorResponse(
        error_code="VALIDATION_ERROR",
        message="bad payload",
        details={"field": "label"},
        request_id="req_xyz",
    )
    assert e.model_dump()["details"] == {"field": "label"}


def test_bot050_error_carries_status_and_code() -> None:
    err = NotFoundError("ENTITY_NOT_FOUND", "entity 'x' not found")
    assert err.error_code == "ENTITY_NOT_FOUND"
    assert err.status_code == 404
    assert err.message == "entity 'x' not found"
    assert err.details == {}


def test_conflict_error_status_409() -> None:
    err = ConflictError("ACTOR_TYPE_IN_USE", "in use", details={"refs": 3})
    assert err.status_code == 409
    assert err.details == {"refs": 3}


def test_not_implemented_stub_status_501() -> None:
    err = NotImplementedStub("NOT_IMPLEMENTED_M3", "deferred to M3")
    assert err.status_code == 501


def test_bot050_error_is_base_class() -> None:
    assert issubclass(NotFoundError, BOT050Error)
    assert issubclass(ConflictError, BOT050Error)
    assert issubclass(NotImplementedStub, BOT050Error)


# --- LLM-domain HTTP envelope mappings ---------------------------------------


def _toy_app(exc_to_raise: Exception) -> FastAPI:
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/boom")
    def boom() -> None:
        raise exc_to_raise

    return app


def test_llm_timeout_returns_504(client_factory: Callable[[FastAPI], Any]) -> None:
    app = _toy_app(LLMTimeoutError("slow", seconds=60))
    client = client_factory(app)
    r = client.get("/boom")
    assert r.status_code == 504
    body = r.json()
    assert body["error_code"] == "LLM_TIMEOUT"
    assert body["details"]["seconds"] == 60


def test_llm_provider_down_returns_503(client_factory: Callable[[FastAPI], Any]) -> None:
    app = _toy_app(LLMProviderDownError("gateway 502"))
    client = client_factory(app)
    r = client.get("/boom")
    assert r.status_code == 503
    assert r.json()["error_code"] == "LLM_PROVIDER_DOWN"


def test_llm_output_returns_502(client_factory: Callable[[FastAPI], Any]) -> None:
    app = _toy_app(LLMOutputError("bad", attempts=3, last_raw="..."))
    client = client_factory(app)
    r = client.get("/boom")
    assert r.status_code == 502
    body = r.json()
    assert body["error_code"] == "LLM_OUTPUT_ERROR"
    assert body["details"]["attempts"] == 3


def test_llm_http_error_classes_have_status_codes() -> None:
    assert LLMTimeoutHTTPError.status_code == 504
    assert LLMUpstreamHTTPError.status_code == 503
    assert LLMOutputHTTPError.status_code == 502
