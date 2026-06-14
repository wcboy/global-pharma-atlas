"""Structured contract for local Codex extraction jobs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from bot050.agents.tools.write import (
    _AddArtifactInput,
    _AddEntityInput,
    _AddGroupInput,
    _AddIssueInput,
    _AddRelationInput,
    _AddSolutionInput,
    _UpdateArtifactInput,
    _UpdateEntityInput,
    _UpdateGroupInput,
    _UpdateIssueInput,
    _UpdateRelationInput,
    _UpdateSolutionInput,
)

AllowedCodexTool = Literal[
    "add_entity",
    "update_entity",
    "add_artifact",
    "update_artifact",
    "add_relation",
    "update_relation",
    "add_group",
    "update_group",
    "add_issue",
    "update_issue",
    "add_solution",
    "update_solution",
]


class CodexReadReceipts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity_ids: list[str] = Field(default_factory=list)
    relation_ids: list[str] = Field(default_factory=list)
    group_ids: list[str] = Field(default_factory=list)
    issue_ids: list[str] = Field(default_factory=list)
    solution_ids: list[str] = Field(default_factory=list)


CodexToolInput = (
    _AddEntityInput
    | _UpdateEntityInput
    | _AddArtifactInput
    | _UpdateArtifactInput
    | _AddRelationInput
    | _UpdateRelationInput
    | _AddGroupInput
    | _UpdateGroupInput
    | _AddIssueInput
    | _UpdateIssueInput
    | _AddSolutionInput
    | _UpdateSolutionInput
)

_INPUT_SCHEMA_BY_TOOL: dict[str, type[BaseModel]] = {
    "add_entity": _AddEntityInput,
    "update_entity": _UpdateEntityInput,
    "add_artifact": _AddArtifactInput,
    "update_artifact": _UpdateArtifactInput,
    "add_relation": _AddRelationInput,
    "update_relation": _UpdateRelationInput,
    "add_group": _AddGroupInput,
    "update_group": _UpdateGroupInput,
    "add_issue": _AddIssueInput,
    "update_issue": _UpdateIssueInput,
    "add_solution": _AddSolutionInput,
    "update_solution": _UpdateSolutionInput,
}


def _normalize_tool_input(tool: str, value: dict[str, Any]) -> dict[str, Any]:
    schema = _INPUT_SCHEMA_BY_TOOL[tool]
    normalized = dict(value)

    if "src_id" in normalized and "src" not in normalized:
        normalized["src"] = normalized.pop("src_id")
    if "dst_id" in normalized and "dst" not in normalized:
        normalized["dst"] = normalized.pop("dst_id")
    if "description" in normalized and "description_short" in schema.model_fields:
        normalized.setdefault("description_short", normalized.pop("description"))

    # Codex often carries citation-level document anchors onto rows whose
    # persistence model only stores citations. Keep the evidence snippets and
    # drop the redundant source_doc_ids for those tool inputs.
    if "source_doc_ids" in normalized and "source_doc_ids" not in schema.model_fields:
        normalized.pop("source_doc_ids")
    if tool == "add_solution":
        normalized.pop("status", None)

    allowed = set(schema.model_fields)
    return {key: item for key, item in normalized.items() if key in allowed}


class CodexOperation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: AllowedCodexTool
    input: CodexToolInput
    client_ref: str | None = Field(
        default=None,
        description=(
            "Optional local reference for rows created by this operation. "
            "Use values like ent_1 or issue_1 when later operations in the "
            "same result need to point at the created row."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _parse_input_for_tool(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        tool = value.get("tool")
        schema = _INPUT_SCHEMA_BY_TOOL.get(str(tool))
        if schema is None:
            return value
        parsed = dict(value)
        raw_input = dict(parsed.get("input") or {})
        for key in list(parsed.keys()):
            if key in {"tool", "input", "client_ref"}:
                continue
            raw_input.setdefault(key, parsed.pop(key))
        parsed["input"] = schema.model_validate(_normalize_tool_input(str(tool), raw_input))
        return parsed

    @model_validator(mode="after")
    def _require_evidence_for_issue_solution(self) -> CodexOperation:
        citations = getattr(self.input, "citations", None)
        if self.tool in {"add_relation", "add_issue", "add_solution"} and not citations:
            raise ValueError(f"{self.tool} requires citations")
        return self


class CodexExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str
    read_receipts: CodexReadReceipts = Field(default_factory=CodexReadReceipts)
    operations: list[CodexOperation] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _link_contextual_solutions(cls, value: Any) -> Any:
        if not isinstance(value, dict) or not isinstance(value.get("operations"), list):
            return value
        parsed = dict(value)
        warnings = list(parsed.get("warnings") or [])
        linked_ops: list[Any] = []
        last_issue_ref: str | None = None
        auto_issue_ref = 0
        for operation in parsed["operations"]:
            if not isinstance(operation, dict):
                linked_ops.append(operation)
                continue
            op = dict(operation)
            tool = str(op.get("tool") or "")
            raw_input = dict(op.get("input") or {})
            for key, item in op.items():
                if key not in {"tool", "input", "client_ref"}:
                    raw_input.setdefault(key, item)

            if tool == "add_issue":
                if not op.get("client_ref"):
                    auto_issue_ref += 1
                    op["client_ref"] = f"issue_auto_{auto_issue_ref}"
                last_issue_ref = str(op["client_ref"])
            elif tool == "update_issue" and raw_input.get("issue_id"):
                last_issue_ref = str(raw_input["issue_id"])
            elif tool == "add_solution" and not raw_input.get("issue_id"):
                if last_issue_ref:
                    raw_input["issue_id"] = last_issue_ref
                    op["input"] = raw_input
                else:
                    warnings.append(
                        "Skipped add_solution without issue_id and no preceding issue context."
                    )
                    continue

            linked_ops.append(op)
        valid_ops: list[Any] = []
        for op in linked_ops:
            try:
                CodexOperation.model_validate(op)
            except ValidationError as exc:
                if isinstance(op, dict):
                    warnings.append(
                        f"Skipped invalid operation {op.get('tool')!r}: {exc.errors()[0].get('msg')}"
                    )
                else:
                    warnings.append("Skipped invalid non-object operation.")
                continue
            valid_ops.append(op)
        parsed["operations"] = valid_ops
        parsed["warnings"] = warnings
        return parsed


def _to_openai_strict_schema(value: Any) -> Any:
    if isinstance(value, dict):
        cleaned = {k: _to_openai_strict_schema(v) for k, v in value.items() if k != "default"}
        if "properties" in cleaned and isinstance(cleaned["properties"], dict):
            cleaned["additionalProperties"] = False
            cleaned["required"] = list(cleaned["properties"].keys())
        return cleaned
    if isinstance(value, list):
        return [_to_openai_strict_schema(item) for item in value]
    return value


def write_codex_output_schema(job_dir: Path) -> Path:
    job_dir.mkdir(parents=True, exist_ok=True)
    path = job_dir / "output_schema.json"
    path.write_text(
        json.dumps(
            _to_openai_strict_schema(CodexExtractionResult.model_json_schema()),
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return path
