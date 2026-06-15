"""
Incremental Web Scraping Utilities
===================================
Learned from BOT004's scraper_cn_provincial.py patterns.

Provides:
  - URL normalisation + MD5 hash deduplication
  - JSON checkpoint load/save (resume across crashes)
  - Tiered HTML fetcher: curl_cffi → requests → Playwright
  - HTML → Markdown extraction via trafilatura
  - Minimum-content validation

All utilities are pure functions / thin wrappers — no state of their own.
The caller owns the progress dict and decides when to persist it.

Progress file schema
--------------------
{
    "downloaded_urls": ["<url_hash>", ...],   # global URL hash log
    "queries_completed": {"<q_hash>": 1, ...},# query-level checkpoints
    "last_page": <int>,                        # page-level checkpoint
    "stats": {"ok": 0, "dedup": 0, "fail": 0}
}
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import platform
import random
import re
import time
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

logger = logging.getLogger("IncrementalScraper")

# Cross-platform neutral User-Agent (Windows Chrome, widely accepted)
_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

# Tracking params to strip during URL normalisation
_TRACKING_PARAMS = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "from", "isappinstalled", "ref", "source",
})

# Domains that consistently block scrapers or return garbage
_BLACKLIST_DOMAINS = frozenset({
    "weixin.qq.com", "mp.weixin.qq.com",
    "zhihu.com", "baidu.com", "so.com",
    "google.com", "bing.com",
    "facebook.com", "twitter.com", "x.com", "youtube.com",
    "bilibili.com", "douyin.com", "taobao.com", "tmall.com",
    "jd.com", "login", "passport",
})

_CN_POLICY_KEYWORDS = [
    "政策", "通知", "公告", "方案", "规定", "办法", "意见",
    "采购", "医保", "药品", "带量", "招标", "挂网",
    "集中采购", "国家医保局", "医疗保障", "中选", "联盟采购",
    "价格", "支付标准", "目录", "报销", "集采",
]

_CN_POLICY_BLACKLIST_DOMAINS = frozenset({
    "baike.baidu.com", "wenku.baidu.com", "tieba.baidu.com",
    "docin.com", "360doc.com", "sohu.com", "sina.com.cn",
})

_GOV_HOST_RE = re.compile(r"(^|\.)gov(\.|$)|(^|\.)gov\.[a-z]{2}($|\.)", re.I)

# Playwright singleton (lazy) — shared within a process
_pw_browser = None
_pw_playwright = None


@dataclass
class FetchResult:
    """Diagnostic result from the tiered fetcher.

    `html` is intentionally kept out of `to_meta()` so callers can return
    compact tool results without accidentally sending page bodies back to MCP
    clients or LLM tool loops.
    """

    html: str | None
    method: str
    status_code: int | None = None
    final_url: str = ""
    content_type: str = ""
    error: str | None = None
    elapsed_ms: int = 0

    @property
    def ok(self) -> bool:
        return bool(self.html)

    def to_meta(self) -> dict:
        data = asdict(self)
        data.pop("html", None)
        data["ok"] = self.ok
        return data


# ── URL utilities ─────────────────────────────────────────────────────────────

def normalize_url(url: str) -> str:
    """Strip fragment, remove tracking params, and sort query params.

    This keeps deduplication stable across common campaign-link variants while
    preserving semantically meaningful query params.
    """
    parsed = urlparse(url)
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    path = parsed.path or "/"
    query = ""
    if parsed.query:
        kept = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=True)
            if k not in _TRACKING_PARAMS
        ]
        if kept:
            query = urlencode(sorted(kept), doseq=True)
    return urlunparse((scheme, netloc, path, "", query, ""))


def validate_http_url(url: str) -> tuple[bool, str]:
    """Basic URL guard shared by scraping tools."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return False, "url must use http or https"
    if not parsed.netloc:
        return False, "url must include a host"
    if is_blacklisted(url):
        return False, "domain is blacklisted for scraping"
    return True, ""


def url_hash(url: str) -> str:
    """12-char MD5 of the normalised URL — used as deduplication key."""
    return hashlib.md5(normalize_url(url).encode()).hexdigest()[:12]


def query_hash(query: str) -> str:
    """8-char MD5 of a search query string."""
    return hashlib.md5(query.encode()).hexdigest()[:8]


def _header_value(headers: Any, name: str, default: str = "") -> str:
    if not headers:
        return default
    for key in (name, name.lower(), name.title()):
        try:
            value = headers.get(key)
        except AttributeError:
            value = None
        if value:
            return str(value)
    try:
        for key, value in headers.items():
            if str(key).lower() == name.lower():
                return str(value)
    except AttributeError:
        pass
    return default


def detect_document_type(url: str, content_type: str = "") -> str:
    """Return html, pdf, docx, or binary using URL and response content-type."""
    lower_url = url.lower()
    lower_type = content_type.lower()
    parsed_path = urlparse(lower_url).path
    if "application/pdf" in lower_type or parsed_path.endswith(".pdf") or parsed_path.endswith("/pdf") or "/pdf/" in parsed_path:
        return "pdf"
    if (
        "wordprocessingml.document" in lower_type
        or "application/msword" in lower_type
        or parsed_path.endswith(".docx")
        or parsed_path.endswith(".doc")
        or parsed_path.endswith("/word")
        or "/word/" in parsed_path
    ):
        return "docx"
    if "text/html" in lower_type or "application/xhtml" in lower_type or not lower_type:
        return "html"
    if lower_type.startswith("text/"):
        return "html"
    return "binary"


def apply_response_encoding(resp: Any, default: str = "utf-8") -> None:
    """Set response encoding before callers read resp.text."""
    content_type = _header_value(getattr(resp, "headers", {}), "content-type")
    charset_match = re.search(r"charset=([^;\s]+)", content_type, flags=re.I)
    encoding = charset_match.group(1).strip("\"'") if charset_match else ""
    if not encoding:
        encoding = str(getattr(resp, "apparent_encoding", "") or "").strip()
    if not encoding:
        encoding = default
    try:
        resp.encoding = encoding
    except Exception:
        logger.debug("[encoding] response object rejected encoding assignment", exc_info=True)


def content_relevance_profiled(
    text: str | None,
    *,
    keywords: list[str] | None,
    min_content_chars: int,
    required_keyword_count: int,
) -> dict:
    """Profile-aware length and keyword validation with BOT100 diagnostics."""
    matched_keywords: list[str] = []
    length = len(text or "")
    if keywords and text:
        lower = text.lower()
        matched_keywords = [kw for kw in keywords if kw.lower() in lower]
    valid_length = length >= min_content_chars
    matched_keyword_count = len(matched_keywords)
    valid_keywords = (
        matched_keyword_count >= required_keyword_count
        if keywords and required_keyword_count > 0
        else True
    )
    valid = bool(text) and valid_length and valid_keywords
    if not text:
        reason = "empty_content"
    elif not valid_length:
        reason = "too_short"
    elif keywords and required_keyword_count > 0 and not valid_keywords:
        reason = "missing_keywords"
    else:
        reason = "ok"
    return {
        "valid": valid,
        "reason": reason,
        "content_chars": length,
        "min_content_chars": min_content_chars,
        "matched_keywords": matched_keywords,
        "required_keyword_count": required_keyword_count,
        "matched_keyword_count": matched_keyword_count,
    }


def is_blacklisted_url(url: str, extra_domains: list[str] | set[str] | tuple[str, ...] | None = None) -> bool:
    """Check the global junk-domain blacklist plus optional profile domains."""
    host = urlparse(url).netloc.lower()
    domains = set(_BLACKLIST_DOMAINS)
    if extra_domains:
        domains.update(d.lower() for d in extra_domains)
    for domain in domains:
        if not domain:
            continue
        domain = domain.lower()
        if host == domain or host.endswith(f".{domain}") or domain in host:
            return True
    return False


def is_blacklisted(url: str) -> bool:
    return is_blacklisted_url(url)


def is_pdf_url(url: str) -> bool:
    lower = url.lower()
    return lower.endswith(".pdf") or "/download/" in lower


def resolve_country_profile(country: str | None, url: str = "") -> dict:
    """Return country-specific scraping defaults, falling back to CN stubs."""
    requested = (country or "cn").strip().lower() or "cn"
    if requested == "cn":
        resolved = "cn"
        reason = "exact"
    else:
        resolved = "cn_fallback"
        reason = "stub_fallback"
    return {
        "country_requested": requested,
        "country_resolved": resolved,
        "country_resolution_reason": reason,
        "keywords": list(_CN_POLICY_KEYWORDS),
        "min_content_chars": 300,
        "required_keyword_count": 2,
        "blacklist_domains": sorted(_CN_POLICY_BLACKLIST_DOMAINS),
        "url": url,
    }


def detect_auto_profile(
    url: str,
    *,
    host: str,
    markdown: str | None = None,
    content_type: str = "",
) -> dict:
    """Apply deterministic auto profile precedence for a single URL."""
    trace: list[dict] = []
    document_type = detect_document_type(url, content_type)
    trace.append({"step": "document_type", "value": document_type})
    if document_type == "pdf":
        trace.append({"step": "profile", "reason": "auto_pdf_url"})
        return {
            "profile_resolved": "policy",
            "profile_resolution_reason": "auto_pdf_url",
            "decision_trace": trace,
            "document_type": document_type,
            "blacklisted": False,
        }
    if _GOV_HOST_RE.search(host.lower()):
        trace.append({"step": "profile", "reason": "auto_gov_host"})
        return {
            "profile_resolved": "policy",
            "profile_resolution_reason": "auto_gov_host",
            "decision_trace": trace,
            "document_type": document_type,
            "blacklisted": False,
        }
    if is_blacklisted_url(url):
        trace.append({"step": "profile", "reason": "blacklisted_domain"})
        return {
            "profile_resolved": None,
            "profile_resolution_reason": "blacklisted_domain",
            "decision_trace": trace,
            "document_type": document_type,
            "blacklisted": True,
        }
    if markdown is not None:
        cn_profile = resolve_country_profile("cn", url=url)
        relevance = content_relevance_profiled(
            markdown,
            keywords=cn_profile["keywords"],
            min_content_chars=cn_profile["min_content_chars"],
            required_keyword_count=cn_profile["required_keyword_count"],
        )
        if relevance["matched_keyword_count"] >= cn_profile["required_keyword_count"]:
            trace.append({"step": "profile", "reason": "auto_keyword_sniff_policy"})
            return {
                "profile_resolved": "policy",
                "profile_resolution_reason": "auto_keyword_sniff_policy",
                "decision_trace": trace,
                "document_type": document_type,
                "blacklisted": False,
                "relevance": relevance,
            }
        trace.append({"step": "profile", "reason": "auto_keyword_sniff_web"})
        return {
            "profile_resolved": "web",
            "profile_resolution_reason": "auto_keyword_sniff_web",
            "decision_trace": trace,
            "document_type": document_type,
            "blacklisted": False,
            "relevance": relevance,
        }
    trace.append({"step": "profile", "reason": "auto_default_web"})
    return {
        "profile_resolved": "web",
        "profile_resolution_reason": "auto_default_web",
        "decision_trace": trace,
        "document_type": document_type,
        "blacklisted": False,
    }


def download_binary_with_meta(
    url: str,
    output_dir: str,
    stem: str,
    *,
    document_type: str,
    min_bytes: int = 2048,
) -> dict:
    """Download a binary artifact and reject tiny failed-document responses."""
    import requests as req
    import urllib3

    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    extension = {"pdf": "pdf", "docx": "docx"}.get(document_type, "bin")
    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, f"{stem}.{extension}")
    start = time.monotonic()
    try:
        resp = req.get(
            url,
            timeout=30,
            headers={"User-Agent": _UA},
            verify=False,
            stream=True,
        )
        status_code = int(getattr(resp, "status_code", 0) or 0)
        if status_code >= 400:
            return {
                "ok": False,
                "document_type": document_type,
                "saved_format": f"{document_type}_raw",
                "file": file_metadata(None),
                "status_code": status_code,
                "error": f"binary download returned HTTP {status_code}",
                "elapsed_ms": int((time.monotonic() - start) * 1000),
            }
        bytes_written = 0
        with open(out_path, "wb") as f:
            if hasattr(resp, "iter_content"):
                for chunk in resp.iter_content(chunk_size=8192):
                    if chunk:
                        bytes_written += len(chunk)
                        f.write(chunk)
            else:
                content = getattr(resp, "content", b"") or b""
                bytes_written = len(content)
                f.write(content)
        if bytes_written < min_bytes:
            try:
                os.remove(out_path)
            except OSError:
                pass
            return {
                "ok": False,
                "document_type": document_type,
                "saved_format": f"{document_type}_raw",
                "file": file_metadata(out_path),
                "status_code": status_code,
                "bytes": bytes_written,
                "min_bytes": min_bytes,
                "error": f"{document_type} download too small: {bytes_written} bytes",
                "elapsed_ms": int((time.monotonic() - start) * 1000),
            }
        return {
            "ok": True,
            "document_type": document_type,
            "saved_format": document_type if document_type in {"pdf", "docx"} else "binary",
            "file": file_metadata(out_path),
            "status_code": status_code,
            "bytes": bytes_written,
            "elapsed_ms": int((time.monotonic() - start) * 1000),
        }
    except Exception as e:
        return {
            "ok": False,
            "document_type": document_type,
            "saved_format": f"{document_type}_raw",
            "file": file_metadata(out_path),
            "error": str(e),
            "elapsed_ms": int((time.monotonic() - start) * 1000),
        }


def build_metadata_header(
    url: str,
    title: str = "",
    *,
    profile: str,
    country: str,
    date: str = "",
) -> str:
    scraped_at = datetime.now(UTC).isoformat()
    return (
        f"<!-- source: {url} | title: {title} | date: {date} | "
        f"profile: {profile} | country: {country} | scraped_at: {scraped_at} -->\n\n"
    )


def parse_retry_after(headers: dict | Mapping, default: float = 0.0) -> float:
    # CC-added hardening; not from BOT004 (per F4)
    value = _header_value(headers, "retry-after")
    if not value:
        return float(default)
    value = value.strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        retry_at = parsedate_to_datetime(value)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=UTC)
        return max(0.0, (retry_at - datetime.now(UTC)).total_seconds())
    except Exception:
        return float(default)


def safe_filename(title: str, max_len: int = 100) -> str:
    """Create a cross-platform filesystem-safe filename."""
    # Remove characters forbidden on Windows AND Unix
    safe = re.sub(r'[\\/\*\?:"<>|\0]', "", title)
    safe = re.sub(r"\s+", "_", safe).strip("_.")
    return safe[:max_len] if safe else "untitled"


# ── Progress / checkpoint system ──────────────────────────────────────────────

def _empty_progress() -> dict:
    return {
        "downloaded_urls": [],
        "queries_completed": {},
        "last_page": 0,
        "stats": {"ok": 0, "dedup": 0, "fail": 0},
    }


def load_progress(progress_file: str) -> dict:
    """Load progress JSON or return a fresh skeleton."""
    if os.path.exists(progress_file):
        try:
            with open(progress_file, encoding="utf-8") as f:
                data = json.load(f)
            # Back-fill missing keys so callers don't need to guard
            base = _empty_progress()
            base.update(data)
            return base
        except Exception as e:
            logger.warning(f"[progress] Could not load {progress_file}: {e} — starting fresh")
    return _empty_progress()


def save_progress(progress_file: str, progress: dict) -> None:
    """Atomically save progress JSON (write to .tmp, rename)."""
    os.makedirs(os.path.dirname(progress_file) or ".", exist_ok=True)
    tmp = progress_file + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(progress, f, ensure_ascii=False, indent=2)
        # Atomic replace — works cross-platform via shutil if os.replace fails
        try:
            os.replace(tmp, progress_file)
        except Exception:
            import shutil
            shutil.move(tmp, progress_file)
    except Exception as e:
        logger.error(f"[progress] Failed to save {progress_file}: {e}")


def is_url_seen(progress: dict, uhash: str) -> bool:
    return uhash in progress["downloaded_urls"]


def mark_url_seen(progress: dict, uhash: str) -> None:
    if uhash not in progress["downloaded_urls"]:
        progress["downloaded_urls"].append(uhash)


def find_cached_file(output_dir: str, uhash: str) -> str | None:
    """Return the first saved artifact matching a URL hash, if present."""
    if not os.path.isdir(output_dir):
        return None
    candidates = sorted(f for f in os.listdir(output_dir) if f.startswith(uhash))
    return os.path.join(output_dir, candidates[0]) if candidates else None


def file_metadata(path: str | None) -> dict:
    if not path or not os.path.exists(path):
        return {"file": path, "exists": False}
    return {
        "file": path,
        "exists": True,
        "bytes": os.path.getsize(path),
        "basename": os.path.basename(path),
    }


def record_url_result(
    progress: dict,
    *,
    uhash: str,
    url: str,
    file: str | None,
    method: str,
    status: str,
    title: str = "",
    content_chars: int = 0,
    error: str | None = None,
) -> None:
    """Record a durable, inspectable checkpoint for one URL."""
    progress.setdefault("url_records", {})
    now = datetime.now(UTC).isoformat()
    existing = progress["url_records"].get(uhash, {})
    progress["url_records"][uhash] = {
        **existing,
        "url": url,
        "normalized_url": normalize_url(url),
        "file": file,
        "method": method,
        "status": status,
        "title": title,
        "content_chars": content_chars,
        "error": error,
        "first_seen_at": existing.get("first_seen_at") or now,
        "last_seen_at": now,
    }
    if status == "success":
        mark_url_seen(progress, uhash)


def progress_summary(progress: dict) -> dict:
    stats = progress.get("stats", {})
    return {
        "downloaded": len(progress.get("downloaded_urls", [])),
        "ok": int(stats.get("ok", 0)),
        "dedup": int(stats.get("dedup", 0)),
        "fail": int(stats.get("fail", 0)),
    }


def is_query_done(progress: dict, qhash: str) -> bool:
    return bool(progress["queries_completed"].get(qhash))


def mark_query_done(progress: dict, qhash: str) -> None:
    progress["queries_completed"][qhash] = 1


# ── Content validation ────────────────────────────────────────────────────────

_MIN_CONTENT_LEN = 200  # characters — below this is usually a redirect / error page

def content_relevance(text: str | None, keywords: list[str] | None = None) -> dict:
    matched_keywords: list[str] = []
    length = len(text or "")
    if keywords and text:
        lower = text.lower()
        matched_keywords = [kw for kw in keywords if kw.lower() in lower]
    valid_length = length >= _MIN_CONTENT_LEN
    valid_keywords = bool(matched_keywords) if keywords else True
    valid = bool(text) and valid_length and valid_keywords
    if not text:
        reason = "empty_content"
    elif not valid_length:
        reason = "too_short"
    elif keywords and not matched_keywords:
        reason = "missing_keywords"
    else:
        reason = "ok"
    return {
        "valid": valid,
        "reason": reason,
        "content_chars": length,
        "min_content_chars": _MIN_CONTENT_LEN,
        "matched_keywords": matched_keywords,
    }


def is_valid_content(text: str | None, keywords: list[str] | None = None) -> bool:
    """Return True if extracted text is substantive and (optionally) relevant."""
    return bool(content_relevance(text, keywords)["valid"])


# ── Playwright helpers ────────────────────────────────────────────────────────

def _get_playwright_browser():
    global _pw_browser, _pw_playwright
    if _pw_browser is None:
        # On Windows, Playwright handles TEMP itself; only set on non-Windows
        if platform.system() != "Windows":
            os.environ.setdefault("TMPDIR", "/tmp")
        from playwright.sync_api import sync_playwright
        _pw_playwright = sync_playwright().start()
        _pw_browser = _pw_playwright.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ],
        )
        logger.info("[playwright] Browser launched")
    return _pw_browser


def _playwright_fetch(url: str, wait_ms: int = 2000) -> str | None:
    result = _playwright_fetch_with_meta(url, wait_ms=wait_ms)
    return result.html


def _playwright_fetch_with_meta(url: str, wait_ms: int = 2000) -> FetchResult:
    start = time.monotonic()
    try:
        browser = _get_playwright_browser()
        ctx = browser.new_context(
            user_agent=_UA,
            ignore_https_errors=True,
            locale="zh-CN",
        )
        page = ctx.new_page()
        response = page.goto(url, wait_until="networkidle", timeout=30_000)
        page.wait_for_timeout(wait_ms)
        html = page.content()
        final_url = page.url
        status_code = response.status if response else None
        ctx.close()
        return FetchResult(
            html=html if html else None,
            method="playwright",
            status_code=status_code,
            final_url=final_url,
            elapsed_ms=int((time.monotonic() - start) * 1000),
        )
    except Exception as e:
        logger.debug(f"[playwright] fetch failed for {url}: {e}")
        return FetchResult(
            html=None,
            method="playwright",
            final_url=url,
            error=str(e),
            elapsed_ms=int((time.monotonic() - start) * 1000),
        )


def _close_playwright() -> None:
    global _pw_browser, _pw_playwright
    for obj in (_pw_browser, _pw_playwright):
        if obj:
            try:
                obj.close() if hasattr(obj, "close") else obj.stop()
            except Exception:
                pass
    _pw_browser = _pw_playwright = None


import atexit

atexit.register(_close_playwright)


# ── Tiered HTML fetcher ───────────────────────────────────────────────────────

def fetch_html_tiered(
    url: str,
    delay_range: tuple[float, float] = (0.3, 0.8),
) -> str | None:
    """Backward-compatible wrapper returning only HTML."""
    return fetch_html_tiered_with_meta(url, delay_range=delay_range).html


def fetch_html_tiered_with_meta(
    url: str,
    delay_range: tuple[float, float] = (0.3, 0.8),
    max_retry_after: float = 30.0,
) -> FetchResult:
    """
    Fetch HTML using a 3-tier fallback strategy (from BOT004):

    1. curl_cffi  — Chrome TLS impersonation; handles broken .gov.cn SSL certs
    2. requests   — Plain HTTPS with verify=False fallback
    3. Playwright — Full headless browser for JS-rendered pages

    Returns FetchResult. A random delay is added before each attempt to reduce
    server-side detection.
    """
    overall_start = time.monotonic()
    errors: list[str] = []
    final_url = url
    content_type = ""
    status_code: int | None = None

    time.sleep(random.uniform(*delay_range))

    # Tier 1: curl_cffi (TLS impersonation)
    try:
        from curl_cffi import requests as curl_req
        resp = curl_req.get(
            url, impersonate="chrome", timeout=15,
            verify=False, allow_redirects=True,
        )
        if resp.status_code in {429, 503}:
            wait_seconds = min(parse_retry_after(resp.headers), max_retry_after)
            if wait_seconds > 0:
                time.sleep(wait_seconds)
            resp = curl_req.get(
                url, impersonate="chrome", timeout=15,
                verify=False, allow_redirects=True,
            )
        status_code = resp.status_code
        final_url = str(getattr(resp, "url", url))
        content_type = _header_value(resp.headers, "content-type")
        apply_response_encoding(resp)
        if resp.status_code == 200 and resp.text:
            logger.debug(f"[fetch] curl_cffi OK: {url}")
            return FetchResult(
                html=resp.text,
                method="curl_cffi",
                status_code=resp.status_code,
                final_url=final_url,
                content_type=content_type,
                elapsed_ms=int((time.monotonic() - overall_start) * 1000),
            )
        errors.append(f"curl_cffi status={resp.status_code}")
    except ImportError:
        pass  # curl_cffi not installed — skip
    except Exception as e:
        logger.debug(f"[fetch] curl_cffi failed: {e}")
        errors.append(f"curl_cffi: {e}")

    # Tier 2: requests (with SSL verify=False for broken certs)
    try:
        import requests as req
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        resp = req.get(
            url, timeout=20,
            headers={"User-Agent": _UA},
            verify=False, allow_redirects=True,
        )
        if resp.status_code in {429, 503}:
            wait_seconds = min(parse_retry_after(resp.headers), max_retry_after)
            if wait_seconds > 0:
                time.sleep(wait_seconds)
            resp = req.get(
                url, timeout=20,
                headers={"User-Agent": _UA},
                verify=False, allow_redirects=True,
            )
        status_code = resp.status_code
        final_url = str(resp.url)
        content_type = _header_value(resp.headers, "content-type")
        apply_response_encoding(resp)
        if resp.status_code == 200 and resp.text:
            logger.debug(f"[fetch] requests OK: {url}")
            return FetchResult(
                html=resp.text,
                method="requests",
                status_code=resp.status_code,
                final_url=final_url,
                content_type=content_type,
                elapsed_ms=int((time.monotonic() - overall_start) * 1000),
            )
        errors.append(f"requests status={resp.status_code}")
    except Exception as e:
        logger.debug(f"[fetch] requests failed: {e}")
        errors.append(f"requests: {e}")

    # Tier 3: Playwright (JS-rendered pages)
    try:
        result = _playwright_fetch_with_meta(url)
        if result.html:
            logger.debug(f"[fetch] playwright OK: {url}")
            result.elapsed_ms = int((time.monotonic() - overall_start) * 1000)
            return result
        if result.error:
            errors.append(f"playwright: {result.error}")
    except Exception as e:
        logger.debug(f"[fetch] playwright failed: {e}")
        errors.append(f"playwright: {e}")

    logger.warning(f"[fetch] all tiers failed for {url}")
    return FetchResult(
        html=None,
        method="failed",
        status_code=status_code,
        final_url=final_url,
        content_type=content_type,
        error="; ".join(errors) or "all fetch tiers failed",
        elapsed_ms=int((time.monotonic() - overall_start) * 1000),
    )


# ── HTML → Markdown via trafilatura ──────────────────────────────────────────

def html_to_markdown(html: str, url: str = "", title: str = "") -> str | None:
    """
    Extract clean Markdown text from raw HTML using trafilatura.
    Prepends a metadata header (url, title, date) for traceability.
    Returns None if extraction yields nothing useful.
    """
    try:
        import trafilatura
        text = trafilatura.extract(
            html,
            include_tables=True,
            include_links=True,
            favor_recall=True,
            url=url or None,
        )
        if not text:
            return None
        date_match = re.search(
            r"(20\d{2})[/-](\d{1,2})[/-](\d{1,2})|"
            r"(20\d{2})年(\d{1,2})月(\d{1,2})日",
            text[:500],
        )
        date_str = date_match.group(0) if date_match else ""
        header = f"<!-- source: {url} | title: {title} | date: {date_str} -->\n\n"
        return header + text
    except ImportError:
        # trafilatura not installed — return raw text via BeautifulSoup
        try:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(html, "lxml")
            for tag in soup(["script", "style", "nav", "footer"]):
                tag.decompose()
            return soup.get_text(separator="\n", strip=True)
        except Exception:
            return None
    except Exception as e:
        logger.debug(f"[trafilatura] extraction error: {e}")
        return None


def extract_title(html: str) -> str:
    """Best-effort title extraction for filenames and notifications."""
    match = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.I | re.S)
    if not match:
        return ""
    title = re.sub(r"\s+", " ", match.group(1)).strip()
    return title[:200]
