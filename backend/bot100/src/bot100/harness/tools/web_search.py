"""WebSearchTool — Lemon (Gemini search) with DNS hijack bypass + Brave fallback.

Some local stacks (Clash / Sing-box TUN **fake-ip**) resolve ``new.lemonapi.site``
to ``198.18.0.0/15``, then TLS fails with ``SSL: UNEXPECTED_EOF_WHILE_READING``.
We detect that case, resolve the real A record via **Cloudflare DNS-over-HTTPS**,
and call Lemon with ``curl --resolve host:443:<real_ip>`` (same trick as the CLI).

Transport order for Lemon
---------------------------
1. **httpx** to ``https://<host>/v1/...`` with ``trust_env=False`` (avoids a broken
   HTTP(S)_PROXY for this hop).
2. If the system DNS answer is a hijack IP, **skip (1)** and go straight to (3).
3. **curl --resolve** using IPv4s from DoH (skipping hijack / bogon ranges).
4. Optional last try: httpx to ``https://<ip>/...`` + ``Host`` header.

If Lemon still fails, **Brave Search** runs as before.

Keys: ``LEMON_API_KEY`` / ``LEMON_BASE_URL``; ``BRAVE_API_KEY``.
Output budget: optional tool arg ``max_output_tokens`` (default from ``WEBSEARCH_MAX_OUTPUT_TOKENS``, capped 512–65536).
"""
from __future__ import annotations

import ipaddress
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
from typing import Any
from urllib.parse import urlencode, urlparse

import httpx

from bot100.harness.models import ToolExecutionResult

from .base import BaseTool

logger = logging.getLogger(__name__)

_LEMON_BASE = "https://new.lemonapi.site/v1"
_BRAVE_SEARCH_URL = "https://api.search.brave.com/res/v1/web/search"
_DEFAULT_MODEL = "[L]gemini-2.5-flash-search"
_DOH_CF = "https://cloudflare-dns.com/dns-query"
_DOH_GOOGLE = "https://dns.google/resolve"
_LEMON_RETRY = max(1, int(os.environ.get("WEBSEARCH_LEMON_ATTEMPTS", "3")))
_BRAVE_RETRY = max(1, int(os.environ.get("WEBSEARCH_BRAVE_ATTEMPTS", "2")))
_RETRY_BACKOFF = float(os.environ.get("WEBSEARCH_BACKOFF_SEC", "0.65"))
# Lemon/OpenAI-style completion cap — factual answers benefit from headroom.
_DEFAULT_MAX_OUTPUT = max(1024, min(65536, int(os.environ.get("WEBSEARCH_MAX_OUTPUT_TOKENS", "24576"))))


def _is_fake_ip_hijack(ip: str) -> bool:
    """198.18.0.0/15 is TEST-NET-2; Sing-box/Clash fake-ip often uses it."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if addr.version != 4:
        return False
    return addr in ipaddress.ip_network("198.18.0.0/15")


def _httpx_client(timeout_s: int, *, trust_env: bool = True) -> httpx.Client:
    return httpx.Client(
        timeout=httpx.Timeout(timeout_s),
        verify=True,
        http2=False,
        follow_redirects=True,
        trust_env=trust_env,
        headers={"User-Agent": "BOT100-WebSearchTool/1.2 (+https://github.com)"},
    )


def _merged_doh_a_records(hostname: str, timeout: int = 12) -> list[str]:
    """IPv4 A records from Cloudflare + Google DoH (order preserved, deduped).

    If one resolver flakes with TLS mid-read, the other often still works.
    """
    seen: set[str] = set()
    out: list[str] = []

    def _consume(data: dict[str, Any]) -> None:
        for ans in data.get("Answer") or []:
            if ans.get("type") != 1:
                continue
            ip_s = str(ans.get("data") or "").strip()
            if not ip_s or ip_s in seen:
                continue
            seen.add(ip_s)
            out.append(ip_s)

    t = min(15, max(5, timeout))
    for url, params in (
        (_DOH_CF, {"name": hostname, "type": "A"}),
        (_DOH_GOOGLE, {"name": hostname, "type": "1"}),
    ):
        for trust_env in (False, True):
            try:
                with _httpx_client(t, trust_env=trust_env) as client:
                    r = client.get(
                        url,
                        params=params,
                        headers={"accept": "application/dns-json"},
                    )
                    r.raise_for_status()
                    _consume(r.json())
                break
            except Exception as exc:  # noqa: BLE001
                logger.debug("DoH %s trust_env=%s for %s: %s", url, trust_env, hostname, exc)
    return out


def _curl_get_json(
    url: str,
    headers: dict[str, str],
    params: dict[str, Any],
    timeout: int,
    *,
    env: dict[str, str],
) -> dict[str, Any]:
    """GET JSON via curl (OpenSSL stack); helps when httpx hits flaky TLS to same host."""
    curl_bin = shutil.which("curl")
    if not curl_bin:
        raise FileNotFoundError("curl executable not found on PATH")
    qs = urlencode({k: str(v) for k, v in params.items()})
    full = f"{url}?{qs}" if qs else url
    cmd: list[str] = [
        curl_bin,
        "-sS",
        "--connect-timeout",
        str(min(20, max(5, timeout // 2))),
        "-m",
        str(timeout),
        full,
    ]
    for k, v in headers.items():
        cmd.extend(["-H", f"{k}: {v}"])
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout + 8,
        env=env,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[:500]
        raise OSError(f"curl exit {proc.returncode}: {err}")
    raw = proc.stdout.strip()
    if not raw:
        raise ValueError("empty response from curl")
    return json.loads(raw)


def _system_dns_ipv4(hostname: str) -> str | None:
    import socket

    try:
        return socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)[0][4][0]
    except OSError:
        return None


def _subprocess_env_without_proxy() -> dict[str, str]:
    """Strip proxy vars for a direct egress attempt when proxied curl fails TLS."""
    drop = frozenset(
        {
            "http_proxy",
            "https_proxy",
            "all_proxy",
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "ALL_PROXY",
        },
    )
    return {k: v for k, v in os.environ.items() if k not in drop}


def _lemon_post_curl_resolve(
    host: str,
    ip: str,
    path: str,
    headers: dict[str, str],
    body: dict[str, Any],
    timeout: int,
    *,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """POST JSON via curl with pinned resolver (bypasses local fake-ip DNS)."""
    curl_bin = shutil.which("curl")
    if not curl_bin:
        raise FileNotFoundError("curl executable not found on PATH")

    fd, tmp_path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(body, f, ensure_ascii=False)
        cmd: list[str] = [
            curl_bin,
            "-sS",
            "--connect-timeout",
            str(min(30, max(5, timeout // 2))),
            "-m",
            str(timeout),
            "--resolve",
            f"{host}:443:{ip}",
            f"https://{host}{path}",
            "-X",
            "POST",
            "-d",
            f"@{tmp_path}",
        ]
        for k, v in headers.items():
            cmd.extend(["-H", f"{k}: {v}"])
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout + 5,
            env=env if env is not None else os.environ.copy(),
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()[:500]
            raise OSError(f"curl exit {proc.returncode}: {err}")
        raw = proc.stdout.strip()
        if not raw:
            raise ValueError("empty response from curl")
        return json.loads(raw)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def _lemon_chat_completion(
    base_url: str,
    headers: dict[str, str],
    body: dict[str, Any],
    timeout: int,
) -> dict[str, Any]:
    """POST /chat/completions to Lemon; prefer real IP via DoH + curl when DNS is hijacked."""
    base = base_url.rstrip("/")
    parsed = urlparse(base if "://" in base else f"https://{base}")
    host = parsed.hostname or "new.lemonapi.site"
    path = "/v1/chat/completions"
    url = f"{parsed.scheme}://{host}{path}"

    doh_ips = _merged_doh_a_records(host, timeout=min(15, timeout))
    real_ips = [ip for ip in doh_ips if not _is_fake_ip_hijack(ip)]
    sys_ip = _system_dns_ipv4(host)
    hijacked = sys_ip is not None and _is_fake_ip_hijack(sys_ip)

    if hijacked:
        logger.info(
            "Lemon DNS for %s points to fake-ip range (%s); using DoH + curl --resolve",
            host,
            sys_ip,
        )
    else:
        try:
            with _httpx_client(timeout) as client:
                r = client.post(url, headers=headers, json=body)
                r.raise_for_status()
                return r.json()
        except (httpx.HTTPError, OSError, json.JSONDecodeError) as e:
            logger.warning("Lemon direct httpx failed (%s); trying DoH + curl", e)

    last_err: Exception | None = None
    for ip in real_ips:
        for label, env in (
            ("proxied", os.environ.copy()),
            ("direct", _subprocess_env_without_proxy()),
        ):
            try:
                data = _lemon_post_curl_resolve(host, ip, path, headers, body, timeout, env=env)
                logger.info("Lemon OK via curl --resolve (%s) %s -> %s", label, host, ip)
                return data
            except Exception as e:
                last_err = e
                logger.debug("Lemon curl (%s) %s failed: %s", label, ip, e)

    if real_ips:
        raise OSError(f"Lemon failed after curl --resolve tries ({last_err})") from last_err

    # No A from DoH — retry plain httpx (e.g. different failure mode)
    with _httpx_client(timeout) as client:
        r = client.post(url, headers=headers, json=body)
        r.raise_for_status()
        return r.json()


def _brave_format_results(data: dict[str, Any]) -> dict[str, Any]:
    web = data.get("web") or {}
    rows = web.get("results") or []
    citations: list[dict[str, str]] = []
    bullets: list[str] = []
    for i, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            continue
        title = str(row.get("title") or "").strip()
        url_s = str(row.get("url") or "").strip()
        desc = str(row.get("description") or "").strip()
        if url_s:
            citations.append({"url": url_s, "title": title or url_s, "snippet": desc})
        line = f"{i}. **{title or '(no title)'}**"
        if desc:
            line += f" — {desc}"
        if url_s:
            line += f"\n   {url_s}"
        bullets.append(line)
    answer = "\n\n".join(bullets) if bullets else "No web results returned."
    return {"answer": answer, "citations": citations, "provider": "brave"}


def _brave_web_search(query: str, api_key: str, count: int, timeout: int) -> dict[str, Any]:
    hdr = {
        "Accept": "application/json",
        "X-Subscription-Token": api_key,
    }
    params = {"q": query, "count": min(count, 20)}
    last_err: Exception | None = None
    for trust_env in (False, True):
        try:
            with _httpx_client(timeout, trust_env=trust_env) as client:
                r = client.get(_BRAVE_SEARCH_URL, headers=hdr, params=params)
                r.raise_for_status()
                return _brave_format_results(r.json())
        except (httpx.HTTPError, OSError, json.JSONDecodeError, ValueError) as exc:
            last_err = exc
            logger.debug("Brave httpx trust_env=%s: %s", trust_env, exc)
    for label, env in (
        ("proxied", os.environ.copy()),
        ("direct", _subprocess_env_without_proxy()),
    ):
        try:
            data = _curl_get_json(_BRAVE_SEARCH_URL, hdr, params, timeout, env=env)
            logger.info("Brave OK via curl GET (%s)", label)
            return _brave_format_results(data)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            last_err = exc
            logger.debug("Brave curl (%s): %s", label, exc)
    raise OSError(f"Brave Search failed after httpx+curl: {last_err}") from last_err


def _extract_citations(message: dict[str, Any]) -> list[dict[str, str]]:
    seen: set[str] = set()
    out: list[dict[str, str]] = []

    def _add(url: str, title: str = "", snippet: str = "") -> None:
        if not url or url in seen:
            return
        seen.add(url)
        out.append({"url": url, "title": title or url, "snippet": snippet})

    candidate_fields = (
        message.get("citations"),
        message.get("context"),
        message.get("annotations"),
        message.get("grounding_metadata"),
    )
    for blob in candidate_fields:
        if not blob:
            continue
        if isinstance(blob, list):
            for item in blob:
                if not isinstance(item, dict):
                    continue
                url = item.get("url") or item.get("uri") or ""
                title = item.get("title") or item.get("name") or ""
                snippet = item.get("snippet") or item.get("content") or ""
                _add(url, title, snippet)
        elif isinstance(blob, dict):
            for v in blob.values():
                if isinstance(v, list):
                    for item in v:
                        if isinstance(item, dict):
                            _add(
                                item.get("url") or item.get("uri") or "",
                                item.get("title") or "",
                                item.get("snippet") or "",
                            )

    if not out:
        text = message.get("content") or ""
        for m in re.finditer(r"\((https?://[^)]+)\)", str(text)):
            _add(m.group(1))
    return out


class WebSearchTool(BaseTool):
    name = "web_search"
    description = (
        "Grounded web search via Gemini (Lemon proxy). Handles common local "
        "fake-ip DNS (198.18.0.0/15) by resolving over HTTPS DNS and calling "
        "Lemon with curl --resolve. Retries transient TLS/network errors, then "
        "falls back to Brave Search if Lemon is still unreachable.\n\n"
        "For **factual / current-events** questions, **expand the `query`**: add "
        "time window, geography, issuing authority, synonyms, bilingual keywords, "
        "and official-vs-media angles so one call gathers enough evidence to "
        "fully answer the user (avoid a single overly narrow keyword)."
    )
    input_schema = {
        "query": {
            "type": "string",
            "required": True,
            "description": (
                "Search query. For factual work, enrich with time/region/authority/"
                "synonyms (ZH+EN) so coverage matches what the user needs."
            ),
        },
        "model": {
            "type": "string",
            "required": False,
            "default": _DEFAULT_MODEL,
            "description": "Lemon model id; defaults to gemini-2.5-flash-search",
        },
        "language": {
            "type": "string",
            "required": False,
            "default": "zh",
            "description": "Response language hint (zh / en / etc.)",
        },
        "timeout": {"type": "integer", "required": False, "default": 60},
        "brave_count": {
            "type": "integer",
            "required": False,
            "default": 15,
            "description": "Max Brave results when Lemon fails completely (API cap 20)",
        },
        "max_output_tokens": {
            "type": "integer",
            "required": False,
            "default": _DEFAULT_MAX_OUTPUT,
            "description": "Lemon completion token budget (larger = longer grounded synthesis)",
        },
    }

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        # Resolve credentials at construction time. We intentionally do NOT
        # fall back to any hard-coded default — those leaked into the repo
        # historically and have been rotated. If neither argument nor env is
        # set, execute() will surface a structured "credentials missing"
        # failure rather than silently using a stale key.
        self.api_key = api_key or os.environ.get("LEMON_API_KEY") or ""
        self.base_url = (base_url or os.environ.get("LEMON_BASE_URL") or _LEMON_BASE).rstrip("/")
        self.brave_key = os.environ.get("BRAVE_API_KEY") or ""

    def execute(
        self,
        payload: dict[str, Any],
        context: dict[str, Any] | None = None,
    ) -> ToolExecutionResult:
        query = (payload.get("query") or "").strip()
        if not query:
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                error="Missing required param: query",
            )
        if not self.api_key:
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                error=(
                    "LEMON_API_KEY is not set. Export it in the BOT100 .env "
                    "(or pass api_key=) before calling web_search."
                ),
            )

        model = payload.get("model") or _DEFAULT_MODEL
        language = payload.get("language") or "zh"
        timeout = int(payload.get("timeout") or 60)
        brave_count = int(payload.get("brave_count") or 15)
        max_out = int(payload.get("max_output_tokens") or _DEFAULT_MAX_OUTPUT)
        max_out = max(512, min(65536, max_out))

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        system_msg = (
            f"You are a research assistant. Search the live web and answer in {language}. "
            "Cover multiple angles implied by the question (definitions, stakeholders, "
            "timeline, regional differences, quantitative facts where available). "
            "Cite sources inline as [n] and provide a sources list at the end. "
            "If the user query is narrow, still broaden retrieval internally and synthesize "
            "across subtopics so the answer is decision-ready."
        )
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": query},
            ],
            "temperature": 0.3,
            "stream": False,
            "max_tokens": max_out,
        }

        start = time.monotonic()

        data: dict[str, Any] | None = None
        provider = "lemon"
        lemon_err: str | None = None

        for attempt in range(_LEMON_RETRY):
            try:
                data = _lemon_chat_completion(self.base_url, headers, body, timeout)
                break
            except httpx.HTTPStatusError as exc:
                lemon_err = f"HTTP {exc.response.status_code}: {exc.response.text[:400]}"
                logger.warning(
                    "Lemon HTTP error (attempt %s/%s): %s",
                    attempt + 1,
                    _LEMON_RETRY,
                    lemon_err,
                )
            except (httpx.TransportError, httpx.RequestError, OSError, ValueError, json.JSONDecodeError) as exc:
                lemon_err = f"{type(exc).__name__}: {exc}"
                logger.warning(
                    "Lemon transport/parse error (attempt %s/%s): %s",
                    attempt + 1,
                    _LEMON_RETRY,
                    lemon_err,
                )
            if data is not None:
                break
            if attempt + 1 < _LEMON_RETRY:
                time.sleep(_RETRY_BACKOFF * (attempt + 1))

        if data is None:
            brave: dict[str, Any] | None = None
            brave_err: str | None = None
            if not self.brave_key:
                brave_err = "BRAVE_API_KEY not set; skipping Brave fallback."
            for attempt in range(_BRAVE_RETRY if self.brave_key else 0):
                try:
                    brave = _brave_web_search(query, self.brave_key, brave_count, timeout)
                    break
                except httpx.HTTPStatusError as exc:
                    brave_err = f"HTTP {exc.response.status_code}: {exc.response.text[:400] if exc.response else ''}"
                    logger.warning(
                        "Brave Search HTTP error (attempt %s/%s): %s",
                        attempt + 1,
                        _BRAVE_RETRY,
                        brave_err,
                    )
                except (
                    httpx.TransportError,
                    httpx.RequestError,
                    OSError,
                    ValueError,
                    json.JSONDecodeError,
                ) as exc:
                    brave_err = f"{type(exc).__name__}: {exc}"
                    logger.warning(
                        "Brave Search error (attempt %s/%s): %s",
                        attempt + 1,
                        _BRAVE_RETRY,
                        brave_err,
                    )
                if attempt + 1 < _BRAVE_RETRY:
                    time.sleep(_RETRY_BACKOFF * (attempt + 1))
            if brave is None:
                elapsed = int((time.monotonic() - start) * 1000)
                return ToolExecutionResult(
                    tool_name=self.name,
                    status="failed",
                    error=f"Lemon failed ({lemon_err}). Brave failed after {_BRAVE_RETRY} tries: {brave_err}",
                    duration_ms=elapsed,
                )
            elapsed = int((time.monotonic() - start) * 1000)
            return ToolExecutionResult(
                tool_name=self.name,
                status="success" if brave["answer"] else "partial",
                output={
                    "query": query,
                    "answer": brave["answer"],
                    "citations": brave["citations"],
                    "model": model,
                    "provider": brave["provider"],
                    "elapsed_ms": elapsed,
                    "note": f"Lemon unavailable ({lemon_err}); used Brave Search.",
                },
                duration_ms=elapsed,
            )

        elapsed = int((time.monotonic() - start) * 1000)
        choices = data.get("choices") or []
        if not choices:
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                error=f"No choices in response: {json.dumps(data)[:300]}",
                duration_ms=elapsed,
            )
        message = choices[0].get("message") or {}
        answer = (message.get("content") or "").strip()
        citations = _extract_citations(message)

        return ToolExecutionResult(
            tool_name=self.name,
            status="success" if answer else "partial",
            output={
                "query": query,
                "answer": answer,
                "citations": citations,
                "model": model,
                "provider": provider,
                "elapsed_ms": elapsed,
            },
            duration_ms=elapsed,
        )
