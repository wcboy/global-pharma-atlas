"""Auth + per-user LLM profile API shapes."""

from __future__ import annotations

from pydantic import BaseModel, Field


class AuthRegister(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[a-zA-Z0-9_]+$")
    password: str = Field(min_length=8, max_length=128)


class AuthLogin(BaseModel):
    username: str
    password: str


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    username: str


class AuthStatusResponse(BaseModel):
    """Public probe so the UI knows whether login is required."""

    multiuser: bool


class UserMeRead(BaseModel):
    id: str
    username: str
    llm_provider: str
    glm_configured: bool
    mimo_configured: bool


class UserLlmUpdate(BaseModel):
    """Partial update; omit a field to leave it unchanged. Empty string clears."""

    llm_provider: str | None = None
    glm_base_url: str | None = None
    glm_api_key: str | None = None
    mimo_base_url: str | None = None
    mimo_api_key: str | None = None
