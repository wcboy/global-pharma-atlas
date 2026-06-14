"""OpenRouter wrapper around `baidu/qianfan-ocr-fast:free` for image OCR.

Module-private (`_qianfan_ocr`) because the ingestors layer is the only
consumer — public callers should depend on `PdfOcrIngestor` /
`OcrIngestor` instead of constructing this client directly.

Confidence heuristic: qianfan-ocr-fast does not return per-token
confidence, so we derive a scalar from response shape:

- `finish_reason == "stop"` → base 0.92 (clean completion)
- `finish_reason == "length"` → base 0.55 (truncated, may be missing chars)
- final score is multiplied by `min(len(text)/20, 1.0)` so very short
  responses (≤ 20 chars) are gently downweighted, since OCR misses
  often manifest as near-empty output.

This is documented heuristic, not a measured probability. Replace with
real confidence if a future model returns it.
"""

from __future__ import annotations

import asyncio
import os

import httpx


class QianfanOcrError(RuntimeError):
    """Raised when the OpenRouter call fails after retries or auth fails."""


class QianfanOcrClient:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://openrouter.ai/api/v1",
        model: str = "baidu/qianfan-ocr-fast:free",
        max_retries: int = 5,
        backoff_base: float = 2.0,
        timeout_seconds: float = 60.0,
        http_referer: str = os.environ.get(
            "QIANFAN_HTTP_REFERER", "https://github.com/wcboy/global-pharma-atlas"
        ),
        x_title: str = "BOT050 OCR",
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.timeout_seconds = timeout_seconds
        self.http_referer = http_referer
        self.x_title = x_title

    async def recognize_image(self, image_b64: str, *, hint: str = "") -> tuple[str, float]:
        if not image_b64:
            raise ValueError("empty image payload")

        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "HTTP-Referer": self.http_referer,
            "X-Title": self.x_title,
            "Content-Type": "application/json",
        }
        prompt = hint or "Extract all text from this image, preserving line breaks."
        body = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{image_b64}"},
                        },
                    ],
                }
            ],
            "temperature": 0.0,
        }

        last_error: str | None = None
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            for attempt in range(self.max_retries + 1):
                response = await client.post(url, headers=headers, json=body)
                if response.status_code == 200:
                    return self._parse_success(response.json())
                if response.status_code == 429 and attempt < self.max_retries:
                    await asyncio.sleep(self.backoff_base * (2**attempt))
                    last_error = "rate limit (429)"
                    continue
                raise QianfanOcrError(f"OpenRouter {response.status_code}: {response.text[:200]}")

        raise QianfanOcrError(f"max retries exceeded: {last_error}")

    @staticmethod
    def _parse_success(payload: dict) -> tuple[str, float]:
        choice = payload["choices"][0]
        text = choice["message"]["content"] or ""
        finish_reason = choice.get("finish_reason", "stop")
        base = 0.92 if finish_reason == "stop" else 0.55
        text_factor = min(len(text.strip()) / 20, 1.0)
        confidence = round(base * text_factor, 3)
        return text, confidence
