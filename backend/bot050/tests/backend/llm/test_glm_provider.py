"""GLMProvider — Anthropic Messages API wire format via httpx.

Happy paths only here (tool-use + JSON-fallback). Error recovery
(retries, timeouts, post-process integration) lives in T12 once the
fixtures are in place.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from bot050.llm.provider import DocumentMeta
from bot050.llm.providers.glm import GLMProvider
from bot050.llm.schemas import ExtractionResult, SceneGenerationConstraints
from bot050.persistence.models import Scene


def _ok_tool_use_response(payload: dict[str, Any]) -> dict[str, Any]:
    """Anthropic Messages API tool-use envelope."""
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


def _ok_text_response(text: str) -> dict[str, Any]:
    return {
        "id": "msg_x",
        "type": "message",
        "role": "assistant",
        "model": "GLM-5.1",
        "content": [{"type": "text", "text": text}],
        "stop_reason": "end_turn",
        "usage": {"input_tokens": 100, "output_tokens": 50},
    }


def _minimal_extraction_payload() -> dict[str, Any]:
    return {
        "entities": [
            {
                "label": "A",
                "actor_type": "patient",
                "description_short": "x",
                "aliases": [],
                "attributes": {},
                "alignment": {
                    "suggested_match_id": None,
                    "confidence": 0.0,
                    "reasoning": "",
                },
            },
            {
                "label": "B",
                "actor_type": "payer",
                "description_short": "x",
                "aliases": [],
                "attributes": {},
                "alignment": {
                    "suggested_match_id": None,
                    "confidence": 0.0,
                    "reasoning": "",
                },
            },
        ],
        "relations": [
            {
                "src_label": "A",
                "dst_label": "B",
                "label": "x",
                "interaction_type": "money_flow",
                "direction": "directed",
                "description_short": "x",
                "description_detailed": "x",
                "attributes": {},
                "alignment": {
                    "suggested_match_id": None,
                    "confidence": 0.0,
                    "reasoning": "",
                },
            },
        ],
        "groups": [],
    }


def _make_provider(
    transport: httpx.MockTransport, *, supports_tool_use: bool = True
) -> GLMProvider:
    return GLMProvider(
        base_url="https://gateway.example",
        api_key="sk-test",
        model="GLM-5.1",
        timeout_seconds=10,
        supports_tool_use=supports_tool_use,
        _transport=transport,
    )


async def test_generate_initial_scene_via_tool_use() -> None:
    captured: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        captured["url"] = str(req.url)
        captured["headers"] = dict(req.headers)
        captured["body"] = json.loads(req.content)
        return httpx.Response(200, json=_ok_tool_use_response(_minimal_extraction_payload()))

    transport = httpx.MockTransport(handler)
    provider = _make_provider(transport)

    result = await provider.generate_initial_scene(
        scene_name="商保支付",
        scene_description="测试场景",
        existing_entities=[],
        constraints=SceneGenerationConstraints(),
    )

    assert isinstance(result, ExtractionResult)
    assert {e.label for e in result.entities} == {"A", "B"}
    assert captured["url"].endswith("/v1/messages")
    assert captured["headers"]["x-api-key"] == "sk-test"
    assert captured["headers"]["anthropic-version"] == "2023-06-01"
    body = captured["body"]
    assert body["model"] == "GLM-5.1"
    assert any(t["name"] == "submit_extraction" for t in body["tools"])
    assert body["tool_choice"] == {"type": "tool", "name": "submit_extraction"}


async def test_generate_initial_scene_via_json_fallback() -> None:
    payload = _minimal_extraction_payload()
    text = "好的:\n```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```"

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_ok_text_response(text))

    transport = httpx.MockTransport(handler)
    provider = _make_provider(transport, supports_tool_use=False)

    result = await provider.generate_initial_scene(
        scene_name="X",
        scene_description="Y",
        existing_entities=[],
        constraints=SceneGenerationConstraints(),
    )
    assert {e.label for e in result.entities} == {"A", "B"}


async def test_extract_from_chunk_via_tool_use() -> None:
    captured: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(req.content)
        return httpx.Response(200, json=_ok_tool_use_response(_minimal_extraction_payload()))

    transport = httpx.MockTransport(handler)
    provider = _make_provider(transport)

    result = await provider.extract_from_chunk(
        chunk_text="患者向商保公司缴纳保费。",
        chunk_index=0,
        chunk_offset=(0, 12),
        existing_entities=[],
        scene=Scene(
            id="sc_1",
            name="商保支付",
            created_at="2026-04-26T00:00:00Z",
            updated_at="2026-04-26T00:00:00Z",
        ),
        document_meta=DocumentMeta(document_id="doc_1", title="访谈.md"),
        target_schema=ExtractionResult,
    )

    assert isinstance(result, ExtractionResult)
    body = captured["body"]
    user_prompt = body["messages"][0]["content"]
    assert "患者向商保公司缴纳保费。" in user_prompt
    assert "chunk_index: 0" in user_prompt
    assert "访谈.md" in user_prompt


async def test_generate_initial_scene_via_streaming_tool_use() -> None:
    """When progress_cb is provided, GLMProvider switches to stream:true
    mode and forwards token-delta progress events to the callback. The
    final accumulated tool_use.input must parse correctly."""
    payload = _minimal_extraction_payload()
    payload_json = json.dumps(payload, ensure_ascii=False)
    # Split the JSON into 3 partial deltas to simulate streaming arrival.
    third = len(payload_json) // 3
    partials = [
        payload_json[:third],
        payload_json[third : 2 * third],
        payload_json[2 * third :],
    ]
    sse_lines: list[str] = []
    for p in partials:
        sse_lines.append(
            "event: content_block_delta\n"
            + "data: "
            + json.dumps(
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "input_json_delta", "partial_json": p},
                }
            )
            + "\n\n"
        )
    sse_lines.append('event: message_stop\ndata: {"type":"message_stop"}\n\n')
    sse_body = "".join(sse_lines).encode("utf-8")

    captured_body: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        captured_body.update(json.loads(req.content))
        return httpx.Response(
            200,
            content=sse_body,
            headers={"content-type": "text/event-stream"},
        )

    provider = _make_provider(httpx.MockTransport(handler))

    progress_events: list[dict[str, Any]] = []

    async def cb(data: dict[str, Any]) -> None:
        progress_events.append(data)

    result = await provider.generate_initial_scene(
        scene_name="商保支付",
        scene_description="测试场景",
        existing_entities=[],
        constraints=SceneGenerationConstraints(),
        progress_cb=cb,
    )

    assert isinstance(result, ExtractionResult)
    assert {e.label for e in result.entities} == {"A", "B"}
    # The request must have asked for streaming.
    assert captured_body.get("stream") is True
    # Callback fired at stream_open + at least one token event +
    # final flush at message_stop.
    event_types = [e.get("event") for e in progress_events]
    assert "stream_open" in event_types
    assert "tokens" in event_types
    last_token = next(e for e in reversed(progress_events) if e.get("event") == "tokens")
    assert last_token["chars"] == len(payload_json)
    assert last_token["deltas"] == 3


async def test_streaming_handles_thinking_delta_then_tool_use() -> None:
    """GLM-5.1 emits thinking_delta tokens (chain-of-thought) before
    the tool_use block opens. Both delta types must accumulate into
    separate counters surfaced via progress_cb."""
    payload = _minimal_extraction_payload()
    payload_json = json.dumps(payload, ensure_ascii=False)

    frames: list[str] = []
    # Thinking content block
    frames.append(
        "event: content_block_start\n"
        'data: {"type":"content_block_start","index":0,'
        '"content_block":{"type":"thinking","thinking":""}}\n\n'
    )
    for chunk in ["用户希望", "我先列出实体", "然后构建关系"]:
        frames.append(
            "event: content_block_delta\ndata: "
            + json.dumps(
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "thinking_delta", "thinking": chunk},
                }
            )
            + "\n\n"
        )
    frames.append('event: content_block_stop\ndata: {"type":"content_block_stop","index":0}\n\n')
    # Tool-use content block
    frames.append(
        "event: content_block_start\n"
        'data: {"type":"content_block_start","index":1,'
        '"content_block":{"type":"tool_use","id":"tu_1","name":"submit_extraction","input":{}}}\n\n'
    )
    half = len(payload_json) // 2
    for p in [payload_json[:half], payload_json[half:]]:
        frames.append(
            "event: content_block_delta\ndata: "
            + json.dumps(
                {
                    "type": "content_block_delta",
                    "index": 1,
                    "delta": {"type": "input_json_delta", "partial_json": p},
                }
            )
            + "\n\n"
        )
    frames.append('event: content_block_stop\ndata: {"type":"content_block_stop","index":1}\n\n')
    frames.append('event: message_stop\ndata: {"type":"message_stop"}\n\n')
    sse_body = "".join(frames).encode("utf-8")

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sse_body, headers={"content-type": "text/event-stream"})

    provider = _make_provider(httpx.MockTransport(handler))
    progress_events: list[dict[str, Any]] = []

    async def cb(data: dict[str, Any]) -> None:
        progress_events.append(data)

    result = await provider.generate_initial_scene(
        scene_name="X",
        scene_description="d",
        existing_entities=[],
        constraints=SceneGenerationConstraints(),
        progress_cb=cb,
    )
    assert isinstance(result, ExtractionResult)
    assert {e.label for e in result.entities} == {"A", "B"}

    # Thinking accumulates independently of tool_use JSON.
    thinking_events = [e for e in progress_events if int(e.get("thinking_chars", 0)) > 0]
    assert thinking_events, "expected at least one thinking-progress event"
    expected_thinking_len = len("用户希望" + "我先列出实体" + "然后构建关系")
    last_thinking = thinking_events[-1]
    assert last_thinking["thinking_chars"] == expected_thinking_len

    # JSON accumulates to the full payload length.
    json_events = [e for e in progress_events if int(e.get("chars", 0)) > 0]
    assert json_events, "expected at least one tool_use-progress event"
    last_json = json_events[-1]
    assert last_json["chars"] == len(payload_json)

    # Incremental text slices: concatenating every emit's
    # thinking_delta_text must reconstruct the full CoT exactly. This
    # is what the frontend appends into the live preview window — if
    # it ever drifts (e.g. an emit ships overlapping or missing chars)
    # the user sees garbled prose.
    reconstructed = "".join(e.get("thinking_delta_text", "") for e in progress_events)
    assert reconstructed == "用户希望我先列出实体然后构建关系"
    reconstructed_json = "".join(e.get("json_delta_text", "") for e in progress_events)
    assert reconstructed_json == payload_json


async def test_streaming_text_delta_does_not_pollute_json_buffer() -> None:
    """Regression: text_delta tokens belong to a separate `text` content
    block (preamble / refusal text). They MUST NOT be concatenated into
    the JSON accumulator — doing so caused the 'Expecting value char 0'
    parse failure when GLM opened with a Chinese explanation."""
    payload = _minimal_extraction_payload()
    payload_json = json.dumps(payload, ensure_ascii=False)

    frames: list[str] = []
    # Text preamble — the bug: under old code these tokens went into
    # accumulated_json and broke the JSON parse.
    frames.append(
        "event: content_block_start\n"
        'data: {"type":"content_block_start","index":0,'
        '"content_block":{"type":"text","text":""}}\n\n'
    )
    for chunk in ["我先解释一下我要做什么：", "这个场景里包括两个实体..."]:
        frames.append(
            "event: content_block_delta\ndata: "
            + json.dumps(
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "text_delta", "text": chunk},
                }
            )
            + "\n\n"
        )
    frames.append('event: content_block_stop\ndata: {"type":"content_block_stop","index":0}\n\n')
    # Tool-use block follows — this is what feeds the JSON parser.
    frames.append(
        "event: content_block_start\n"
        'data: {"type":"content_block_start","index":1,'
        '"content_block":{"type":"tool_use","id":"tu_1","name":"submit_extraction","input":{}}}\n\n'
    )
    frames.append(
        "event: content_block_delta\ndata: "
        + json.dumps(
            {
                "type": "content_block_delta",
                "index": 1,
                "delta": {"type": "input_json_delta", "partial_json": payload_json},
            }
        )
        + "\n\n"
    )
    frames.append('event: content_block_stop\ndata: {"type":"content_block_stop","index":1}\n\n')
    frames.append('event: message_stop\ndata: {"type":"message_stop"}\n\n')
    sse_body = "".join(frames).encode("utf-8")

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sse_body)

    provider = _make_provider(httpx.MockTransport(handler))
    progress_events: list[dict[str, Any]] = []

    async def cb(data: dict[str, Any]) -> None:
        progress_events.append(data)

    # Should succeed — text tokens are isolated, JSON parser sees only
    # the input_json_delta payload.
    result = await provider.generate_initial_scene(
        scene_name="X",
        scene_description="d",
        existing_entities=[],
        constraints=SceneGenerationConstraints(),
        progress_cb=cb,
    )
    assert isinstance(result, ExtractionResult)
    assert {e.label for e in result.entities} == {"A", "B"}

    # text_chars should track the preamble, chars should track ONLY
    # the JSON. Mixing them up was the bug.
    text_events = [e for e in progress_events if int(e.get("text_chars", 0)) > 0]
    assert text_events, "expected text_delta to surface as text_chars"
    expected_text = "我先解释一下我要做什么：" + "这个场景里包括两个实体..."
    assert text_events[-1]["text_chars"] == len(expected_text)
    last_json = next(e for e in reversed(progress_events) if int(e.get("chars", 0)) > 0)
    assert last_json["chars"] == len(payload_json)


async def test_streaming_text_only_no_tool_use_surfaces_text_in_error() -> None:
    """If GLM responds with text_delta only (no tool_use block), the
    error must include the text content so the user can see WHAT GLM
    said instead of getting an opaque 'no tool_use deltas' message."""
    refusal_text = "抱歉，我无法回答这个问题。"
    frames: list[str] = []
    frames.append(
        "event: content_block_start\n"
        'data: {"type":"content_block_start","index":0,'
        '"content_block":{"type":"text","text":""}}\n\n'
    )
    frames.append(
        "event: content_block_delta\ndata: "
        + json.dumps(
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": refusal_text},
            }
        )
        + "\n\n"
    )
    frames.append('event: content_block_stop\ndata: {"type":"content_block_stop","index":0}\n\n')
    frames.append('event: message_stop\ndata: {"type":"message_stop"}\n\n')
    sse_body = "".join(frames).encode("utf-8")

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sse_body)

    provider = _make_provider(httpx.MockTransport(handler))

    async def cb(_: dict[str, Any]) -> None:
        pass

    import pytest as _pytest

    from bot050.llm.errors import LLMOutputError as _LLMOutputError

    with _pytest.raises(_LLMOutputError) as exc_info:
        await provider.generate_initial_scene(
            scene_name="X",
            scene_description="d",
            existing_entities=[],
            constraints=SceneGenerationConstraints(),
            progress_cb=cb,
        )
    # Error must mention "text instead" + include the actual text so the
    # user can see GLM's refusal/explanation.
    assert "text instead" in str(exc_info.value)
    assert refusal_text in str(exc_info.value)


async def test_streaming_malformed_json_raises_output_error() -> None:
    """If accumulated partial_json deltas don't form valid JSON, surface
    LLMOutputError so the upstream retry loop can see it."""
    sse_body = (
        "event: content_block_delta\n"
        + "data: "
        + json.dumps(
            {
                "type": "content_block_delta",
                "delta": {"type": "input_json_delta", "partial_json": "{not json"},
            }
        )
        + "\n\n"
        + 'event: message_stop\ndata: {"type":"message_stop"}\n\n'
    ).encode("utf-8")

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sse_body)

    provider = _make_provider(httpx.MockTransport(handler))

    async def cb(_: dict[str, Any]) -> None:
        pass

    import pytest as _pytest

    from bot050.llm.errors import LLMOutputError as _LLMOutputError

    with _pytest.raises(_LLMOutputError):
        await provider.generate_initial_scene(
            scene_name="X",
            scene_description="d",
            existing_entities=[],
            constraints=SceneGenerationConstraints(),
            progress_cb=cb,
        )


async def test_supports_tool_use_property_reflects_init() -> None:
    transport = httpx.MockTransport(lambda req: httpx.Response(500))
    p1 = _make_provider(transport, supports_tool_use=True)
    p2 = _make_provider(transport, supports_tool_use=False)
    assert p1.supports_tool_use is True
    assert p2.supports_tool_use is False


# ---------- Error-recovery tests (T11) ----------

import pytest  # noqa: E402

from bot050.llm.errors import (  # noqa: E402
    LLMOutputError,
    LLMProviderDownError,
    LLMThinkingRunawayError,
    LLMTimeoutError,
)


def _provider_with_transport(
    transport: httpx.MockTransport,
    *,
    timeout_seconds: int = 10,
    supports_tool_use: bool = True,
) -> GLMProvider:
    return GLMProvider(
        base_url="https://gateway.example",
        api_key="sk-test",
        model="GLM-5.1",
        timeout_seconds=timeout_seconds,
        supports_tool_use=supports_tool_use,
        _transport=transport,
    )


@pytest.mark.llm_golden
async def test_validation_retry_recovers_on_second_attempt(golden_transport) -> None:
    provider = _provider_with_transport(golden_transport("glm_scene_init_validation_retry"))
    result = await provider.generate_initial_scene(
        scene_name="X",
        scene_description="d",
        existing_entities=[],
        constraints=SceneGenerationConstraints(),
    )
    assert len(result.entities) == 1
    assert result.entities[0].label == "投保用户"
    assert result.entities[0].alignment.confidence == 0.9


@pytest.mark.llm_golden
async def test_pbm_and_unknown_actor_and_orphan_post_process_via_golden(
    golden_transport,
) -> None:
    provider = _provider_with_transport(golden_transport("glm_scene_init_pbm_unknown_actor"))
    result = await provider.generate_initial_scene(
        scene_name="X",
        scene_description="d",
        existing_entities=[],
        constraints=SceneGenerationConstraints(),
    )
    labels = {e.label for e in result.entities}
    assert "TPA 服务方" in labels  # PBM rewritten in label
    assert "幽灵实体" in labels  # orphan stub inserted
    pbm = next(e for e in result.entities if e.label == "TPA 服务方")
    assert pbm.actor_type.value == "other"  # unknown 'regulator' -> other
    assert pbm.attributes["actor_type_raw"] == "regulator"
    assert "TPA" in pbm.aliases  # alias rewritten too
    ghost = next(e for e in result.entities if e.label == "幽灵实体")
    assert ghost.attributes.get("inserted_as_orphan_stub") is True


async def test_timeout_raises_llm_timeout_error() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("simulated", request=req)

    provider = _provider_with_transport(httpx.MockTransport(handler), timeout_seconds=5)
    with pytest.raises(LLMTimeoutError) as exc_info:
        await provider.generate_initial_scene(
            scene_name="X",
            scene_description="d",
            existing_entities=[],
            constraints=SceneGenerationConstraints(),
        )
    assert exc_info.value.seconds == 5


async def test_5xx_raises_llm_provider_down_error() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text="bad gateway")

    provider = _provider_with_transport(httpx.MockTransport(handler))
    with pytest.raises(LLMProviderDownError):
        await provider.generate_initial_scene(
            scene_name="X",
            scene_description="d",
            existing_entities=[],
            constraints=SceneGenerationConstraints(),
        )


async def test_exhausted_retries_raises_llm_output_error() -> None:
    """All 3 attempts return invalid payloads -> LLMOutputError."""

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "m",
                "type": "message",
                "role": "assistant",
                "model": "GLM-5.1",
                "stop_reason": "tool_use",
                "usage": {"input_tokens": 1, "output_tokens": 1},
                "content": [
                    {
                        "type": "tool_use",
                        "id": "tu",
                        "name": "submit_extraction",
                        "input": {
                            "entities": [
                                {
                                    "label": "X",
                                    "actor_type": "patient",
                                    "description_short": "x",
                                    "alignment": {
                                        "suggested_match_id": None,
                                        "confidence": 99,  # out of [0,1]
                                        "reasoning": "",
                                    },
                                }
                            ],
                            "relations": [],
                            "groups": [],
                        },
                    }
                ],
            },
        )

    provider = _provider_with_transport(httpx.MockTransport(handler))
    with pytest.raises(LLMOutputError) as exc_info:
        await provider.generate_initial_scene(
            scene_name="X",
            scene_description="d",
            existing_entities=[],
            constraints=SceneGenerationConstraints(),
        )
    assert exc_info.value.attempts == 3


@pytest.mark.llm_golden
async def test_tool_use_happy_via_golden_fixture(golden_transport) -> None:
    """Sanity check: full happy-path round-trip from REAL GLM-5.1 recording
    to ExtractionResult. Asserts on shape, not specific labels — the
    recording can be re-captured against a live gateway and labels may
    drift slightly across runs.
    """
    provider = _provider_with_transport(golden_transport("glm_scene_init_tool_use_happy"))
    result = await provider.generate_initial_scene(
        scene_name="商保支付",
        scene_description="国内商业健康保险的支付链路",
        existing_entities=[],
        constraints=SceneGenerationConstraints(),
    )
    # Shape: respects the 4-15 entity / 3-25 relation / require_groups
    # default constraints from SceneGenerationConstraints.
    assert 4 <= len(result.entities) <= 15
    assert 3 <= len(result.relations) <= 25
    assert len(result.groups) >= 1

    # Coverage: a real 商保支付 scene must include at least a patient
    # (insured) and a payer (insurer), and the payment link must surface
    # a money_flow relation.
    actor_types = {e.actor_type.value for e in result.entities}
    assert "patient" in actor_types
    assert "payer" in actor_types
    assert any(r.interaction_type.value == "money_flow" for r in result.relations)

    # Every relation's src/dst must resolve to a known entity label
    # (post-process stub-fill should guarantee this).
    entity_labels = {e.label for e in result.entities}
    for r in result.relations:
        assert r.src_label in entity_labels
        assert r.dst_label in entity_labels


# ---------- Extended-thinking control (regression for 505s GLM hang) ----------


async def test_disable_thinking_appends_thinking_disabled_field() -> None:
    """When the provider is configured with disable_thinking=True (the
    default), every request body must carry `thinking.type = "disabled"`
    so the gateway can forward it to GLM as `enable_thinking: false`.

    Without this field, GLM-5.1 enables extended thinking by default
    and can burn 60k+ chars of CoT on broad prompts before opening a
    tool_use block. This is the regression for the 505s/40% hang in
    the production screenshot.
    """
    captured_body: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        captured_body.update(json.loads(req.content))
        return httpx.Response(200, json=_ok_tool_use_response(_minimal_extraction_payload()))

    provider = GLMProvider(
        base_url="https://gateway.example",
        api_key="sk-test",
        model="GLM-5.1",
        timeout_seconds=10,
        supports_tool_use=True,
        disable_thinking=True,
        _transport=httpx.MockTransport(handler),
    )
    await provider.generate_initial_scene(
        scene_name="X",
        scene_description="d",
        existing_entities=[],
        constraints=SceneGenerationConstraints(),
    )
    assert captured_body.get("thinking") == {"type": "disabled"}


async def test_disable_thinking_false_omits_thinking_field() -> None:
    """When disable_thinking=False, the `thinking` field must NOT appear
    in the request body (we don't override the gateway default — opt-in
    only). This lets tests/operators easily re-enable CoT for cases
    where it's actually wanted."""
    captured_body: dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        captured_body.update(json.loads(req.content))
        return httpx.Response(200, json=_ok_tool_use_response(_minimal_extraction_payload()))

    provider = GLMProvider(
        base_url="https://gateway.example",
        api_key="sk-test",
        model="GLM-5.1",
        timeout_seconds=10,
        supports_tool_use=True,
        disable_thinking=False,
        _transport=httpx.MockTransport(handler),
    )
    await provider.generate_initial_scene(
        scene_name="X",
        scene_description="d",
        existing_entities=[],
        constraints=SceneGenerationConstraints(),
    )
    assert "thinking" not in captured_body


async def test_streaming_aborts_when_thinking_exceeds_max_chars() -> None:
    """Safety net: if the gateway ignores `thinking.disabled` and CoT
    runs away anyway, the streaming parser must abort at the configured
    char limit instead of waiting the full timeout. The error must be
    LLMThinkingRunawayError (NOT LLMOutputError, so the dual-track
    retry loop won't catch it and re-burn budget on the same prompt)."""
    # Build a stream of thinking_delta frames summing well over the limit
    # we'll set on the provider (50 chars). 6 frames × 20 chars = 120 chars.
    chunk = "x" * 20
    frames: list[str] = []
    frames.append(
        "event: content_block_start\n"
        'data: {"type":"content_block_start","index":0,'
        '"content_block":{"type":"thinking","thinking":""}}\n\n'
    )
    for _ in range(6):
        frames.append(
            "event: content_block_delta\ndata: "
            + json.dumps(
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "thinking_delta", "thinking": chunk},
                }
            )
            + "\n\n"
        )
    sse_body = "".join(frames).encode("utf-8")

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=sse_body,
            headers={"content-type": "text/event-stream"},
        )

    provider = GLMProvider(
        base_url="https://gateway.example",
        api_key="sk-test",
        model="GLM-5.1",
        timeout_seconds=10,
        supports_tool_use=True,
        disable_thinking=False,  # let the runaway happen naturally
        max_thinking_chars=50,
        _transport=httpx.MockTransport(handler),
    )

    progress_events: list[dict[str, Any]] = []

    async def cb(data: dict[str, Any]) -> None:
        progress_events.append(data)

    with pytest.raises(LLMThinkingRunawayError) as exc_info:
        await provider.generate_initial_scene(
            scene_name="X",
            scene_description="d",
            existing_entities=[],
            constraints=SceneGenerationConstraints(),
            progress_cb=cb,
        )
    assert exc_info.value.thinking_chars >= 50
    assert exc_info.value.limit == 50
    # And the user must have seen at least one progress emit before the
    # error — silent failure is the worst possible UX.
    assert any(e.get("event") == "tokens" for e in progress_events)
