"""Scene-memory tools for the agent — Phase C Slice C.5.

Two write tools that let the agent capture user-stated rules in the
middle of a conversation. Reads are NOT exposed as a tool: scene rules
are eagerly injected into the system prompt every turn, so the agent
already sees them without needing a tool round-trip.

  * ``remember_rule(text, kind?)`` — append a rule/glossary/fact to
    the current scene. Triggers when the user says "记住...", "以后...",
    "默认...", or when the agent itself decides a sticky preference is
    worth persisting.
  * ``forget_rule(memory_id)`` — soft-delete a scene rule by id. The
    agent sees the id list inside the system prompt, so it can target
    specific entries.

The tools only mutate ``scope='scene'`` rows for the active scene.
Global rules are managed out-of-band (seed at provisioning time and
forked into new scenes at scene-creation time).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from bot050.agents.tools.registry import (
    ToolContext,
    ToolDefinition,
    ToolReturn,
    tool_registry,
)
from bot050.persistence.ids import new_id
from bot050.persistence.models import SceneMemory
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound
from bot050.persistence.repositories.scene_memory import SceneMemoryRepo


class _RememberRuleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(
        min_length=1,
        max_length=2000,
        description=(
            "The rule text to persist verbatim. Write in Chinese, second-"
            "person imperative when possible (e.g. '把具体公司名归到大颗粒度角色')."
        ),
    )
    kind: Literal["rule", "glossary", "fact"] = Field(
        default="rule",
        description=(
            "rule = behavioural directive. glossary = domain term clarification. "
            "fact = sticky fact learned from the user."
        ),
    )


async def _remember_rule(ctx: ToolContext, inp: _RememberRuleInput) -> ToolReturn:
    ts = datetime.now(tz=UTC)
    mem = SceneMemory(
        id=new_id(),
        scope="scene",
        scene_id=ctx.scene_id,
        kind=inp.kind,
        text=inp.text,
        created_at=ts,
        updated_at=ts,
    )
    SceneMemoryRepo(ctx.conn).insert(mem)
    return {
        "id": mem.id,
        "kind": mem.kind,
        "text": mem.text,
        "created_at": mem.created_at.isoformat(),
    }, []


class _ForgetRuleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    memory_id: str = Field(description="ID of the scene-rule to forget.")


async def _forget_rule(ctx: ToolContext, inp: _ForgetRuleInput) -> ToolReturn:
    repo = SceneMemoryRepo(ctx.conn)
    try:
        mem = repo.get(inp.memory_id)
    except RepoNotFound:
        return {"error": f"memory {inp.memory_id!r} not found"}, []
    if mem.scope != "scene" or mem.scene_id != ctx.scene_id:
        return {"error": (f"memory {inp.memory_id!r} is not a rule of the active scene")}, []
    if mem.deleted_at is not None:
        return {"id": mem.id, "already_deleted": True}, []
    repo.soft_delete(inp.memory_id)
    return {"id": mem.id, "forgotten": True}, []


REGISTERED_MEMORY_TOOLS: list[ToolDefinition] = [
    ToolDefinition(
        name="remember_rule",
        description=(
            "Persist a directive/glossary/fact for the active scene. The "
            "rule will be injected into your system prompt on every "
            "subsequent turn so future-you behaves accordingly. Use this "
            "when the user says '记住...', '以后...', '默认...', or when "
            "they correct an extraction granularity / naming convention "
            "and you want to lock the new behavior in."
        ),
        input_schema=_RememberRuleInput,
        handler=_remember_rule,
    ),
    ToolDefinition(
        name="forget_rule",
        description=(
            "Remove a scene-rule by id when the user asks you to drop it "
            "('忘掉那条规则' / '不用再这样了'). Only scope='scene' rules "
            "of the current scene can be forgotten via this tool."
        ),
        input_schema=_ForgetRuleInput,
        handler=_forget_rule,
    ),
]


def register_memory_tools() -> None:
    for td in REGISTERED_MEMORY_TOOLS:
        if td.name in tool_registry.names():
            continue
        tool_registry.register(td)


register_memory_tools()
