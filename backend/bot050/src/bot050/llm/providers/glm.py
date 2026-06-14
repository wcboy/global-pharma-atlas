"""GLMProvider — talks to an Anthropic-compatible Messages API gateway.

Wire format: POST {base_url}/v1/messages with x-api-key + anthropic-version
headers. The gateway (api.svips.org) routes the model name 'GLM-5.1' to
the GLM backend while keeping the Anthropic envelope.

Dual-track:
  - if supports_tool_use: send tools=[submit_extraction] + tool_choice
    forced; parse the tool_use block's `input` directly.
  - else: send a plain user message; rely on extract_json_block to parse.
Both branches retry up to 3 attempts on validation failure with a
correction hint appended.

Streaming: when `progress_cb` is provided, switches to `stream: true`
mode. The gateway then sends Anthropic SSE events; we accumulate
`input_json_delta.partial_json` chunks into the final tool_use input.
This converts the 30-300s opaque wait into a live byte stream — users
see "已生成 N 字符" tick instead of staring at a blank progress bar.

We send `accept-encoding: identity` for streaming requests — gzip/br
compression buffers SSE frames until enough bytes accumulate to fill a
compression block, which defeats the entire point of streaming and
manifests as a 30-60s "frozen" wait followed by a sudden burst.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

import httpx

logger = logging.getLogger(__name__)
from pydantic import BaseModel, ValidationError

from bot050.llm.dual_track import (
    build_correction_hint,
    derive_tool_schema,
    extract_json_block,
)
from bot050.llm.errors import (
    LLMOutputError,
    LLMProviderDownError,
    LLMThinkingRunawayError,
    LLMTimeoutError,
)
from bot050.llm.post_process import (
    fill_orphan_src_dst_stubs,
    normalize_actor_types,
    rewrite_pbm_to_tpa,
)
from bot050.llm.prompts import (
    DOC_EXTRACT_PROMPT,
    ENTITIES_ONLY_PROMPT,
    RELATIONS_GIVEN_ENTITIES_PROMPT,
    SCENE_INIT_PROMPT,
)
from bot050.llm.provider import DocumentMeta, LLMProvider, ProgressCallback
from bot050.llm.schemas import ExtractedEntity, ExtractionResult, SceneGenerationConstraints

if TYPE_CHECKING:
    from bot050.persistence.models import Entity, Scene

_MAX_ATTEMPTS = 3
_TOOL_NAME = "submit_extraction"
_TOOL_DESC = "Submit the extracted policy graph (entities, relations, groups)."


def _entity_labels(entities: list[Entity]) -> list[str]:
    return [e.label for e in entities]


def _constraints_summary(c: SceneGenerationConstraints) -> str:
    return (
        f"{c.min_entities}-{c.max_entities} entities, "
        f"{c.min_relations}-{c.max_relations} relations, "
        f"groups {'required' if c.require_groups else 'optional'}"
    )


class GLMProvider(LLMProvider):
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str = "GLM-5.1",
        timeout_seconds: int = 300,
        supports_tool_use: bool = True,
        disable_thinking: bool = True,
        max_thinking_chars: int = 20000,
        _transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds
        self._supports_tool_use = supports_tool_use
        self._disable_thinking = disable_thinking
        self._max_thinking_chars = max_thinking_chars
        self._transport = _transport

    @property
    def supports_tool_use(self) -> bool:
        return self._supports_tool_use

    async def generate_initial_scene(
        self,
        *,
        scene_name: str,
        scene_description: str,
        existing_entities: list[Entity],
        constraints: SceneGenerationConstraints,
        progress_cb: ProgressCallback | None = None,
    ) -> ExtractionResult:
        user_msg = SCENE_INIT_PROMPT.render_user(
            scene_name=scene_name,
            scene_description=scene_description,
            existing_entity_labels=_entity_labels(existing_entities),
            constraints_summary=_constraints_summary(constraints),
        )
        result = await self._extract_with_dual_track(
            system_prompt=SCENE_INIT_PROMPT.system,
            user_prompt=user_msg,
            schema_class=ExtractionResult,
            progress_cb=progress_cb,
        )
        assert isinstance(result, ExtractionResult)
        return result

    async def extract_from_chunk(
        self,
        *,
        chunk_text: str,
        chunk_index: int,
        chunk_offset: tuple[int, int],
        existing_entities: list[Entity],
        scene: Scene,
        document_meta: DocumentMeta,
        target_schema: type[BaseModel] = ExtractionResult,
        progress_cb: ProgressCallback | None = None,
    ) -> BaseModel:
        user_msg = DOC_EXTRACT_PROMPT.render_user(
            scene_name=scene.name,
            scene_description=scene.description or "",
            document_title=document_meta.title or document_meta.document_id,
            chunk_index=chunk_index,
            chunk_offset=f"{chunk_offset[0]}-{chunk_offset[1]}",
            existing_entity_labels=_entity_labels(existing_entities),
            chunk_text=chunk_text,
        )
        result = await self._extract_with_dual_track(
            system_prompt=DOC_EXTRACT_PROMPT.system,
            user_prompt=user_msg,
            schema_class=target_schema,
            progress_cb=progress_cb,
        )
        assert isinstance(result, BaseModel)
        return result

    async def extract_entities_only(
        self,
        *,
        chunk_text: str,
        chunk_index: int,
        chunk_offset: tuple[int, int],
        existing_entities: list[Entity],
        scene: Scene,
        document_meta: DocumentMeta,
        progress_cb: ProgressCallback | None = None,
    ) -> ExtractionResult:
        user_msg = ENTITIES_ONLY_PROMPT.render_user(
            scene_name=scene.name,
            scene_description=scene.description or "",
            document_title=document_meta.title or document_meta.document_id,
            chunk_index=chunk_index,
            chunk_offset=f"{chunk_offset[0]}-{chunk_offset[1]}",
            existing_entity_labels=_entity_labels(existing_entities),
            chunk_text=chunk_text,
        )
        result = await self._extract_with_dual_track(
            system_prompt=ENTITIES_ONLY_PROMPT.system,
            user_prompt=user_msg,
            schema_class=ExtractionResult,
            progress_cb=progress_cb,
            apply_orphan_stubs=False,
        )
        assert isinstance(result, ExtractionResult)
        return result

    async def extract_relations_given_entities(
        self,
        *,
        chunk_text: str,
        chunk_index: int,
        chunk_offset: tuple[int, int],
        existing_entities: list[Entity],
        known_entities: list[ExtractedEntity],
        scene: Scene,
        document_meta: DocumentMeta,
        progress_cb: ProgressCallback | None = None,
    ) -> ExtractionResult:
        known_nodes_json = json.dumps(
            [
                {
                    "label": e.label,
                    "actor_type": e.actor_type.value,
                    "aliases": list(e.aliases),
                }
                for e in known_entities
            ],
            ensure_ascii=False,
            indent=2,
        )
        user_msg = RELATIONS_GIVEN_ENTITIES_PROMPT.render_user(
            scene_name=scene.name,
            scene_description=scene.description or "",
            document_title=document_meta.title or document_meta.document_id,
            chunk_index=chunk_index,
            chunk_offset=f"{chunk_offset[0]}-{chunk_offset[1]}",
            existing_entity_labels=_entity_labels(existing_entities),
            chunk_text=chunk_text,
            known_nodes_json=known_nodes_json,
        )
        result = await self._extract_with_dual_track(
            system_prompt=RELATIONS_GIVEN_ENTITIES_PROMPT.system,
            user_prompt=user_msg,
            schema_class=ExtractionResult,
            progress_cb=progress_cb,
            apply_orphan_stubs=False,
        )
        assert isinstance(result, ExtractionResult)

        # Cross-ref invariant: every label reference in stage-2 output
        # must hit a stage-1 entity. We enforce this AFTER schema
        # validation since Pydantic can't express "must be in this
        # arbitrary set". Violations fail-fast with LLMOutputError —
        # the dual-track loop's retry only fires on schema/JSON errors,
        # so callers retrying should be done at TwoStageMethod or
        # higher.
        known_labels = {e.label for e in known_entities}
        violations: list[str] = []
        for r in result.relations:
            if r.src_label not in known_labels:
                violations.append(f"relation.src_label={r.src_label!r}")
            if r.dst_label not in known_labels:
                violations.append(f"relation.dst_label={r.dst_label!r}")
        for g in result.groups:
            for m in g.member_labels:
                if m not in known_labels:
                    violations.append(f"group[{g.label!r}].member={m!r}")
        for issue in result.issues:
            for a in issue.anchored_entity_labels:
                if a not in known_labels:
                    violations.append(f"issue[{issue.label!r}].anchored_entity={a!r}")
        if violations:
            raise LLMOutputError(
                f"unknown labels in stage-2 output: {violations[:5]}"
                + ("..." if len(violations) > 5 else ""),
                attempts=_MAX_ATTEMPTS,
                last_raw="",
            )
        return result

    async def _extract_with_dual_track(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema_class: type[BaseModel],
        progress_cb: ProgressCallback | None = None,
        apply_orphan_stubs: bool = True,
    ) -> Any:
        # `apply_orphan_stubs` is the safety net for single-pass extraction:
        # if the model invents a src/dst label without an entry in
        # `entities`, we synthesise a minimal stub so downstream
        # alignment doesn't trip. Two-stage extraction (Phase 3) should
        # NOT invoke this — its whole point is to enforce the closed
        # known_nodes set, and a stub would silently hide cross-ref
        # violations the caller is trying to detect.
        last_raw = ""
        attempt_user = user_prompt
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            try:
                if self._supports_tool_use:
                    if progress_cb is not None:
                        raw_obj = await self._tool_call_streaming(
                            system_prompt, attempt_user, schema_class, progress_cb
                        )
                    else:
                        raw_obj = await self._tool_call(system_prompt, attempt_user, schema_class)
                else:
                    raw_text = await self._raw_call(system_prompt, attempt_user)
                    last_raw = raw_text
                    block = extract_json_block(raw_text)
                    if not block:
                        raise LLMOutputError(
                            "no JSON block found",
                            attempts=attempt,
                            last_raw=raw_text,
                        )
                    raw_obj = json.loads(block)

                cleaned = rewrite_pbm_to_tpa(raw_obj)
                cleaned = normalize_actor_types(cleaned)
                if apply_orphan_stubs:
                    cleaned = fill_orphan_src_dst_stubs(cleaned)
                return schema_class.model_validate(cleaned)
            except ValidationError as ve:
                if attempt >= _MAX_ATTEMPTS:
                    raise LLMOutputError(
                        f"validation failed after {_MAX_ATTEMPTS} attempts",
                        attempts=attempt,
                        last_raw=last_raw,
                    ) from ve
                attempt_user = user_prompt + "\n\n" + build_correction_hint(ve, raw=last_raw)
            except json.JSONDecodeError as je:
                if attempt >= _MAX_ATTEMPTS:
                    raise LLMOutputError(
                        f"JSON parse failed after {_MAX_ATTEMPTS} attempts",
                        attempts=attempt,
                        last_raw=last_raw,
                    ) from je
                attempt_user = user_prompt + (
                    "\n\n上一次输出无法解析为 JSON。请仅输出有效 JSON,不要任何前后文字。"
                )
            except LLMOutputError as oe:
                # GLM responded with text/thinking only and never opened
                # a tool_use block — most common when GLM-5.1 ignores
                # tool_choice and answers conversationally. Retry with
                # an aggressive corrective hint that quotes its own
                # off-track output back to it.
                if attempt >= _MAX_ATTEMPTS:
                    raise
                last_raw = oe.last_raw
                offending = oe.last_raw[:300] if oe.last_raw else "(空响应)"
                attempt_user = user_prompt + (
                    "\n\n## 协议违规修正(第 " + str(attempt) + " 次重试)\n"
                    "你上一次的响应**没有调用 submit_extraction 工具**,而是产出了:\n"
                    "```\n" + offending + "\n```\n"
                    "这是协议违规。本次请**严格**通过 submit_extraction 工具调用提交结果,"
                    "不要输出任何 text 类型的 content_block。"
                )
        raise LLMOutputError(
            "exhausted retries",
            attempts=_MAX_ATTEMPTS,
            last_raw=last_raw,
        )

    def _maybe_disable_thinking(self, body: dict[str, Any]) -> None:
        """Append the thinking-disabled hint when configured.

        GLM-5.1's Anthropic-compatible gateway forwards `thinking.type =
        "disabled"` to Zhipu's `enable_thinking: false`. When the gateway
        version doesn't recognize it, the field is silently ignored — so
        adding it is safe whether or not the upstream supports it. The
        guarded streaming abort (max_thinking_chars) is the safety net
        if the field is ignored AND CoT runs away.
        """
        if self._disable_thinking:
            body["thinking"] = {"type": "disabled"}

    async def _tool_call(
        self, system_prompt: str, user_prompt: str, schema_class: type[BaseModel]
    ) -> dict[str, Any]:
        body = {
            "model": self._model,
            "max_tokens": 8192,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
            "tools": [
                derive_tool_schema(
                    name=_TOOL_NAME, description=_TOOL_DESC, schema_class=schema_class
                )
            ],
            "tool_choice": {"type": "tool", "name": _TOOL_NAME},
        }
        self._maybe_disable_thinking(body)
        data = await self._post(body)
        for block in data.get("content", []):
            if block.get("type") == "tool_use" and block.get("name") == _TOOL_NAME:
                return dict(block.get("input", {}))
        raise LLMOutputError(
            "tool_use block missing from response",
            attempts=1,
            last_raw=json.dumps(data, ensure_ascii=False)[:2000],
        )

    async def _raw_call(self, system_prompt: str, user_prompt: str) -> str:
        body = {
            "model": self._model,
            "max_tokens": 8192,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        data = await self._post(body)
        chunks = [b.get("text", "") for b in data.get("content", []) if b.get("type") == "text"]
        return "\n".join(chunks)

    async def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url,
                timeout=self._timeout,
                transport=self._transport,
                headers={"user-agent": "BOT050/0.0.1"},
            ) as client:
                resp = await client.post("/v1/messages", json=body, headers=headers)
        except httpx.TimeoutException as te:
            raise LLMTimeoutError(
                f"LLM call exceeded {self._timeout}s", seconds=self._timeout
            ) from te
        except httpx.HTTPError as he:
            raise LLMProviderDownError(f"transport error: {he!r}") from he
        if resp.status_code >= 500:
            raise LLMProviderDownError(f"gateway returned {resp.status_code}: {resp.text[:500]}")
        if resp.status_code >= 400:
            raise LLMProviderDownError(f"gateway returned {resp.status_code}: {resp.text[:500]}")
        return dict(resp.json())

    async def _tool_call_streaming(
        self,
        system_prompt: str,
        user_prompt: str,
        schema_class: type[BaseModel],
        progress_cb: ProgressCallback,
    ) -> dict[str, Any]:
        """Stream-mode variant of _tool_call.

        Sends `stream: true` to the Anthropic-compatible gateway and
        consumes the resulting SSE event stream. Tool-use partial JSON
        deltas are accumulated into the final `tool_use.input` dict.
        Every ~5 deltas we forward a progress event upstream so the
        browser sees real motion ("已生成 N 字符") instead of a
        completely opaque GLM call.
        """
        body = {
            "model": self._model,
            "max_tokens": 8192,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
            "tools": [
                derive_tool_schema(
                    name=_TOOL_NAME, description=_TOOL_DESC, schema_class=schema_class
                )
            ],
            "tool_choice": {"type": "tool", "name": _TOOL_NAME},
            "stream": True,
        }
        self._maybe_disable_thinking(body)
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
            "accept": "text/event-stream",
            # Critical for SSE: refuse gzip/br compression. Compressed
            # streams buffer until a block fills, defeating live token
            # streaming and producing the "first byte at 41s then
            # everything" failure mode.
            "accept-encoding": "identity",
            "cache-control": "no-cache",
        }

        accumulated_json = ""
        accumulated_thinking = ""
        accumulated_text = ""  # text_delta lives in its OWN block; never JSON
        deltas = 0
        bytes_received = 0
        # Throttle progress emits so SSE volume stays bounded — GLM-5.1
        # fires thinking_delta tokens very fast (multiple per second).
        last_progress_emit = 0
        # Char offsets we've already shipped to the client. Each emit
        # ships only the slice past the offset so the UI can append
        # incrementally without retransmitting the whole CoT every tick.
        thinking_emit_offset = 0
        text_emit_offset = 0
        json_emit_offset = 0

        async def emit_tokens_progress(event_label: str = "tokens") -> None:
            """Bundle current state into one progress event.

            GLM-5.1 emits THREE distinct delta streams, each belonging
            to a different content_block type:
              - thinking_delta  → "thinking" block (chain-of-thought)
              - text_delta      → "text" block (preamble / refusal text)
              - input_json_delta → "tool_use" block (the structured answer)

            We surface all three so the UI can show what's happening,
            but ONLY input_json_delta feeds the downstream JSON parser
            — mixing text_delta in here was the cause of the
            'Expecting value: line 1 column 1 (char 0)' bug.

            Each emit also includes the INCREMENTAL slice of each
            content stream since the last emit (thinking_delta_text /
            text_delta_text / json_delta_text). The frontend appends
            these to a live preview window so the user sees the actual
            CoT prose, not just a character counter ticking up.
            """
            nonlocal thinking_emit_offset, text_emit_offset, json_emit_offset
            thinking_slice = accumulated_thinking[thinking_emit_offset:]
            text_slice = accumulated_text[text_emit_offset:]
            json_slice = accumulated_json[json_emit_offset:]
            thinking_emit_offset = len(accumulated_thinking)
            text_emit_offset = len(accumulated_text)
            json_emit_offset = len(accumulated_json)
            await progress_cb(
                {
                    "event": event_label,
                    "deltas": deltas,
                    "thinking_chars": len(accumulated_thinking),
                    "text_chars": len(accumulated_text),
                    "chars": len(accumulated_json),
                    "bytes": bytes_received,
                    "thinking_delta_text": thinking_slice,
                    "text_delta_text": text_slice,
                    "json_delta_text": json_slice,
                    "label": (
                        "GLM 思考 "
                        + str(len(accumulated_thinking))
                        + " 字 · 解释 "
                        + str(len(accumulated_text))
                        + " 字 · 输出 "
                        + str(len(accumulated_json))
                        + " 字"
                    ),
                }
            )

        try:
            async with (
                httpx.AsyncClient(
                    base_url=self._base_url,
                    timeout=self._timeout,
                    transport=self._transport,
                    headers={"user-agent": "BOT050/0.0.1"},
                ) as client,
                client.stream("POST", "/v1/messages", json=body, headers=headers) as resp,
            ):
                logger.info(
                    "GLM stream opened: status=%s content-type=%s content-encoding=%s",
                    resp.status_code,
                    resp.headers.get("content-type"),
                    resp.headers.get("content-encoding", "(none)"),
                )
                if resp.status_code >= 400:
                    body_bytes = await resp.aread()
                    text = body_bytes.decode("utf-8", errors="replace")[:500]
                    raise LLMProviderDownError(f"gateway returned {resp.status_code}: {text}")

                await progress_cb(
                    {
                        "event": "stream_open",
                        "label": "GLM 中转站已建立流式连接",
                    }
                )

                buffer = ""
                async for chunk in resp.aiter_text():
                    bytes_received += len(chunk)
                    buffer += chunk
                    # Anthropic SSE frames are separated by \n\n and
                    # may contain multiple `event:` / `data:` lines.
                    while True:
                        sep = buffer.find("\n\n")
                        if sep == -1:
                            break
                        block = buffer[:sep]
                        buffer = buffer[sep + 2 :]
                        event_name = "message"
                        data_str = ""
                        for line in block.split("\n"):
                            if line.startswith("event:"):
                                event_name = line[6:].strip()
                            elif line.startswith("data:"):
                                data_str += line[5:].lstrip()
                        if not data_str:
                            continue
                        try:
                            data = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue

                        if event_name == "content_block_delta":
                            delta = data.get("delta", {})
                            delta_type = delta.get("type")
                            if delta_type == "input_json_delta":
                                accumulated_json += delta.get("partial_json", "")
                                deltas += 1
                            elif delta_type == "thinking_delta":
                                # GLM-5.1 specific: chain-of-thought
                                # tokens emitted before the tool_use
                                # block opens. Surface them so the
                                # user sees motion during the long
                                # reasoning phase.
                                accumulated_thinking += delta.get("thinking", "")
                                deltas += 1
                                # Safety net: if disable_thinking was
                                # ignored by the gateway and CoT is
                                # melting down, abort instead of
                                # waiting the full timeout. The error
                                # surfaces directly to the route
                                # (it's not LLMOutputError so the
                                # retry loop won't catch it).
                                if (
                                    self._max_thinking_chars > 0
                                    and len(accumulated_thinking) >= self._max_thinking_chars
                                ):
                                    # Force a final progress emit so
                                    # the UI reflects the final
                                    # thinking-char count before the
                                    # error surfaces.
                                    await emit_tokens_progress("tokens")
                                    raise LLMThinkingRunawayError(
                                        "GLM 思考已达 "
                                        + str(len(accumulated_thinking))
                                        + " 字仍未输出工具调用"
                                        "（上限 "
                                        + str(self._max_thinking_chars)
                                        + " 字）。请缩窄 prompt:"
                                        "把宽泛主题(如「整个集采环路」)拆成"
                                        "具体子问题(如「集采流程的核心三方:"
                                        "医保局/医院/药企」)。",
                                        thinking_chars=len(accumulated_thinking),
                                        limit=self._max_thinking_chars,
                                    )
                            elif delta_type == "text_delta":
                                # Preamble / refusal text. STAYS OUT
                                # of accumulated_json — feeding it
                                # in caused the "Expecting value
                                # char 0" parse failure when GLM
                                # opened with a Chinese explanation
                                # before (or instead of) the tool
                                # call.
                                accumulated_text += delta.get("text", "")
                                deltas += 1
                            if deltas - last_progress_emit >= 3:
                                last_progress_emit = deltas
                                await emit_tokens_progress("tokens")
                        elif event_name == "content_block_stop":
                            # Force-flush at each block boundary
                            # (thinking → text → tool_use transitions
                            # are the most user-meaningful ticks).
                            if deltas > last_progress_emit:
                                last_progress_emit = deltas
                                await emit_tokens_progress("tokens")
                        elif event_name == "message_delta":
                            # Carries stop_reason + final usage. If
                            # stop_reason is max_tokens we want to
                            # surface that explicitly downstream.
                            stop_reason = data.get("delta", {}).get("stop_reason")
                            if stop_reason and stop_reason not in (
                                "tool_use",
                                "end_turn",
                            ):
                                logger.warning(
                                    "GLM stream ended with stop_reason=%s; "
                                    "thinking=%d text=%d json=%d",
                                    stop_reason,
                                    len(accumulated_thinking),
                                    len(accumulated_text),
                                    len(accumulated_json),
                                )
                        elif event_name == "message_stop":
                            if deltas > last_progress_emit:
                                await emit_tokens_progress("tokens")
                        elif event_name == "error":
                            # Anthropic-style streamed error. Data
                            # shape: {"type":"error","error":{"type":"...","message":"..."}}
                            err = data.get("error", {})
                            err_type = err.get("type", "unknown")
                            err_msg = err.get("message", str(data))
                            raise LLMProviderDownError(
                                f"gateway error event ({err_type}): {err_msg}"
                            )
                        else:
                            # Unknown event types — log so we can
                            # extend support if the gateway adds new
                            # ones. Notably ping/keepalive frames
                            # land here harmlessly.
                            logger.debug(
                                "unknown SSE event type=%r data=%s",
                                event_name,
                                data_str[:200],
                            )
        except httpx.TimeoutException as te:
            raise LLMTimeoutError(
                f"LLM call exceeded {self._timeout}s", seconds=self._timeout
            ) from te
        except httpx.HTTPError as he:
            raise LLMProviderDownError(f"transport error: {he!r}") from he

        logger.info(
            "GLM stream closed: bytes=%d deltas=%d thinking_chars=%d text_chars=%d json_chars=%d",
            bytes_received,
            deltas,
            len(accumulated_thinking),
            len(accumulated_text),
            len(accumulated_json),
        )

        if not accumulated_json.strip():
            # GLM produced no tool_use deltas. Three common reasons:
            # 1. Model returned text-only (refusal/explanation) — we
            #    captured it in accumulated_text. Surface that so the
            #    upstream retry loop can include it in the correction
            #    hint, OR fall back to extracting a JSON block out of
            #    it (some models embed JSON in fenced code).
            # 2. Stream cut off prematurely (network/proxy buffering).
            # 3. Model emitted thinking_delta but never opened a
            #    tool_use block before stop — usually a max_tokens cap
            #    being hit during the thinking phase.
            embedded = extract_json_block(accumulated_text)
            if embedded:
                try:
                    return dict(json.loads(embedded))
                except json.JSONDecodeError:
                    pass
            if accumulated_text:
                preview = accumulated_text[:500]
                raise LLMOutputError(
                    f"no tool_use deltas in stream; got text instead: {preview}",
                    attempts=1,
                    last_raw=accumulated_text[:2000],
                )
            if accumulated_thinking:
                # Thinking-only response — model never produced output.
                # Likely max_tokens exhausted in CoT. Surface the
                # thinking preview so the user can see what happened.
                preview = accumulated_thinking[-300:]
                raise LLMOutputError(
                    "GLM only produced thinking, no tool_use output "
                    f"(thinking ended with: ...{preview})",
                    attempts=1,
                    last_raw=accumulated_thinking[-2000:],
                )
            raise LLMOutputError(
                f"empty stream from gateway (received {bytes_received} bytes, {deltas} deltas)",
                attempts=1,
                last_raw="",
            )
        try:
            return dict(json.loads(accumulated_json))
        except json.JSONDecodeError as je:
            raise LLMOutputError(
                f"streamed JSON malformed: {je}",
                attempts=1,
                last_raw=accumulated_json[:2000],
            ) from je
