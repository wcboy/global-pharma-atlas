"""Tests for QianfanOcrClient — async OpenRouter wrapper around
baidu/qianfan-ocr-fast:free. Mocks httpx via respx."""

from __future__ import annotations

import base64

import httpx
import pytest
import respx

from bot050.ingestors._qianfan_ocr import QianfanOcrClient, QianfanOcrError

_BASE = "https://openrouter.ai/api/v1"
_FAKE_B64 = base64.b64encode(b"fakepng").decode()


def _ok_payload(text: str, finish_reason: str = "stop") -> dict:
    return {
        "id": "chatcmpl-x",
        "model": "baidu/qianfan-ocr-fast-20260420",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": finish_reason,
            }
        ],
        "usage": {
            "prompt_tokens": 10,
            "completion_tokens": len(text),
            "total_tokens": 10 + len(text),
        },
    }


@pytest.mark.asyncio
async def test_recognize_image_returns_text_and_confidence():
    async with respx.mock(base_url=_BASE) as mock:
        mock.post("/chat/completions").mock(
            return_value=httpx.Response(200, json=_ok_payload("识别出的文字"))
        )
        client = QianfanOcrClient(
            api_key="sk-test", base_url=_BASE, model="baidu/qianfan-ocr-fast:free"
        )
        text, conf = await client.recognize_image(_FAKE_B64)
    assert text == "识别出的文字"
    assert 0.0 <= conf <= 1.0
    # finish_reason == "stop" should give a positive confidence (not zero)
    assert conf > 0.0


@pytest.mark.asyncio
async def test_recognize_image_retries_on_429_then_succeeds():
    async with respx.mock(base_url=_BASE) as mock:
        route = mock.post("/chat/completions")
        route.side_effect = [
            httpx.Response(429, json={"error": {"message": "rate limit"}}),
            httpx.Response(429, json={"error": {"message": "rate limit"}}),
            httpx.Response(200, json=_ok_payload("终于成功")),
        ]
        client = QianfanOcrClient(
            api_key="sk-test",
            base_url=_BASE,
            model="baidu/qianfan-ocr-fast:free",
            max_retries=5,
            backoff_base=0.0,  # no sleep in tests
        )
        text, _ = await client.recognize_image(_FAKE_B64)
    assert text == "终于成功"
    assert route.call_count == 3


@pytest.mark.asyncio
async def test_recognize_image_raises_after_max_retries():
    async with respx.mock(base_url=_BASE) as mock:
        mock.post("/chat/completions").mock(
            return_value=httpx.Response(429, json={"error": {"message": "rate limit"}})
        )
        client = QianfanOcrClient(
            api_key="sk-test",
            base_url=_BASE,
            model="baidu/qianfan-ocr-fast:free",
            max_retries=2,
            backoff_base=0.0,
        )
        with pytest.raises(QianfanOcrError, match="rate limit|max retries"):
            await client.recognize_image(_FAKE_B64)


@pytest.mark.asyncio
async def test_recognize_image_raises_on_auth_failure():
    async with respx.mock(base_url=_BASE) as mock:
        mock.post("/chat/completions").mock(
            return_value=httpx.Response(401, json={"error": {"message": "invalid api key"}})
        )
        client = QianfanOcrClient(
            api_key="sk-bad", base_url=_BASE, model="baidu/qianfan-ocr-fast:free"
        )
        with pytest.raises(QianfanOcrError, match="invalid api key|401"):
            await client.recognize_image(_FAKE_B64)


@pytest.mark.asyncio
async def test_recognize_image_sends_image_data_url_and_model():
    captured: dict = {}

    def capture(request: httpx.Request) -> httpx.Response:
        import json as _json

        captured["body"] = _json.loads(request.content.decode())
        captured["auth"] = request.headers.get("Authorization")
        return httpx.Response(200, json=_ok_payload("hi"))

    async with respx.mock(base_url=_BASE) as mock:
        mock.post("/chat/completions").mock(side_effect=capture)
        client = QianfanOcrClient(
            api_key="sk-test",
            base_url=_BASE,
            model="baidu/qianfan-ocr-fast:free",
        )
        await client.recognize_image(_FAKE_B64, hint="政策文件首页")

    assert captured["auth"] == "Bearer sk-test"
    body = captured["body"]
    assert body["model"] == "baidu/qianfan-ocr-fast:free"
    # multimodal message: must contain image_url with data: URI
    parts = body["messages"][-1]["content"]
    image_parts = [p for p in parts if isinstance(p, dict) and p.get("type") == "image_url"]
    assert len(image_parts) == 1
    assert image_parts[0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert _FAKE_B64 in image_parts[0]["image_url"]["url"]


@pytest.mark.asyncio
async def test_recognize_image_rejects_empty_payload():
    client = QianfanOcrClient(
        api_key="sk-test", base_url=_BASE, model="baidu/qianfan-ocr-fast:free"
    )
    with pytest.raises(ValueError, match="empty"):
        await client.recognize_image("")


@pytest.mark.asyncio
async def test_confidence_drops_when_finish_reason_is_length():
    """Finish-reason `length` means the model was truncated → lower
    confidence in the recognized text since we may be missing chars."""

    async with respx.mock(base_url=_BASE) as mock:
        mock.post("/chat/completions").mock(
            return_value=httpx.Response(200, json=_ok_payload("x" * 100, finish_reason="length"))
        )
        client = QianfanOcrClient(
            api_key="sk-test", base_url=_BASE, model="baidu/qianfan-ocr-fast:free"
        )
        _, conf_truncated = await client.recognize_image(_FAKE_B64)

    async with respx.mock(base_url=_BASE) as mock:
        mock.post("/chat/completions").mock(
            return_value=httpx.Response(200, json=_ok_payload("x" * 100, finish_reason="stop"))
        )
        client = QianfanOcrClient(
            api_key="sk-test", base_url=_BASE, model="baidu/qianfan-ocr-fast:free"
        )
        _, conf_clean = await client.recognize_image(_FAKE_B64)

    assert conf_truncated < conf_clean
