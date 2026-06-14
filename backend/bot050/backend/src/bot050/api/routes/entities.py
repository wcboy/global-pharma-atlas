"""/api/entities — global entity CRUD; scene filter via ?scene_id=."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response

from bot050.alignment.pairwise import DEFAULT_FUZZY_THRESHOLD
from bot050.api.dependencies import get_conn
from bot050.api.errors import BadRequestError, NotFoundError
from bot050.api.scene_guard import assert_scene_alive
from bot050.api.schemas.common import ListResponse
from bot050.api.schemas.entities import (
    EntityBatchCreate,
    EntityBatchResponse,
    EntityCreate,
    EntityRead,
    EntityReadDetail,
    EntityUpdate,
    EntityVerifyRequest,
)
from bot050.api.schemas.entity_merge import (
    MergeCandidateRead,
    MergeCandidatesResponse,
    MergeRequest,
    MergeResultRead,
)
from bot050.persistence.ids import new_id
from bot050.persistence.models import Entity
from bot050.persistence.repositories.actor_types import ActorTypesRepo
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound
from bot050.persistence.repositories.commits import make_manual_commit
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.issues import IssuesRepo
from bot050.persistence.repositories.narratives import NarrativesRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.types import ACTOR_KIND_ACTOR_TYPES, ActorType, NodeKind, ParentType
from bot050.services.entity_merge import find_merge_candidates, merge_entities
from bot050.services.graph_service import GraphService

if TYPE_CHECKING:
    import duckdb

router = APIRouter(prefix="/api/entities", tags=["entities"])

ConnDep = Annotated["duckdb.DuckDBPyConnection", Depends(get_conn)]


def _assert_actor_type_exists(conn: duckdb.DuckDBPyConnection, actor_type: str) -> None:
    try:
        ActorTypesRepo(conn).get(actor_type)
    except RepoNotFound as exc:
        raise NotFoundError(
            "ACTOR_TYPE_NOT_FOUND", f"actor_type {actor_type!r} is not a registered type"
        ) from exc


from bot050.api.mappers import entity_to_read as _to_read  # noqa: E402


def _is_postprocess_category_parent(entity: Entity) -> bool:
    return entity.attributes.get("postprocess_role") == "category_parent"


def _json_object(value: object) -> dict[str, object]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _scene_entity_ids(conn: duckdb.DuckDBPyConnection, scene_id: str) -> set[str]:
    ids: set[str] = set()
    rel_rows = conn.execute(
        """
        SELECT src_id, dst_id
        FROM relations
        WHERE list_contains(scene_ids, ?)
          AND deleted_at IS NULL
          AND draft_session_id IS NULL
        """,
        [scene_id],
    ).fetchall()
    for src_id, dst_id in rel_rows:
        ids.add(str(src_id))
        ids.add(str(dst_id))

    issue_rows = conn.execute(
        """
        SELECT anchored_entity_ids
        FROM issues
        WHERE scene_id = ?
          AND deleted_at IS NULL
          AND draft_session_id IS NULL
        """,
        [scene_id],
    ).fetchall()
    for (anchored_entity_ids,) in issue_rows:
        ids.update(_string_list(anchored_entity_ids))

    postprocess_rows = conn.execute(
        """
        SELECT id, attributes, sub_entity_ids
        FROM entities
        WHERE deleted_at IS NULL
          AND draft_session_id IS NULL
        """,
    ).fetchall()
    for entity_id, raw_attributes, raw_sub_entity_ids in postprocess_rows:
        attributes = _json_object(raw_attributes)
        if attributes.get("postprocess_role") == "category_parent":
            continue
        postprocess_scene_ids = _string_list(attributes.get("postprocess_scene_ids"))
        if scene_id not in postprocess_scene_ids:
            continue
        ids.add(str(entity_id))
        child_ids_by_scene = attributes.get("postprocess_child_ids_by_scene")
        if isinstance(child_ids_by_scene, dict) and scene_id in child_ids_by_scene:
            ids.update(_string_list(child_ids_by_scene.get(scene_id)))
        else:
            ids.update(_string_list(raw_sub_entity_ids))
    return ids


def _compact_entity_read(entity: EntityRead) -> EntityRead:
    return entity.model_copy(update={"source_refs": [], "citations": []})


def _validate_kind_actor_type_combo(node_kind: NodeKind, actor_type: str) -> None:
    """NodeKind refactor — when `node_kind = actor`, actor_type must be
    one of the 10 actor categories (instrument/platform are legacy and
    excluded). When kind is instrument/platform, actor_type must be
    'other' per the §9 Q2 decision."""
    if node_kind == NodeKind.ACTOR:
        try:
            at_enum = ActorType(actor_type)
        except ValueError:
            return  # unknown actor_type values (custom:* etc.) are not gated here
        if at_enum not in ACTOR_KIND_ACTOR_TYPES:
            from bot050.api.errors import BadRequestError

            raise BadRequestError(
                "ACTOR_TYPE_NOT_VALID_FOR_KIND",
                f"actor_type {actor_type!r} is a legacy placeholder "
                f"(use node_kind={actor_type!r} instead) — the actor kind "
                "expects one of: government, payer, provider, supplier, "
                "patient, intermediary, association, charity, media, other",
            )
    else:
        if actor_type != ActorType.OTHER.value:
            from bot050.api.errors import BadRequestError

            raise BadRequestError(
                "ACTOR_TYPE_REQUIRED_OTHER_FOR_NON_ACTOR",
                f"node_kind={node_kind.value!r} requires actor_type='other' "
                f"(got {actor_type!r}). non-actor nodes have no actor sub-category",
            )


def _validate_secondary_actor_types(
    conn: duckdb.DuckDBPyConnection,
    primary: str,
    secondaries: list[str],
) -> list[str]:
    """Slice N — secondary types must (a) exist in the actor-types
    vocabulary, (b) not duplicate the primary, (c) be deduped while
    preserving order. Returns the cleaned list."""
    seen: set[str] = {primary}
    cleaned: list[str] = []
    for s in secondaries:
        if s in seen:
            continue
        _assert_actor_type_exists(conn, s)
        seen.add(s)
        cleaned.append(s)
    return cleaned


@router.post("", response_model=EntityRead, status_code=status.HTTP_201_CREATED)
def create_entity(body: EntityCreate, conn: ConnDep) -> EntityRead:
    _assert_actor_type_exists(conn, body.actor_type)
    _validate_kind_actor_type_combo(body.node_kind, body.actor_type)
    secondaries = _validate_secondary_actor_types(conn, body.actor_type, body.secondary_actor_types)
    ts = datetime.now(tz=UTC)
    entity = Entity(
        id=new_id(),
        label=body.label,
        node_kind=body.node_kind,
        actor_type=body.actor_type,
        description_short=body.description_short,
        aliases=body.aliases,
        created_via=body.created_via,
        attributes=body.attributes,
        tags=body.tags,
        extra=body.extra,
        sub_entity_ids=body.sub_entity_ids,
        secondary_actor_types=secondaries,
        created_at=ts,
        updated_at=ts,
    )
    cid = make_manual_commit(conn, scene_id=None)
    EntitiesRepo(conn).insert(entity, actor="user", commit_id=cid)
    return _to_read(entity)


@router.post(
    "/batch",
    response_model=EntityBatchResponse,
    status_code=status.HTTP_201_CREATED,
)
def batch_create_entities(
    body: EntityBatchCreate,
    conn: ConnDep,
) -> EntityBatchResponse:
    if not body.items:
        return EntityBatchResponse(ids=[])
    for item in body.items:
        _assert_actor_type_exists(conn, item.actor_type)
    items = [it.model_dump(mode="json") for it in body.items]
    cid = make_manual_commit(conn, scene_id=None)
    ids = GraphService(conn).batch_create_entities(items, actor="user", commit_id=cid)
    return EntityBatchResponse(ids=ids)


@router.get("", response_model=ListResponse[EntityRead])
def list_entities(
    conn: ConnDep,
    scene_id: str | None = Query(default=None),
    compact: bool = Query(default=False),
) -> ListResponse[EntityRead]:
    repo = EntitiesRepo(conn)
    if scene_id is None:
        items = [_to_read(e) for e in repo.list_alive()]
        if compact:
            items = [_compact_entity_read(item) for item in items]
        return ListResponse[EntityRead](items=items)
    assert_scene_alive(conn, scene_id)
    # Scene-filtered: visible entities are endpoints of in-scene relations
    # PLUS entities anchored by in-scene issues. Anchors-only entities
    # (no relation in this scene) would otherwise be missing from the
    # client view, causing the UI to render `id.slice(0, 8)` (a ULID
    # prefix like `01KQ7NAF`) in place of the label.
    ids = _scene_entity_ids(conn, scene_id)
    items = [
        _to_read(entity)
        for entity in repo.list_alive_by_ids(ids)
        if not _is_postprocess_category_parent(entity)
    ]
    if compact:
        items = [_compact_entity_read(item) for item in items]
    return ListResponse[EntityRead](items=items)


# --- A2 retroactive merge ---
#
# These endpoints MUST register before `GET /{entity_id}` because
# FastAPI matches routes in definition order and `{entity_id}` would
# otherwise swallow `merge-candidates`. The POST path is multi-segment
# (`/{primary_id}/merge/{secondary_id}`) so it cannot collide, but
# co-locating both endpoints here keeps the A2 surface readable.


@router.get("/merge-candidates", response_model=MergeCandidatesResponse)
def list_merge_candidates(
    conn: ConnDep,
    threshold: int = Query(default=DEFAULT_FUZZY_THRESHOLD, ge=0, le=100),
) -> MergeCandidatesResponse:
    """Pairwise fuzzy scan over alive entities, bucketed by actor_type.

    Default threshold 92 mirrors the ingest-time aligner; lower it
    (e.g. 80) for Chinese-only graphs where token_sort_ratio degrades
    to char-level Levenshtein and common abbreviations score under 92.
    """
    repo = EntitiesRepo(conn)
    candidates = find_merge_candidates(repo, threshold=threshold)
    return MergeCandidatesResponse(
        items=[
            MergeCandidateRead(
                primary_id=c.primary_id,
                secondary_id=c.secondary_id,
                primary_label=c.primary_label,
                secondary_label=c.secondary_label,
                score=c.score,
                actor_type=c.actor_type,
            )
            for c in candidates
        ]
    )


@router.post(
    "/{primary_id}/merge/{secondary_id}",
    response_model=MergeResultRead,
)
def merge_entity(
    primary_id: str,
    secondary_id: str,
    body: MergeRequest,
    conn: ConnDep,
) -> MergeResultRead:
    """Fold `secondary` into `primary`. Service-level invariants:

    * `primary` survives (id, created_at preserved); `secondary` is
      soft-deleted at the end.
    * `actor_type` must match — cross-type merges are rejected at the
      service boundary even though `list_merge_candidates` already
      buckets by type.

    Errors:
      * 404 ENTITY_NOT_FOUND if either id is unknown.
      * 400 MERGE_SELF if `primary_id == secondary_id`.
      * 400 MERGE_ACTOR_TYPE_MISMATCH if actor_types differ.
    """
    repo = EntitiesRepo(conn)
    try:
        repo.get(primary_id)
        repo.get(secondary_id)
    except RepoNotFound as exc:
        raise NotFoundError("ENTITY_NOT_FOUND", str(exc)) from exc

    cid = make_manual_commit(conn, scene_id=None)
    try:
        result = merge_entities(
            primary_id=primary_id,
            secondary_id=secondary_id,
            entities_repo=repo,
            relations_repo=RelationsRepo(conn),
            issues_repo=IssuesRepo(conn),
            actor="user",
            commit_id=cid,
            dry_run=body.dry_run,
        )
    except ValueError as exc:
        # Service guards: self-merge and actor_type mismatch.
        code = "MERGE_SELF" if "self" in str(exc) else "MERGE_ACTOR_TYPE_MISMATCH"
        raise BadRequestError(code, str(exc)) from exc

    return MergeResultRead(
        primary_id=result.primary_id,
        secondary_id=result.secondary_id,
        added_aliases=result.added_aliases,
        merged_citation_count=result.merged_citation_count,
        relations_redirected=result.relations_redirected,
        issues_swapped=result.issues_swapped,
        dry_run=result.dry_run,
    )


@router.get("/{entity_id}", response_model=EntityReadDetail)
def read_entity(entity_id: str, conn: ConnDep) -> EntityReadDetail:
    repo = EntitiesRepo(conn)
    try:
        entity = repo.get(entity_id)
    except RepoNotFound as exc:
        raise NotFoundError("ENTITY_NOT_FOUND", str(exc)) from exc
    if entity.deleted_at is not None:
        raise NotFoundError("ENTITY_NOT_FOUND", f"entity {entity_id!r} is deleted")
    narratives = NarrativesRepo(conn).list_by_parent(ParentType.ENTITY, entity_id, scene_id=None)
    return EntityReadDetail(
        **_to_read(entity).model_dump(),
        narrative_count=len(narratives),
    )


@router.patch("/{entity_id}", response_model=EntityRead)
def update_entity(
    entity_id: str,
    body: EntityUpdate,
    conn: ConnDep,
) -> EntityRead:
    repo = EntitiesRepo(conn)
    try:
        existing = repo.get(entity_id)
    except RepoNotFound as exc:
        raise NotFoundError("ENTITY_NOT_FOUND", str(exc)) from exc
    if existing.deleted_at is not None:
        raise NotFoundError("ENTITY_NOT_FOUND", f"entity {entity_id!r} is deleted")
    if body.actor_type is not None:
        _assert_actor_type_exists(conn, body.actor_type)
    # Validate end-state (kind, actor_type) combo if either changed.
    if body.node_kind is not None or body.actor_type is not None:
        end_kind = body.node_kind if body.node_kind is not None else existing.node_kind
        end_actor_type = body.actor_type if body.actor_type is not None else existing.actor_type
        _validate_kind_actor_type_combo(end_kind, end_actor_type)
    secondaries: list[str] | None = None
    if body.secondary_actor_types is not None:
        # Resolve effective primary against the in-flight patch so a
        # caller flipping both axes in one request is validated end-state.
        primary = body.actor_type if body.actor_type is not None else existing.actor_type
        secondaries = _validate_secondary_actor_types(conn, primary, body.secondary_actor_types)
    cid = make_manual_commit(conn, scene_id=None)
    repo.update(
        entity_id,
        label=body.label,
        node_kind=body.node_kind.value if body.node_kind is not None else None,
        actor_type=body.actor_type,
        description_short=body.description_short,
        aliases=body.aliases,
        attributes=body.attributes,
        tags=body.tags,
        sub_entity_ids=body.sub_entity_ids,
        secondary_actor_types=secondaries,
        actor="user",
        commit_id=cid,
    )
    return _to_read(repo.get(entity_id))


@router.patch("/{entity_id}/verify", response_model=EntityRead)
def verify_entity(
    entity_id: str,
    body: EntityVerifyRequest,
    conn: ConnDep,
) -> EntityRead:
    """Set or revoke the human-approval flag on an entity (A3b).

    The reviewer identity is server-side ("user" until per-user auth
    lands) — clients cannot impersonate. `verified=False` resets the
    full tri-tuple (False, NULL, NULL) so stale reviewer info never
    coexists with `verified=False`.
    """
    repo = EntitiesRepo(conn)
    try:
        existing = repo.get(entity_id)
    except RepoNotFound as exc:
        raise NotFoundError("ENTITY_NOT_FOUND", str(exc)) from exc
    if existing.deleted_at is not None:
        raise NotFoundError("ENTITY_NOT_FOUND", f"entity {entity_id!r} is deleted")

    cid = make_manual_commit(conn, scene_id=None)
    repo.set_verified(
        entity_id,
        verified=body.verified,
        verified_by="user" if body.verified else None,
        actor="user",
        commit_id=cid,
    )
    return _to_read(repo.get(entity_id))


@router.delete("/{entity_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_entity(entity_id: str, conn: ConnDep) -> Response:
    cid = make_manual_commit(conn, scene_id=None)
    GraphService(conn).delete_entity_cascading(entity_id, actor="user", commit_id=cid)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
