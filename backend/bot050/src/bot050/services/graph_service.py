"""GraphService — orchestrates multi-repository operations.

Most pure CRUD goes directly through the repositories; this service is
reserved for operations that span tables (atomic batches, scene
aggregation, cascade deletes) or that need to enforce contracts the
repository layer doesn't know about (e.g. translate persistence
NotFoundError to API NotFoundError with a typed error_code).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from bot050.api.errors import NotFoundError as ApiNotFound
from bot050.persistence.repositories.actor_types import ActorTypesRepo
from bot050.persistence.repositories.base import NotFoundError as RepoNotFound
from bot050.persistence.repositories.entities import EntitiesRepo
from bot050.persistence.repositories.groups import GroupsRepo
from bot050.persistence.repositories.issues import IssuesRepo
from bot050.persistence.repositories.relations import RelationsRepo
from bot050.persistence.repositories.scenes import ScenesRepo

if TYPE_CHECKING:
    import duckdb

    from bot050.persistence.models import Entity, Group, Relation, Scene


@dataclass
class SceneView:
    scene: Scene
    entities: list[Entity]
    relations: list[Relation]
    groups: list[Group]


class GraphService:
    def __init__(self, conn: duckdb.DuckDBPyConnection) -> None:
        self.conn = conn
        self.scenes = ScenesRepo(conn)
        self.entities = EntitiesRepo(conn)
        self.relations = RelationsRepo(conn)
        self.groups = GroupsRepo(conn)
        self.issues = IssuesRepo(conn)

    def get_scene_view(self, scene_id: str) -> SceneView:
        try:
            scene = self.scenes.get(scene_id)
        except RepoNotFound as exc:
            raise ApiNotFound("SCENE_NOT_FOUND", str(exc)) from exc
        if scene.deleted_at is not None:
            raise ApiNotFound("SCENE_NOT_FOUND", f"scene {scene_id!r} is deleted")
        relations = self.relations.list_by_scene(scene_id)
        groups = self.groups.list_by_scene(scene_id)
        entity_ids: set[str] = set()
        for r in relations:
            entity_ids.add(r.src_id)
            entity_ids.add(r.dst_id)
        for issue in self.issues.list_by_scene(scene_id):
            entity_ids.update(issue.anchored_entity_ids)
        for group in groups:
            entity_ids.update(group.member_node_ids)
        entities: list[object] = []
        for eid in entity_ids:
            try:
                ent = self.entities.get(eid)
            except RepoNotFound:
                continue
            if ent.deleted_at is None:
                entities.append(ent)
        return SceneView(scene=scene, entities=entities, relations=relations, groups=groups)  # type: ignore[arg-type]

    def delete_entity_cascading(
        self,
        entity_id: str,
        *,
        actor: str | None = None,
        scene_id: str | None = None,
        commit_id: str | None = None,
    ) -> None:
        try:
            entity = self.entities.get(entity_id)
        except RepoNotFound as e:
            raise ApiNotFound("ENTITY_NOT_FOUND", str(e)) from e
        if entity.deleted_at is not None:
            return  # idempotent
        self.entities.soft_delete_with_cascade(
            entity_id,
            relations_repo=self.relations,
            actor=actor,
            scene_id=scene_id,
            commit_id=commit_id,
        )

    def delete_scene_cascading(
        self,
        scene_id: str,
        *,
        actor: str | None = None,
        commit_id: str | None = None,
    ) -> None:
        """Soft-delete a scene plus everything that lives only within it.

        Cascade scope:
          - relations: remove this scene from ``scene_ids`` when the edge is
            shared across scenes; soft-delete only rows exclusive to this
            scene
          - groups: same detach-vs-tombstone rule as relations
          - entities are global; we leave them alone (other scenes may
            reference them; orphaned ones become invisible automatically
            because visibility is derived through relations).
          - issues + solutions anchored to this scene → HARD-deleted (see
            below); evidence_facts are also HARD-deleted because they are
            scene-scoped source cards and become unreachable from any UI once
            the parent scene is gone.
          - per-scene chat history (agent_sessions + agent_messages),
            attachments, scene_memory(scope='scene'), ingestion_jobs,
            generic_links, and any documents + narratives bound to this
            scene are HARD-deleted.

        Why hard-delete the per-scene tables: DuckDB rejects UPDATEs that
        touch a UNIQUE-constrained column (here, scenes.name) when the
        row is still referenced by FKs in another table — even by rows
        that have ``deleted_at`` set, since soft-delete just flips a
        column and leaves the FK pointer intact. Soft-deleting the scene
        mutates `name` to free the unique slot for reuse (b869e64), which
        trips that constraint as long as ANY FK reference to scenes.id
        survives. Removing those FK refs first lets the soft_delete
        UPDATE succeed. The user's confirmation dialog says "此操作不可
        在前端撤销" so this lossy cleanup is in line with their
        expectation.

        Disk-side cleanup (attachments live under
        ``<data_root>/scenes/<scene_id>/attachments/``) is intentionally
        out of scope here — left as a manual sweep until we wire the
        attachment-storage helper through.
        """
        try:
            scene = self.scenes.get(scene_id)
        except RepoNotFound as e:
            raise ApiNotFound("SCENE_NOT_FOUND", str(e)) from e
        if scene.deleted_at is not None:
            return  # idempotent
        # DuckDB's FK implementation does not allow deleting child
        # agent_messages and parent agent_sessions in the same transaction
        # (the parent delete still sees the child key). Purge scene-scoped FK
        # tables first; if that fails, the graph rows below remain untouched.
        self._purge_fk_dependents(scene_id)
        self.conn.execute("BEGIN")
        try:
            self.relations.soft_delete_by_scene(scene_id, actor=actor, commit_id=commit_id)
            self.groups.soft_delete_by_scene(scene_id, actor=actor, commit_id=commit_id)
            self.scenes.soft_delete(scene_id)
            self.conn.execute("COMMIT")
        except Exception:
            try:
                self.conn.execute("ROLLBACK")
            except Exception:
                # DuckDB marks a connection invalid after some fatal errors; in
                # that state rollback itself can fail. Preserve the original
                # exception so the API surfaces the real cause.
                pass
            raise

    def _purge_fk_dependents(self, scene_id: str) -> None:
        """Hard-delete every row that holds a FK reference to scenes.id.

        Order is dictated by the FK chain — children before parents:
          solutions      → issues       (FK was dropped in 0015 but we
                                         still purge for tidiness)
          evidence_facts → scenes
          issues         → scenes
          ingestion_jobs → documents, scenes
          narratives     → documents, scenes
          agent_subagent_tasks → agent_sessions
          agent_messages → agent_sessions
          generic_links / attachments / scene_memory / documents → scenes

        The full list of FK sources (verified against
        ``duckdb_constraints()`` on live DBs): agent_sessions,
        agent_subagent_tasks, attachments, documents, generic_links,
        ingestion_jobs, issues, narratives, scene_memory. Missing any of
        them leaves the scenes-name UPDATE blocked by DuckDB's FK
        constraint check.
        """
        issue_ids = self._ids(
            "SELECT id FROM issues WHERE scene_id = ?",
            [scene_id],
        )
        # solutions live under issues; clear them first so the per-scene
        # issue purge doesn't strand orphan solution rows. The 0015 FK was
        # dropped, so this is hygiene rather than a constraint requirement.
        solution_ids = self._ids(
            """
            SELECT id FROM solutions
            WHERE issue_id IN (SELECT id FROM issues WHERE scene_id = ?)
            """,
            [scene_id],
        )
        self._delete_rows_by_id("solutions", solution_ids)
        self._delete_rows_by_id(
            "evidence_facts",
            self._ids("SELECT id FROM evidence_facts WHERE scene_id = ?", [scene_id]),
        )
        # issues FK → scenes(id); soft-delete leaves the FK pointer intact,
        # so we hard-delete to actually free the reference.
        self._delete_rows_by_id("issues", issue_ids)
        # ingestion_jobs FK → scenes(id) AND → documents(id); must precede
        # the documents purge so the documents DELETE doesn't trip its own
        # FK guard.
        self._delete_rows_by_id(
            "ingestion_jobs",
            self._ids("SELECT id FROM ingestion_jobs WHERE scene_id = ?", [scene_id]),
        )
        # generic_links FK → scenes(id); reserved table, usually empty,
        # but a stray row would block the scene UPDATE just the same.
        self._delete_rows_by_id(
            "generic_links",
            self._ids("SELECT id FROM generic_links WHERE scene_id = ?", [scene_id]),
        )
        # narratives FK → scenes(id) AND → documents(id), so a scene-bound
        # narrative AND any narrative pointing at one of this scene's
        # documents must go before we touch documents.
        self._delete_rows_by_id(
            "narratives",
            self._ids(
                """
                SELECT id FROM narratives
                WHERE scene_id = ?
                   OR source_ref IN (SELECT id FROM documents WHERE scene_id = ?)
                """,
                [scene_id, scene_id],
            ),
        )
        self._delete_agent_subagent_tasks_for_scene(scene_id)
        self._delete_agent_messages_for_scene(scene_id)
        self._delete_rows_by_id(
            "agent_sessions",
            self._ids("SELECT id FROM agent_sessions WHERE scene_id = ?", [scene_id]),
        )
        self._delete_rows_by_id(
            "attachments",
            self._ids("SELECT id FROM attachments WHERE scene_id = ?", [scene_id]),
        )
        # scene_memory.scene_id is nullable (scope='global' rows store NULL),
        # so this only sweeps scope='scene' rows for the target scene.
        self._delete_rows_by_id(
            "scene_memory",
            self._ids("SELECT id FROM scene_memory WHERE scene_id = ?", [scene_id]),
        )
        self._delete_rows_by_id(
            "documents",
            self._ids("SELECT id FROM documents WHERE scene_id = ?", [scene_id]),
        )

    def _ids(self, query: str, params: list[object]) -> list[str]:
        return [row[0] for row in self.conn.execute(query, params).fetchall()]

    def _delete_rows_by_id(self, table: str, ids: list[str]) -> None:
        """Delete rows one primary key at a time.

        DuckDB can invalidate the whole connection on some large indexed
        deletes. Scene deletion is rare; temporarily dropping secondary
        indexes plus small PK deletes keeps the API process healthy after
        deleting a chat/extraction-heavy scene.
        """
        if not ids:
            return
        indexes = self._secondary_indexes_for_table(table)
        for index_name, _sql in indexes:
            self.conn.execute(f"DROP INDEX IF EXISTS {self._quote_identifier(index_name)}")  # noqa: S608
        try:
            for row_id in ids:
                self.conn.execute(f"DELETE FROM {table} WHERE id = ?", [row_id])  # noqa: S608
        finally:
            for _index_name, sql in indexes:
                self.conn.execute(sql)

    def _secondary_indexes_for_table(self, table: str) -> list[tuple[str, str]]:
        rows = self.conn.execute(
            """
            SELECT index_name, sql
            FROM duckdb_indexes()
            WHERE table_name = ?
              AND sql IS NOT NULL
            ORDER BY index_name
            """,
            [table],
        ).fetchall()
        return [(str(index_name), str(sql)) for index_name, sql in rows]

    def _quote_identifier(self, identifier: str) -> str:
        return '"' + identifier.replace('"', '""') + '"'

    def _table_exists(self, table_name: str) -> bool:
        row = self.conn.execute(
            """
            SELECT COUNT(*)
            FROM duckdb_tables()
            WHERE table_name = ?
            """,
            [table_name],
        ).fetchone()
        return bool(row and row[0])

    def _delete_agent_subagent_tasks_for_scene(self, scene_id: str) -> None:
        """Purge optional sub-agent task rows before deleting sessions.

        Some live DBs contain this table from an earlier Codex-extraction
        workflow even though fresh migration-built test DBs do not. Any row
        pointing at a session in this scene blocks agent_sessions deletion.
        """
        if not self._table_exists("agent_subagent_tasks"):
            return
        self._delete_rows_by_id(
            "agent_subagent_tasks",
            self._ids(
                """
                SELECT id
                FROM agent_subagent_tasks
                WHERE scene_id = ?
                   OR parent_session_id IN (
                        SELECT id FROM agent_sessions WHERE scene_id = ?
                   )
                   OR child_session_id IN (
                        SELECT id FROM agent_sessions WHERE scene_id = ?
                   )
                """,
                [scene_id, scene_id, scene_id],
            ),
        )

    def _delete_agent_messages_for_scene(self, scene_id: str) -> None:
        """Delete chat messages without DuckDB's indexed bulk-delete path.

        On the live dev DB, deleting old ``agent_messages`` rows while the
        ``idx_agent_messages_session(session_id, ts)`` secondary index exists
        can hit DuckDB's fatal "Failed to delete all rows from index" path,
        invalidating the whole connection. Drop that secondary index for the
        purge, delete by primary key, then recreate it. Scene deletion is rare
        enough that rebuilding this index is preferable to poisoning the API
        process.
        """
        self.conn.execute("DROP INDEX IF EXISTS idx_agent_messages_session")
        try:
            sessions = self.conn.execute(
                "SELECT id FROM agent_sessions WHERE scene_id = ?",
                [scene_id],
            ).fetchall()
            for (session_id,) in sessions:
                message_ids = self.conn.execute(
                    "SELECT id FROM agent_messages WHERE session_id = ?",
                    [session_id],
                ).fetchall()
                for (message_id,) in message_ids:
                    self.conn.execute("DELETE FROM agent_messages WHERE id = ?", [message_id])
        finally:
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_agent_messages_session "
                "ON agent_messages(session_id, ts)"
            )

    def batch_create_entities(
        self,
        items: list[dict[str, Any]],
        *,
        actor: str | None = None,
        scene_id: str | None = None,
        commit_id: str | None = None,
    ) -> list[str]:
        """Insert N entities atomically; return their generated ids in order."""
        from bot050.api.errors import BadRequestError
        from bot050.persistence.ids import new_id
        from bot050.persistence.models import Entity

        prepared: list[Entity] = []
        ts = datetime.now(tz=UTC)
        actor_types = ActorTypesRepo(self.conn)
        for raw in items:
            try:
                entity = Entity.model_validate(
                    {**raw, "id": new_id(), "created_at": ts, "updated_at": ts}
                )
                actor_types.get(entity.actor_type)
                prepared.append(entity)
            except Exception as exc:
                raise BadRequestError("VALIDATION_ERROR", f"invalid entity payload: {exc}") from exc

        self.conn.execute("BEGIN")
        try:
            for ent in prepared:
                self.entities.insert(ent, actor=actor, scene_id=scene_id, commit_id=commit_id)
            self.conn.execute("COMMIT")
        except Exception as exc:
            self.conn.execute("ROLLBACK")
            raise BadRequestError("VALIDATION_ERROR", f"batch insert failed: {exc}") from exc
        return [ent.id for ent in prepared]

    def batch_create_relations(
        self,
        items: list[dict[str, Any]],
        *,
        actor: str | None = None,
        scene_id: str | None = None,
        commit_id: str | None = None,
    ) -> list[str]:
        """Insert N relations atomically after pre-flighting endpoint existence.

        Pre-flight: collect every ``src_id``/``dst_id``, verify each entity
        exists and is not soft-deleted before any DB writes. Any miss raises
        ``ApiNotFound("ENTITY_NOT_FOUND", ...)`` so the caller never sees a
        partial batch.

        After pre-flight, validate each ``Relation`` payload and insert all
        rows inside a single transaction; on execute exception, ``ROLLBACK``
        and re-raise as ``BadRequestError("VALIDATION_ERROR", ...)``.
        """
        from bot050.api.errors import BadRequestError
        from bot050.persistence.ids import new_id
        from bot050.persistence.models import Relation

        # Pre-flight endpoint validation — collect missing endpoints up front.
        endpoint_ids: set[str] = set()
        for raw in items:
            if "src_id" in raw:
                endpoint_ids.add(str(raw["src_id"]))
            if "dst_id" in raw:
                endpoint_ids.add(str(raw["dst_id"]))
        for eid in endpoint_ids:
            try:
                e = self.entities.get(eid)
            except RepoNotFound as exc:
                raise ApiNotFound("ENTITY_NOT_FOUND", f"endpoint entity {eid!r} not found") from exc
            if e.deleted_at is not None:
                raise ApiNotFound("ENTITY_NOT_FOUND", f"endpoint entity {eid!r} is deleted")

        prepared: list[Relation] = []
        ts = datetime.now(tz=UTC)
        for raw in items:
            try:
                prepared.append(
                    Relation.model_validate(
                        {**raw, "id": new_id(), "created_at": ts, "updated_at": ts}
                    )
                )
            except Exception as exc:
                raise BadRequestError(
                    "VALIDATION_ERROR", f"invalid relation payload: {exc}"
                ) from exc

        self.conn.execute("BEGIN")
        try:
            for r in prepared:
                self.relations.insert(r, actor=actor, scene_id=scene_id, commit_id=commit_id)
            self.conn.execute("COMMIT")
        except Exception as exc:
            self.conn.execute("ROLLBACK")
            raise BadRequestError(
                "VALIDATION_ERROR", f"batch relation insert failed: {exc}"
            ) from exc
        return [r.id for r in prepared]
