"""Tests for the settings → QianfanOcrClient factory."""

from __future__ import annotations

from bot050.config import Settings
from bot050.ingestors._qianfan_factory import qianfan_ocr_client_from_settings


def test_factory_returns_none_when_api_key_missing() -> None:
    settings = Settings(openrouter_api_key=None)
    assert qianfan_ocr_client_from_settings(settings) is None


def test_factory_returns_none_when_api_key_empty_string() -> None:
    settings = Settings(openrouter_api_key="")
    assert qianfan_ocr_client_from_settings(settings) is None


def test_factory_returns_client_when_key_present() -> None:
    settings = Settings(
        openrouter_api_key="sk-test",
        openrouter_base_url="https://openrouter.ai/api/v1",
        ocr_model="baidu/qianfan-ocr-fast:free",
    )
    client = qianfan_ocr_client_from_settings(settings)
    assert client is not None
    assert client.api_key == "sk-test"
    assert client.base_url == "https://openrouter.ai/api/v1"
    assert client.model == "baidu/qianfan-ocr-fast:free"
