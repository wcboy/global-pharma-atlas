"""API-backed structured JSON job runner for Codex-equivalent extraction.

This module intentionally mirrors the local ``codex exec`` boundary:
callers prepare the exact same prompt bundle, then expect exactly one
structured JSON object back. Database writes, citation validation, and
draft replay remain owned by the route layer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bot050.agents.codex_local import CodexExecutionError, _parse_codex_stdout
from bot050.agents.events import MessageCompleteEvent, TextDeltaEvent
from bot050.agents.mimo_client import MimoAgentClient


class ApiJsonJobError(RuntimeError):
    pass


@dataclass(frozen=True)
class ApiJsonJobSettings:
    provider: str
    base_url: str
    api_key: str
    model: str
    timeout_seconds: int
    max_completion_tokens: int
    max_thinking_chars: int


_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)


def _parse_api_output(text: str) -> dict[str, Any]:
    try:
        return _parse_codex_stdout(text)
    except CodexExecutionError:
        pass

    fenced = _JSON_FENCE_RE.findall(text)
    for candidate in reversed(fenced):
        try:
            return _parse_codex_stdout(candidate)
        except CodexExecutionError:
            continue

    raise ApiJsonJobError("API output did not contain a structured extraction result")


def _build_client(settings: ApiJsonJobSettings) -> MimoAgentClient:
    provider = settings.provider.lower()
    if provider != "mimo":
        raise ApiJsonJobError(f"unsupported API JSON provider {settings.provider!r}")
    if not settings.base_url:
        raise ApiJsonJobError("MiMo base_url is required")
    if not settings.api_key:
        raise ApiJsonJobError("MiMo api_key is required")
    return MimoAgentClient(
        base_url=settings.base_url,
        api_key=settings.api_key,
        model=settings.model,
        timeout_seconds=settings.timeout_seconds,
        max_completion_tokens=settings.max_completion_tokens,
        max_thinking_chars=settings.max_thinking_chars,
    )


async def run_api_json_job(
    *,
    settings: ApiJsonJobSettings,
    prompt_path: Path,
) -> dict[str, Any]:
    prompt = prompt_path.read_text(encoding="utf-8")
    client = _build_client(settings)
    text_parts: list[str] = []
    complete_text_parts: list[str] = []

    async for event in client.chat_with_tools(
        messages=[{"role": "user", "content": [{"type": "text", "text": prompt}]}],
        tools=[],
        system=(
            "You are an API-backed Codex-equivalent structured extraction runner. "
            "Use only the user's prompt as input. Return exactly one JSON object, "
            "with no Markdown fences and no explanatory prose."
        ),
        max_tokens=settings.max_completion_tokens,
    ):
        if isinstance(event, TextDeltaEvent):
            text_parts.append(event.text)
        elif isinstance(event, MessageCompleteEvent):
            for block in event.content:
                if block.get("type") == "text" and block.get("text"):
                    complete_text_parts.append(str(block["text"]))

    text = "".join(text_parts).strip() or "".join(complete_text_parts).strip()
    if not text:
        raise ApiJsonJobError("API output did not contain a structured extraction result")
    return _parse_api_output(text)
