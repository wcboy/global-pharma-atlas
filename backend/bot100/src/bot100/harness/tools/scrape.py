"""Canonical profile-aware scrape tool."""
from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse

from bot100.harness.models import ToolExecutionResult

from .base import BaseTool
from .config import ToolConfig
from .incremental_scraper import (
    content_relevance_profiled,
    detect_auto_profile,
    detect_document_type,
    download_binary_with_meta,
    extract_title,
    fetch_html_tiered_with_meta,
    file_metadata,
    find_cached_file,
    html_to_markdown,
    is_blacklisted_url,
    is_url_seen,
    load_progress,
    normalize_url,
    progress_summary,
    record_url_result,
    resolve_country_profile,
    safe_filename,
    save_progress,
    url_hash,
)


class ScrapeTool(BaseTool):
    name = "scrape"
    description = (
        "Scrape one URL with profile-based web, policy, or auto behavior; saves "
        "HTML/Markdown/PDF/DOCX artifacts with dedup, validation metadata, and "
        "tiered fetch diagnostics."
    )
    default_profile = "auto"
    input_schema = {
        "url": {
            "type": "string",
            "required": True,
            "default": None,
            "semantic": "Single HTTP or HTTPS URL to fetch; no search or batch semantics.",
        },
        "profile": {
            "type": "string",
            "required": False,
            "default": "auto",
            "enum": ["web", "policy", "auto"],
            "semantic": "Selects validation, default output_dir, keyword policy, and binary handling.",
        },
        "country": {
            "type": "string",
            "required": False,
            "default": "cn",
            "semantic": "Policy jurisdiction profile key; initial real profile is cn, with tw/au stubs falling back.",
        },
        "output_dir": {
            "type": "string",
            "required": False,
            "default": None,
            "semantic": "Override artifact directory; if omitted, resolved from profile.",
        },
        "force": {
            "type": "boolean",
            "required": False,
            "default": False,
            "semantic": "If false, URL hash cache returns existing artifact; if true, fetch and overwrite checkpoint record.",
        },
        "keywords": {
            "type": "array",
            "items": {"type": "string"},
            "required": False,
            "default": None,
            "semantic": "Override policy keyword set for this one URL; web ignores it unless auto resolves policy.",
        },
        "min_content_chars": {
            "type": "integer",
            "required": False,
            "default": None,
            "semantic": "Override profile minimum extracted text length; default comes from resolved profile.",
        },
        "required_keyword_count": {
            "type": "integer",
            "required": False,
            "default": None,
            "semantic": "Override policy keyword threshold; default comes from resolved profile.",
        },
    }

    def __init__(self, config: ToolConfig):
        self.config = config

    def execute(self, payload: dict[str, Any], context: dict[str, Any] | None = None) -> ToolExecutionResult:
        url = payload.get("url")
        if not url:
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                output={"validation": {"action": "invalid_input"}},
                error="Missing required param: url",
            )

        parsed = urlparse(url)
        profile_requested = str(payload.get("profile") or self.default_profile or "auto").lower()
        country_requested = str(payload.get("country") or "cn").lower()
        decision_trace: list[dict] = []
        if profile_requested not in {"web", "policy", "auto"}:
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                output={
                    "url": url,
                    "profile_requested": profile_requested,
                    "validation": {"action": "invalid_input"},
                    "decision_trace": decision_trace,
                },
                error="profile must be one of web, policy, auto",
            )
        if parsed.scheme not in {"http", "https"}:
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                output={
                    "url": url,
                    "profile_requested": profile_requested,
                    "profile_resolved": None,
                    "profile_resolution_reason": "invalid_url",
                    "country_requested": country_requested,
                    "decision_trace": decision_trace,
                    "cached": False,
                    "method": "validation_reject",
                    "validation": {"action": "invalid_input"},
                },
                error="url must use http or https",
            )
        if not parsed.netloc:
            return ToolExecutionResult(
                tool_name=self.name,
                status="failed",
                output={
                    "url": url,
                    "profile_requested": profile_requested,
                    "profile_resolved": None,
                    "profile_resolution_reason": "invalid_url",
                    "country_requested": country_requested,
                    "decision_trace": decision_trace,
                    "cached": False,
                    "method": "validation_reject",
                    "validation": {"action": "invalid_input"},
                },
                error="url must include a host",
            )

        host = parsed.netloc.lower()
        normalized = normalize_url(url)
        uhash = url_hash(url)
        force = bool(payload.get("force", False))
        country_profile = resolve_country_profile(country_requested, url=url)
        country_resolved = country_profile["country_resolved"]

        fetch = None
        title = ""
        markdown = None
        document_type = detect_document_type(url)
        profile_resolved = ""
        profile_reason = ""

        if profile_requested == "auto":
            pre_resolution = detect_auto_profile(url, host=host, content_type="")
            decision_trace.extend(pre_resolution["decision_trace"])
            document_type = pre_resolution["document_type"]
            if pre_resolution.get("blacklisted"):
                return self._failed_before_fetch(
                    url=url,
                    normalized=normalized,
                    uhash=uhash,
                    profile_requested=profile_requested,
                    country_requested=country_requested,
                    country_resolved=country_resolved,
                    reason="blacklisted_domain",
                    decision_trace=decision_trace,
                    error="domain is blacklisted for scraping",
                )
            if pre_resolution["profile_resolution_reason"] in {"auto_pdf_url", "auto_gov_host"}:
                profile_resolved = pre_resolution["profile_resolved"]
                profile_reason = pre_resolution["profile_resolution_reason"]
            else:
                fetch = fetch_html_tiered_with_meta(url)
                if not fetch.html:
                    return self._fetch_failed(
                        url=url,
                        normalized=normalized,
                        uhash=uhash,
                        profile_requested=profile_requested,
                        profile_resolved=None,
                        profile_reason="all_fetch_tiers_failed",
                        country_requested=country_requested,
                        country_resolved=country_resolved,
                        decision_trace=decision_trace,
                        fetch=fetch,
                        output_dir=payload.get("output_dir") or self._default_output_dir("web"),
                    )
                title = extract_title(fetch.html)
                markdown = html_to_markdown(fetch.html, url=url, title=title)
                post_resolution = detect_auto_profile(
                    url,
                    host=host,
                    markdown=markdown,
                    content_type=fetch.content_type,
                )
                decision_trace.extend(post_resolution["decision_trace"])
                profile_resolved = post_resolution["profile_resolved"]
                profile_reason = post_resolution["profile_resolution_reason"]
                document_type = post_resolution["document_type"]
        else:
            profile_resolved = profile_requested
            profile_reason = f"explicit_{profile_requested}"
            decision_trace.append({"step": "profile", "reason": profile_reason})

        if not profile_resolved:
            return self._failed_before_fetch(
                url=url,
                normalized=normalized,
                uhash=uhash,
                profile_requested=profile_requested,
                country_requested=country_requested,
                country_resolved=country_resolved,
                reason=profile_reason or "profile_resolution_failed",
                decision_trace=decision_trace,
                error="profile resolution failed",
            )

        blacklist_domains = country_profile["blacklist_domains"] if profile_resolved == "policy" else None
        if is_blacklisted_url(url, blacklist_domains):
            return self._failed_before_fetch(
                url=url,
                normalized=normalized,
                uhash=uhash,
                profile_requested=profile_requested,
                country_requested=country_requested,
                country_resolved=country_resolved,
                reason="blacklisted_domain",
                decision_trace=decision_trace,
                error="domain is blacklisted for scraping",
            )

        output_dir = payload.get("output_dir") or self._default_output_dir(profile_resolved)
        os.makedirs(output_dir, exist_ok=True)
        progress_file = os.path.join(output_dir, "_progress.json")
        progress = load_progress(progress_file)

        if not force and is_url_seen(progress, uhash):
            cached_file = find_cached_file(output_dir, uhash)
            progress["stats"]["dedup"] += 1
            record_url_result(
                progress,
                uhash=uhash,
                url=url,
                file=cached_file,
                method="dedup_cache",
                status="success",
            )
            save_progress(progress_file, progress)
            return ToolExecutionResult(
                tool_name=self.name,
                status="success",
                output={
                    **self._base_output(
                        url=url,
                        normalized=normalized,
                        uhash=uhash,
                        profile_requested=profile_requested,
                        profile_resolved=profile_resolved,
                        profile_reason=profile_reason,
                        country_requested=country_requested,
                        country_resolved=country_resolved,
                        decision_trace=decision_trace,
                    ),
                    "message": f"缓存命中: {url}",
                    "cached": True,
                    "method": "dedup_cache",
                    "artifact_type": self._artifact_type_from_file(cached_file),
                    "saved_format": "cached",
                    "file": file_metadata(cached_file),
                    "validation": {"action": "accepted"},
                    "checkpoint": {"path": progress_file, "stats": progress_summary(progress)},
                    "note": "Already downloaded; pass force=true to re-fetch",
                },
            )

        if document_type in {"pdf", "docx", "binary"} and document_type != "html":
            return self._handle_binary(
                url=url,
                normalized=normalized,
                uhash=uhash,
                profile_requested=profile_requested,
                profile_resolved=profile_resolved,
                profile_reason=profile_reason,
                country_requested=country_requested,
                country_resolved=country_resolved,
                decision_trace=decision_trace,
                document_type=document_type,
                output_dir=output_dir,
                progress_file=progress_file,
                progress=progress,
            )

        if fetch is None:
            fetch = fetch_html_tiered_with_meta(url)
            if not fetch.html:
                return self._fetch_failed(
                    url=url,
                    normalized=normalized,
                    uhash=uhash,
                    profile_requested=profile_requested,
                    profile_resolved=profile_resolved,
                    profile_reason="all_fetch_tiers_failed",
                    country_requested=country_requested,
                    country_resolved=country_resolved,
                    decision_trace=decision_trace,
                    fetch=fetch,
                    output_dir=output_dir,
                    progress_file=progress_file,
                    progress=progress,
                )
            title = extract_title(fetch.html)
            markdown = html_to_markdown(fetch.html, url=url, title=title)

        return self._save_html_result(
            url=url,
            normalized=normalized,
            uhash=uhash,
            profile_requested=profile_requested,
            profile_resolved=profile_resolved,
            profile_reason=profile_reason,
            country_requested=country_requested,
            country_resolved=country_resolved,
            country_profile=country_profile,
            decision_trace=decision_trace,
            fetch=fetch,
            title=title,
            markdown=markdown,
            output_dir=output_dir,
            progress_file=progress_file,
            progress=progress,
            payload=payload,
        )

    def _default_output_dir(self, profile: str) -> str:
        leaf = "raw_policies" if profile == "policy" else "scraped_pages"
        return os.path.join(self.config.data_dir, leaf)

    def _base_output(
        self,
        *,
        url: str,
        normalized: str,
        uhash: str,
        profile_requested: str,
        profile_resolved: str | None,
        profile_reason: str,
        country_requested: str,
        country_resolved: str,
        decision_trace: list[dict],
    ) -> dict:
        return {
            "url": url,
            "normalized_url": normalized,
            "hash": uhash,
            "profile_requested": profile_requested,
            "profile_resolved": profile_resolved,
            "profile_resolution_reason": profile_reason,
            "country_requested": country_requested,
            "country_resolved": country_resolved,
            "decision_trace": decision_trace,
        }

    def _failed_before_fetch(
        self,
        *,
        url: str,
        normalized: str,
        uhash: str,
        profile_requested: str,
        country_requested: str,
        country_resolved: str,
        reason: str,
        decision_trace: list[dict],
        error: str,
    ) -> ToolExecutionResult:
        return ToolExecutionResult(
            tool_name=self.name,
            status="failed",
            output={
                **self._base_output(
                    url=url,
                    normalized=normalized,
                    uhash=uhash,
                    profile_requested=profile_requested,
                    profile_resolved=None,
                    profile_reason=reason,
                    country_requested=country_requested,
                    country_resolved=country_resolved,
                    decision_trace=decision_trace,
                ),
                "cached": False,
                "method": "validation_reject",
                "artifact_type": "none",
                "validation": {"action": "rejected"},
            },
            error=error,
        )

    def _fetch_failed(
        self,
        *,
        url: str,
        normalized: str,
        uhash: str,
        profile_requested: str,
        profile_resolved: str | None,
        profile_reason: str,
        country_requested: str,
        country_resolved: str,
        decision_trace: list[dict],
        fetch,
        output_dir: str,
        progress_file: str | None = None,
        progress: dict | None = None,
    ) -> ToolExecutionResult:
        if progress_file is None:
            os.makedirs(output_dir, exist_ok=True)
            progress_file = os.path.join(output_dir, "_progress.json")
        if progress is None:
            progress = load_progress(progress_file)
        progress["stats"]["fail"] += 1
        record_url_result(
            progress,
            uhash=uhash,
            url=url,
            file=None,
            method=fetch.method,
            status="failed",
            error=fetch.error,
        )
        save_progress(progress_file, progress)
        return ToolExecutionResult(
            tool_name=self.name,
            status="failed",
            output={
                **self._base_output(
                    url=url,
                    normalized=normalized,
                    uhash=uhash,
                    profile_requested=profile_requested,
                    profile_resolved=profile_resolved,
                    profile_reason=profile_reason,
                    country_requested=country_requested,
                    country_resolved=country_resolved,
                    decision_trace=decision_trace,
                ),
                "cached": False,
                "method": "fetch_failed",
                "fetch": fetch.to_meta(),
                "artifact_type": "none",
                "validation": {"action": "fetch_failed"},
                "checkpoint": {"path": progress_file, "stats": progress_summary(progress)},
            },
            error=fetch.error or f"All fetch tiers failed for {url}",
        )

    def _handle_binary(
        self,
        *,
        url: str,
        normalized: str,
        uhash: str,
        profile_requested: str,
        profile_resolved: str,
        profile_reason: str,
        country_requested: str,
        country_resolved: str,
        decision_trace: list[dict],
        document_type: str,
        output_dir: str,
        progress_file: str,
        progress: dict,
    ) -> ToolExecutionResult:
        meta = download_binary_with_meta(url, output_dir, uhash, document_type=document_type)
        if meta.get("ok"):
            progress["stats"]["ok"] += 1
            record_url_result(
                progress,
                uhash=uhash,
                url=url,
                file=meta.get("file", {}).get("file"),
                method=f"{document_type}_download",
                status="success",
            )
            save_progress(progress_file, progress)
            return ToolExecutionResult(
                tool_name=self.name,
                status="success",
                output={
                    **self._base_output(
                        url=url,
                        normalized=normalized,
                        uhash=uhash,
                        profile_requested=profile_requested,
                        profile_resolved=profile_resolved,
                        profile_reason=profile_reason,
                        country_requested=country_requested,
                        country_resolved=country_resolved,
                        decision_trace=decision_trace,
                    ),
                    "message": f"已下载 {document_type.upper()}: {meta.get('file', {}).get('file')}",
                    "cached": False,
                    "method": f"{document_type}_download",
                    "artifact_type": document_type,
                    "saved_format": meta.get("saved_format", document_type),
                    "file": meta.get("file", file_metadata(None)),
                    "fetch": {
                        "ok": True,
                        "method": f"{document_type}_download",
                        "status_code": meta.get("status_code"),
                        "elapsed_ms": meta.get("elapsed_ms", 0),
                    },
                    "relevance": {
                        "valid": True,
                        "reason": f"{document_type}_not_text_checked",
                        "content_chars": 0,
                        "min_content_chars": 0,
                        "matched_keywords": [],
                        "required_keyword_count": 0,
                        "matched_keyword_count": 0,
                    },
                    "validation": {"action": "binary_accepted"},
                    "checkpoint": {"path": progress_file, "stats": progress_summary(progress)},
                },
            )

        progress["stats"]["fail"] += 1
        record_url_result(
            progress,
            uhash=uhash,
            url=url,
            file=meta.get("file", {}).get("file"),
            method=f"{document_type}_download",
            status="failed",
            error=meta.get("error"),
        )
        save_progress(progress_file, progress)
        return ToolExecutionResult(
            tool_name=self.name,
            status="failed",
            output={
                **self._base_output(
                    url=url,
                    normalized=normalized,
                    uhash=uhash,
                    profile_requested=profile_requested,
                    profile_resolved=profile_resolved,
                    profile_reason="binary_too_small" if meta.get("bytes") is not None else "binary_download_failed",
                    country_requested=country_requested,
                    country_resolved=country_resolved,
                    decision_trace=decision_trace,
                ),
                "cached": False,
                "method": f"{document_type}_download",
                "artifact_type": document_type,
                "saved_format": meta.get("saved_format", f"{document_type}_raw"),
                "file": meta.get("file", file_metadata(None)),
                "fetch": {
                    "ok": False,
                    "method": f"{document_type}_download",
                    "status_code": meta.get("status_code"),
                    "elapsed_ms": meta.get("elapsed_ms", 0),
                },
                "validation": {"action": "binary_rejected"},
                "checkpoint": {"path": progress_file, "stats": progress_summary(progress)},
            },
            error=meta.get("error") or "binary download failed",
        )

    def _save_html_result(
        self,
        *,
        url: str,
        normalized: str,
        uhash: str,
        profile_requested: str,
        profile_resolved: str,
        profile_reason: str,
        country_requested: str,
        country_resolved: str,
        country_profile: dict,
        decision_trace: list[dict],
        fetch,
        title: str,
        markdown: str | None,
        output_dir: str,
        progress_file: str,
        progress: dict,
        payload: dict[str, Any],
    ) -> ToolExecutionResult:
        keywords = self._keywords_for_payload(payload, profile_resolved, country_profile)
        min_content_chars = int(
            payload.get("min_content_chars")
            if payload.get("min_content_chars") is not None
            else (country_profile["min_content_chars"] if profile_resolved == "policy" else 200)
        )
        required_keyword_count = int(
            payload.get("required_keyword_count")
            if payload.get("required_keyword_count") is not None
            else (country_profile["required_keyword_count"] if profile_resolved == "policy" else 0)
        )
        relevance = content_relevance_profiled(
            markdown,
            keywords=keywords,
            min_content_chars=min_content_chars,
            required_keyword_count=required_keyword_count,
        )
        title_part = safe_filename(title, max_len=72) if title else ""
        stem = f"{uhash}_{title_part}" if title_part else uhash

        if relevance["valid"]:
            out_path = os.path.join(output_dir, f"{stem}.md")
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(markdown or "")
            saved_format = "markdown"
            method = "tiered_markdown"
            artifact_type = "markdown"
            validation_action = "accepted"
            status = "success"
            error = None
        elif profile_resolved == "web":
            out_path = os.path.join(output_dir, f"{stem}.html")
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(fetch.html or "")
            saved_format = "html_partial"
            method = "tiered_html_partial"
            artifact_type = "html"
            validation_action = "save_partial"
            status = "success"
            error = None
        else:
            out_path = os.path.join(output_dir, f"{stem}.html")
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(fetch.html or "")
            saved_format = "html_unvalidated"
            method = "tiered_html_unvalidated"
            artifact_type = "html"
            validation_action = "save_as_unvalidated"
            status = "failed"
            error = "keyword threshold not met"

        progress["stats"]["ok" if status == "success" else "fail"] += 1
        record_url_result(
            progress,
            uhash=uhash,
            url=url,
            file=out_path,
            method=f"{fetch.method}_{saved_format}",
            status=status,
            title=title,
            content_chars=int(relevance.get("content_chars", 0)),
            error=error,
        )
        save_progress(progress_file, progress)

        return ToolExecutionResult(
            tool_name=self.name,
            status=status,
            output={
                **self._base_output(
                    url=url,
                    normalized=normalized,
                    uhash=uhash,
                    profile_requested=profile_requested,
                    profile_resolved=profile_resolved,
                    profile_reason=profile_reason,
                    country_requested=country_requested,
                    country_resolved=country_resolved,
                    decision_trace=decision_trace,
                ),
                "message": f"已抓取并保存为 {saved_format}: {out_path}",
                "cached": False,
                "method": method,
                "fetch": fetch.to_meta(),
                "artifact_type": artifact_type,
                "saved_format": saved_format,
                "file": file_metadata(out_path),
                "title": title,
                "relevance": relevance,
                "validation": {"action": validation_action},
                "checkpoint": {"path": progress_file, "stats": progress_summary(progress)},
            },
            error=error,
        )

    def _keywords_for_payload(self, payload: dict[str, Any], profile: str, country_profile: dict) -> list[str] | None:
        if profile != "policy":
            return None
        keywords = payload.get("keywords")
        if keywords is None:
            return list(country_profile["keywords"])
        if isinstance(keywords, str):
            return [k.strip() for k in keywords.split(",") if k.strip()]
        return [str(k) for k in keywords if str(k).strip()]

    def _artifact_type_from_file(self, path: str | None) -> str:
        if not path:
            return "none"
        ext = os.path.splitext(path)[1].lower()
        return {
            ".md": "markdown",
            ".html": "html",
            ".htm": "html",
            ".pdf": "pdf",
            ".docx": "docx",
        }.get(ext, "binary")
