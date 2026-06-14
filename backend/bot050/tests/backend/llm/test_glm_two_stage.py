"""Phase 3b — GLMProvider two-stage extraction tests.

Covers:
- extract_entities_only renders the entities-only prompt + returns
  ExtractionResult with the entities the gateway returned.
- extract_relations_given_entities injects known_nodes JSON, validates
  cross-refs, and rejects stage-2 output whose labels escape the known
  set.
- Phase 3 spec §6.6 acceptance: test_two_stage_rejects_unknown_src_label.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from bot050.llm.errors import LLMOutputError
from bot050.llm.provider import DocumentMeta
from bot050.llm.providers.glm import GLMProvider
from bot050.llm.schemas import (
    AlignmentHint,
    ExtractedEntity,
    ExtractionResult,
)
from bot050.persistence.models import Scene


def _make_provider(transport: httpx.MockTransport) -> GLMProvider:
    return GLMProvider(
        base_url="https://gateway.example",
        api_key="sk-test",
        model="GLM-5.1",
        timeout_seconds=10,
        supports_tool_use=True,
        _transport=transport,
    )


def _scene() -> Scene:
    return Scene(
        id="sc_1",
        name="商保支付",
        created_at="2026-04-26T00:00:00Z",
        updated_at="2026-04-26T00:00:00Z",
    )


def _ok_tool_use(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": "msg_x",
        "type": "message",
        "role": "assistant",
        "model": "GLM-5.1",
        "content": [
            {
                "type": "tool_use",
                "id": "tu_1",
                "name": "submit_extraction",
                "input": payload,
            }
        ],
        "stop_reason": "tool_use",
        "usage": {"input_tokens": 100, "output_tokens": 50},
    }


def _entity_payload(label: str) -> dict[str, Any]:
    return {
        "label": label,
        "actor_type": "government",
        "description_short": f"{label} desc",
        "aliases": [],
        "attributes": {},
        "alignment": {"suggested_match_id": None, "confidence": 1.0, "reasoning": "t"},
    }


def _relation_payload(src: str, dst: str) -> dict[str, Any]:
    return {
        "src_label": src,
        "dst_label": dst,
        "label": "rel",
        "interaction_type": "policy_flow",
        "direction": "directed",
        "description_short": f"{src}→{dst}",
        "description_detailed": "detailed reference excerpt sufficient for validation.",
        "attributes": {},
        "alignment": {"suggested_match_id": None, "confidence": 1.0, "reasoning": "t"},
    }


def _known(label: str) -> ExtractedEntity:
    return ExtractedEntity(
        label=label,
        actor_type="government",
        description_short=f"{label} d",
        aliases=[],
        attributes={},
        alignment=AlignmentHint(suggested_match_id=None, confidence=1.0, reasoning="t"),
    )


@pytest.mark.asyncio
async def test_extract_entities_only_invokes_entities_prompt() -> None:
    """extract_entities_only renders the stage-1 prompt + parses entities."""
    captured: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(req.content)
        return httpx.Response(
            200,
            json=_ok_tool_use(
                {
                    "entities": [_entity_payload("国家医保局"), _entity_payload("省级医保部门")],
                    "relations": [],
                    "groups": [],
                    "issues": [],
                }
            ),
        )

    transport = httpx.MockTransport(handler)
    provider = _make_provider(transport)

    result = await provider.extract_entities_only(
        chunk_text="某段政策片段。",
        chunk_index=0,
        chunk_offset=(0, 8),
        existing_entities=[],
        scene=_scene(),
        document_meta=DocumentMeta(document_id="d1", title="政策"),
    )

    assert isinstance(result, ExtractionResult)
    assert len(result.entities) == 2
    assert {e.label for e in result.entities} == {"国家医保局", "省级医保部门"}

    # Stage-1 prompt must instruct the model to emit ONLY entities
    user_prompt = captured["body"]["messages"][0]["content"]
    system_prompt = captured["body"]["system"]
    assert "只抽取实体" in system_prompt or "entities only" in system_prompt
    assert "某段政策片段。" in user_prompt
    assert "chunk_index: 0" in user_prompt


@pytest.mark.asyncio
async def test_extract_relations_given_entities_injects_known_nodes() -> None:
    """Stage-2 prompt must contain a known_nodes JSON block, and the
    output's relations must validate against the supplied known set."""
    captured: dict[str, Any] = {}
    known = [_known("国家医保局"), _known("省级医保部门")]

    def handler(req: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(req.content)
        return httpx.Response(
            200,
            json=_ok_tool_use(
                {
                    "entities": [],
                    "relations": [_relation_payload("国家医保局", "省级医保部门")],
                    "groups": [],
                    "issues": [],
                }
            ),
        )

    transport = httpx.MockTransport(handler)
    provider = _make_provider(transport)

    result = await provider.extract_relations_given_entities(
        chunk_text="国家医保局指导省级医保部门工作。",
        chunk_index=0,
        chunk_offset=(0, 16),
        existing_entities=[],
        known_entities=known,
        scene=_scene(),
        document_meta=DocumentMeta(document_id="d1", title="政策"),
    )

    assert isinstance(result, ExtractionResult)
    assert len(result.entities) == 0  # entities suppressed in stage 2
    assert len(result.relations) == 1

    user_prompt = captured["body"]["messages"][0]["content"]
    # known_nodes JSON block must be in the prompt with both labels
    assert "known_nodes" in user_prompt
    assert "国家医保局" in user_prompt
    assert "省级医保部门" in user_prompt


@pytest.mark.asyncio
async def test_two_stage_rejects_unknown_src_label() -> None:
    """Spec §6.6 acceptance: stage-2 output with src_label outside the
    known_nodes set must trigger LLMOutputError."""
    known = [_known("国家医保局")]  # only one known label

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_ok_tool_use(
                {
                    "entities": [],
                    "relations": [
                        # src_label is NOT in known set → must reject
                        _relation_payload("某未知主体", "国家医保局")
                    ],
                    "groups": [],
                    "issues": [],
                }
            ),
        )

    transport = httpx.MockTransport(handler)
    provider = _make_provider(transport)

    with pytest.raises(LLMOutputError, match="unknown labels"):
        await provider.extract_relations_given_entities(
            chunk_text="某未知主体与国家医保局发生关系。",
            chunk_index=0,
            chunk_offset=(0, 16),
            existing_entities=[],
            known_entities=known,
            scene=_scene(),
            document_meta=DocumentMeta(document_id="d1", title="政策"),
        )


@pytest.mark.asyncio
async def test_two_stage_rejects_unknown_member_in_group() -> None:
    """Cross-ref also covers group.member_labels."""
    known = [_known("a"), _known("b")]

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_ok_tool_use(
                {
                    "entities": [],
                    "relations": [],
                    "groups": [
                        {
                            "label": "g1",
                            "semantic_type": "institutional",
                            "member_labels": ["a", "phantom"],  # 'phantom' not in known
                            "description": "grp desc",
                            "alignment": {
                                "suggested_match_id": None,
                                "confidence": 1.0,
                                "reasoning": "t",
                            },
                        }
                    ],
                    "issues": [],
                }
            ),
        )

    transport = httpx.MockTransport(handler)
    provider = _make_provider(transport)

    with pytest.raises(LLMOutputError, match="unknown labels"):
        await provider.extract_relations_given_entities(
            chunk_text="...",
            chunk_index=0,
            chunk_offset=(0, 1),
            existing_entities=[],
            known_entities=known,
            scene=_scene(),
            document_meta=DocumentMeta(document_id="d1"),
        )
