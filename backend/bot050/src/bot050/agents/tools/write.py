"""Write tools — Phase B. Agent-authored mutations land in a per-session
draft sandbox; user commits or discards via the chat panel.

Tool inventory:
  Entities:  add_entity, update_entity, delete_entity (cascades to relations)
  Relations: add_relation, update_relation, delete_relation
  Groups:    add_group, update_group, delete_group
  Issues:    add_issue, resolve_issue
  Solutions: add_solution, update_solution, delete_solution
  Facts:     add_fact

Each handler returns ``(json_result, sse_events)``. SSE events carry the
full row payload so the canvas can apply changes locally without a
follow-up GET (Q3=b in AGENT_HANDOFF.md).

Copy-on-write rules (Q1=b):

* Pure add → INSERT a draft row with draft_session_id set.
* Update on a committed row → INSERT a replacement draft with
  draft_replaces_id pointing at the original. Original is untouched.
* Update on this session's existing draft for the same original → UPDATE
  the draft in place (one draft per (table, original) per session).
* Delete on a committed row → INSERT a tombstone draft
  (draft_pending_delete=TRUE). For entities this also tombstones every
  relation touching them.
* Delete on this session's pure-add draft → DELETE the draft row directly
  (it never existed publicly, no tombstone needed).
* If a row's draft_session_id belongs to ANOTHER session → error. We
  never mutate another agent's in-flight work.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from bot050.agents.tools._session_view import merge_session_view
from bot050.agents.tools.registry import (
    ToolContext,
    ToolDefinition,
    ToolReturn,
    tool_registry,
)
from bot050.persistence.ids import new_id
from bot050.persistence.models import (
    Citation,
    Entity,
    EvidenceFact,
    Group,
    Issue,
    Relation,
    Solution,
)
from bot050.persistence.repositories.base import NotFoundError as RepoNotFoundError
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.evidence_facts import EvidenceFactsRepo
from bot050.persistence.repositories.groups import GroupsRepo
from bot050.persistence.repositories.issues import IssuesRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.repositories.solutions import SolutionsRepo
from bot050.persistence.types import (
    CreatedVia,
    Direction,
    EdgeType,
    GroupSemanticType,
    IssueStatus,
    NodeKind,
    Severity,
)
from bot050.services.evidence_fact_dedupe import fact_fingerprint_from_fields

_AgentVia = CreatedVia.LLM_AGENT


def _now() -> datetime:
    return datetime.now(tz=UTC)


# JSON-Schema-friendly Literal types (Q6 — surface enum values to the LLM).
# NodeKind refactor: `instrument` and `platform` are no longer offered as
# actor_type values to the agent — those go on the kind axis via the
# add_artifact / update_artifact tools.
_ActorTypeLit = Literal[
    "government",
    "payer",
    "provider",
    "supplier",
    "patient",
    "intermediary",
    "association",
    "charity",
    "media",
    "other",
]
_ArtifactKindLit = Literal["instrument", "platform"]
_EdgeTypeLit = Literal[
    "money_flow", "information_flow", "service_flow", "policy_flow", "contractual", "other"
]
_GroupSemanticLit = Literal["process", "institutional", "geographic", "informal"]
_DirectionLit = Literal["directed", "undirected"]
_SeverityLit = Literal["critical", "high", "medium", "low"]
_IssueStatusLit = Literal["open", "in_progress", "resolved"]
_FactTypeLit = Literal[
    "metric_observation",
    "mechanism_evidence",
    "case_example",
    "source_note",
]
_FactConfidenceLit = Literal["direct", "inferred", "conflicting"]


# -----------------------------------------------------------------------------
# Shared helpers
# -----------------------------------------------------------------------------


def _entity_payload(e: Entity) -> dict[str, Any]:
    return {
        "id": e.id,
        "label": e.label,
        "node_kind": e.node_kind.value,
        "actor_type": e.actor_type,
        "secondary_actor_types": list(e.secondary_actor_types),
        "description_short": e.description_short,
        "aliases": list(e.aliases),
        "attributes": e.attributes,
        "tags": list(e.tags),
        "sub_entity_ids": list(e.sub_entity_ids),
        "citations": [c.model_dump() for c in e.citations],
        "draft_session_id": e.draft_session_id,
        "draft_replaces_id": e.draft_replaces_id,
        "draft_pending_delete": e.draft_pending_delete,
    }


def _clean_secondary_actor_types(primary: str, secondaries: list[str]) -> list[str]:
    """Slice N — drop primary duplicates and dedupe while preserving
    order. Vocabulary check is left to the API layer at commit time;
    invalid values would surface as commit errors."""
    seen: set[str] = {primary}
    cleaned: list[str] = []
    for s in secondaries:
        if s in seen:
            continue
        seen.add(s)
        cleaned.append(s)
    return cleaned


def _relation_payload(r: Relation, label_lookup: dict[str, str]) -> dict[str, Any]:
    return {
        "id": r.id,
        "label": r.label,
        "interaction_type": r.interaction_type.value,
        "direction": r.direction.value,
        "src_id": r.src_id,
        "src_label": label_lookup.get(r.src_id, "(unknown)"),
        "dst_id": r.dst_id,
        "dst_label": label_lookup.get(r.dst_id, "(unknown)"),
        "scene_ids": list(r.scene_ids),
        "description_short": r.description_short,
        "attributes": r.attributes,
        "tags": list(r.tags),
        "citations": [c.model_dump() for c in r.citations],
        "draft_session_id": r.draft_session_id,
        "draft_replaces_id": r.draft_replaces_id,
        "draft_pending_delete": r.draft_pending_delete,
    }


def _group_payload(g: Group) -> dict[str, Any]:
    return {
        "id": g.id,
        "label": g.label,
        "semantic_type": g.semantic_type.value,
        "member_node_ids": list(g.member_node_ids),
        "scene_ids": list(g.scene_ids),
        "description": g.description,
        "draft_session_id": g.draft_session_id,
        "draft_replaces_id": g.draft_replaces_id,
        "draft_pending_delete": g.draft_pending_delete,
    }


def _issue_payload(i: Issue) -> dict[str, Any]:
    return {
        "id": i.id,
        "label": i.label,
        "severity": i.severity.value,
        "status": i.status.value,
        "description": i.description,
        "anchored_entity_ids": list(i.anchored_entity_ids),
        "anchored_relation_ids": list(i.anchored_relation_ids),
        "source_doc_ids": list(i.source_doc_ids),
        "resolution_notes": i.resolution_notes,
        "scene_id": i.scene_id,
        "attributes": i.attributes,
        "tags": list(i.tags),
        "citations": [c.model_dump() for c in i.citations],
        "draft_session_id": i.draft_session_id,
        "draft_replaces_id": i.draft_replaces_id,
        "draft_pending_delete": i.draft_pending_delete,
    }


def _solution_payload(s: Solution) -> dict[str, Any]:
    return {
        "id": s.id,
        "issue_id": s.issue_id,
        "label": s.label,
        "description": s.description,
        "status": s.status,
        "source_doc_ids": list(s.source_doc_ids),
        "citations": [c.model_dump() for c in s.citations],
        "draft_session_id": s.draft_session_id,
        "draft_replaces_id": s.draft_replaces_id,
        "draft_pending_delete": s.draft_pending_delete,
    }


def _fact_payload(f: EvidenceFact) -> dict[str, Any]:
    return {
        "id": f.id,
        "scene_id": f.scene_id,
        "fact_type": f.fact_type,
        "subject_label": f.subject_label,
        "predicate": f.predicate,
        "object_text": f.object_text,
        "metric_key": f.metric_key,
        "value": f.value,
        "value_text": f.value_text,
        "unit": f.unit,
        "time_period": f.time_period,
        "geography": f.geography,
        "material_type": f.material_type,
        "confidence": f.confidence,
        "description": f.description,
        "source_doc_ids": list(f.source_doc_ids),
        "linked_entity_ids": list(f.linked_entity_ids),
        "linked_relation_ids": list(f.linked_relation_ids),
        "linked_issue_ids": list(f.linked_issue_ids),
        "linked_solution_ids": list(f.linked_solution_ids),
        "attributes": f.attributes,
        "tags": list(f.tags),
        "citations": [c.model_dump() for c in f.citations],
        "draft_session_id": f.draft_session_id,
        "draft_replaces_id": f.draft_replaces_id,
        "draft_pending_delete": f.draft_pending_delete,
    }


def _existing_session_draft_for(drafts: list[Any], session_id: str, original_id: str) -> Any | None:
    """Return this session's existing draft pointing at original_id, if any.

    Used to enforce the one-draft-per-(table, original) invariant — a
    second update on the same row updates the existing draft rather than
    making a new replacement.
    """
    for d in drafts:
        if d.draft_session_id == session_id and d.draft_replaces_id == original_id:
            return d
    return None


def _validate_kind_consistency(
    parent_node_kind: NodeKind,
    parent_actor_type: str,
    children: list[Entity],
) -> str | None:
    """Slice L.2 (extended by NodeKind refactor) — the canvas inherits
    children's relations onto the collapsed parent and renders the stack
    with the parent's color/shape. A mismatched child therefore visually
    disappears into the wrong category. We force the agent to address it
    explicitly: either change one side's classification with intent, or
    drop the parent/child link.

    Containment must match on `node_kind` first; when the kind is
    `actor`, additionally on `actor_type`. Cross-kind containment (a
    hospital actor containing a policy instrument) is always rejected.
    Use a relation, not a parent/child link, for those cases.

    Returns an error string when any child violates the invariant,
    otherwise None.
    """
    kind_bad = [c for c in children if c.node_kind != parent_node_kind]
    if kind_bad:
        summary = ", ".join(f"{c.id} ({c.label!r}: {c.node_kind.value})" for c in kind_bad)
        return (
            f"parent/child node_kind mismatch — parent is "
            f"{parent_node_kind.value!r} but these children differ: {summary}. "
            "Sub-entity nesting requires the same kind on both sides "
            "(actors under actors, instruments under instruments, etc.) "
            "so the canvas's category hierarchy stays coherent. For "
            "cross-kind links (e.g. an actor uses an instrument) create "
            "a relation instead of a parent/child link."
        )
    if parent_node_kind != NodeKind.ACTOR:
        return None
    actor_bad = [c for c in children if c.actor_type != parent_actor_type]
    if not actor_bad:
        return None
    summary = ", ".join(f"{c.id} ({c.label!r}: {c.actor_type})" for c in actor_bad)
    return (
        f"parent/child actor_type mismatch — parent is {parent_actor_type!r} "
        f"but these children differ: {summary}. Sub-entities must share "
        "the parent's actor_type so the canvas's category color/shape "
        "stays consistent. Either re-classify one side first, or drop "
        "the link."
    )


def _resolve_entity_ref(ctx: ToolContext, ref: str) -> tuple[Entity | None, str | None]:
    """Look up an entity by id or by label/alias in the merged session view.

    Returns (entity, error_message). On ambiguity (multiple label matches),
    returns (None, error). On miss, returns (None, error).
    """
    repo = EntitiesRepo(ctx.conn)
    drafts = repo.list_drafts(ctx.session_id)
    visible = merge_session_view(repo.list_alive(), drafts)

    def stable_entity(entity: Entity) -> Entity:
        if entity.draft_replaces_id is None:
            return entity
        return entity.model_copy(update={"id": entity.draft_replaces_id})

    replacement_by_original = {
        d.draft_replaces_id: d
        for d in drafts
        if d.draft_replaces_id is not None and not d.draft_pending_delete
    }

    # Try id first
    replacement = replacement_by_original.get(ref)
    if replacement is not None:
        return stable_entity(replacement), None
    by_id = next((e for e in visible if e.id == ref), None)
    if by_id is not None:
        return stable_entity(by_id), None
    if len(ref) >= 16:
        prefix_matches = [e for e in visible if e.id.startswith(ref[:16])]
        if len(prefix_matches) == 1:
            return stable_entity(prefix_matches[0]), None
    # Then label / alias
    needle = ref.strip().lower()
    matches = [
        e
        for e in visible
        if e.label.lower() == needle or any(a.lower() == needle for a in e.aliases)
    ]
    if len(matches) == 1:
        return stable_entity(matches[0]), None
    if len(matches) > 1:
        return None, (
            f"ambiguous reference {ref!r}: matches "
            f"{[e.id for e in matches]} — pass an entity_id instead"
        )
    return None, f"no entity matches {ref!r} (label/alias miss)"


# -----------------------------------------------------------------------------
# Entity tools
# -----------------------------------------------------------------------------


_CITATIONS_DESC = (
    "Cite-1: when the write is driven by an attachment, attach one or "
    "more {doc_id, snippet, offset_start?, offset_end?, note?} entries "
    "anchoring the assertion back to source text. Required whenever you "
    "extract this row from an attachment; omit (or pass None) when the "
    "row comes from user dictation or pure reasoning. Keep snippets "
    "under ~500 chars."
)


class _AddEntityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(description="Display name of the new entity.")
    actor_type: _ActorTypeLit = Field(
        description=(
            "Controlled-vocab actor classification. Required so downstream "
            "color/shape rendering matches existing entities."
        )
    )
    description_short: str | None = Field(
        default=None,
        description="One-line summary; surfaces under the label on the canvas.",
    )
    aliases: list[str] = Field(default_factory=list)
    sub_entity_ids: list[str] = Field(
        default_factory=list,
        description=(
            "Optional list of existing entity IDs to nest under this one as "
            "children (e.g. abstract '大型跨国药企' parent → specific "
            "'辉瑞' children). Children must already exist; use add_entity "
            "first if needed."
        ),
    )
    secondary_actor_types: list[str] = Field(
        default_factory=list,
        description=(
            "Slice N — supplemental actor classifications. The primary "
            "kind stays in `actor_type` (drives canvas color/shape and "
            "parent-child consistency); list additional kinds here when "
            "the entity legitimately reads as more than one (e.g. 患者"
            "组织: actor_type='association', secondary_actor_types=["
            "'patient']). Same controlled vocabulary as actor_type. "
            "Duplicates of the primary are dropped silently."
        ),
    )
    citations: list[Citation] | None = Field(default=None, description=_CITATIONS_DESC)


async def _add_entity(ctx: ToolContext, inp: _AddEntityInput) -> ToolReturn:
    repo = EntitiesRepo(ctx.conn)
    if inp.sub_entity_ids:
        visible = merge_session_view(repo.list_alive(), repo.list_drafts(ctx.session_id))
        by_id = {e.id: e for e in visible}
        missing = [cid for cid in inp.sub_entity_ids if cid not in by_id]
        if missing:
            return ({"error": f"sub_entity child id(s) not found: {missing}"}, [])
        children = [by_id[cid] for cid in inp.sub_entity_ids]
        err = _validate_kind_consistency(NodeKind.ACTOR, inp.actor_type, children)
        if err:
            return ({"error": err}, [])
    ts = _now()
    entity = Entity(
        id=new_id(),
        label=inp.label,
        node_kind=NodeKind.ACTOR,
        actor_type=inp.actor_type,
        description_short=inp.description_short,
        aliases=list(inp.aliases),
        sub_entity_ids=list(inp.sub_entity_ids),
        secondary_actor_types=_clean_secondary_actor_types(
            inp.actor_type, list(inp.secondary_actor_types)
        ),
        citations=list(inp.citations or []),
        created_via=_AgentVia,
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
    )
    repo.insert(entity)
    payload = _entity_payload(entity)
    return (
        {"entity_id": entity.id, "label": entity.label, "actor_type": entity.actor_type},
        [{"type": "draft_entity_added", **payload}],
    )


class _UpdateEntityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity_id: str = Field(description="ID of the entity to update.")
    label: str | None = None
    actor_type: _ActorTypeLit | None = None
    description_short: str | None = None
    aliases: list[str] | None = None
    sub_entity_ids: list[str] | None = Field(
        default=None,
        description=(
            "Replace the parent's full children list. To add or remove a "
            "single child without rebuilding the list, prefer the dedicated "
            "link_sub_entity / unlink_sub_entity tools."
        ),
    )
    secondary_actor_types: list[str] | None = Field(
        default=None,
        description=(
            "Slice N — replace the entity's full list of supplemental "
            "actor classifications. Pass [] to clear; omit to leave "
            "untouched. Duplicates of the (effective) primary are "
            "silently filtered."
        ),
    )
    citations: list[Citation] | None = Field(default=None, description=_CITATIONS_DESC)


async def _update_entity(ctx: ToolContext, inp: _UpdateEntityInput) -> ToolReturn:
    repo = EntitiesRepo(ctx.conn)
    drafts = repo.list_drafts(ctx.session_id)

    # Case A: target IS this session's pure-add draft → UPDATE in place.
    own_pure_add = next(
        (
            d
            for d in drafts
            if d.id == inp.entity_id
            and d.draft_session_id == ctx.session_id
            and d.draft_replaces_id is None
            and not d.draft_pending_delete
        ),
        None,
    )
    if own_pure_add is not None:
        next_actor = inp.actor_type or own_pure_add.actor_type
        next_children_ids = (
            list(inp.sub_entity_ids)
            if inp.sub_entity_ids is not None
            else list(own_pure_add.sub_entity_ids)
        )
        if next_children_ids:
            visible = merge_session_view(repo.list_alive(), drafts)
            by_id = {e.id: e for e in visible}
            missing = [cid for cid in next_children_ids if cid not in by_id]
            if missing:
                return ({"error": f"sub_entity child id(s) not found: {missing}"}, [])
            err = _validate_kind_consistency(
                own_pure_add.node_kind,
                next_actor,
                [by_id[cid] for cid in next_children_ids],
            )
            if err:
                return ({"error": err}, [])
        next_secondaries = (
            _clean_secondary_actor_types(next_actor, list(inp.secondary_actor_types))
            if inp.secondary_actor_types is not None
            else _clean_secondary_actor_types(next_actor, list(own_pure_add.secondary_actor_types))
        )
        updated = own_pure_add.model_copy(
            update={
                "label": inp.label if inp.label is not None else own_pure_add.label,
                "actor_type": next_actor,
                "description_short": (
                    inp.description_short
                    if inp.description_short is not None
                    else own_pure_add.description_short
                ),
                "aliases": (
                    list(inp.aliases) if inp.aliases is not None else list(own_pure_add.aliases)
                ),
                "sub_entity_ids": next_children_ids,
                "secondary_actor_types": next_secondaries,
                "citations": (
                    list(inp.citations)
                    if inp.citations is not None
                    else list(own_pure_add.citations)
                ),
                "updated_at": _now(),
            }
        )
        # Replace the row: discard old, insert updated. Same id preserved.
        ctx.conn.execute("DELETE FROM entities WHERE id = ?", [own_pure_add.id])
        repo.insert(updated)
        return (
            {"entity_id": updated.id, "applied": "in_place_pure_add"},
            [{"type": "draft_entity_updated", **_entity_payload(updated)}],
        )

    # Case B: target is committed (or this session's existing replacement).
    # Find original (the committed row).
    try:
        original = repo.get(inp.entity_id)
    except Exception:
        return ({"error": f"entity {inp.entity_id!r} not found"}, [])

    if original.deleted_at is not None:
        return ({"error": f"entity {inp.entity_id!r} is already deleted"}, [])
    if original.draft_session_id is not None and original.draft_session_id != ctx.session_id:
        return (
            {"error": f"entity {inp.entity_id!r} is owned by another session's draft"},
            [],
        )

    # Existing replacement draft for this original from this session?
    existing = _existing_session_draft_for(drafts, ctx.session_id, inp.entity_id)
    if existing is not None and existing.draft_pending_delete:
        return (
            {"error": f"entity {inp.entity_id!r} is marked for deletion in this session"},
            [],
        )

    base = existing if existing is not None else original
    overlay_label = inp.label if inp.label is not None else base.label
    overlay_actor = inp.actor_type or base.actor_type
    overlay_desc = (
        inp.description_short if inp.description_short is not None else base.description_short
    )
    overlay_aliases = list(inp.aliases) if inp.aliases is not None else list(base.aliases)
    overlay_sub_entity_ids = (
        list(inp.sub_entity_ids) if inp.sub_entity_ids is not None else list(base.sub_entity_ids)
    )
    overlay_citations = list(inp.citations) if inp.citations is not None else list(base.citations)
    overlay_secondary_actor_types = (
        _clean_secondary_actor_types(overlay_actor, list(inp.secondary_actor_types))
        if inp.secondary_actor_types is not None
        else _clean_secondary_actor_types(overlay_actor, list(base.secondary_actor_types))
    )

    if overlay_sub_entity_ids:
        visible = merge_session_view(repo.list_alive(), drafts)
        by_id = {e.id: e for e in visible}
        missing = [cid for cid in overlay_sub_entity_ids if cid not in by_id]
        if missing:
            return ({"error": f"sub_entity child id(s) not found: {missing}"}, [])
        err = _validate_kind_consistency(
            base.node_kind,
            overlay_actor,
            [by_id[cid] for cid in overlay_sub_entity_ids],
        )
        if err:
            return ({"error": err}, [])

    if existing is not None:
        # Update the in-place replacement draft.
        updated = existing.model_copy(
            update={
                "label": overlay_label,
                "actor_type": overlay_actor,
                "description_short": overlay_desc,
                "aliases": overlay_aliases,
                "sub_entity_ids": overlay_sub_entity_ids,
                "secondary_actor_types": overlay_secondary_actor_types,
                "citations": overlay_citations,
                "updated_at": _now(),
            }
        )
        ctx.conn.execute("DELETE FROM entities WHERE id = ?", [existing.id])
        repo.insert(updated)
        return (
            {"entity_id": original.id, "applied": "in_place_replacement"},
            [{"type": "draft_entity_updated", **_entity_payload(updated)}],
        )

    # New replacement draft.
    ts = _now()
    replacement = Entity(
        id=new_id(),
        label=overlay_label,
        node_kind=base.node_kind,
        actor_type=overlay_actor,
        description_short=overlay_desc,
        aliases=overlay_aliases,
        sub_entity_ids=overlay_sub_entity_ids,
        secondary_actor_types=overlay_secondary_actor_types,
        citations=overlay_citations,
        created_via=_AgentVia,
        attributes=dict(original.attributes),
        tags=list(original.tags),
        extra=dict(original.extra),
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
        draft_replaces_id=original.id,
    )
    repo.insert(replacement)
    return (
        {"entity_id": original.id, "applied": "new_replacement_draft"},
        [{"type": "draft_entity_updated", **_entity_payload(replacement)}],
    )


class _DeleteEntityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity_id: str = Field(description="ID of the entity to delete.")


async def _delete_entity(ctx: ToolContext, inp: _DeleteEntityInput) -> ToolReturn:
    repo = EntitiesRepo(ctx.conn)
    rel_repo = RelationsRepo(ctx.conn)
    drafts = repo.list_drafts(ctx.session_id)

    # Case A: target IS this session's pure-add draft → DELETE outright.
    own_pure_add = next(
        (
            d
            for d in drafts
            if d.id == inp.entity_id
            and d.draft_session_id == ctx.session_id
            and d.draft_replaces_id is None
            and not d.draft_pending_delete
        ),
        None,
    )
    if own_pure_add is not None:
        ctx.conn.execute("DELETE FROM entities WHERE id = ?", [own_pure_add.id])
        # Cascade: also DELETE this-session relation drafts touching it.
        rel_drafts = rel_repo.list_drafts(ctx.session_id)
        cascaded: list[dict[str, Any]] = []
        for r in rel_drafts:
            if r.src_id == own_pure_add.id or r.dst_id == own_pure_add.id:
                ctx.conn.execute("DELETE FROM relations WHERE id = ?", [r.id])
                cascaded.append({"type": "draft_relation_deleted", "id": r.id})
        events = [{"type": "draft_entity_deleted", "id": own_pure_add.id}, *cascaded]
        return (
            {
                "entity_id": own_pure_add.id,
                "applied": "deleted_pure_add",
                "cascaded": len(cascaded),
            },
            events,
        )

    # Case B: target is committed → tombstone + cascade.
    try:
        original = repo.get(inp.entity_id)
    except Exception:
        return ({"error": f"entity {inp.entity_id!r} not found"}, [])
    if original.deleted_at is not None:
        return ({"error": f"entity {inp.entity_id!r} is already deleted"}, [])
    if original.draft_session_id is not None and original.draft_session_id != ctx.session_id:
        return (
            {"error": f"entity {inp.entity_id!r} is owned by another session's draft"},
            [],
        )

    # Drop any pre-existing replacement draft for this original (delete cancels update).
    existing_for_original = _existing_session_draft_for(drafts, ctx.session_id, inp.entity_id)
    if existing_for_original is not None:
        ctx.conn.execute("DELETE FROM entities WHERE id = ?", [existing_for_original.id])

    ts = _now()
    tombstone = Entity(
        id=new_id(),
        label=original.label,
        actor_type=original.actor_type,
        description_short=original.description_short,
        aliases=list(original.aliases),
        citations=list(original.citations),
        created_via=_AgentVia,
        attributes=dict(original.attributes),
        tags=list(original.tags),
        extra=dict(original.extra),
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
        draft_replaces_id=original.id,
        draft_pending_delete=True,
    )
    repo.insert(tombstone)
    events: list[dict[str, Any]] = [{"type": "draft_entity_deleted", "id": original.id}]

    # Cascade: tombstone every committed relation touching the entity, and
    # drop any session-draft relations referencing it (they'd be orphans).
    committed_rels = rel_repo.list_by_scene(ctx.scene_id)
    cascaded_count = 0
    for r in committed_rels:
        if r.src_id != original.id and r.dst_id != original.id:
            continue
        if r.draft_session_id is not None and r.draft_session_id != ctx.session_id:
            continue
        # Already-existing tombstone draft from this session for r? Skip.
        rel_drafts = rel_repo.list_drafts(ctx.session_id)
        prior = _existing_session_draft_for(rel_drafts, ctx.session_id, r.id)
        if prior is not None:
            continue
        rel_tomb = Relation(
            id=new_id(),
            src_id=r.src_id,
            dst_id=r.dst_id,
            scene_ids=list(r.scene_ids),
            label=r.label,
            interaction_type=r.interaction_type,
            direction=r.direction,
            description_short=r.description_short,
            citations=list(r.citations),
            created_via=_AgentVia,
            attributes=dict(r.attributes),
            tags=list(r.tags),
            extra=dict(r.extra),
            created_at=ts,
            updated_at=ts,
            draft_session_id=ctx.session_id,
            draft_replaces_id=r.id,
            draft_pending_delete=True,
        )
        rel_repo.insert(rel_tomb)
        events.append({"type": "draft_relation_deleted", "id": r.id})
        cascaded_count += 1

    rel_drafts = rel_repo.list_drafts(ctx.session_id)
    for r in rel_drafts:
        if r.draft_replaces_id is not None or r.draft_pending_delete:
            continue
        if r.src_id == original.id or r.dst_id == original.id:
            ctx.conn.execute("DELETE FROM relations WHERE id = ?", [r.id])
            events.append({"type": "draft_relation_deleted", "id": r.id})
            cascaded_count += 1

    return (
        {
            "entity_id": original.id,
            "applied": "tombstoned",
            "cascaded": cascaded_count,
        },
        events,
    )


# -----------------------------------------------------------------------------
# Sub-entity convenience tools (Slice H.2)
#
# These wrap _update_entity with delta semantics so the agent can append /
# remove a single child without rebuilding the full sub_entity_ids list.
# -----------------------------------------------------------------------------


class _LinkSubEntityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    parent_id: str = Field(description="ID of the abstract / umbrella entity.")
    child_id: str = Field(description="ID of the more-specific entity to nest under the parent.")


def _resolve_current_children(
    repo: EntitiesRepo, ctx: ToolContext, parent_id: str
) -> tuple[list[str] | None, str | None]:
    """Return the parent's currently-visible sub_entity_ids list, picking
    the same row precedence _update_entity uses (own pure-add → existing
    replacement draft → committed original)."""
    drafts = repo.list_drafts(ctx.session_id)
    own_pure_add = next(
        (
            d
            for d in drafts
            if d.id == parent_id
            and d.draft_session_id == ctx.session_id
            and d.draft_replaces_id is None
            and not d.draft_pending_delete
        ),
        None,
    )
    if own_pure_add is not None:
        return list(own_pure_add.sub_entity_ids), None
    existing = _existing_session_draft_for(drafts, ctx.session_id, parent_id)
    if existing is not None:
        return list(existing.sub_entity_ids), None
    try:
        original = repo.get(parent_id)
    except Exception:
        return None, f"parent {parent_id!r} not found"
    if original.deleted_at is not None:
        return None, f"parent {parent_id!r} is already deleted"
    return list(original.sub_entity_ids), None


async def _link_sub_entity(ctx: ToolContext, inp: _LinkSubEntityInput) -> ToolReturn:
    if inp.parent_id == inp.child_id:
        return ({"error": "parent and child must be different entities"}, [])
    repo = EntitiesRepo(ctx.conn)
    visible = merge_session_view(repo.list_alive(), repo.list_drafts(ctx.session_id))
    by_id = {e.id: e for e in visible}
    child = by_id.get(inp.child_id)
    if child is None:
        return ({"error": f"child {inp.child_id!r} not found"}, [])
    parent = by_id.get(inp.parent_id)
    if parent is None:
        return ({"error": f"parent {inp.parent_id!r} not found"}, [])
    err = _validate_kind_consistency(parent.node_kind, parent.actor_type, [child])
    if err:
        return ({"error": err}, [])
    children, lookup_err = _resolve_current_children(repo, ctx, inp.parent_id)
    if lookup_err:
        return ({"error": lookup_err}, [])
    assert children is not None
    if inp.child_id in children:
        return (
            {
                "parent_id": inp.parent_id,
                "applied": "noop_already_linked",
                "sub_entity_ids": children,
            },
            [],
        )
    next_children = [*children, inp.child_id]
    return await _update_entity(
        ctx,
        _UpdateEntityInput(entity_id=inp.parent_id, sub_entity_ids=next_children),
    )


class _UnlinkSubEntityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    parent_id: str
    child_id: str


async def _unlink_sub_entity(ctx: ToolContext, inp: _UnlinkSubEntityInput) -> ToolReturn:
    repo = EntitiesRepo(ctx.conn)
    children, err = _resolve_current_children(repo, ctx, inp.parent_id)
    if err:
        return ({"error": err}, [])
    assert children is not None
    if inp.child_id not in children:
        return (
            {
                "parent_id": inp.parent_id,
                "applied": "noop_not_linked",
                "sub_entity_ids": children,
            },
            [],
        )
    next_children = [c for c in children if c != inp.child_id]
    return await _update_entity(
        ctx,
        _UpdateEntityInput(entity_id=inp.parent_id, sub_entity_ids=next_children),
    )


# -----------------------------------------------------------------------------
# Artifact tools (NodeKind = instrument | platform)
#
# Per NODEKIND_REFACTOR §9 Q4 these are split out from add_entity /
# update_entity so the agent's mental model stays clean: actors go
# through add_entity (which only accepts actor-only actor_type values),
# non-actor nodes (政策工具 / 保险产品 / 数字平台 / 基础设施) go through
# add_artifact. Server-side, artifact entities are persisted with
# `actor_type='other'` and the node_kind field carries the meaningful
# axis.
# -----------------------------------------------------------------------------


class _AddArtifactInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(description="Display name of the artifact node.")
    node_kind: _ArtifactKindLit = Field(
        description=(
            "`instrument` for policy artifacts / insurance products / "
            "specific projects (惠民保, 创新药目录, 慈善援助项目). "
            "`platform` for digital platforms / infrastructure (处方流转"
            "平台, 统一支付结算平台, 追溯码体系). If the node is an "
            "operating organization that runs a platform, prefer "
            "add_entity with the appropriate actor_type instead."
        )
    )
    description_short: str | None = Field(
        default=None,
        description="One-line summary; surfaces under the label on the canvas.",
    )
    aliases: list[str] = Field(default_factory=list)
    sub_entity_ids: list[str] = Field(
        default_factory=list,
        description=(
            "Optional children of the same kind. An instrument may "
            "contain sub-instruments (a 创新药目录 with specific drug "
            "entries); a platform may contain sub-platforms. Cross-kind "
            "containment is rejected — use a relation for those."
        ),
    )
    citations: list[Citation] | None = Field(default=None, description=_CITATIONS_DESC)


async def _add_artifact(ctx: ToolContext, inp: _AddArtifactInput) -> ToolReturn:
    repo = EntitiesRepo(ctx.conn)
    kind = NodeKind(inp.node_kind)
    if inp.sub_entity_ids:
        visible = merge_session_view(repo.list_alive(), repo.list_drafts(ctx.session_id))
        by_id = {e.id: e for e in visible}
        missing = [cid for cid in inp.sub_entity_ids if cid not in by_id]
        if missing:
            return ({"error": f"sub_entity child id(s) not found: {missing}"}, [])
        children = [by_id[cid] for cid in inp.sub_entity_ids]
        err = _validate_kind_consistency(kind, "other", children)
        if err:
            return ({"error": err}, [])
    ts = _now()
    entity = Entity(
        id=new_id(),
        label=inp.label,
        node_kind=kind,
        actor_type="other",  # NodeKind §9 Q2 — non-actor nodes use 'other'
        description_short=inp.description_short,
        aliases=list(inp.aliases),
        sub_entity_ids=list(inp.sub_entity_ids),
        secondary_actor_types=[],
        citations=list(inp.citations or []),
        created_via=_AgentVia,
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
    )
    repo.insert(entity)
    payload = _entity_payload(entity)
    return (
        {"entity_id": entity.id, "label": entity.label, "node_kind": kind.value},
        [{"type": "draft_entity_added", **payload}],
    )


class _UpdateArtifactInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity_id: str = Field(description="ID of the artifact entity to update.")
    label: str | None = None
    description_short: str | None = None
    aliases: list[str] | None = None
    sub_entity_ids: list[str] | None = None
    citations: list[Citation] | None = Field(default=None, description=_CITATIONS_DESC)


async def _update_artifact(ctx: ToolContext, inp: _UpdateArtifactInput) -> ToolReturn:
    """Mutate label / description / aliases / sub_entity_ids on a node
    whose `node_kind` is instrument or platform. Cannot change the kind
    or actor_type — those are intentionally fixed at creation. To
    re-classify between actor and artifact, delete and recreate via the
    correct add_* tool."""
    repo = EntitiesRepo(ctx.conn)
    drafts = repo.list_drafts(ctx.session_id)
    visible = merge_session_view(repo.list_alive(), drafts)
    by_id = {e.id: e for e in visible}
    target = by_id.get(inp.entity_id)
    if target is None:
        return ({"error": f"entity {inp.entity_id!r} not found"}, [])
    if target.node_kind == NodeKind.ACTOR:
        return (
            {
                "error": (
                    f"entity {inp.entity_id!r} is an actor (node_kind=actor) — "
                    "use update_entity, not update_artifact"
                )
            },
            [],
        )
    return await _update_entity(
        ctx,
        _UpdateEntityInput(
            entity_id=inp.entity_id,
            label=inp.label,
            description_short=inp.description_short,
            aliases=inp.aliases,
            sub_entity_ids=inp.sub_entity_ids,
            citations=inp.citations,
        ),
    )


# -----------------------------------------------------------------------------
# Relation tools
# -----------------------------------------------------------------------------


class _AddRelationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    src: str = Field(description="Source entity — either an entity_id or its label/alias.")
    dst: str = Field(description="Destination entity — either an entity_id or its label/alias.")
    label: str = Field(description="Edge label shown on the canvas.")
    interaction_type: _EdgeTypeLit = Field(
        description="Controlled-vocab classification of the interaction."
    )
    direction: _DirectionLit = Field(default="directed")
    description_short: str | None = None
    citations: list[Citation] | None = Field(default=None, description=_CITATIONS_DESC)


async def _add_relation(ctx: ToolContext, inp: _AddRelationInput) -> ToolReturn:
    src, src_err = _resolve_entity_ref(ctx, inp.src)
    if src_err:
        return ({"error": f"src: {src_err}"}, [])
    dst, dst_err = _resolve_entity_ref(ctx, inp.dst)
    if dst_err:
        return ({"error": f"dst: {dst_err}"}, [])
    assert src is not None and dst is not None
    repo = RelationsRepo(ctx.conn)
    ts = _now()
    rel = Relation(
        id=new_id(),
        src_id=src.id,
        dst_id=dst.id,
        scene_ids=[ctx.scene_id],
        label=inp.label,
        interaction_type=EdgeType(inp.interaction_type),
        direction=Direction(inp.direction),
        description_short=inp.description_short,
        citations=list(inp.citations or []),
        created_via=_AgentVia,
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
    )
    repo.insert(rel)
    payload = _relation_payload(rel, {src.id: src.label, dst.id: dst.label})
    return (
        {
            "relation_id": rel.id,
            "src_id": src.id,
            "dst_id": dst.id,
            "label": rel.label,
        },
        [{"type": "draft_relation_added", **payload}],
    )


class _UpdateRelationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    relation_id: str = Field(description="ID of the relation to update.")
    label: str | None = None
    interaction_type: _EdgeTypeLit | None = None
    direction: _DirectionLit | None = None
    description_short: str | None = None
    citations: list[Citation] | None = Field(default=None, description=_CITATIONS_DESC)


async def _update_relation(ctx: ToolContext, inp: _UpdateRelationInput) -> ToolReturn:
    repo = RelationsRepo(ctx.conn)
    ent_repo = EntitiesRepo(ctx.conn)
    drafts = repo.list_drafts(ctx.session_id)
    own_pure_add = next(
        (
            d
            for d in drafts
            if d.id == inp.relation_id
            and d.draft_session_id == ctx.session_id
            and d.draft_replaces_id is None
            and not d.draft_pending_delete
        ),
        None,
    )

    def _label_lookup() -> dict[str, str]:
        return {e.id: e.label for e in ent_repo.list_alive()}

    if own_pure_add is not None:
        updated = own_pure_add.model_copy(
            update={
                "label": inp.label if inp.label is not None else own_pure_add.label,
                "interaction_type": (
                    EdgeType(inp.interaction_type)
                    if inp.interaction_type
                    else own_pure_add.interaction_type
                ),
                "direction": (
                    Direction(inp.direction) if inp.direction else own_pure_add.direction
                ),
                "description_short": (
                    inp.description_short
                    if inp.description_short is not None
                    else own_pure_add.description_short
                ),
                "citations": (
                    list(inp.citations)
                    if inp.citations is not None
                    else list(own_pure_add.citations)
                ),
                "updated_at": _now(),
            }
        )
        ctx.conn.execute("DELETE FROM relations WHERE id = ?", [own_pure_add.id])
        repo.insert(updated)
        return (
            {"relation_id": updated.id, "applied": "in_place_pure_add"},
            [{"type": "draft_relation_updated", **_relation_payload(updated, _label_lookup())}],
        )

    try:
        original = repo.get(inp.relation_id)
    except Exception:
        return ({"error": f"relation {inp.relation_id!r} not found"}, [])
    if original.deleted_at is not None:
        return ({"error": f"relation {inp.relation_id!r} is already deleted"}, [])
    if original.draft_session_id is not None and original.draft_session_id != ctx.session_id:
        return (
            {"error": f"relation {inp.relation_id!r} owned by another session's draft"},
            [],
        )

    existing = _existing_session_draft_for(drafts, ctx.session_id, inp.relation_id)
    if existing is not None and existing.draft_pending_delete:
        return (
            {"error": f"relation {inp.relation_id!r} is marked for deletion in this session"},
            [],
        )
    base = existing if existing is not None else original
    overlay = base.model_copy(
        update={
            "label": inp.label if inp.label is not None else base.label,
            "interaction_type": (
                EdgeType(inp.interaction_type) if inp.interaction_type else base.interaction_type
            ),
            "direction": (Direction(inp.direction) if inp.direction else base.direction),
            "description_short": (
                inp.description_short
                if inp.description_short is not None
                else base.description_short
            ),
            "citations": (
                list(inp.citations) if inp.citations is not None else list(base.citations)
            ),
            "updated_at": _now(),
        }
    )

    if existing is not None:
        ctx.conn.execute("DELETE FROM relations WHERE id = ?", [existing.id])
        repo.insert(overlay)
        return (
            {"relation_id": original.id, "applied": "in_place_replacement"},
            [{"type": "draft_relation_updated", **_relation_payload(overlay, _label_lookup())}],
        )

    ts = _now()
    replacement = Relation(
        id=new_id(),
        src_id=original.src_id,
        dst_id=original.dst_id,
        scene_ids=list(original.scene_ids),
        label=overlay.label,
        interaction_type=overlay.interaction_type,
        direction=overlay.direction,
        description_short=overlay.description_short,
        citations=list(overlay.citations),
        created_via=_AgentVia,
        attributes=dict(original.attributes),
        tags=list(original.tags),
        extra=dict(original.extra),
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
        draft_replaces_id=original.id,
    )
    repo.insert(replacement)
    return (
        {"relation_id": original.id, "applied": "new_replacement_draft"},
        [{"type": "draft_relation_updated", **_relation_payload(replacement, _label_lookup())}],
    )


class _DeleteRelationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    relation_id: str = Field(description="ID of the relation to delete.")


async def _delete_relation(ctx: ToolContext, inp: _DeleteRelationInput) -> ToolReturn:
    repo = RelationsRepo(ctx.conn)
    drafts = repo.list_drafts(ctx.session_id)

    own_pure_add = next(
        (
            d
            for d in drafts
            if d.id == inp.relation_id
            and d.draft_session_id == ctx.session_id
            and d.draft_replaces_id is None
            and not d.draft_pending_delete
        ),
        None,
    )
    if own_pure_add is not None:
        ctx.conn.execute("DELETE FROM relations WHERE id = ?", [own_pure_add.id])
        return (
            {"relation_id": own_pure_add.id, "applied": "deleted_pure_add"},
            [{"type": "draft_relation_deleted", "id": own_pure_add.id}],
        )

    try:
        original = repo.get(inp.relation_id)
    except Exception:
        return ({"error": f"relation {inp.relation_id!r} not found"}, [])
    if original.deleted_at is not None:
        return ({"error": f"relation {inp.relation_id!r} is already deleted"}, [])
    if original.draft_session_id is not None and original.draft_session_id != ctx.session_id:
        return (
            {"error": f"relation {inp.relation_id!r} owned by another session's draft"},
            [],
        )

    existing = _existing_session_draft_for(drafts, ctx.session_id, inp.relation_id)
    if existing is not None:
        ctx.conn.execute("DELETE FROM relations WHERE id = ?", [existing.id])

    ts = _now()
    tomb = Relation(
        id=new_id(),
        src_id=original.src_id,
        dst_id=original.dst_id,
        scene_ids=list(original.scene_ids),
        label=original.label,
        interaction_type=original.interaction_type,
        direction=original.direction,
        description_short=original.description_short,
        citations=list(original.citations),
        created_via=_AgentVia,
        attributes=dict(original.attributes),
        tags=list(original.tags),
        extra=dict(original.extra),
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
        draft_replaces_id=original.id,
        draft_pending_delete=True,
    )
    repo.insert(tomb)
    return (
        {"relation_id": original.id, "applied": "tombstoned"},
        [{"type": "draft_relation_deleted", "id": original.id}],
    )


# -----------------------------------------------------------------------------
# Group tools
# -----------------------------------------------------------------------------


class _AddGroupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str
    semantic_type: _GroupSemanticLit
    member_node_ids: list[str] = Field(
        description="IDs of entities the group encloses. Must already exist."
    )
    description: str | None = None


def _resolve_group_member_ids(
    ctx: ToolContext, member_node_ids: list[str]
) -> tuple[list[str] | None, list[str]]:
    ent_repo = EntitiesRepo(ctx.conn)
    drafts = ent_repo.list_drafts(ctx.session_id)
    visible = merge_session_view(ent_repo.list_alive(), drafts)
    stable_by_visible_id = {e.id: (e.draft_replaces_id or e.id) for e in visible}
    for draft in drafts:
        if draft.draft_replaces_id is not None and not draft.draft_pending_delete:
            stable_by_visible_id[draft.draft_replaces_id] = draft.draft_replaces_id
    for member_id in member_node_ids:
        if member_id in stable_by_visible_id or len(member_id) < 16:
            continue
        matches = [
            visible_id for visible_id in stable_by_visible_id if visible_id.startswith(member_id[:16])
        ]
        if len(matches) == 1:
            stable_by_visible_id[member_id] = stable_by_visible_id[matches[0]]
    missing = [member_id for member_id in member_node_ids if member_id not in stable_by_visible_id]
    if missing:
        return None, missing
    return [stable_by_visible_id[member_id] for member_id in member_node_ids], []


async def _add_group(ctx: ToolContext, inp: _AddGroupInput) -> ToolReturn:
    # Validate members exist in the merged session view.
    member_node_ids, missing = _resolve_group_member_ids(ctx, list(inp.member_node_ids))
    if missing:
        return ({"error": f"unknown member entities: {missing}"}, [])
    assert member_node_ids is not None

    repo = GroupsRepo(ctx.conn)
    ts = _now()
    grp = Group(
        id=new_id(),
        label=inp.label,
        member_node_ids=member_node_ids,
        scene_ids=[ctx.scene_id],
        description=inp.description,
        semantic_type=GroupSemanticType(inp.semantic_type),
        created_via=_AgentVia,
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
    )
    repo.insert(grp)
    return (
        {"group_id": grp.id, "label": grp.label},
        [{"type": "draft_group_added", **_group_payload(grp)}],
    )


class _UpdateGroupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    group_id: str
    label: str | None = None
    semantic_type: _GroupSemanticLit | None = None
    member_node_ids: list[str] | None = None
    description: str | None = None


async def _update_group(ctx: ToolContext, inp: _UpdateGroupInput) -> ToolReturn:
    repo = GroupsRepo(ctx.conn)
    drafts = repo.list_drafts(ctx.session_id)
    own_pure_add = next(
        (
            d
            for d in drafts
            if d.id == inp.group_id
            and d.draft_session_id == ctx.session_id
            and d.draft_replaces_id is None
            and not d.draft_pending_delete
        ),
        None,
    )

    if own_pure_add is not None:
        member_node_ids = None
        if inp.member_node_ids is not None:
            member_node_ids, missing = _resolve_group_member_ids(ctx, list(inp.member_node_ids))
            if missing:
                return ({"error": f"unknown member entities: {missing}"}, [])
            assert member_node_ids is not None
        updated = own_pure_add.model_copy(
            update={
                "label": inp.label if inp.label is not None else own_pure_add.label,
                "semantic_type": (
                    GroupSemanticType(inp.semantic_type)
                    if inp.semantic_type
                    else own_pure_add.semantic_type
                ),
                "member_node_ids": (
                    member_node_ids
                    if inp.member_node_ids is not None
                    else list(own_pure_add.member_node_ids)
                ),
                "description": (
                    inp.description if inp.description is not None else own_pure_add.description
                ),
                "updated_at": _now(),
            }
        )
        ctx.conn.execute("DELETE FROM groups WHERE id = ?", [own_pure_add.id])
        repo.insert(updated)
        return (
            {"group_id": updated.id, "applied": "in_place_pure_add"},
            [{"type": "draft_group_updated", **_group_payload(updated)}],
        )

    try:
        original = repo.get(inp.group_id)
    except Exception:
        return ({"error": f"group {inp.group_id!r} not found"}, [])
    if original.deleted_at is not None:
        return ({"error": f"group {inp.group_id!r} is already deleted"}, [])
    if original.draft_session_id is not None and original.draft_session_id != ctx.session_id:
        return ({"error": f"group {inp.group_id!r} owned by another session's draft"}, [])

    existing = _existing_session_draft_for(drafts, ctx.session_id, inp.group_id)
    if existing is not None and existing.draft_pending_delete:
        return ({"error": f"group {inp.group_id!r} is marked for deletion"}, [])
    base = existing if existing is not None else original
    member_node_ids = None
    if inp.member_node_ids is not None:
        member_node_ids, missing = _resolve_group_member_ids(ctx, list(inp.member_node_ids))
        if missing:
            return ({"error": f"unknown member entities: {missing}"}, [])
        assert member_node_ids is not None
    overlay = base.model_copy(
        update={
            "label": inp.label if inp.label is not None else base.label,
            "semantic_type": (
                GroupSemanticType(inp.semantic_type) if inp.semantic_type else base.semantic_type
            ),
            "member_node_ids": (
                member_node_ids
                if inp.member_node_ids is not None
                else list(base.member_node_ids)
            ),
            "description": (inp.description if inp.description is not None else base.description),
            "updated_at": _now(),
        }
    )
    if existing is not None:
        ctx.conn.execute("DELETE FROM groups WHERE id = ?", [existing.id])
        repo.insert(overlay)
        return (
            {"group_id": original.id, "applied": "in_place_replacement"},
            [{"type": "draft_group_updated", **_group_payload(overlay)}],
        )

    ts = _now()
    replacement = Group(
        id=new_id(),
        label=overlay.label,
        member_node_ids=list(overlay.member_node_ids),
        scene_ids=list(original.scene_ids),
        description=overlay.description,
        semantic_type=overlay.semantic_type,
        source_refs=list(original.source_refs),
        created_via=_AgentVia,
        attributes=dict(original.attributes),
        tags=list(original.tags),
        extra=dict(original.extra),
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
        draft_replaces_id=original.id,
    )
    repo.insert(replacement)
    return (
        {"group_id": original.id, "applied": "new_replacement_draft"},
        [{"type": "draft_group_updated", **_group_payload(replacement)}],
    )


class _DeleteGroupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    group_id: str


async def _delete_group(ctx: ToolContext, inp: _DeleteGroupInput) -> ToolReturn:
    repo = GroupsRepo(ctx.conn)
    drafts = repo.list_drafts(ctx.session_id)
    own_pure_add = next(
        (
            d
            for d in drafts
            if d.id == inp.group_id
            and d.draft_session_id == ctx.session_id
            and d.draft_replaces_id is None
            and not d.draft_pending_delete
        ),
        None,
    )
    if own_pure_add is not None:
        ctx.conn.execute("DELETE FROM groups WHERE id = ?", [own_pure_add.id])
        return (
            {"group_id": own_pure_add.id, "applied": "deleted_pure_add"},
            [{"type": "draft_group_deleted", "id": own_pure_add.id}],
        )

    try:
        original = repo.get(inp.group_id)
    except Exception:
        return ({"error": f"group {inp.group_id!r} not found"}, [])
    if original.deleted_at is not None:
        return ({"error": f"group {inp.group_id!r} is already deleted"}, [])
    if original.draft_session_id is not None and original.draft_session_id != ctx.session_id:
        return ({"error": f"group {inp.group_id!r} owned by another session's draft"}, [])

    existing = _existing_session_draft_for(drafts, ctx.session_id, inp.group_id)
    if existing is not None:
        ctx.conn.execute("DELETE FROM groups WHERE id = ?", [existing.id])

    ts = _now()
    tomb = Group(
        id=new_id(),
        label=original.label,
        member_node_ids=list(original.member_node_ids),
        scene_ids=list(original.scene_ids),
        description=original.description,
        semantic_type=original.semantic_type,
        source_refs=list(original.source_refs),
        created_via=_AgentVia,
        attributes=dict(original.attributes),
        tags=list(original.tags),
        extra=dict(original.extra),
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
        draft_replaces_id=original.id,
        draft_pending_delete=True,
    )
    repo.insert(tomb)
    return (
        {"group_id": original.id, "applied": "tombstoned"},
        [{"type": "draft_group_deleted", "id": original.id}],
    )


# -----------------------------------------------------------------------------
# Issue tools
# -----------------------------------------------------------------------------


_ANCHORED_ENTITY_IDS_DESC = (
    "Entity ids the issue 'pins' onto in the canvas — the actors / "
    "instruments / platforms whose interaction CAUSES the problem. "
    "Pass as many as apply (typically 1–4). Use `query_graph` or "
    "`find_entities` first to get the ids; the canvas highlight only "
    "fires for ids that already exist (committed or drafts in this "
    "session). Skip when the issue is structural with no clear actor."
)

_ANCHORED_RELATION_IDS_DESC = (
    "Relation ids whose interaction the issue is *about*. Different "
    "from `anchored_entity_ids`: anchor a relation when the problem is "
    "about the EDGE itself (e.g. '保司无法直接结算给药企' anchors the "
    "保司→药企 资金流 relation), and an entity when the problem is "
    "about the ACTOR (e.g. '保司缺乏专业能力' anchors 保司). When the "
    "doc text mentions BOTH the parties and the flow, pass both lists. "
    "Use `list_relations` / `query_graph` to find relation ids."
)

_RESOLUTION_NOTES_DESC = (
    "Free-text explanation of any reform direction, pilot experience, "
    "or proposed remedy that the source mentions for THIS issue. Do "
    "NOT change `status` to 'resolved' — resolution_notes is a "
    "*record* that ideas/pilots exist, not a claim that the problem "
    "is solved. Required when the document explicitly discusses "
    "remedies; leave unset when the doc only describes the problem. "
    "When the source actually resolves the issue (e.g. a regulation "
    "that instates a fix), call `resolve_issue` instead so the row "
    "becomes status=resolved."
)


class _AddIssueInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(
        description="One-sentence problem summary (≤30 chars). E.g. '惠民保陷入死亡螺旋'."
    )
    severity: _SeverityLit
    description: str | None = Field(
        default=None,
        description=(
            "50–200 char detailed description quoting the source's key "
            "phrasing where possible. Don't paraphrase away the original "
            "voice — analysts re-read this when they triage."
        ),
    )
    anchored_entity_ids: list[str] = Field(
        default_factory=list, description=_ANCHORED_ENTITY_IDS_DESC
    )
    anchored_relation_ids: list[str] = Field(
        default_factory=list, description=_ANCHORED_RELATION_IDS_DESC
    )
    source_doc_ids: list[str] = Field(
        default_factory=list,
        description=(
            "Attachment/document ids this issue was extracted from. When "
            "the issue is driven by uploaded source material, pass the "
            "attachment id(s) returned by list_attachments."
        ),
    )
    resolution_notes: str | None = Field(default=None, description=_RESOLUTION_NOTES_DESC)
    attributes: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Structured metadata for downstream views. For Policy Graph "
            "issue-chain layout, set attributes.policy_tools to a list of "
            "policy tool labels or instrument entity ids, e.g. "
            "{'policy_tools': ['创新药目录']}."
        ),
    )
    citations: list[Citation] | None = Field(default=None, description=_CITATIONS_DESC)


def _validate_issue_anchors(
    ctx: ToolContext,
    anchored_entity_ids: list[str],
    anchored_relation_ids: list[str],
) -> str | None:
    """Reject anchor ids that don't resolve in the current session view
    (alive committed rows ∪ this session's drafts). Without this guard the
    agent could persist hallucinated / cross-scene ids, and the frontend's
    PropertyEditor falls back to rendering `eid.slice(0,8)` because the
    label can't be resolved. Returns an error message or None."""
    if anchored_entity_ids:
        ent_repo = EntitiesRepo(ctx.conn)
        entity_drafts = ent_repo.list_drafts(ctx.session_id)
        visible_eids = {e.id for e in merge_session_view(ent_repo.list_alive(), entity_drafts)}
        visible_eids.update(
            d.draft_replaces_id
            for d in entity_drafts
            if d.draft_replaces_id is not None and not d.draft_pending_delete
        )
        unknown = [eid for eid in anchored_entity_ids if eid not in visible_eids]
        if unknown:
            return (
                f"anchored_entity_ids reference entities not visible in this "
                f"session: {unknown!r}. Use find_entities / query_graph to "
                f"resolve labels to ids before anchoring."
            )
    if anchored_relation_ids:
        rel_repo = RelationsRepo(ctx.conn)
        relation_drafts = rel_repo.list_drafts(ctx.session_id)
        visible_rids = {
            r.id
            for r in merge_session_view(rel_repo.list_by_scene(ctx.scene_id), relation_drafts)
        }
        visible_rids.update(
            d.draft_replaces_id
            for d in relation_drafts
            if d.draft_replaces_id is not None and not d.draft_pending_delete
        )
        unknown_rel = [rid for rid in anchored_relation_ids if rid not in visible_rids]
        if unknown_rel:
            return (
                f"anchored_relation_ids reference relations not visible in "
                f"this scene/session: {unknown_rel!r}. Use list_relations to "
                f"resolve before anchoring."
            )
    return None


def _resolve_issue_anchor_entity_ids(
    ctx: ToolContext, anchored_entity_ids: list[str]
) -> tuple[list[str], list[str]]:
    ent_repo = EntitiesRepo(ctx.conn)
    entity_drafts = ent_repo.list_drafts(ctx.session_id)
    visible = merge_session_view(ent_repo.list_alive(), entity_drafts)
    stable_by_visible_id = {e.id: (e.draft_replaces_id or e.id) for e in visible}
    for draft in entity_drafts:
        if draft.draft_replaces_id is not None and not draft.draft_pending_delete:
            stable_by_visible_id[draft.draft_replaces_id] = draft.draft_replaces_id
    resolved: list[str] = []
    missing: list[str] = []
    for entity_id in anchored_entity_ids:
        if entity_id in stable_by_visible_id:
            resolved.append(stable_by_visible_id[entity_id])
            continue
        if len(entity_id) >= 16:
            matches = [
                visible_id for visible_id in stable_by_visible_id if visible_id.startswith(entity_id[:16])
            ]
            if len(matches) == 1:
                resolved.append(stable_by_visible_id[matches[0]])
                continue
        missing.append(entity_id)
    return resolved, missing


def _resolve_issue_anchor_relation_ids(
    ctx: ToolContext, anchored_relation_ids: list[str]
) -> tuple[list[str], list[str]]:
    rel_repo = RelationsRepo(ctx.conn)
    relation_drafts = rel_repo.list_drafts(ctx.session_id)
    visible = merge_session_view(rel_repo.list_by_scene(ctx.scene_id), relation_drafts)
    stable_by_visible_id = {r.id: (r.draft_replaces_id or r.id) for r in visible}
    for draft in relation_drafts:
        if draft.draft_replaces_id is not None and not draft.draft_pending_delete:
            stable_by_visible_id[draft.draft_replaces_id] = draft.draft_replaces_id
    resolved: list[str] = []
    missing: list[str] = []
    for relation_id in anchored_relation_ids:
        if relation_id in stable_by_visible_id:
            resolved.append(stable_by_visible_id[relation_id])
            continue
        if len(relation_id) >= 16:
            matches = [
                visible_id for visible_id in stable_by_visible_id if visible_id.startswith(relation_id[:16])
            ]
            if len(matches) == 1:
                resolved.append(stable_by_visible_id[matches[0]])
                continue
        missing.append(relation_id)
    return resolved, missing


async def _add_issue(ctx: ToolContext, inp: _AddIssueInput) -> ToolReturn:
    anchored_entity_ids, missing_entity_ids = _resolve_issue_anchor_entity_ids(
        ctx, list(inp.anchored_entity_ids)
    )
    anchored_relation_ids, missing_relation_ids = _resolve_issue_anchor_relation_ids(
        ctx, list(inp.anchored_relation_ids)
    )
    if missing_entity_ids:
        return ({"error": f"unknown anchored entities: {missing_entity_ids}"}, [])
    if missing_relation_ids:
        return ({"error": f"unknown anchored relations: {missing_relation_ids}"}, [])
    repo = IssuesRepo(ctx.conn)
    ts = _now()
    issue = Issue(
        id=new_id(),
        scene_id=ctx.scene_id,
        label=inp.label,
        severity=Severity(inp.severity),
        status=IssueStatus.OPEN,
        description=inp.description,
        anchored_entity_ids=anchored_entity_ids,
        anchored_relation_ids=anchored_relation_ids,
        source_doc_ids=list(inp.source_doc_ids),
        resolution_notes=inp.resolution_notes,
        attributes=dict(inp.attributes),
        citations=list(inp.citations or []),
        created_via=_AgentVia,
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
    )
    repo.insert(issue)
    return (
        {"issue_id": issue.id, "label": issue.label, "severity": issue.severity.value},
        [{"type": "draft_issue_added", **_issue_payload(issue)}],
    )


class _ResolveIssueInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    issue_id: str
    resolution_notes: str = Field(
        description="Free-text explanation of how the issue was addressed."
    )
    source_doc_ids: list[str] = Field(
        description=(
            "Required (Slice H.3): IDs of one or more documents/files that "
            "RESOLVE this issue. resolve_issue is now scoped to "
            "document-driven resolutions only — for status changes that "
            "aren't backed by a file, call update_issue instead."
        )
    )


async def _resolve_issue(ctx: ToolContext, inp: _ResolveIssueInput) -> ToolReturn:
    if not inp.source_doc_ids:
        return (
            {
                "error": (
                    "resolve_issue requires source_doc_ids — a non-empty "
                    "list of documents/files that resolved this issue. "
                    "If you want to change status without referencing a "
                    "file, use update_issue."
                )
            },
            [],
        )
    repo = IssuesRepo(ctx.conn)
    drafts = repo.list_drafts(ctx.session_id)
    own_pure_add = next(
        (
            d
            for d in drafts
            if d.id == inp.issue_id
            and d.draft_session_id == ctx.session_id
            and d.draft_replaces_id is None
            and not d.draft_pending_delete
        ),
        None,
    )
    if own_pure_add is not None:
        merged_doc_ids = list({*own_pure_add.source_doc_ids, *inp.source_doc_ids})
        updated = own_pure_add.model_copy(
            update={
                "status": IssueStatus.RESOLVED,
                "resolution_notes": inp.resolution_notes,
                "source_doc_ids": merged_doc_ids,
                "updated_at": _now(),
            }
        )
        ctx.conn.execute("DELETE FROM issues WHERE id = ?", [own_pure_add.id])
        repo.insert(updated)
        return (
            {"issue_id": updated.id, "applied": "in_place_pure_add"},
            [{"type": "draft_issue_updated", **_issue_payload(updated)}],
        )

    try:
        original = repo.get(inp.issue_id)
    except Exception:
        return ({"error": f"issue {inp.issue_id!r} not found"}, [])
    if original.deleted_at is not None:
        return ({"error": f"issue {inp.issue_id!r} is already deleted"}, [])
    if original.draft_session_id is not None and original.draft_session_id != ctx.session_id:
        return ({"error": f"issue {inp.issue_id!r} owned by another session's draft"}, [])

    existing = _existing_session_draft_for(drafts, ctx.session_id, inp.issue_id)
    base = existing if existing is not None else original
    merged_doc_ids = list({*base.source_doc_ids, *inp.source_doc_ids})
    overlay = base.model_copy(
        update={
            "status": IssueStatus.RESOLVED,
            "resolution_notes": inp.resolution_notes,
            "source_doc_ids": merged_doc_ids,
            "updated_at": _now(),
        }
    )
    if existing is not None:
        ctx.conn.execute("DELETE FROM issues WHERE id = ?", [existing.id])
        repo.insert(overlay)
        return (
            {"issue_id": original.id, "applied": "in_place_replacement"},
            [{"type": "draft_issue_updated", **_issue_payload(overlay)}],
        )

    ts = _now()
    replacement = Issue(
        id=new_id(),
        scene_id=original.scene_id,
        label=original.label,
        severity=original.severity,
        status=IssueStatus.RESOLVED,
        description=original.description,
        anchored_entity_ids=list(original.anchored_entity_ids),
        anchored_relation_ids=list(original.anchored_relation_ids),
        source_doc_ids=merged_doc_ids,
        resolution_notes=inp.resolution_notes,
        citations=list(original.citations),
        created_via=_AgentVia,
        attributes=dict(original.attributes),
        tags=list(original.tags),
        extra=dict(original.extra),
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
        draft_replaces_id=original.id,
    )
    repo.insert(replacement)
    return (
        {"issue_id": original.id, "applied": "new_replacement_draft"},
        [{"type": "draft_issue_updated", **_issue_payload(replacement)}],
    )


# -----------------------------------------------------------------------------
# update_issue (Slice H.3) — generic state changes that don't imply
# document-backed resolution. resolve_issue stays scoped to "this issue
# was resolved by document(s)"; everything else (severity adjustment,
# label cleanup, status → in_progress, description edits) goes here.
# -----------------------------------------------------------------------------


class _UpdateIssueInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    issue_id: str
    label: str | None = None
    severity: _SeverityLit | None = None
    status: _IssueStatusLit | None = Field(
        default=None,
        description=(
            "Set status WITHOUT requiring a source_doc_ids reference. "
            "Use this for `in_progress` or `open` transitions, or for "
            "`resolved` only when the resolution is NOT document-driven "
            "(prefer resolve_issue when documents back the resolution)."
        ),
    )
    description: str | None = None
    anchored_entity_ids: list[str] | None = Field(
        default=None,
        description=(
            "Replace the entity-anchor list. Pass the FULL desired list "
            "(union semantics aren't supported). " + _ANCHORED_ENTITY_IDS_DESC
        ),
    )
    anchored_relation_ids: list[str] | None = Field(
        default=None,
        description=(
            "Replace the relation-anchor list. Pass the FULL desired list "
            "(union semantics aren't supported). " + _ANCHORED_RELATION_IDS_DESC
        ),
    )
    source_doc_ids: list[str] | None = Field(
        default=None,
        description=(
            "Optional attachment/document ids that additionally support this issue. "
            "When provided, values are merged with existing source_doc_ids."
        ),
    )
    resolution_notes: str | None = Field(
        default=None,
        description=("Set or replace the resolution_notes field. " + _RESOLUTION_NOTES_DESC),
    )
    attributes: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Merge/update structured metadata. Use this to add or replace "
            "attributes.policy_tools for the policy-tool-first issue chain "
            "without wiping unrelated attributes."
        ),
    )
    citations: list[Citation] | None = Field(default=None, description=_CITATIONS_DESC)


async def _update_issue(ctx: ToolContext, inp: _UpdateIssueInput) -> ToolReturn:
    resolved_anchored_entity_ids = None
    if inp.anchored_entity_ids is not None:
        resolved_anchored_entity_ids, missing_entity_ids = _resolve_issue_anchor_entity_ids(
            ctx, list(inp.anchored_entity_ids)
        )
        if missing_entity_ids:
            return ({"error": f"unknown anchored entities: {missing_entity_ids}"}, [])
    resolved_anchored_relation_ids = None
    if inp.anchored_relation_ids is not None:
        resolved_anchored_relation_ids, missing_relation_ids = _resolve_issue_anchor_relation_ids(
            ctx, list(inp.anchored_relation_ids)
        )
        if missing_relation_ids:
            return ({"error": f"unknown anchored relations: {missing_relation_ids}"}, [])
    repo = IssuesRepo(ctx.conn)
    drafts = repo.list_drafts(ctx.session_id)
    own_pure_add = next(
        (
            d
            for d in drafts
            if d.id == inp.issue_id
            and d.draft_session_id == ctx.session_id
            and d.draft_replaces_id is None
            and not d.draft_pending_delete
        ),
        None,
    )

    def _patch(model_cls: type[Issue], base_issue: Issue) -> Issue:
        return base_issue.model_copy(
            update={
                "label": inp.label if inp.label is not None else base_issue.label,
                "severity": (Severity(inp.severity) if inp.severity else base_issue.severity),
                "status": (IssueStatus(inp.status) if inp.status else base_issue.status),
                "description": (
                    inp.description if inp.description is not None else base_issue.description
                ),
                "anchored_entity_ids": (
                    resolved_anchored_entity_ids
                    if resolved_anchored_entity_ids is not None
                    else list(base_issue.anchored_entity_ids)
                ),
                "anchored_relation_ids": (
                    resolved_anchored_relation_ids
                    if resolved_anchored_relation_ids is not None
                    else list(base_issue.anchored_relation_ids)
                ),
                "source_doc_ids": (
                    list(dict.fromkeys([*base_issue.source_doc_ids, *inp.source_doc_ids]))
                    if inp.source_doc_ids is not None
                    else list(base_issue.source_doc_ids)
                ),
                "resolution_notes": (
                    inp.resolution_notes
                    if inp.resolution_notes is not None
                    else base_issue.resolution_notes
                ),
                "attributes": (
                    {**dict(base_issue.attributes), **dict(inp.attributes)}
                    if inp.attributes is not None
                    else dict(base_issue.attributes)
                ),
                "citations": (
                    list(inp.citations) if inp.citations is not None else list(base_issue.citations)
                ),
                "updated_at": _now(),
            }
        )

    if own_pure_add is not None:
        updated = _patch(Issue, own_pure_add)
        ctx.conn.execute("DELETE FROM issues WHERE id = ?", [own_pure_add.id])
        repo.insert(updated)
        return (
            {"issue_id": updated.id, "applied": "in_place_pure_add"},
            [{"type": "draft_issue_updated", **_issue_payload(updated)}],
        )

    try:
        original = repo.get(inp.issue_id)
    except Exception:
        return ({"error": f"issue {inp.issue_id!r} not found"}, [])
    if original.deleted_at is not None:
        return ({"error": f"issue {inp.issue_id!r} is already deleted"}, [])
    if original.draft_session_id is not None and original.draft_session_id != ctx.session_id:
        return (
            {"error": f"issue {inp.issue_id!r} owned by another session's draft"},
            [],
        )

    existing = _existing_session_draft_for(drafts, ctx.session_id, inp.issue_id)
    base = existing if existing is not None else original
    overlay = _patch(Issue, base)
    if existing is not None:
        ctx.conn.execute("DELETE FROM issues WHERE id = ?", [existing.id])
        repo.insert(overlay)
        return (
            {"issue_id": original.id, "applied": "in_place_replacement"},
            [{"type": "draft_issue_updated", **_issue_payload(overlay)}],
        )

    ts = _now()
    replacement = Issue(
        id=new_id(),
        scene_id=original.scene_id,
        label=overlay.label,
        severity=overlay.severity,
        status=overlay.status,
        description=overlay.description,
        anchored_entity_ids=list(overlay.anchored_entity_ids),
        anchored_relation_ids=list(overlay.anchored_relation_ids),
        source_doc_ids=list(overlay.source_doc_ids),
        resolution_notes=overlay.resolution_notes,
        citations=list(overlay.citations),
        created_via=_AgentVia,
        attributes=dict(overlay.attributes),
        tags=list(original.tags),
        extra=dict(original.extra),
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
        draft_replaces_id=original.id,
    )
    repo.insert(replacement)
    return (
        {"issue_id": original.id, "applied": "new_replacement_draft"},
        [{"type": "draft_issue_updated", **_issue_payload(replacement)}],
    )


# -----------------------------------------------------------------------------
# Solution tools
# -----------------------------------------------------------------------------


class _AddSolutionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    issue_id: str = Field(description="The issue this solution addresses.")
    label: str
    description: str | None = None
    source_doc_ids: list[str] = Field(
        default_factory=list,
        description=(
            "IDs of attachments/documents that proposed this solution "
            "(Agent-1). REQUIRED whenever the solution was suggested by, "
            "or distilled from, a file the user uploaded — pass the "
            "attachment id(s) returned by `list_attachments`. Leave "
            "empty only for solutions you author from general reasoning."
        ),
    )
    citations: list[Citation] | None = Field(default=None, description=_CITATIONS_DESC)


async def _add_solution(ctx: ToolContext, inp: _AddSolutionInput) -> ToolReturn:
    # Validate issue exists in current session view.
    issue_repo = IssuesRepo(ctx.conn)
    repo = SolutionsRepo(ctx.conn)
    issue_drafts = issue_repo.list_drafts(ctx.session_id)
    visible_issues = merge_session_view(issue_repo.list_by_scene(ctx.scene_id), issue_drafts)
    replacement_by_original = {
        d.draft_replaces_id: d
        for d in issue_drafts
        if d.draft_replaces_id is not None and not d.draft_pending_delete
    }
    candidate_issue_id = inp.issue_id
    visible_issue_ids = {i.id for i in visible_issues}
    visible_issue_ids.update(replacement_by_original)
    if candidate_issue_id not in visible_issue_ids:
        try:
            referenced_solution = repo.get(candidate_issue_id)
        except RepoNotFoundError:
            return ({"error": f"issue {inp.issue_id!r} not found in current scene"}, [])
        if (
            referenced_solution.deleted_at is None
            and referenced_solution.issue_id in visible_issue_ids
        ):
            candidate_issue_id = referenced_solution.issue_id
        else:
            return ({"error": f"issue {inp.issue_id!r} not found in current scene"}, [])

    stable_issue_id = candidate_issue_id
    if candidate_issue_id in replacement_by_original:
        stable_issue_id = candidate_issue_id
    else:
        matched = next((i for i in visible_issues if i.id == candidate_issue_id), None)
        if matched is not None and matched.draft_replaces_id is not None:
            stable_issue_id = matched.draft_replaces_id

    ts = _now()
    sol = Solution(
        id=new_id(),
        issue_id=stable_issue_id,
        label=inp.label,
        description=inp.description,
        status="proposed",
        source_doc_ids=list(inp.source_doc_ids),
        citations=list(inp.citations or []),
        created_via=_AgentVia,
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
    )
    repo.insert(sol)
    return (
        {"solution_id": sol.id, "label": sol.label},
        [{"type": "draft_solution_added", **_solution_payload(sol)}],
    )


class _UpdateSolutionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    solution_id: str
    label: str | None = None
    description: str | None = None
    status: str | None = Field(
        default=None,
        description="proposed / adopted / rejected — free text, no enum constraint yet.",
    )
    source_doc_ids: list[str] | None = Field(
        default=None,
        description=(
            "Optional: replace the source document anchor list. Pass "
            "the full desired list — values UNION semantics aren't "
            "applied here (use add_solution if you want to start "
            "fresh). Leave None to keep the existing list intact."
        ),
    )
    citations: list[Citation] | None = Field(default=None, description=_CITATIONS_DESC)


def _solution_doc_ids(inp_value: list[str] | None, fallback: list[str]) -> list[str]:
    return list(inp_value) if inp_value is not None else list(fallback)


async def _update_solution(ctx: ToolContext, inp: _UpdateSolutionInput) -> ToolReturn:
    repo = SolutionsRepo(ctx.conn)
    drafts = repo.list_drafts(ctx.session_id)
    own_pure_add = next(
        (
            d
            for d in drafts
            if d.id == inp.solution_id
            and d.draft_session_id == ctx.session_id
            and d.draft_replaces_id is None
            and not d.draft_pending_delete
        ),
        None,
    )
    if own_pure_add is not None:
        updated = own_pure_add.model_copy(
            update={
                "label": inp.label if inp.label is not None else own_pure_add.label,
                "description": (
                    inp.description if inp.description is not None else own_pure_add.description
                ),
                "status": inp.status if inp.status is not None else own_pure_add.status,
                "source_doc_ids": _solution_doc_ids(
                    inp.source_doc_ids, own_pure_add.source_doc_ids
                ),
                "citations": (
                    list(inp.citations)
                    if inp.citations is not None
                    else list(own_pure_add.citations)
                ),
                "updated_at": _now(),
            }
        )
        ctx.conn.execute("DELETE FROM solutions WHERE id = ?", [own_pure_add.id])
        repo.insert(updated)
        return (
            {"solution_id": updated.id, "applied": "in_place_pure_add"},
            [{"type": "draft_solution_updated", **_solution_payload(updated)}],
        )

    try:
        original = repo.get(inp.solution_id)
    except Exception:
        return ({"error": f"solution {inp.solution_id!r} not found"}, [])
    if original.deleted_at is not None:
        return ({"error": f"solution {inp.solution_id!r} is already deleted"}, [])
    if original.draft_session_id is not None and original.draft_session_id != ctx.session_id:
        return (
            {"error": f"solution {inp.solution_id!r} owned by another session's draft"},
            [],
        )

    existing = _existing_session_draft_for(drafts, ctx.session_id, inp.solution_id)
    base = existing if existing is not None else original
    overlay = base.model_copy(
        update={
            "label": inp.label if inp.label is not None else base.label,
            "description": (inp.description if inp.description is not None else base.description),
            "status": inp.status if inp.status is not None else base.status,
            "source_doc_ids": _solution_doc_ids(inp.source_doc_ids, base.source_doc_ids),
            "citations": (
                list(inp.citations) if inp.citations is not None else list(base.citations)
            ),
            "updated_at": _now(),
        }
    )
    if existing is not None:
        ctx.conn.execute("DELETE FROM solutions WHERE id = ?", [existing.id])
        repo.insert(overlay)
        return (
            {"solution_id": original.id, "applied": "in_place_replacement"},
            [{"type": "draft_solution_updated", **_solution_payload(overlay)}],
        )

    ts = _now()
    replacement = Solution(
        id=new_id(),
        issue_id=original.issue_id,
        label=overlay.label,
        description=overlay.description,
        status=overlay.status,
        source_doc_ids=list(overlay.source_doc_ids),
        citations=list(overlay.citations),
        created_via=_AgentVia,
        attributes=dict(original.attributes),
        tags=list(original.tags),
        extra=dict(original.extra),
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
        draft_replaces_id=original.id,
    )
    repo.insert(replacement)
    return (
        {"solution_id": original.id, "applied": "new_replacement_draft"},
        [{"type": "draft_solution_updated", **_solution_payload(replacement)}],
    )


class _DeleteSolutionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    solution_id: str


async def _delete_solution(ctx: ToolContext, inp: _DeleteSolutionInput) -> ToolReturn:
    repo = SolutionsRepo(ctx.conn)
    drafts = repo.list_drafts(ctx.session_id)
    own_pure_add = next(
        (
            d
            for d in drafts
            if d.id == inp.solution_id
            and d.draft_session_id == ctx.session_id
            and d.draft_replaces_id is None
            and not d.draft_pending_delete
        ),
        None,
    )
    if own_pure_add is not None:
        ctx.conn.execute("DELETE FROM solutions WHERE id = ?", [own_pure_add.id])
        return (
            {"solution_id": own_pure_add.id, "applied": "deleted_pure_add"},
            [{"type": "draft_solution_deleted", "id": own_pure_add.id}],
        )

    try:
        original = repo.get(inp.solution_id)
    except Exception:
        return ({"error": f"solution {inp.solution_id!r} not found"}, [])
    if original.deleted_at is not None:
        return ({"error": f"solution {inp.solution_id!r} is already deleted"}, [])
    if original.draft_session_id is not None and original.draft_session_id != ctx.session_id:
        return ({"error": f"solution {inp.solution_id!r} owned by another session's draft"}, [])

    existing = _existing_session_draft_for(drafts, ctx.session_id, inp.solution_id)
    if existing is not None:
        ctx.conn.execute("DELETE FROM solutions WHERE id = ?", [existing.id])

    ts = _now()
    tomb = Solution(
        id=new_id(),
        issue_id=original.issue_id,
        label=original.label,
        description=original.description,
        status=original.status,
        source_doc_ids=list(original.source_doc_ids),
        citations=list(original.citations),
        created_via=_AgentVia,
        attributes=dict(original.attributes),
        tags=list(original.tags),
        extra=dict(original.extra),
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
        draft_replaces_id=original.id,
        draft_pending_delete=True,
    )
    repo.insert(tomb)
    return (
        {"solution_id": original.id, "applied": "tombstoned"},
        [{"type": "draft_solution_deleted", "id": original.id}],
    )


# -----------------------------------------------------------------------------
# Evidence / Fact tools
# -----------------------------------------------------------------------------


class _AddFactInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact_type: _FactTypeLit = Field(
        description=(
            "metric_observation=数值/比例/金额; mechanism_evidence=机制/规则/流程; "
            "case_example=具体赔付或落地案例; source_note=其它重要定性事实。"
        )
    )
    subject_label: str = Field(description="事实主体,优先使用已有图谱节点 label。")
    predicate: str | None = Field(default=None, description="事实谓词,如 参保率/赔付率/运营成本上限。")
    object_text: str = Field(description="保留原始口径的事实陈述,必须可被 citation 支撑。")
    metric_key: str | None = Field(default=None, description="可选标准化指标 key,如 enrollment_rate。")
    value: float | None = Field(default=None, description="可解析数值;无法干净解析时留空。")
    value_text: str | None = Field(default=None, description="原始数值字符串,如 95.4%、6.2亿元。")
    unit: str | None = None
    time_period: str | None = None
    geography: str | None = None
    material_type: str | None = Field(
        default=None, description="policy / interview / meeting / literature / other"
    )
    confidence: _FactConfidenceLit = "direct"
    description: str | None = None
    source_doc_ids: list[str] = Field(
        default_factory=list,
        description="附件/document ids。文档事实必须非空。",
    )
    linked_entity_ids: list[str] = Field(default_factory=list)
    linked_relation_ids: list[str] = Field(default_factory=list)
    linked_issue_ids: list[str] = Field(default_factory=list)
    linked_solution_ids: list[str] = Field(default_factory=list)
    attributes: dict[str, Any] = Field(
        default_factory=dict,
        description="结构化扩展。无法关联图谱 id 时必须设置 unlinked_reason。",
    )
    tags: list[str] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)
    citations: list[Citation] = Field(default_factory=list)


def _visible_fact_link_ids(ctx: ToolContext) -> dict[str, set[str]]:
    entity_repo = EntitiesRepo(ctx.conn)
    relation_repo = RelationsRepo(ctx.conn)
    issue_repo = IssuesRepo(ctx.conn)
    solution_repo = SolutionsRepo(ctx.conn)
    entity_ids = {e.id for e in merge_session_view(entity_repo.list_alive(), entity_repo.list_drafts(ctx.session_id))}
    relation_ids = {
        r.id
        for r in merge_session_view(
            relation_repo.list_by_scene(ctx.scene_id),
            relation_repo.list_drafts(ctx.session_id),
        )
    }
    issue_ids = {
        i.id
        for i in merge_session_view(
            issue_repo.list_by_scene(ctx.scene_id),
            issue_repo.list_drafts(ctx.session_id),
        )
    }
    solution_ids = {s.id for s in solution_repo.list_alive_by_scene(ctx.scene_id)}
    solution_ids.update(s.id for s in solution_repo.list_drafts(ctx.session_id))
    return {
        "entity": entity_ids,
        "relation": relation_ids,
        "issue": issue_ids,
        "solution": solution_ids,
    }


def _validate_fact_input(ctx: ToolContext, inp: _AddFactInput) -> str | None:
    if not inp.source_doc_ids:
        return "add_fact requires source_doc_ids"
    if not inp.citations:
        return "add_fact requires citations"
    linked_count = (
        len(inp.linked_entity_ids)
        + len(inp.linked_relation_ids)
        + len(inp.linked_issue_ids)
        + len(inp.linked_solution_ids)
    )
    if linked_count == 0 and not inp.attributes.get("unlinked_reason"):
        return "add_fact requires at least one linked_*_ids value or attributes.unlinked_reason"
    visible = _visible_fact_link_ids(ctx)
    unknown = {
        "linked_entity_ids": [item for item in inp.linked_entity_ids if item not in visible["entity"]],
        "linked_relation_ids": [
            item for item in inp.linked_relation_ids if item not in visible["relation"]
        ],
        "linked_issue_ids": [item for item in inp.linked_issue_ids if item not in visible["issue"]],
        "linked_solution_ids": [
            item for item in inp.linked_solution_ids if item not in visible["solution"]
        ],
    }
    unknown = {key: items for key, items in unknown.items() if items}
    if unknown:
        return f"add_fact references unknown linked ids: {unknown}"
    return None


def _find_duplicate_fact(ctx: ToolContext, inp: _AddFactInput) -> EvidenceFact | None:
    repo = EvidenceFactsRepo(ctx.conn)
    target = fact_fingerprint_from_fields(
        scene_id=ctx.scene_id,
        fact_type=inp.fact_type,
        subject_label=inp.subject_label,
        predicate=inp.predicate,
        object_text=inp.object_text,
    )
    candidates = [
        *repo.list_by_scene(ctx.scene_id),
        *repo.list_drafts(ctx.session_id),
    ]
    for existing in candidates:
        if existing.draft_pending_delete:
            continue
        current = fact_fingerprint_from_fields(
            scene_id=existing.scene_id,
            fact_type=existing.fact_type,
            subject_label=existing.subject_label,
            predicate=existing.predicate,
            object_text=existing.object_text,
        )
        if current == target:
            return existing
    return None


async def _add_fact(ctx: ToolContext, inp: _AddFactInput) -> ToolReturn:
    validation_error = _validate_fact_input(ctx, inp)
    if validation_error:
        return ({"error": validation_error}, [])
    duplicate = _find_duplicate_fact(ctx, inp)
    if duplicate is not None:
        return (
            {
                "skipped": True,
                "reason": "duplicate_fact",
                "existing_fact_id": duplicate.id,
            },
            [
                {
                    "type": "draft_fact_duplicate_skipped",
                    "existing_fact_id": duplicate.id,
                    "subject_label": inp.subject_label,
                    "predicate": inp.predicate,
                    "object_text": inp.object_text,
                }
            ],
        )
    ts = _now()
    fact = EvidenceFact(
        id=new_id(),
        scene_id=ctx.scene_id,
        fact_type=inp.fact_type,
        subject_label=inp.subject_label,
        predicate=inp.predicate,
        object_text=inp.object_text,
        metric_key=inp.metric_key,
        value=inp.value,
        value_text=inp.value_text,
        unit=inp.unit,
        time_period=inp.time_period,
        geography=inp.geography,
        material_type=inp.material_type,
        confidence=inp.confidence,
        description=inp.description,
        source_doc_ids=list(inp.source_doc_ids),
        linked_entity_ids=list(inp.linked_entity_ids),
        linked_relation_ids=list(inp.linked_relation_ids),
        linked_issue_ids=list(inp.linked_issue_ids),
        linked_solution_ids=list(inp.linked_solution_ids),
        created_via=_AgentVia,
        attributes=dict(inp.attributes),
        tags=list(inp.tags),
        extra=dict(inp.extra),
        citations=list(inp.citations),
        created_at=ts,
        updated_at=ts,
        draft_session_id=ctx.session_id,
    )
    EvidenceFactsRepo(ctx.conn).insert(fact)
    return (
        {"fact_id": fact.id, "label": fact.subject_label, "fact_type": fact.fact_type},
        [{"type": "draft_fact_added", **_fact_payload(fact)}],
    )


# -----------------------------------------------------------------------------
# Registration
# -----------------------------------------------------------------------------


REGISTERED_WRITE_TOOLS: list[ToolDefinition] = [
    ToolDefinition(
        name="add_entity",
        description=(
            "Create a new ACTOR entity in the current scene as a draft. "
            "Actors are persons, organizations, agencies — anything with "
            "agency. For non-actor nodes (政策工具 / 保险产品 / 数字平台 / "
            "基础设施) use add_artifact instead. The new row is invisible "
            "to other users until the user commits this conversation's "
            "drafts."
        ),
        input_schema=_AddEntityInput,
        handler=_add_entity,
    ),
    ToolDefinition(
        name="update_entity",
        description=(
            "Update fields on an existing entity (committed or "
            "this-conversation's draft). Only fields you pass are changed; "
            "omitted fields keep their current value."
        ),
        input_schema=_UpdateEntityInput,
        handler=_update_entity,
    ),
    ToolDefinition(
        name="delete_entity",
        description=(
            "Mark an entity for deletion in this conversation's draft. "
            "Cascades to all relations touching it (they're tombstoned "
            "too). Original is preserved until the user commits."
        ),
        input_schema=_DeleteEntityInput,
        handler=_delete_entity,
    ),
    ToolDefinition(
        name="link_sub_entity",
        description=(
            "Nest a more-specific child entity under an abstract parent "
            "entity. Use when a previously-abstract actor (e.g. '大型跨国"
            "药企') is later resolved to a specific instance (e.g. '辉瑞'): "
            "create / locate the child via add_entity / find_entities first, "
            "then call link_sub_entity to attach. Idempotent — already-"
            "linked children no-op."
        ),
        input_schema=_LinkSubEntityInput,
        handler=_link_sub_entity,
    ),
    ToolDefinition(
        name="unlink_sub_entity",
        description=(
            "Remove a child entity from a parent's sub_entity_ids list. "
            "Idempotent — unlinking a non-member no-ops. Does NOT delete "
            "the child entity itself; use delete_entity for that."
        ),
        input_schema=_UnlinkSubEntityInput,
        handler=_unlink_sub_entity,
    ),
    ToolDefinition(
        name="add_artifact",
        description=(
            "Create a NON-ACTOR node — a policy artifact (instrument) or "
            "digital platform / infrastructure (platform). Use when the "
            "node has no agency: it is something actors create, wield, "
            "or inhabit. Examples: 惠民保 (instrument), 创新药目录 "
            "(instrument), 处方流转平台 (platform), 追溯码体系 (platform). "
            "For human/organizational subjects with agency, use add_entity."
        ),
        input_schema=_AddArtifactInput,
        handler=_add_artifact,
    ),
    ToolDefinition(
        name="update_artifact",
        description=(
            "Update label / description / aliases / sub_entity_ids on an "
            "instrument or platform node. The node's kind is fixed at "
            "creation — cannot be flipped to actor by this tool. To "
            "re-classify, delete and recreate via the correct add_* tool."
        ),
        input_schema=_UpdateArtifactInput,
        handler=_update_artifact,
    ),
    ToolDefinition(
        name="add_relation",
        description=(
            "Create a relation between two entities. `src` and `dst` "
            "accept either an entity_id or its label/alias; lookup resolves "
            "in the current session's view. The endpoints must already "
            "exist — this tool will not auto-create entities."
        ),
        input_schema=_AddRelationInput,
        handler=_add_relation,
    ),
    ToolDefinition(
        name="update_relation",
        description="Update fields on an existing relation. Source/destination cannot be changed (delete + add for endpoint changes).",
        input_schema=_UpdateRelationInput,
        handler=_update_relation,
    ),
    ToolDefinition(
        name="delete_relation",
        description="Mark a relation for deletion in this conversation's draft.",
        input_schema=_DeleteRelationInput,
        handler=_delete_relation,
    ),
    ToolDefinition(
        name="add_group",
        description=(
            "Create a dashed-boundary group enclosing existing entities. "
            "All `member_node_ids` must already exist (committed or "
            "drafts in this session)."
        ),
        input_schema=_AddGroupInput,
        handler=_add_group,
    ),
    ToolDefinition(
        name="update_group",
        description="Update label / semantic_type / membership / description on an existing group.",
        input_schema=_UpdateGroupInput,
        handler=_update_group,
    ),
    ToolDefinition(
        name="delete_group",
        description="Mark a group for deletion in this conversation's draft. Member entities are unaffected.",
        input_schema=_DeleteGroupInput,
        handler=_delete_group,
    ),
    ToolDefinition(
        name="add_issue",
        description=(
            "Record a policy-implementation problem in the current scene. "
            "Issues anchor to entities/relations and surface in the "
            "right-side issue panel for human review.\n\n"
            "When extracting an issue from a document/attachment, you "
            "MUST fill *all four* contextual fields, not just label + "
            "severity:\n"
            "  • `anchored_entity_ids` — actor(s) the problem is about\n"
            "  • `anchored_relation_ids` — flow/edge the problem is "
            "about (use BOTH lists when the doc names parties AND the "
            "interaction; e.g. '保司无法直接结算给药企' anchors the "
            "保司 entity, the 药企 entity, AND the 资金流 relation)\n"
            "  • `resolution_notes` — any reform/pilot/proposed remedy "
            "the source mentions for this issue (don't change status)\n"
            "  • `citations` — the literal source snippet(s) that back "
            "the assertion (Cite-1 contract — see field doc)\n"
            "An issue without citations + anchors is a half-record and "
            "the analyst can't trust or follow it back to the source."
        ),
        input_schema=_AddIssueInput,
        handler=_add_issue,
    ),
    ToolDefinition(
        name="update_issue",
        description=(
            "Update an issue's label / severity / status / description / "
            "anchored_entity_ids / anchored_relation_ids / "
            "resolution_notes WITHOUT implying document-backed "
            "resolution. Use this when re-reading the doc surfaces extra "
            "anchors or reform notes you missed on the first pass — "
            "pass the FULL replacement list for `anchored_*_ids`. For "
            "open ↔ in_progress transitions, severity reclassification, "
            "or label/description edits this is also the right tool. "
            "For document-driven resolution (status → resolved with a "
            "source_doc_ids reference), use resolve_issue instead."
        ),
        input_schema=_UpdateIssueInput,
        handler=_update_issue,
    ),
    ToolDefinition(
        name="resolve_issue",
        description=(
            "Mark an issue as resolved BY one or more documents/files. "
            "Required `source_doc_ids` is what makes this tool different "
            "from update_issue: it asserts the resolution is backed by "
            "uploaded material in this scene (e.g. a policy document the "
            "user attached that addresses the issue). For status changes "
            "without a document, call update_issue. For a structured "
            "resolution proposal, prefer add_solution."
        ),
        input_schema=_ResolveIssueInput,
        handler=_resolve_issue,
    ),
    ToolDefinition(
        name="add_solution",
        description=(
            "Propose a structured solution for a specific issue. Solutions "
            "are first-class rows that a human can later mark as adopted "
            "or rejected, separately from the issue's own status."
        ),
        input_schema=_AddSolutionInput,
        handler=_add_solution,
    ),
    ToolDefinition(
        name="update_solution",
        description="Update label / description / status on an existing solution.",
        input_schema=_UpdateSolutionInput,
        handler=_update_solution,
    ),
    ToolDefinition(
        name="delete_solution",
        description="Mark a solution for deletion in this conversation's draft.",
        input_schema=_DeleteSolutionInput,
        handler=_delete_solution,
    ),
    ToolDefinition(
        name="add_fact",
        description=(
            "Add a traceable Evidence/Fact row in this conversation's draft. "
            "Use this for concrete metrics, mechanism details, and claim/payment "
            "cases that should support reports without becoming graph nodes. "
            "Every fact from a source file must include source_doc_ids and citations, "
            "and should link to known entity/relation/issue/solution ids whenever possible."
        ),
        input_schema=_AddFactInput,
        handler=_add_fact,
    ),
]


def register_write_tools() -> None:
    for td in REGISTERED_WRITE_TOOLS:
        if td.name in tool_registry.names():
            continue
        tool_registry.register(td)


register_write_tools()
