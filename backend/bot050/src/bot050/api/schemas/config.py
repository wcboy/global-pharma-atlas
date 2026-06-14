"""ConfigRead — vocabularies and active LLM provider, for app bootstrap."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class ActorTypeOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type_key: str
    display_name: str
    default_color: str | None = None
    default_shape: str = "rect"
    is_builtin: bool = True


class ConfigRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actor_types: list[ActorTypeOption]
    edge_types: list[str]
    group_semantic_types: list[str]
    trigger_modes: list[str]
    directions: list[str]
    llm_provider: str
