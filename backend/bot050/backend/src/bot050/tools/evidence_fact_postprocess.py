"""Lightweight post-processing for Evidence / Fact rows."""

from __future__ import annotations

import argparse
import json
import os
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any, TypeVar

from bot050.config import get_settings
from bot050.persistence.db import connect
from bot050.persistence.models import Citation, EvidenceFact
from bot050.persistence.repositories.base import encode_json, now
from bot050.persistence.repositories.evidence_facts import EvidenceFactsRepo
from bot050.services.evidence_fact_dedupe import (
    duplicate_fact_groups,
    fact_fingerprint,
    metric_review_reason,
)

T = TypeVar("T")


def _stable_union(first: Iterable[T], second: Iterable[T]) -> list[T]:
    seen: set[T] = set()
    merged: list[T] = []
    for item in [*first, *second]:
        if item in seen:
            continue
        seen.add(item)
        merged.append(item)
    return merged


def _citation_key(citation: Citation) -> tuple[Any, ...]:
    return (
        citation.doc_id,
        citation.snippet,
        citation.offset_start,
        citation.offset_end,
        citation.note,
    )


def _merge_citations(first: list[Citation], second: list[Citation]) -> list[Citation]:
    seen: set[tuple[Any, ...]] = set()
    merged: list[Citation] = []
    for citation in [*first, *second]:
        key = _citation_key(citation)
        if key in seen:
            continue
        seen.add(key)
        merged.append(citation)
    return merged


def _choose_canonical(group: list[EvidenceFact]) -> EvidenceFact:
    return sorted(group, key=lambda item: (item.created_at, item.id))[0]


def _group_summary(group: list[EvidenceFact]) -> dict[str, Any]:
    canonical = _choose_canonical(group)
    return {
        "fingerprint": fact_fingerprint(canonical),
        "canonical_fact_id": canonical.id,
        "duplicate_fact_ids": [item.id for item in group if item.id != canonical.id],
        "fact_type": canonical.fact_type,
        "subject_label": canonical.subject_label,
        "predicate": canonical.predicate,
        "object_text": canonical.object_text,
        "source_doc_ids": sorted({doc for item in group for doc in item.source_doc_ids}),
    }


def _apply_duplicate_group(conn: Any, group: list[EvidenceFact]) -> int:
    canonical = _choose_canonical(group)
    duplicates = [item for item in group if item.id != canonical.id]
    merged_source_doc_ids = list(canonical.source_doc_ids)
    merged_linked_entity_ids = list(canonical.linked_entity_ids)
    merged_linked_relation_ids = list(canonical.linked_relation_ids)
    merged_linked_issue_ids = list(canonical.linked_issue_ids)
    merged_linked_solution_ids = list(canonical.linked_solution_ids)
    merged_tags = list(canonical.tags)
    merged_citations = list(canonical.citations)
    duplicate_ids: list[str] = []
    for duplicate in duplicates:
        duplicate_ids.append(duplicate.id)
        merged_source_doc_ids = _stable_union(merged_source_doc_ids, duplicate.source_doc_ids)
        merged_linked_entity_ids = _stable_union(
            merged_linked_entity_ids, duplicate.linked_entity_ids
        )
        merged_linked_relation_ids = _stable_union(
            merged_linked_relation_ids, duplicate.linked_relation_ids
        )
        merged_linked_issue_ids = _stable_union(merged_linked_issue_ids, duplicate.linked_issue_ids)
        merged_linked_solution_ids = _stable_union(
            merged_linked_solution_ids, duplicate.linked_solution_ids
        )
        merged_tags = _stable_union(merged_tags, duplicate.tags)
        merged_citations = _merge_citations(merged_citations, duplicate.citations)
    attributes = dict(canonical.attributes)
    attributes["dedupe_fingerprint"] = fact_fingerprint(canonical)
    attributes["dedupe_merged_fact_ids"] = _stable_union(
        list(attributes.get("dedupe_merged_fact_ids") or []),
        duplicate_ids,
    )
    ts = now()
    conn.execute(
        """
        UPDATE evidence_facts
        SET source_doc_ids = ?,
            linked_entity_ids = ?,
            linked_relation_ids = ?,
            linked_issue_ids = ?,
            linked_solution_ids = ?,
            tags = ?,
            citations = ?::JSON,
            attributes = ?::JSON,
            updated_at = ?
        WHERE id = ?
        """,
        [
            merged_source_doc_ids,
            merged_linked_entity_ids,
            merged_linked_relation_ids,
            merged_linked_issue_ids,
            merged_linked_solution_ids,
            merged_tags,
            encode_json([citation.model_dump() for citation in merged_citations]),
            encode_json(attributes),
            ts,
            canonical.id,
        ],
    )
    for duplicate in duplicates:
        duplicate_attrs = dict(duplicate.attributes)
        duplicate_attrs["dedupe_duplicate_of"] = canonical.id
        duplicate_attrs["dedupe_fingerprint"] = fact_fingerprint(canonical)
        conn.execute(
            """
            UPDATE evidence_facts
            SET attributes = ?::JSON, deleted_at = ?, updated_at = ?
            WHERE id = ?
            """,
            [encode_json(duplicate_attrs), ts, ts, duplicate.id],
        )
    return len(duplicates)


def _apply_metric_review(conn: Any, fact: EvidenceFact, reason: str) -> None:
    attributes = dict(fact.attributes)
    reasons = list(attributes.get("metric_review_reasons") or [])
    if reason not in reasons:
        reasons.append(reason)
    attributes["metric_review_reasons"] = reasons
    tags = _stable_union(fact.tags, ["needs_metric_normalization"])
    conn.execute(
        """
        UPDATE evidence_facts
        SET attributes = ?::JSON, tags = ?, updated_at = ?
        WHERE id = ?
        """,
        [encode_json(attributes), tags, now(), fact.id],
    )


def postprocess_evidence_facts(
    conn: Any,
    *,
    scene_ids: list[str],
    apply: bool = False,
) -> dict[str, Any]:
    repo = EvidenceFactsRepo(conn)
    scenes: list[dict[str, Any]] = []
    total_duplicates = 0
    total_metric_review = 0
    for scene_id in scene_ids:
        facts = repo.list_by_scene(scene_id)
        duplicate_groups = duplicate_fact_groups(facts)
        metric_reviews = [
            {"fact_id": fact.id, "reason": reason}
            for fact in facts
            if (reason := metric_review_reason(fact)) is not None
        ]
        duplicate_summaries = [_group_summary(group) for group in duplicate_groups]
        duplicate_count = sum(len(group) - 1 for group in duplicate_groups)
        total_duplicates += duplicate_count
        total_metric_review += len(metric_reviews)
        if apply:
            for group in duplicate_groups:
                _apply_duplicate_group(conn, group)
            for item in metric_reviews:
                _apply_metric_review(conn, repo.get(item["fact_id"]), item["reason"])
        scenes.append(
            {
                "scene_id": scene_id,
                "facts_seen": len(facts),
                "duplicate_groups": len(duplicate_groups),
                "duplicate_facts": duplicate_count,
                "metric_review_facts": len(metric_reviews),
                "duplicates": duplicate_summaries,
                "metric_reviews": metric_reviews,
            }
        )
    return {
        "applied": apply,
        "scene_count": len(scene_ids),
        "duplicate_facts": total_duplicates,
        "metric_review_facts": total_metric_review,
        "scenes": scenes,
    }


def _write_reports(report: dict[str, Any], report_dir: Path) -> tuple[Path, Path]:
    report_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = report_dir / f"evidence_fact_postprocess_{stamp}.json"
    md_path = report_dir / f"evidence_fact_postprocess_{stamp}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# Evidence Fact Postprocess Report",
        "",
        f"- applied: {report['applied']}",
        f"- scene_count: {report['scene_count']}",
        f"- duplicate_facts: {report['duplicate_facts']}",
        f"- metric_review_facts: {report['metric_review_facts']}",
        "",
    ]
    for scene in report["scenes"]:
        lines.extend(
            [
                f"## Scene {scene['scene_id']}",
                "",
                f"- facts_seen: {scene['facts_seen']}",
                f"- duplicate_groups: {scene['duplicate_groups']}",
                f"- duplicate_facts: {scene['duplicate_facts']}",
                f"- metric_review_facts: {scene['metric_review_facts']}",
                "",
            ]
        )
        for group in scene["duplicates"][:20]:
            lines.append(
                "- duplicate: "
                f"keep `{group['canonical_fact_id']}`, drop {group['duplicate_fact_ids']} "
                f"subject={group['subject_label']} predicate={group['predicate']}"
            )
        if scene["duplicates"]:
            lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Post-process BOT050 Evidence/Fact duplicates.")
    parser.add_argument("--db-path", default=str(get_settings().db_path))
    parser.add_argument("--scene-id", action="append", required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--report-dir",
        default=os.environ.get("EVIDENCE_INBOX_DIR", "data/evidence_inbox"),
    )
    args = parser.parse_args(argv)
    conn = connect(args.db_path)
    try:
        report = postprocess_evidence_facts(
            conn,
            scene_ids=args.scene_id,
            apply=args.apply,
        )
        json_path, md_path = _write_reports(report, Path(args.report_dir))
        print(json.dumps({**report, "json_path": str(json_path), "md_path": str(md_path)}, ensure_ascii=False))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
