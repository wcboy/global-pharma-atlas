"""Merge deployment-level LLM settings with per-user overrides from the registry."""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot050.config import Settings, get_settings

if TYPE_CHECKING:
    from starlette.requests import Request


def merge_llm_settings(request: Request | None) -> Settings:
    """Return effective Settings for LLM calls (env + optional user profile)."""
    base = get_settings()
    if request is None:
        return base
    uid = getattr(request.state, "user_id", None)
    reg = getattr(request.app.state, "registry_conn", None)
    if not uid or reg is None:
        return base
    from bot050.persistence.repositories.users import UsersRepo

    u = UsersRepo(reg).get_by_id(uid)
    if u is None:
        return base
    kwargs: dict[str, str] = {}
    if u.glm_api_key:
        kwargs["llm_api_key"] = u.glm_api_key
    if u.glm_base_url:
        kwargs["llm_base_url"] = u.glm_base_url
    if u.mimo_api_key:
        kwargs["mimo_api_key"] = u.mimo_api_key
    if u.mimo_base_url:
        kwargs["mimo_base_url"] = u.mimo_base_url
    if u.llm_provider:
        kwargs["llm_provider"] = u.llm_provider.lower()
    if not kwargs:
        return base
    return base.model_copy(update=kwargs)
