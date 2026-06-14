"""/api/auth — registration, login, and per-user LLM API profile."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Request, status

from bot050.api.errors import (
    BadRequestError,
    ConflictError,
    NotFoundError,
    UnauthorizedError,
)
from bot050.api.schemas.auth import (
    AuthLogin,
    AuthRegister,
    AuthStatusResponse,
    AuthTokenResponse,
    UserLlmUpdate,
    UserMeRead,
)
from bot050.auth.jwt_tokens import mint_access_token
from bot050.auth.passwords import hash_password, verify_password
from bot050.config import get_settings
from bot050.persistence.ids import new_id
from bot050.persistence.migrations import migrate
from bot050.persistence.repositories.users import UsersRepo

if TYPE_CHECKING:
    import duckdb

router = APIRouter(prefix="/api/auth", tags=["auth"])
_log = logging.getLogger(__name__)


def _registry_conn(request: Request) -> duckdb.DuckDBPyConnection:
    reg = getattr(request.app.state, "registry_conn", None)
    if reg is None:
        raise BadRequestError(
            "AUTH_DISABLED",
            "Multi-user auth is not enabled (set BOT050_JWT_SECRET).",
        )
    return reg


RegistryDep = Annotated["duckdb.DuckDBPyConnection", Depends(_registry_conn)]


@router.get("/status", response_model=AuthStatusResponse)
def auth_status() -> AuthStatusResponse:
    return AuthStatusResponse(multiuser=bool(get_settings().jwt_secret))


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_account(body: AuthRegister, request: Request) -> AuthTokenResponse:
    settings = get_settings()
    if not settings.jwt_secret:
        raise BadRequestError(
            "AUTH_DISABLED",
            "Multi-user auth is not enabled on this server.",
        )
    reg = _registry_conn(request)
    repo = UsersRepo(reg)
    if repo.get_by_username(body.username) is not None:
        raise ConflictError("USERNAME_TAKEN", f"username {body.username!r} is already registered")

    user_id = new_id()
    ph = hash_password(body.password)
    try:
        repo.insert(user_id=user_id, username=body.username, password_hash=ph)
    except Exception as exc:  # pragma: no cover - duckdb unique race
        _log.exception("user insert failed")
        raise ConflictError("USERNAME_TAKEN", "could not create user") from exc

    user_db = Path(settings.user_data_dir) / f"{user_id}.duckdb"
    try:
        migrate(user_db)
    except Exception as exc:
        try:
            reg.execute("DELETE FROM users WHERE id = ?", [user_id])
        except Exception:
            _log.exception("failed to roll back user row after migrate error")
        raise BadRequestError(
            "USER_DB_INIT_FAILED",
            "Could not initialize user database; please retry.",
        ) from exc

    token = mint_access_token(user_id=user_id, secret=settings.jwt_secret)
    return AuthTokenResponse(
        access_token=token,
        user_id=user_id,
        username=body.username,
    )


@router.post("/login", response_model=AuthTokenResponse)
def login(body: AuthLogin, request: Request) -> AuthTokenResponse:
    settings = get_settings()
    if not settings.jwt_secret:
        raise BadRequestError(
            "AUTH_DISABLED",
            "Multi-user auth is not enabled on this server.",
        )
    reg = _registry_conn(request)
    repo = UsersRepo(reg)
    row = repo.get_by_username(body.username)
    if row is None or not verify_password(body.password, row.password_hash):
        raise UnauthorizedError("AUTH_INVALID", "Unknown username or wrong password")
    token = mint_access_token(user_id=row.id, secret=settings.jwt_secret)
    return AuthTokenResponse(
        access_token=token,
        user_id=row.id,
        username=row.username,
    )


@router.get("/me", response_model=UserMeRead)
def read_me(request: Request, reg: RegistryDep) -> UserMeRead:
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise UnauthorizedError("UNAUTHORIZED", "Missing authentication")
    repo = UsersRepo(reg)
    u = repo.get_by_id(uid)
    if u is None:
        raise NotFoundError("USER_NOT_FOUND", "User no longer exists")
    pub = repo.row_to_public(u)
    return UserMeRead(
        id=str(pub["id"]),
        username=str(pub["username"]),
        llm_provider=str(pub["llm_provider"]),
        glm_configured=bool(pub["glm_configured"]),
        mimo_configured=bool(pub["mimo_configured"]),
    )


@router.patch("/me", response_model=UserMeRead)
def update_me(body: UserLlmUpdate, request: Request, reg: RegistryDep) -> UserMeRead:
    uid = getattr(request.state, "user_id", None)
    if not uid:
        raise UnauthorizedError("UNAUTHORIZED", "Missing authentication")
    repo = UsersRepo(reg)
    u = repo.get_by_id(uid)
    if u is None:
        raise NotFoundError("USER_NOT_FOUND", "User no longer exists")

    data = body.model_dump(exclude_unset=True)
    if data:
        repo.update_llm_profile(
            uid,
            llm_provider=data.get("llm_provider"),
            glm_base_url=data.get("glm_base_url"),
            glm_api_key=data.get("glm_api_key"),
            mimo_base_url=data.get("mimo_base_url"),
            mimo_api_key=data.get("mimo_api_key"),
        )
    u2 = repo.get_by_id(uid)
    assert u2 is not None
    pub = repo.row_to_public(u2)
    return UserMeRead(
        id=str(pub["id"]),
        username=str(pub["username"]),
        llm_provider=str(pub["llm_provider"]),
        glm_configured=bool(pub["glm_configured"]),
        mimo_configured=bool(pub["mimo_configured"]),
    )
