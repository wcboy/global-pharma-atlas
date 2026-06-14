"""Read-only tools for the agent — Phase A scope, draft-aware.

Five tools that let the agent introspect a scene without modifying it:
  - query_graph:      one-shot summary (entity/relation counts + actor mix)
  - find_entities:    label substring search → list of {id, label, type}
  - inspect_entity:   full detail of one entity (incl. its relations)
  - inspect_relation: full detail of one relation (incl. src/dst entities)
  - list_issues:      all issues in the scene, ordered by severity

These intentionally return small, model-friendly payloads (label
strings rather than UUID-only refs) so the model can chain calls
without re-resolving IDs. They DON'T return embeddings or
`source_refs` — those are noise for the agent.

**Draft visibility (Phase B)**: each tool merges committed rows with
this-session's drafts via `merge_session_view`, so the agent always sees
its own in-flight changes. Without this, a turn that adds an entity
would not see that entity on the next turn and could re-add it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field

from bot050.agents.tools._session_view import merge_session_view
from bot050.agents.tools.registry import (
    ToolContext,
    ToolDefinition,
    ToolReturn,
    tool_registry,
)
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.groups import GroupsRepo
from bot050.persistence.repositories.issues import IssuesRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.repositories.solutions import SolutionsRepo

if TYPE_CHECKING:
    from bot050.persistence.models import Relation


# -------- scene visibility for the global entity pool --------


def _visible_entity_ids(ctx: ToolContext) -> frozenset[str]:
    """IDs of entities the agent should see in the active scene.

    The `entities` table is project-global (see migration 0004 — entities
    are shared across scenes so alignment can reuse cross-scene labels).
    Without a filter, every read tool would expose 全 project's entities
    even in a fresh empty scene — what one user reported as "新场景看到 45
    个无关实体".

    An entity is visible in this scene iff ANY of:
      1. It is a draft owned by this session.
      2. It is the src or dst of a committed/draft relation in this scene.
      3. It is a member of a committed/draft group in this scene.
      4. It is anchored by a committed/draft issue in this scene.

    Caveat: an `add_entity` followed by `commit_drafts` with NO
    relation/group/issue tying the entity to the scene will become invisible
    on the next session — there is no entity↔scene link table yet. The
    runner's system prompt instructs the agent to always wire newly-added
    entities into a relation, but isolated entities created via the public
    write API can disappear. Tracked as future work: dedicated
    entity_scene_links table.
    """
    rels_repo = RelationsRepo(ctx.conn)
    grps_repo = GroupsRepo(ctx.conn)
    issues_repo = IssuesRepo(ctx.conn)
    entities_repo = EntitiesRepo(ctx.conn)

    visible: set[str] = set()

    # 1. Drafts owned by this session — including pure-add drafts that
    # have no relation yet (the agent must still see them mid-turn).
    for d in entities_repo.list_drafts(ctx.session_id):
        visible.add(d.id)
        # commit-replace drafts shadow a committed row; expose both IDs
        # so a follow-up tool call referencing the original ID still
        # resolves.
        if d.draft_replaces_id:
            visible.add(d.draft_replaces_id)

    # 2. Relation endpoints (committed + this-session drafts).
    for r in merge_session_view(
        rels_repo.list_by_scene(ctx.scene_id),
        rels_repo.list_drafts(ctx.session_id),
    ):
        visible.add(r.src_id)
        visible.add(r.dst_id)

    # 3. Group members.
    for g in merge_session_view(
        grps_repo.list_by_scene(ctx.scene_id),
        grps_repo.list_drafts(ctx.session_id),
    ):
        for m in g.member_node_ids:
            visible.add(m)

    # 4. Issue anchors.
    for i in merge_session_view(
        issues_repo.list_by_scene(ctx.scene_id),
        issues_repo.list_drafts(ctx.session_id),
    ):
        for eid in i.anchored_entity_ids:
            visible.add(eid)

    return frozenset(visible)


# -------- query_graph --------


class _QueryGraphInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # No fields — the tool always queries the active scene from
    # ToolContext. Keeping the schema explicit (vs omitting it) makes
    # Anthropic's tool-call validation happy.


async def _query_graph(ctx: ToolContext, _: _QueryGraphInput) -> ToolReturn:
    entities_repo = EntitiesRepo(ctx.conn)
    relations_repo = RelationsRepo(ctx.conn)
    visible_ids = _visible_entity_ids(ctx)
    entities = merge_session_view(
        entities_repo.list_alive(),
        entities_repo.list_drafts(ctx.session_id),
    )
    entities = [e for e in entities if e.id in visible_ids]
    relations = merge_session_view(
        relations_repo.list_by_scene(ctx.scene_id),
        relations_repo.list_drafts(ctx.session_id),
    )
    actor_mix: dict[str, int] = {}
    node_kind_mix: dict[str, int] = {}
    for e in entities:
        actor_mix[e.actor_type] = actor_mix.get(e.actor_type, 0) + 1
        node_kind_mix[e.node_kind.value] = node_kind_mix.get(e.node_kind.value, 0) + 1
    edge_mix: dict[str, int] = {}
    for r in relations:
        edge_mix[r.interaction_type.value] = edge_mix.get(r.interaction_type.value, 0) + 1
    result = {
        "scene_id": ctx.scene_id,
        "entity_count": len(entities),
        "relation_count": len(relations),
        "node_kind_distribution": node_kind_mix,
        "actor_type_distribution": actor_mix,
        "interaction_type_distribution": edge_mix,
        "entity_labels": [e.label for e in entities],
    }
    return result, []


# -------- find_entities --------


class _FindEntitiesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pattern: str = Field(
        description=(
            "Case-insensitive substring to match against entity labels and "
            "aliases. Empty string matches all."
        )
    )
    limit: int = Field(default=20, ge=1, le=100)


async def _find_entities(ctx: ToolContext, inp: _FindEntitiesInput) -> ToolReturn:
    repo = EntitiesRepo(ctx.conn)
    needle = inp.pattern.lower()
    results: list[dict[str, Any]] = []
    visible_ids = _visible_entity_ids(ctx)
    visible = merge_session_view(repo.list_alive(), repo.list_drafts(ctx.session_id))
    for e in visible:
        if e.id not in visible_ids:
            continue
        haystack = (e.label + " " + " ".join(e.aliases)).lower()
        if needle and needle not in haystack:
            continue
        results.append(
            {
                "id": e.id,
                "label": e.label,
                "node_kind": e.node_kind.value,
                "actor_type": e.actor_type,
                "description_short": e.description_short,
                "aliases": e.aliases,
                "policy_tool": e.attributes.get("policy_tool") is True,
                "is_draft": e.draft_session_id is not None,
            }
        )
        if len(results) >= inp.limit:
            break
    return {"matches": results, "truncated": len(results) >= inp.limit}, []


# -------- inspect_entity --------


class _InspectEntityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity_id: str = Field(description="ID of the entity to inspect.")


async def _inspect_entity(ctx: ToolContext, inp: _InspectEntityInput) -> ToolReturn:
    repo = EntitiesRepo(ctx.conn)
    rel_repo = RelationsRepo(ctx.conn)
    visible_ids = _visible_entity_ids(ctx)
    visible_entities = merge_session_view(repo.list_alive(), repo.list_drafts(ctx.session_id))
    e = next((x for x in visible_entities if x.id == inp.entity_id), None)
    if e is None or e.id not in visible_ids:
        return {"error": f"entity {inp.entity_id!r} not found in current scene"}, []

    # Find relations where this entity participates (either side) in
    # the active scene. Cross-reference src/dst labels for legibility.
    scene_relations = merge_session_view(
        rel_repo.list_by_scene(ctx.scene_id),
        rel_repo.list_drafts(ctx.session_id),
    )
    label_lookup = {x.id: x.label for x in visible_entities}
    incident: list[dict[str, Any]] = []
    for r in scene_relations:
        if r.src_id != e.id and r.dst_id != e.id:
            continue
        other_id = r.dst_id if r.src_id == e.id else r.src_id
        incident.append(
            {
                "id": r.id,
                "label": r.label,
                "interaction_type": r.interaction_type.value,
                "direction": r.direction.value,
                "this_side": "src" if r.src_id == e.id else "dst",
                "other_id": other_id,
                "other_label": label_lookup.get(other_id, "(unknown)"),
                "is_draft": r.draft_session_id is not None,
            }
        )
    return {
        "id": e.id,
        "label": e.label,
        "node_kind": e.node_kind.value,
        "actor_type": e.actor_type,
        "secondary_actor_types": e.secondary_actor_types,
        "description_short": e.description_short,
        "aliases": e.aliases,
        "attributes": e.attributes,
        "tags": e.tags,
        "is_draft": e.draft_session_id is not None,
        "incident_relations": incident,
    }, []


# -------- inspect_relation --------


class _InspectRelationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    relation_id: str = Field(description="ID of the relation to inspect.")


async def _inspect_relation(ctx: ToolContext, inp: _InspectRelationInput) -> ToolReturn:
    rel_repo = RelationsRepo(ctx.conn)
    ent_repo = EntitiesRepo(ctx.conn)
    scene_relations = merge_session_view(
        rel_repo.list_by_scene(ctx.scene_id),
        rel_repo.list_drafts(ctx.session_id),
    )
    target: Relation | None = next((r for r in scene_relations if r.id == inp.relation_id), None)
    if target is None:
        return {"error": f"relation {inp.relation_id!r} not found in current session view"}, []

    visible_entities = merge_session_view(
        ent_repo.list_alive(), ent_repo.list_drafts(ctx.session_id)
    )
    label_lookup = {x.id: x.label for x in visible_entities}

    return {
        "id": target.id,
        "label": target.label,
        "interaction_type": target.interaction_type.value,
        "direction": target.direction.value,
        "src_id": target.src_id,
        "src_label": label_lookup.get(target.src_id, "(unknown)"),
        "dst_id": target.dst_id,
        "dst_label": label_lookup.get(target.dst_id, "(unknown)"),
        "description_short": target.description_short,
        "attributes": target.attributes,
        "tags": target.tags,
        "is_draft": target.draft_session_id is not None,
    }, []


# -------- list_issues --------


class _ListIssuesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    severity_min: str | None = Field(
        default=None,
        description=(
            "Only return issues at this severity or higher. "
            "One of: critical, high, medium, low. Defaults to all."
        ),
    )


_SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}


async def _list_issues(ctx: ToolContext, inp: _ListIssuesInput) -> ToolReturn:
    issues_repo = IssuesRepo(ctx.conn)
    issues = merge_session_view(
        issues_repo.list_by_scene(ctx.scene_id),
        issues_repo.list_drafts(ctx.session_id),
    )
    threshold = _SEVERITY_RANK.get(inp.severity_min or "low", 3)
    filtered = [i for i in issues if _SEVERITY_RANK.get(i.severity.value, 3) <= threshold]
    return {
        "scene_id": ctx.scene_id,
        "total": len(filtered),
        "issues": [
            {
                "id": i.id,
                "label": i.label,
                "severity": i.severity.value,
                "status": i.status.value,
                "description": i.description,
                "anchored_entity_ids": i.anchored_entity_ids,
                "anchored_relation_ids": i.anchored_relation_ids,
                "source_doc_ids": i.source_doc_ids,
                "resolution_notes": i.resolution_notes,
                "attributes": i.attributes,
                "citations_count": len(i.citations),
                "is_draft": i.draft_session_id is not None,
            }
            for i in filtered
        ],
    }, []


# -------- list_relations --------


class _ListRelationsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    interaction_type: str | None = Field(
        default=None,
        description=(
            "Filter to one interaction_type "
            "(money_flow / information_flow / service_flow / policy_flow / "
            "contractual / other). Default: all types."
        ),
    )


async def _list_relations(ctx: ToolContext, inp: _ListRelationsInput) -> ToolReturn:
    rel_repo = RelationsRepo(ctx.conn)
    ent_repo = EntitiesRepo(ctx.conn)
    relations = merge_session_view(
        rel_repo.list_by_scene(ctx.scene_id),
        rel_repo.list_drafts(ctx.session_id),
    )
    if inp.interaction_type:
        relations = [r for r in relations if r.interaction_type.value == inp.interaction_type]
    label_lookup = {
        e.id: e.label
        for e in merge_session_view(ent_repo.list_alive(), ent_repo.list_drafts(ctx.session_id))
    }
    return {
        "scene_id": ctx.scene_id,
        "total": len(relations),
        "relations": [
            {
                "id": r.id,
                "label": r.label,
                "interaction_type": r.interaction_type.value,
                "direction": r.direction.value,
                "src_id": r.src_id,
                "src_label": label_lookup.get(r.src_id, "(unknown)"),
                "dst_id": r.dst_id,
                "dst_label": label_lookup.get(r.dst_id, "(unknown)"),
                "description_short": r.description_short,
                "is_draft": r.draft_session_id is not None,
            }
            for r in relations
        ],
    }, []


# -------- list_groups --------


class _ListGroupsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    semantic_type: str | None = Field(
        default=None,
        description=(
            "Filter to one semantic_type "
            "(process / institutional / geographic / informal). Default: all."
        ),
    )


async def _list_groups(ctx: ToolContext, inp: _ListGroupsInput) -> ToolReturn:
    grp_repo = GroupsRepo(ctx.conn)
    ent_repo = EntitiesRepo(ctx.conn)
    groups = merge_session_view(
        grp_repo.list_by_scene(ctx.scene_id),
        grp_repo.list_drafts(ctx.session_id),
    )
    if inp.semantic_type:
        groups = [g for g in groups if g.semantic_type.value == inp.semantic_type]
    label_lookup = {
        e.id: e.label
        for e in merge_session_view(ent_repo.list_alive(), ent_repo.list_drafts(ctx.session_id))
    }
    return {
        "scene_id": ctx.scene_id,
        "total": len(groups),
        "groups": [
            {
                "id": g.id,
                "label": g.label,
                "semantic_type": g.semantic_type.value,
                "description": g.description,
                "member_node_ids": list(g.member_node_ids),
                "member_labels": [label_lookup.get(m, "(unknown)") for m in g.member_node_ids],
                "is_draft": g.draft_session_id is not None,
            }
            for g in groups
        ],
    }, []


# -------- inspect_group --------


class _InspectGroupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    group_id: str = Field(description="ID of the group to inspect.")


async def _inspect_group(ctx: ToolContext, inp: _InspectGroupInput) -> ToolReturn:
    grp_repo = GroupsRepo(ctx.conn)
    ent_repo = EntitiesRepo(ctx.conn)
    rel_repo = RelationsRepo(ctx.conn)
    visible_groups = merge_session_view(
        grp_repo.list_by_scene(ctx.scene_id), grp_repo.list_drafts(ctx.session_id)
    )
    g = next((x for x in visible_groups if x.id == inp.group_id), None)
    if g is None:
        return {"error": f"group {inp.group_id!r} not found in current session view"}, []

    visible_entities = merge_session_view(
        ent_repo.list_alive(), ent_repo.list_drafts(ctx.session_id)
    )
    label_lookup = {e.id: e.label for e in visible_entities}
    member_ids = set(g.member_node_ids)

    # Internal relations: edges where BOTH endpoints are members.
    scene_relations = merge_session_view(
        rel_repo.list_by_scene(ctx.scene_id), rel_repo.list_drafts(ctx.session_id)
    )
    internal = [
        {
            "id": r.id,
            "label": r.label,
            "interaction_type": r.interaction_type.value,
            "src_id": r.src_id,
            "src_label": label_lookup.get(r.src_id, "(unknown)"),
            "dst_id": r.dst_id,
            "dst_label": label_lookup.get(r.dst_id, "(unknown)"),
        }
        for r in scene_relations
        if r.src_id in member_ids and r.dst_id in member_ids
    ]

    return {
        "id": g.id,
        "label": g.label,
        "semantic_type": g.semantic_type.value,
        "description": g.description,
        "member_node_ids": list(g.member_node_ids),
        "member_labels": [label_lookup.get(m, "(unknown)") for m in g.member_node_ids],
        "internal_relations": internal,
        "is_draft": g.draft_session_id is not None,
    }, []


# -------- get_graph_snapshot --------


class _GetGraphSnapshotInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # No fields — always operates on the active scene.


async def _get_graph_snapshot(ctx: ToolContext, _: _GetGraphSnapshotInput) -> ToolReturn:
    """One-call full inventory: counts + every entity / relation / group /
    issue / solution (without source_refs/embeddings/etc). Use as a global
    health check before deciding which writes to attempt — saves chaining
    several list_* tools."""
    ent_repo = EntitiesRepo(ctx.conn)
    rel_repo = RelationsRepo(ctx.conn)
    grp_repo = GroupsRepo(ctx.conn)
    iss_repo = IssuesRepo(ctx.conn)
    sol_repo = SolutionsRepo(ctx.conn)

    visible_ids = _visible_entity_ids(ctx)
    entities = merge_session_view(ent_repo.list_alive(), ent_repo.list_drafts(ctx.session_id))
    entities = [e for e in entities if e.id in visible_ids]
    relations = merge_session_view(
        rel_repo.list_by_scene(ctx.scene_id), rel_repo.list_drafts(ctx.session_id)
    )
    groups = merge_session_view(
        grp_repo.list_by_scene(ctx.scene_id), grp_repo.list_drafts(ctx.session_id)
    )
    issues = merge_session_view(
        iss_repo.list_by_scene(ctx.scene_id), iss_repo.list_drafts(ctx.session_id)
    )
    # Solutions: scope drafts to issues we're surfacing here (a session is
    # scene-bound at the AgentSession level, but draft solutions could
    # in principle reference an issue from a different scene if the agent
    # passed a stale id — keep the snapshot tight by filtering).
    issue_ids_in_scope = {i.id for i in issues}
    solutions = merge_session_view(
        sol_repo.list_alive_by_scene(ctx.scene_id),
        [s for s in sol_repo.list_drafts(ctx.session_id) if s.issue_id in issue_ids_in_scope],
    )
    label_lookup = {e.id: e.label for e in entities}
    return {
        "scene_id": ctx.scene_id,
        "counts": {
            "entities": len(entities),
            "relations": len(relations),
            "groups": len(groups),
            "issues": len(issues),
            "solutions": len(solutions),
        },
        "entities": [
            {
                "id": e.id,
                "label": e.label,
                "node_kind": e.node_kind.value,
                "actor_type": e.actor_type,
                "description_short": e.description_short,
                "attributes": {
                    key: value
                    for key, value in e.attributes.items()
                    if key in {"policy_tool", "policy_tools"}
                },
                "is_draft": e.draft_session_id is not None,
            }
            for e in entities
        ],
        "relations": [
            {
                "id": r.id,
                "label": r.label,
                "interaction_type": r.interaction_type.value,
                "direction": r.direction.value,
                "src_id": r.src_id,
                "src_label": label_lookup.get(r.src_id, "(unknown)"),
                "dst_id": r.dst_id,
                "dst_label": label_lookup.get(r.dst_id, "(unknown)"),
                "is_draft": r.draft_session_id is not None,
            }
            for r in relations
        ],
        "groups": [
            {
                "id": g.id,
                "label": g.label,
                "semantic_type": g.semantic_type.value,
                "member_node_ids": list(g.member_node_ids),
                "is_draft": g.draft_session_id is not None,
            }
            for g in groups
        ],
        "issues": [
            {
                "id": i.id,
                "label": i.label,
                "severity": i.severity.value,
                "status": i.status.value,
                "anchored_entity_ids": list(i.anchored_entity_ids),
                "anchored_relation_ids": list(i.anchored_relation_ids),
                "resolution_notes": i.resolution_notes,
                "source_doc_ids": list(i.source_doc_ids),
                "attributes": i.attributes,
                "citations_count": len(i.citations),
                "is_draft": i.draft_session_id is not None,
            }
            for i in issues
        ],
        "solutions": [
            {
                "id": s.id,
                "issue_id": s.issue_id,
                "label": s.label,
                "status": s.status,
                "source_doc_ids": list(s.source_doc_ids),
                "citations_count": len(s.citations),
                "is_draft": s.draft_session_id is not None,
            }
            for s in solutions
        ],
    }, []


# -------- registration --------


REGISTERED_READ_TOOLS: list[ToolDefinition] = [
    ToolDefinition(
        name="query_graph",
        description=(
            "Get a one-shot overview of the current scene's graph: counts, "
            "actor-type distribution, interaction-type distribution, and "
            "the full entity-label list. Use this first when you need to "
            "understand what's already in the scene before answering or "
            "deciding which deeper inspection tools to call."
        ),
        input_schema=_QueryGraphInput,
        handler=_query_graph,
    ),
    ToolDefinition(
        name="find_entities",
        description=(
            "Search entities by case-insensitive substring against label "
            "and aliases. Returns up to `limit` matches with id, label, "
            "actor_type, and short description. Empty pattern returns all "
            "(up to limit). Use this to resolve a name the user mentioned "
            "to an entity_id before calling inspect_entity."
        ),
        input_schema=_FindEntitiesInput,
        handler=_find_entities,
    ),
    ToolDefinition(
        name="inspect_entity",
        description=(
            "Get full detail on one entity by id, including all relations "
            "incident to it within the active scene (with neighbor labels). "
            "Use after find_entities to drill into a specific actor."
        ),
        input_schema=_InspectEntityInput,
        handler=_inspect_entity,
    ),
    ToolDefinition(
        name="inspect_relation",
        description=(
            "Get full detail on one relation by id, including resolved "
            "src/dst labels. Use to understand a specific interaction "
            "after seeing it in inspect_entity output."
        ),
        input_schema=_InspectRelationInput,
        handler=_inspect_relation,
    ),
    ToolDefinition(
        name="list_issues",
        description=(
            "List all issues (policy-implementation problems) in the "
            "active scene, optionally filtered by minimum severity. Each "
            "issue includes severity, status, description, and the "
            "entity/relation labels it's anchored to."
        ),
        input_schema=_ListIssuesInput,
        handler=_list_issues,
    ),
    ToolDefinition(
        name="list_relations",
        description=(
            "List every relation in the active scene with src/dst labels "
            "resolved. Optionally filter by interaction_type. Use this "
            "when you need to see the full edge inventory before deciding "
            "what to add/update/delete — query_graph only returns counts."
        ),
        input_schema=_ListRelationsInput,
        handler=_list_relations,
    ),
    ToolDefinition(
        name="list_groups",
        description=(
            "List every group in the active scene with member labels "
            "resolved. Optionally filter by semantic_type. Use this to "
            "review group memberships before adding/modifying."
        ),
        input_schema=_ListGroupsInput,
        handler=_list_groups,
    ),
    ToolDefinition(
        name="inspect_group",
        description=(
            "Get full detail on one group: members, internal relations "
            "(edges where both endpoints are members), and metadata. "
            "Use after list_groups to drill into a specific cluster."
        ),
        input_schema=_InspectGroupInput,
        handler=_inspect_group,
    ),
    ToolDefinition(
        name="get_graph_snapshot",
        description=(
            "One-call full inventory of the active scene: counts + every "
            "entity, relation, group, and issue (all with labels resolved, "
            "without noisy fields like source_refs/embeddings). Use this "
            "as a global health-check before a multi-step edit, instead "
            "of chaining list_relations + list_groups + list_issues."
        ),
        input_schema=_GetGraphSnapshotInput,
        handler=_get_graph_snapshot,
    ),
]


def register_read_tools() -> None:
    """Idempotent — safe to call multiple times across test sessions."""
    for td in REGISTERED_READ_TOOLS:
        if td.name in tool_registry.names():
            continue
        tool_registry.register(td)


# Register on import so a plain `from bot050.agents.tools import ...`
# is sufficient. Test code that needs deterministic state can call
# tool_registry.clear() and re-register.
register_read_tools()
