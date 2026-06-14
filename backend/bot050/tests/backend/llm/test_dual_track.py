"""Provider-agnostic dual-track helpers.

extract_json_block: pull a JSON object out of mixed prose / fenced output.
derive_tool_schema: turn a Pydantic model into an Anthropic-Tool input_schema.
build_correction_hint: format a retry hint after a ValidationError.
"""

from __future__ import annotations

from pydantic import BaseModel, ValidationError

from bot050.llm.dual_track import (
    build_correction_hint,
    derive_tool_schema,
    extract_json_block,
)
from bot050.llm.schemas import ExtractionResult


class _Toy(BaseModel):
    n: int
    s: str


def test_extract_json_block_prefers_fenced_block() -> None:
    raw = """好的,这是结果:

```json
{"n": 1, "s": "a"}
```

希望对你有帮助!"""
    assert extract_json_block(raw) == '{"n": 1, "s": "a"}'


def test_extract_json_block_falls_back_to_first_brace_balanced_object() -> None:
    raw = '前言... {"n": 2, "s": "b"} ...后语'
    assert extract_json_block(raw) == '{"n": 2, "s": "b"}'


def test_extract_json_block_handles_nested_braces() -> None:
    raw = '{"a": {"b": {"c": 1}}, "d": [1,2,3]}'
    assert extract_json_block(raw) == raw


def test_extract_json_block_returns_empty_when_none_found() -> None:
    assert extract_json_block("no json here at all") == ""


def test_derive_tool_schema_produces_anthropic_tool_envelope() -> None:
    tool = derive_tool_schema(
        name="submit_extraction",
        description="Submit the extracted policy graph",
        schema_class=ExtractionResult,
    )
    assert tool["name"] == "submit_extraction"
    assert tool["description"].startswith("Submit")
    assert tool["input_schema"]["type"] == "object"
    assert "entities" in tool["input_schema"]["properties"]


def test_build_correction_hint_includes_field_path() -> None:
    try:
        _Toy(n="not an int", s="ok")  # type: ignore[arg-type]
    except ValidationError as e:
        hint = build_correction_hint(e, raw='{"n": "not an int", "s": "ok"}')
    assert "n" in hint
    assert "validation" in hint.lower()
