from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from bot050.agents.events import MessageCompleteEvent, TextDeltaEvent


def test_mimo_api_json_job_collects_text_and_parses_json(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from bot050.agents import api_json_job
    from bot050.agents.mimo_client import MimoAgentClient

    captured: dict[str, Any] = {}

    async def fake_chat_with_tools(self: MimoAgentClient, **kwargs: Any):
        captured.update(kwargs)
        yield TextDeltaEvent(text='{"summary":"ok",')
        yield TextDeltaEvent(text='"operations":[]}')
        yield MessageCompleteEvent(
            stop_reason="end_turn",
            content=[{"type": "text", "text": '{"summary":"ok","operations":[]}'}],
            usage={"input_tokens": 10, "output_tokens": 3},
        )

    monkeypatch.setattr(MimoAgentClient, "chat_with_tools", fake_chat_with_tools)
    prompt_path = tmp_path / "prompt.md"
    prompt_path.write_text("return json", encoding="utf-8")

    result = asyncio.run(
        api_json_job.run_api_json_job(
            settings=api_json_job.ApiJsonJobSettings(
                provider="mimo",
                base_url="https://token-plan-sgp.xiaomimimo.com/v1",
                api_key="tp-test",
                model="mimo-v2.5-pro",
                timeout_seconds=30,
                max_completion_tokens=16384,
                max_thinking_chars=20000,
            ),
            prompt_path=prompt_path,
        )
    )

    assert result == {"summary": "ok", "operations": []}
    assert captured["tools"] == []
    assert captured["system"]
    assert captured["messages"][0]["content"][0]["text"] == "return json"


def test_mimo_api_json_job_rejects_empty_or_non_json_output(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from bot050.agents import api_json_job
    from bot050.agents.mimo_client import MimoAgentClient

    async def fake_chat_with_tools(self: MimoAgentClient, **kwargs: Any):
        yield TextDeltaEvent(text="not json")
        yield MessageCompleteEvent(
            stop_reason="end_turn",
            content=[{"type": "text", "text": "not json"}],
            usage=None,
        )

    monkeypatch.setattr(MimoAgentClient, "chat_with_tools", fake_chat_with_tools)
    prompt_path = tmp_path / "prompt.md"
    prompt_path.write_text("return json", encoding="utf-8")

    with pytest.raises(api_json_job.ApiJsonJobError, match="structured extraction result"):
        asyncio.run(
            api_json_job.run_api_json_job(
                settings=api_json_job.ApiJsonJobSettings(
                    provider="mimo",
                    base_url="https://token-plan-sgp.xiaomimimo.com/v1",
                    api_key="tp-test",
                    model="mimo-v2.5-pro",
                    timeout_seconds=30,
                    max_completion_tokens=16384,
                    max_thinking_chars=20000,
                ),
                prompt_path=prompt_path,
            )
        )
