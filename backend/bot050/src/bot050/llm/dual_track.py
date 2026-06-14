"""Provider-agnostic helpers for the dual-track call discipline.

- extract_json_block: pull the JSON object out of LLM output (fenced or inline).
- derive_tool_schema: turn a Pydantic model into an Anthropic Tool schema.
- build_correction_hint: format a retry hint when the LLM output failed validation.

The "loop until success or N attempts" outer driver lives in providers/glm.py
because it needs the wire transport; only its primitives live here.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pydantic import BaseModel, ValidationError


_FENCED_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def extract_json_block(raw: str) -> str:
    """Return the JSON object as a string, or '' if none found.

    Strategy: prefer the first fenced ```json block; fallback to the first
    brace-balanced top-level object scanned char-by-char.
    """
    m = _FENCED_RE.search(raw)
    if m:
        return m.group(1)

    start = raw.find("{")
    if start == -1:
        return ""
    depth = 0
    in_str = False
    escape = False
    for i in range(start, len(raw)):
        c = raw[i]
        if escape:
            escape = False
            continue
        if c == "\\":
            escape = True
            continue
        if c == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return raw[start : i + 1]
    return ""


def derive_tool_schema(
    *, name: str, description: str, schema_class: type[BaseModel]
) -> dict[str, Any]:
    """Build an Anthropic-compat Tool definition from a Pydantic model."""
    return {
        "name": name,
        "description": description,
        "input_schema": schema_class.model_json_schema(),
    }


def build_correction_hint(err: ValidationError, *, raw: str) -> str:
    """Render a concise correction hint to append to the next prompt."""
    bullets: list[str] = []
    for e in err.errors():
        loc = ".".join(str(part) for part in e["loc"])
        bullets.append(f"- {loc}: {e['msg']} (input: {e.get('input')!r})")
    bullets_text = "\n".join(bullets) if bullets else "- (no field-level info)"
    return (
        "JSON Schema validation failed on the previous output. "
        "上一次输出未通过 JSON Schema 校验。请严格按 schema 修正以下字段后重新输出"
        "完整的 JSON(只输出 JSON,不要解释):\n"
        f"{bullets_text}\n\n"
        f"上次原始输出片段:\n{raw[:800]}"
    )
