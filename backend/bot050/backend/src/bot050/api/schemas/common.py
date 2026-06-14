"""Common API DTOs — error envelope and shared primitives."""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

T = TypeVar("T")


class ErrorResponse(BaseModel):
    """Uniform error body returned for every non-2xx response.

    Frontend code is expected to switch on `error_code`; `message` is for
    end-user display; `details` is a free-form bag for context (e.g.
    field paths from validation errors). `request_id` mirrors the
    `X-Request-ID` response header for log correlation.
    """

    model_config = ConfigDict(extra="forbid")

    error_code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    request_id: str


class IDParam(BaseModel):
    """Wrapper for path-id validation (strip whitespace, reject empty)."""

    model_config = ConfigDict(extra="forbid")

    id: str

    @field_validator("id", mode="before")
    @classmethod
    def _strip(cls, v: str) -> str:
        if not isinstance(v, str):
            raise TypeError("id must be a string")
        s = v.strip()
        if not s:
            raise ValueError("id must not be empty")
        return s


class ListResponse(BaseModel, Generic[T]):
    """Standard list-shape response. `total` defaults to `len(items)` so
    paging-aware endpoints can override without forcing all callers to."""

    model_config = ConfigDict(extra="forbid")

    items: list[T]
    total: int | None = None

    @model_validator(mode="after")
    def _default_total(self) -> ListResponse[T]:
        if self.total is None:
            object.__setattr__(self, "total", len(self.items))
        return self
