"""Audit citation coverage across BOT050 graph tables."""

from __future__ import annotations

import argparse
import json
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from bot050.config import get_settings
from bot050.persistence.db import connect

if TYPE_CHECKING:
    import duckdb

_OUTPUT_DEFAULT = "audit_report.md"


@dataclass(frozen=True)
class AuditRow:
    table: str
    row_id: str
    label: str
    created_via: str
    citation_count: int


@dataclass(frozen=True)
class TableSummary:
    table: str
    total_rows: int
    rows_with_citations: int
    coverage_pct: float
    median_citations: float


def _citation_count(raw: object) -> int:
    if raw is None:
        return 0
    value = json.loads(raw) if isinstance(raw, str) else raw
    return len(value or [])


def _fetch_rows(
    conn: duckdb.DuckDBPyConnection,
    table: str,
    sql: str,
    params: list[Any],
) -> list[AuditRow]:
    cur = conn.execute(sql, params)
    rows = cur.fetchall()
    return [
        AuditRow(
            table=table,
            row_id=str(row[0]),
            label=str(row[1] or ""),
            created_via=str(row[2] or ""),
            citation_count=_citation_count(row[3]),
        )
        for row in rows
    ]


def _queries(scene_id: str | None) -> list[tuple[str, str, list[Any]]]:
    if scene_id is None:
        return [
            (
                "entities",
                """
                SELECT id, label, created_via, citations
                FROM entities
                WHERE deleted_at IS NULL
                ORDER BY created_at
                """,
                [],
            ),
            (
                "relations",
                """
                SELECT id, label, created_via, citations
                FROM relations
                WHERE deleted_at IS NULL
                ORDER BY created_at
                """,
                [],
            ),
            (
                "issues",
                """
                SELECT id, label, created_via, citations
                FROM issues
                WHERE deleted_at IS NULL
                ORDER BY created_at
                """,
                [],
            ),
            (
                "solutions",
                """
                SELECT id, label, created_via, citations
                FROM solutions
                WHERE deleted_at IS NULL
                ORDER BY created_at
                """,
                [],
            ),
        ]

    return [
        (
            "entities",
            """
            SELECT id, label, created_via, citations
            FROM entities
            WHERE deleted_at IS NULL
              AND id IN (
                SELECT src_id FROM relations
                WHERE deleted_at IS NULL AND list_contains(scene_ids, ?)
                UNION
                SELECT dst_id FROM relations
                WHERE deleted_at IS NULL AND list_contains(scene_ids, ?)
                UNION
                SELECT unnest(anchored_entity_ids) FROM issues
                WHERE deleted_at IS NULL AND scene_id = ?
              )
            ORDER BY created_at
            """,
            [scene_id, scene_id, scene_id],
        ),
        (
            "relations",
            """
            SELECT id, label, created_via, citations
            FROM relations
            WHERE deleted_at IS NULL
              AND list_contains(scene_ids, ?)
            ORDER BY created_at
            """,
            [scene_id],
        ),
        (
            "issues",
            """
            SELECT id, label, created_via, citations
            FROM issues
            WHERE deleted_at IS NULL
              AND scene_id = ?
            ORDER BY created_at
            """,
            [scene_id],
        ),
        (
            "solutions",
            """
            SELECT s.id, s.label, s.created_via, s.citations
            FROM solutions AS s
            JOIN issues AS i ON i.id = s.issue_id
            WHERE s.deleted_at IS NULL
              AND i.deleted_at IS NULL
              AND i.scene_id = ?
            ORDER BY s.created_at
            """,
            [scene_id],
        ),
    ]


def _summarize(table: str, rows: list[AuditRow]) -> TableSummary:
    total = len(rows)
    cited = sum(1 for row in rows if row.citation_count > 0)
    counts = [row.citation_count for row in rows]
    return TableSummary(
        table=table,
        total_rows=total,
        rows_with_citations=cited,
        coverage_pct=(cited / total * 100) if total else 0.0,
        median_citations=float(statistics.median(counts)) if counts else 0.0,
    )


def _is_anomaly(row: AuditRow) -> bool:
    return row.created_via.startswith("llm_") and row.citation_count == 0


def build_report(conn: duckdb.DuckDBPyConnection, *, scene_id: str | None) -> str:
    rows_by_table: dict[str, list[AuditRow]] = {}
    for table, sql, params in _queries(scene_id):
        rows_by_table[table] = _fetch_rows(conn, table, sql, params)

    summaries = [_summarize(table, rows) for table, rows in rows_by_table.items()]
    uncited_rows = [
        row for rows in rows_by_table.values() for row in rows if row.citation_count == 0
    ][:10]

    scope = f"scene `{scene_id}`" if scene_id is not None else "all scenes"
    lines = [
        "# Citation Audit",
        "",
        f"Scope: {scope}",
        "",
        "| Table | Total Rows | Rows With Citations | Coverage % | Median Citations |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for summary in summaries:
        lines.append(
            "| "
            f"{summary.table} | "
            f"{summary.total_rows} | "
            f"{summary.rows_with_citations} | "
            f"{summary.coverage_pct:.1f}% | "
            f"{summary.median_citations:.1f} |"
        )

    lines.extend(
        [
            "",
            "## Uncited Rows",
            "",
            "| Table | ID | Label | created_via | Flag |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    if uncited_rows:
        for row in uncited_rows:
            flag = "ANOMALY" if _is_anomaly(row) else ""
            lines.append(
                f"| {row.table} | `{row.row_id}` | {row.label} | {row.created_via} | {flag} |"
            )
    else:
        lines.append("| - | - | - | - | - |")

    return "\n".join(lines) + "\n"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Audit BOT050 citation coverage.")
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--scene-id", help="Audit one scene.")
    scope.add_argument("--all-scenes", action="store_true", help="Audit all rows.")
    parser.add_argument("--db-path", default=get_settings().db_path, help="DuckDB graph path.")
    parser.add_argument("--output", default=_OUTPUT_DEFAULT, help="Markdown report path.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    conn = connect(args.db_path)
    try:
        report = build_report(conn, scene_id=args.scene_id if not args.all_scenes else None)
    finally:
        conn.close()
    Path(args.output).write_text(report, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
