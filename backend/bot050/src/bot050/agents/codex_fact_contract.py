"""Structured contract for local Codex fact extraction jobs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from bot050.agents.codex_contract import CodexReadReceipts, _to_openai_strict_schema
from bot050.agents.tools.write import _AddFactInput
from bot050.persistence.models import Citation

FactType = Literal[
    "metric_observation",
    "mechanism_evidence",
    "case_example",
    "source_note",
]
FactConfidence = Literal["direct", "inferred", "conflicting"]


class CodexFact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_ref: str | None = None
    fact_type: FactType
    subject_label: str
    predicate: str | None = None
    object_text: str
    metric_key: str | None = None
    value: float | None = None
    value_text: str | None = None
    unit: str | None = None
    time_period: str | None = None
    geography: str | None = None
    source_doc_ids: list[str] = Field(default_factory=list)
    linked_entity_ids: list[str] = Field(default_factory=list)
    linked_relation_ids: list[str] = Field(default_factory=list)
    linked_issue_ids: list[str] = Field(default_factory=list)
    linked_solution_ids: list[str] = Field(default_factory=list)
    material_type: str | None = None
    description: str | None = None
    confidence: FactConfidence = "direct"
    attributes: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)
    citations: list[Citation] = Field(default_factory=list)

    @model_validator(mode="after")
    def _require_source_and_link(self) -> CodexFact:
        if not self.source_doc_ids:
            raise ValueError("facts require source_doc_ids")
        if not self.citations:
            raise ValueError("facts require citations")
        linked_count = (
            len(self.linked_entity_ids)
            + len(self.linked_relation_ids)
            + len(self.linked_issue_ids)
            + len(self.linked_solution_ids)
        )
        if linked_count == 0 and not self.attributes.get("unlinked_reason"):
            raise ValueError(
                "facts must link to known graph ids or set attributes.unlinked_reason"
            )
        return self


class CodexFactOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: Literal["add_fact"]
    input: _AddFactInput
    client_ref: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_input(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        parsed = dict(value)
        raw_input = dict(parsed.get("input") or {})
        if parsed.get("client_ref") is None and raw_input.get("client_ref") is not None:
            parsed["client_ref"] = raw_input.get("client_ref")
        raw_input.pop("client_ref", None)
        parsed["input"] = raw_input
        return parsed



class CodexFactExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str
    read_receipts: CodexReadReceipts = Field(default_factory=CodexReadReceipts)
    operations: list[CodexFactOperation] = Field(default_factory=list)
    # Backward-compatible legacy shape. New prompt uses operations/add_fact.
    facts: list[CodexFact] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _facts_to_operations(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        parsed = dict(value)
        if parsed.get("operations"):
            return parsed
        facts = parsed.get("facts")
        if isinstance(facts, list):
            operations = []
            for fact in facts:
                if not isinstance(fact, dict):
                    continue
                fact_input = dict(fact)
                client_ref = fact_input.pop("client_ref", None)
                operations.append({"tool": "add_fact", "input": fact_input, "client_ref": client_ref})
            parsed["operations"] = operations
        return parsed


def write_codex_fact_output_schema(job_dir: Path) -> Path:
    job_dir.mkdir(parents=True, exist_ok=True)
    path = job_dir / "output_schema.json"
    path.write_text(
        json.dumps(
            _to_openai_strict_schema(CodexFactExtractionResult.model_json_schema()),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return path
