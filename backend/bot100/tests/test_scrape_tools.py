"""Unit tests for BOT100 scrape_policy / scrape_web tool contracts.

These tests do not touch the network. They patch the tiered fetcher so the
assertions stay focused on URL deduplication, checkpoint shape, and the
notify-friendly result payload.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_BOT100_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_BOT100_SRC) not in sys.path:
    sys.path.insert(0, str(_BOT100_SRC))

from bot100.harness.tools.config import ToolConfig  # noqa: E402
from bot100.harness.tools.incremental_scraper import (  # noqa: E402
    FetchResult,
    apply_response_encoding,
    fetch_html_tiered_with_meta,
    resolve_country_profile,
)
from bot100.harness.tools.scrape import ScrapeTool  # noqa: E402
from bot100.harness.tools.scrape_policy import ScrapePolicyTool  # noqa: E402
from bot100.harness.tools.scrape_web import ScrapeWebTool  # noqa: E402


@pytest.fixture
def tool_config(tmp_path: Path) -> ToolConfig:
    return ToolConfig(
        bot_root=str(tmp_path),
        data_dir=str(tmp_path / "data"),
        venv_python=sys.executable,
    )


def _fetch(html: str, *, method: str = "requests") -> FetchResult:
    return FetchResult(
        html=html,
        method=method,
        status_code=200,
        final_url="https://example.gov.cn/doc",
        content_type="text/html; charset=utf-8",
        elapsed_ms=12,
    )


def test_scrape_web_writes_markdown_checkpoint_and_hits_cache(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    html = "<html><head><title>测试网页</title></head><body>content</body></html>"
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.fetch_html_tiered_with_meta",
        lambda url: _fetch(html, method="requests"),
    )
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.html_to_markdown",
        lambda html, url="", title="": f"# {title}\n" + ("网页正文" * 80),
    )

    out_dir = tmp_path / "pages"
    tool = ScrapeWebTool(tool_config)
    first = tool.execute({"url": "https://Example.gov.cn/doc?utm_source=x&a=1", "output_dir": str(out_dir)})

    assert first.status == "success", first.error
    assert first.output["cached"] is False
    assert first.output["method"] == "tiered_markdown"
    assert first.output["fetch"]["method"] == "requests"
    assert first.output["file"]["exists"] is True
    assert first.output["file"]["basename"].endswith(".md")
    assert first.output["checkpoint"]["stats"] == {"downloaded": 1, "ok": 1, "dedup": 0, "fail": 0}

    progress = json.loads((out_dir / "_progress.json").read_text(encoding="utf-8"))
    assert len(progress["downloaded_urls"]) == 1
    record = next(iter(progress["url_records"].values()))
    assert record["method"] == "requests_markdown"
    assert record["title"] == "测试网页"

    second = tool.execute({"url": "https://example.gov.cn/doc?a=1", "output_dir": str(out_dir)})

    assert second.status == "success"
    assert second.output["cached"] is True
    assert second.output["method"] == "dedup_cache"
    assert second.output["file"]["exists"] is True
    progress_after = json.loads((out_dir / "_progress.json").read_text(encoding="utf-8"))
    assert len(progress_after["downloaded_urls"]) == 1
    assert progress_after["stats"]["dedup"] == 1


def test_scrape_policy_saves_unvalidated_html_when_keywords_do_not_match(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    html = "<html><head><title>普通新闻</title></head><body>content</body></html>"
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.fetch_html_tiered_with_meta",
        lambda url: _fetch(html, method="curl_cffi"),
    )
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.html_to_markdown",
        lambda html, url="", title="": "普通网页正文" * 80,
    )

    out_dir = tmp_path / "policies"
    tool = ScrapePolicyTool(tool_config)
    result = tool.execute(
        {
            "url": "https://gov.example.cn/news/1",
            "output_dir": str(out_dir),
            "keywords": ["医保", "采购"],
        }
    )

    # Policy validation failures now return failed while still saving an artifact
    # for manual review; web partial-save remains success.
    assert result.status == "failed"
    assert result.output["method"] == "tiered_html_unvalidated"
    assert result.output["relevance"]["valid"] is False
    assert result.output["relevance"]["reason"] == "missing_keywords"
    assert result.output["fetch"]["method"] == "curl_cffi"
    assert result.output["file"]["basename"].endswith(".html")
    assert (out_dir / "_progress.json").is_file()


def test_scrape_policy_writes_markdown_when_policy_keywords_match(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    html = "<html><head><title>医保采购通知</title></head><body>content</body></html>"
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.fetch_html_tiered_with_meta",
        lambda url: _fetch(html, method="playwright"),
    )
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.html_to_markdown",
        lambda html, url="", title="": "关于医保药品采购政策的通知" * 30,
    )

    out_dir = tmp_path / "policies"
    result = ScrapePolicyTool(tool_config).execute(
        {"url": "https://gov.example.cn/policy/1", "output_dir": str(out_dir)}
    )

    assert result.status == "success", result.error
    assert result.output["method"] == "tiered_markdown"
    assert result.output["relevance"]["valid"] is True
    assert "医保" in result.output["relevance"]["matched_keywords"]
    assert result.output["file"]["basename"].endswith(".md")


@pytest.mark.parametrize("tool_cls", [ScrapeTool, ScrapeWebTool, ScrapePolicyTool])
def test_scrape_tools_reject_non_http_urls(tool_cls: type, tool_config: ToolConfig) -> None:
    result = tool_cls(tool_config).execute({"url": "file:///etc/passwd"})
    assert result.status == "failed"
    assert "http or https" in (result.error or "")


def test_response_encoding_applies_apparent_encoding() -> None:
    class FakeResponse:
        headers = {}
        encoding = None
        apparent_encoding = "GB2312"

    resp = FakeResponse()

    apply_response_encoding(resp)

    assert resp.encoding == "GB2312"


def test_country_tw_stub_falls_back_to_cn() -> None:
    profile = resolve_country_profile("tw", url="https://www.nhi.gov.tw/policy")

    assert profile["country_requested"] == "tw"
    assert profile["country_resolved"] == "cn_fallback"
    assert profile["country_resolution_reason"] == "stub_fallback"
    assert profile["required_keyword_count"] == 2
    assert "医保" in profile["keywords"]


def test_retry_after_header_triggers_bounded_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeResponse:
        def __init__(self, status_code: int, text: str, headers: dict[str, str]) -> None:
            self.status_code = status_code
            self.text = text
            self.headers = headers
            self.url = "https://example.gov.cn/doc"

    class FakeCurlRequests:
        calls = 0

        @classmethod
        def get(cls, *args, **kwargs):
            cls.calls += 1
            if cls.calls == 1:
                return FakeResponse(429, "", {"Retry-After": "1"})
            return FakeResponse(200, "<html><body>医保采购政策正文</body></html>", {"content-type": "text/html"})

    class FakeCurlCffi:
        requests = FakeCurlRequests

    sleep_calls: list[float] = []
    monkeypatch.setitem(sys.modules, "curl_cffi", FakeCurlCffi)
    monkeypatch.setattr("bot100.harness.tools.incremental_scraper.time.sleep", sleep_calls.append)
    monkeypatch.setattr("bot100.harness.tools.incremental_scraper.random.uniform", lambda a, b: 0.0)

    result = fetch_html_tiered_with_meta("https://example.gov.cn/doc", delay_range=(0.0, 0.0))

    assert result.status_code == 200
    assert result.method == "curl_cffi"
    assert "医保采购" in (result.html or "")
    assert FakeCurlRequests.calls == 2
    assert 1.0 in sleep_calls


def test_scrape_auto_resolves_pdf_url_to_policy_without_sniff(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    def fail_fetch(url: str):
        raise AssertionError("auto pdf should not fetch HTML for sniffing")

    monkeypatch.setattr("bot100.harness.tools.scrape.fetch_html_tiered_with_meta", fail_fetch)
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.download_binary_with_meta",
        lambda url, output_dir, stem, *, document_type, min_bytes=2048: {
            "ok": True,
            "document_type": document_type,
            "saved_format": "pdf",
            "file": {
                "file": str(tmp_path / "policies" / f"{stem}.pdf"),
                "exists": True,
                "bytes": 4096,
                "basename": f"{stem}.pdf",
            },
            "bytes": 4096,
        },
    )

    result = ScrapeTool(tool_config).execute(
        {
            "url": "https://example.org/files/policy.pdf",
            "output_dir": str(tmp_path / "policies"),
        }
    )

    assert result.status == "success", result.error
    assert result.output["profile_resolved"] == "policy"
    assert result.output["profile_resolution_reason"] == "auto_pdf_url"
    assert result.output["method"] == "pdf_download"
    assert result.output["artifact_type"] == "pdf"


def test_scrape_auto_rejects_global_blacklist_before_fetch(
    monkeypatch: pytest.MonkeyPatch,
    tool_config: ToolConfig,
) -> None:
    def fail_fetch(url: str):
        raise AssertionError("blacklisted host should be rejected before fetch")

    monkeypatch.setattr("bot100.harness.tools.scrape.fetch_html_tiered_with_meta", fail_fetch)

    result = ScrapeTool(tool_config).execute({"url": "https://mp.weixin.qq.com/s/example"})

    assert result.status == "failed"
    assert result.output["profile_resolution_reason"] == "blacklisted_domain"
    assert result.output["validation"]["action"] == "rejected"


def test_scrape_auto_resolves_gov_host_to_policy(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    html = "<html><head><title>医保采购通知</title></head><body>content</body></html>"
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.fetch_html_tiered_with_meta",
        lambda url: _fetch(html, method="requests"),
    )
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.html_to_markdown",
        lambda html, url="", title="": "医保药品集中采购政策通知" * 30,
    )

    result = ScrapeTool(tool_config).execute(
        {"url": "https://www.example.gov.cn/policy/1", "output_dir": str(tmp_path / "policies")}
    )

    assert result.status == "success", result.error
    assert result.output["profile_resolved"] == "policy"
    assert result.output["profile_resolution_reason"] == "auto_gov_host"
    assert result.output["country_resolved"] == "cn"
    assert result.output["validation"]["action"] == "accepted"


def test_scrape_auto_sniffs_policy_keywords_after_fetch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    html = "<html><head><title>地方动态</title></head><body>content</body></html>"
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.fetch_html_tiered_with_meta",
        lambda url: _fetch(html, method="requests"),
    )
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.html_to_markdown",
        lambda html, url="", title="": "医保药品集中采购执行通知" * 30,
    )

    result = ScrapeTool(tool_config).execute(
        {"url": "https://example.org/news/1", "output_dir": str(tmp_path / "policies")}
    )

    assert result.status == "success", result.error
    assert result.output["profile_resolved"] == "policy"
    assert result.output["profile_resolution_reason"] == "auto_keyword_sniff_policy"
    assert result.output["relevance"]["matched_keyword_count"] >= 2


def test_scrape_auto_sniffs_web_when_keywords_below_threshold(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    html = "<html><head><title>Python</title></head><body>content</body></html>"
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.fetch_html_tiered_with_meta",
        lambda url: _fetch(html, method="requests"),
    )
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.html_to_markdown",
        lambda html, url="", title="": "Python release notes and documentation " * 20,
    )

    result = ScrapeTool(tool_config).execute(
        {"url": "https://www.python.org/", "output_dir": str(tmp_path / "pages")}
    )

    assert result.status == "success", result.error
    assert result.output["profile_resolved"] == "web"
    assert result.output["profile_resolution_reason"] == "auto_keyword_sniff_web"
    assert result.output["method"] == "tiered_markdown"


def test_policy_validation_unvalidated_returns_failed_with_artifact(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    html = "<html><head><title>普通新闻</title></head><body>content</body></html>"
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.fetch_html_tiered_with_meta",
        lambda url: _fetch(html, method="curl_cffi"),
    )
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.html_to_markdown",
        lambda html, url="", title="": "普通网页正文" * 80,
    )

    out_dir = tmp_path / "policies"
    result = ScrapeTool(tool_config).execute(
        {
            "url": "https://gov.example.cn/news/1",
            "profile": "policy",
            "output_dir": str(out_dir),
            "keywords": ["医保", "采购"],
        }
    )

    assert result.status == "failed"
    assert result.error == "keyword threshold not met"
    assert result.output["saved_format"] == "html_unvalidated"
    assert result.output["validation"]["action"] == "save_as_unvalidated"
    assert result.output["file"]["exists"] is True
    assert result.output["file"]["basename"].endswith(".html")


def test_web_validation_saves_partial_success(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    html = "<html><head><title>Short</title></head><body>short</body></html>"
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.fetch_html_tiered_with_meta",
        lambda url: _fetch(html, method="requests"),
    )
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.html_to_markdown",
        lambda html, url="", title="": "short",
    )

    out_dir = tmp_path / "pages"
    result = ScrapeTool(tool_config).execute(
        {"url": "https://example.org/short", "profile": "web", "output_dir": str(out_dir)}
    )

    assert result.status == "success", result.error
    assert result.output["profile_resolved"] == "web"
    assert result.output["saved_format"] == "html_partial"
    assert result.output["validation"]["action"] == "save_partial"
    assert result.output["file"]["exists"] is True


def test_alias_scrape_web_uses_canonical_tool(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    html = "<html><head><title>Alias Web</title></head><body>content</body></html>"
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.fetch_html_tiered_with_meta",
        lambda url: _fetch(html, method="requests"),
    )
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.html_to_markdown",
        lambda html, url="", title="": "Alias web body " * 30,
    )

    result = ScrapeWebTool(tool_config).execute(
        {"url": "https://example.org/page", "output_dir": str(tmp_path / "pages")}
    )

    assert result.tool_name == "scrape_web"
    assert result.status == "success", result.error
    assert result.output["profile_requested"] == "web"
    assert result.output["profile_resolved"] == "web"
    assert result.output["validation"]["action"] == "accepted"


def test_alias_scrape_policy_uses_canonical_tool(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    html = "<html><head><title>Alias Policy</title></head><body>content</body></html>"
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.fetch_html_tiered_with_meta",
        lambda url: _fetch(html, method="requests"),
    )
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.html_to_markdown",
        lambda html, url="", title="": "医保药品集中采购政策通知 " * 30,
    )

    result = ScrapePolicyTool(tool_config).execute(
        {"url": "https://example.gov.cn/policy/1", "output_dir": str(tmp_path / "policies")}
    )

    assert result.tool_name == "scrape_policy"
    assert result.status == "success", result.error
    assert result.output["profile_requested"] == "policy"
    assert result.output["profile_resolved"] == "policy"
    assert result.output["validation"]["action"] == "accepted"


def test_scrape_policy_country_tw_fallback_records_metadata(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    html = "<html><head><title>TW Stub</title></head><body>content</body></html>"
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.fetch_html_tiered_with_meta",
        lambda url: _fetch(html, method="requests"),
    )
    monkeypatch.setattr(
        "bot100.harness.tools.scrape.html_to_markdown",
        lambda html, url="", title="": "医保药品集中采购政策通知 " * 30,
    )

    result = ScrapeTool(tool_config).execute(
        {
            "url": "https://example.gov.tw/policy/1",
            "profile": "policy",
            "country": "tw",
            "output_dir": str(tmp_path / "policies"),
        }
    )

    assert result.status == "success", result.error
    assert result.output["country_requested"] == "tw"
    assert result.output["country_resolved"] == "cn_fallback"
    assert result.output["profile_resolved"] == "policy"


def test_pdf_too_small_fails_and_records_checkpoint(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    tool_config: ToolConfig,
) -> None:
    def fake_download(url, output_dir, stem, *, document_type, min_bytes=2048):
        return {
            "ok": False,
            "document_type": document_type,
            "saved_format": "pdf_raw",
            "file": {"file": str(tmp_path / "policies" / f"{stem}.pdf"), "exists": False},
            "bytes": 120,
            "min_bytes": min_bytes,
            "error": "pdf download too small: 120 bytes",
        }

    monkeypatch.setattr("bot100.harness.tools.scrape.download_binary_with_meta", fake_download)

    out_dir = tmp_path / "policies"
    result = ScrapeTool(tool_config).execute(
        {
            "url": "https://example.gov.cn/policy.pdf",
            "profile": "policy",
            "output_dir": str(out_dir),
        }
    )

    assert result.status == "failed"
    assert result.output["profile_resolution_reason"] == "binary_too_small"
    assert result.output["validation"]["action"] == "binary_rejected"
    assert result.output["file"]["exists"] is False
    assert result.output["checkpoint"]["stats"]["fail"] == 1
    assert (out_dir / "_progress.json").is_file()
