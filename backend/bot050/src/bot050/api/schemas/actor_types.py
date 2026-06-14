"""ActorType DTOs."""

from __future__ import annotations

from datetime import datetime  # noqa: TC003 — pydantic needs runtime access
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ActorTypeCreate(BaseModel):
    """Create a custom actor type. The full `type_key` is `custom:<suffix>`."""

    model_config = ConfigDict(extra="forbid")

    type_key_suffix: str
    display_name: str
    default_color: str | None = None
    default_shape: str = "rect"
    attributes: dict[str, Any] = Field(default_factory=dict)
    extra: dict[str, Any] = Field(default_factory=dict)

    @field_validator("type_key_suffix", mode="before")
    @classmethod
    def _validate_suffix(cls, v: object) -> str:
        if not isinstance(v, str):
            raise TypeError("type_key_suffix must be a string")
        s = v.strip()
        if not s:
            raise ValueError("type_key_suffix must not be empty")
        if ":" in s:
            raise ValueError("type_key_suffix must not contain ':'")
        return s


class ActorTypeRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type_key: str
    display_name: str
    default_color: str | None = None
    default_shape: str = "rect"
    is_builtin: bool
    attributes: dict[str, Any]
    extra: dict[str, Any]
    created_at: datetime
