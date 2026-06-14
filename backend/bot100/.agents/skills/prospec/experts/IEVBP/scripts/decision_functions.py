#!/usr/bin/env python3
"""
IEVBP Decision Functions — Code-Driven Decision Logic (v1.0)
=============================================================
Centralizes all deterministic decision logic that was previously
expressed as natural-language instructions in E2_collector.md.

Design Principles:
    - Every function replaces a specific paragraph from E2_collector.md
    - Zero LLM dependency for deterministic decisions
    - Each function has ≥3 doctest cases
    - Project config loaded from project_config.json when needed

Usage:
    # As library (primary use)
    from decision_functions import rank_urls, validate_md_content, ...

    # Self-test
    python decision_functions.py --self-test

Cross-reference:
    TF-01 in tasks/framework-hardening-v5/todo.md
    §3-§6 in council/E2_collector.md (superseded by this file)
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse


# ============================================================
# DF-01: URL Quality Ranking
# Replaces: E2_collector.md §6.2 L157
#   Original: "筛选优先级: 省份名在 title 中 + .gov.cn > 任意 .gov.cn > 其他"
# ============================================================

@dataclass
class ScoredURL:
    """URL with calculated priority score and ranking evidence."""
    url: str
    title: str
    score: int = 0
    reasons: list[str] = field(default_factory=list)

    def __repr__(self) -> str:
        return f"ScoredURL(score={self.score}, url={self.url!r})"


def rank_urls(
    urls: list[dict],
    province_name: str,
    category_keywords: Optional[list[str]] = None,
) -> list[ScoredURL]:
    """
    Rank candidate URLs by quality for a given province.
    Replaces the natural-language priority rule in E2_collector.md §6.2.

    Args:
        urls: List of dicts with keys 'url' and 'title' (and optional 'snippet', 'date').
        province_name: Chinese province name (e.g., "四川", "北京").
        category_keywords: Optional product keywords (e.g., ["口腔种植体", "种植牙"]).

    Returns:
        List of ScoredURL sorted by descending score.

    Scoring Rules (deterministic, no LLM):
        +40  .gov.cn domain
        +30  province name appears in title
        +20  category keyword appears in title
        +10  title contains VBP action words (集中带量采购/执行/落实...)
        +5   has date metadata (recency signal)
        -50  known noise domains (百度百科, 知乎, 微信公众号)
        -30  title clearly indicates non-policy (新闻/解读/评论/答记者问)

    >>> results = rank_urls([
    ...     {"url": "https://ybj.sc.gov.cn/doc/123", "title": "四川省关于做好口腔种植体集中带量采购的通知"},
    ...     {"url": "https://baike.baidu.com/item/集采", "title": "集中带量采购_百度百科"},
    ...     {"url": "https://www.gov.cn/zhengce/123", "title": "国家医保局关于口腔种植体集采"},
    ... ], province_name="四川", category_keywords=["口腔种植体"])
    >>> results[0].url
    'https://ybj.sc.gov.cn/doc/123'
    >>> results[0].score >= 100
    True
    >>> results[-1].score < 0
    True

    >>> results = rank_urls([
    ...     {"url": "https://ybj.he.gov.cn/a", "title": "河北省关于集中带量采购的通知"},
    ...     {"url": "https://news.sina.com.cn/b", "title": "集采解读：河北省政策分析"},
    ... ], province_name="河北")
    >>> results[0].url
    'https://ybj.he.gov.cn/a'

    >>> rank_urls([], province_name="北京")
    []
    """
    if not urls:
        return []

    # Noise domains to penalize
    NOISE_DOMAINS = {
        "baike.baidu.com", "zhidao.baidu.com", "wenku.baidu.com",
        "zhihu.com", "www.zhihu.com", "zhuanlan.zhihu.com",
        "mp.weixin.qq.com", "baijiahao.baidu.com",
        "wiki.mbalib.com", "news.sina.com.cn",
    }

    # Title patterns indicating non-policy content
    NON_POLICY_PATTERNS = re.compile(
        r"(解读|评论|答记者问|新闻发布会|政策问答|百科|百度百科|知乎|"
        r"专家观点|市场分析|行业报告|投资|股票)"
    )

    # VBP action words (synced with policy_title_filter.py)
    VBP_ACTION = re.compile(
        r"(集中带量采购|带量采购|中选结果|执行|落实|使用工作|"
        r"落地执行|实施方案|实施工作|挂网结果)"
    )

    scored = []
    for item in urls:
        url = item.get("url", "")
        title = item.get("title", "")
        s = ScoredURL(url=url, title=title)

        # Rule 1: .gov.cn domain (+40)
        parsed = urlparse(url)
        hostname = parsed.hostname or ""
        if hostname.endswith(".gov.cn"):
            s.score += 40
            s.reasons.append("+40 .gov.cn")

        # Rule 2: province name in title (+30)
        if province_name and province_name in title:
            s.score += 30
            s.reasons.append(f"+30 省份'{province_name}'出现在标题中")

        # Rule 3: category keyword in title (+20)
        if category_keywords:
            for kw in category_keywords:
                if kw in title:
                    s.score += 20
                    s.reasons.append(f"+20 品种词'{kw}'出现在标题中")
                    break  # only count once

        # Rule 4: VBP action words in title (+10)
        if VBP_ACTION.search(title):
            s.score += 10
            s.reasons.append("+10 标题含VBP行动词")

        # Rule 5: has date (+5)
        if item.get("date"):
            s.score += 5
            s.reasons.append("+5 有日期元数据")

        # Penalty 1: noise domain (-50)
        if hostname in NOISE_DOMAINS:
            s.score -= 50
            s.reasons.append(f"-50 噪声域名'{hostname}'")

        # Penalty 2: non-policy title pattern (-30)
        if NON_POLICY_PATTERNS.search(title):
            s.score -= 30
            s.reasons.append("-30 标题含非政策特征词")

        scored.append(s)

    # Sort descending by score, stable sort preserves original order for ties
    scored.sort(key=lambda x: x.score, reverse=True)
    return scored


# ============================================================
# DF-02: MD Content Validation
# Replaces: E2_collector.md §3 L74-82
#   Original: inline validate_md_content() with hardcoded rules
# ============================================================

@dataclass
class ValidationResult:
    """Result of content validation with evidence."""
    is_valid: bool
    filepath: str
    file_size: int = 0
    failure_reason: str = ""

    def __repr__(self) -> str:
        status = "✅" if self.is_valid else "❌"
        return f"{status} {self.filepath} ({self.file_size}B) {self.failure_reason}"


def validate_md_content(filepath: str, min_size: int = 200) -> ValidationResult:
    """
    Validate that a .md file contains real policy content.
    Replaces the inline validate_md_content() in E2_collector.md §3.

    Checks:
        1. File exists
        2. File size > min_size bytes (default 200, prevents ERR-005 empty files)
        3. First line does not contain poison words (404, not found, etc.)
        4. File is valid UTF-8

    Args:
        filepath: Path to the .md file.
        min_size: Minimum file size in bytes (default 200).

    Returns:
        ValidationResult with is_valid flag and failure_reason.

    >>> import tempfile, os
    >>> # Test 1: valid file
    >>> f = tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False)
    >>> _ = f.write("# 北京市关于做好集采的通知\\n" + "政策正文内容" * 50)
    >>> f.close()
    >>> validate_md_content(f.name).is_valid
    True
    >>> os.unlink(f.name)

    >>> # Test 2: file too small
    >>> f = tempfile.NamedTemporaryFile(mode='w', suffix='.md', delete=False)
    >>> _ = f.write("x")
    >>> f.close()
    >>> r = validate_md_content(f.name)
    >>> r.is_valid
    False
    >>> '200' in r.failure_reason
    True
    >>> os.unlink(f.name)

    >>> # Test 3: file does not exist
    >>> validate_md_content("/nonexistent/path.md").is_valid
    False
    """
    path = Path(filepath)

    # Check 1: existence
    if not path.exists():
        return ValidationResult(
            is_valid=False, filepath=str(path),
            failure_reason="文件不存在",
        )

    # Check 2: size
    size = path.stat().st_size
    if size < min_size:
        return ValidationResult(
            is_valid=False, filepath=str(path), file_size=size,
            failure_reason=f"文件过小 ({size}B < {min_size}B 阈值)，疑似空文件 [ERR-005]",
        )

    # Check 3: poison words in first line
    POISON_WORDS = [
        "404", "not found", "error", "找不到", "已撤稿",
        "已删除", "页面不存在", "无法访问", "forbidden", "403",
    ]
    try:
        with open(path, "r", encoding="utf-8") as f:
            first_line = f.readline().strip().lower()
    except UnicodeDecodeError:
        return ValidationResult(
            is_valid=False, filepath=str(path), file_size=size,
            failure_reason="文件非 UTF-8 编码",
        )

    for w in POISON_WORDS:
        if w in first_line:
            return ValidationResult(
                is_valid=False, filepath=str(path), file_size=size,
                failure_reason=f"首行含毒词'{w}'，疑似无效页面",
            )

    return ValidationResult(is_valid=True, filepath=str(path), file_size=size)


# ============================================================
# DF-03: Gap Type Classification
# Replaces: E2_collector.md §5 L125-128
#   Original: "LLM 提取后，核心字段(doc_number, effective_date)为空:"
# ============================================================

class GapType:
    """Gap type constants for structured gap analysis."""
    COMPLETE = "COMPLETE"              # All critical fields populated
    MINOR_GAP = "MINOR_GAP"            # Non-critical fields missing
    CRITICAL_GAP = "CRITICAL_GAP"      # Critical fields missing, search needed
    EMPTY_EXTRACTION = "EMPTY_EXTRACTION"  # Extraction fundamentally failed


# Critical fields that MUST have values after extraction
CRITICAL_FIELDS = [
    "doc_number",       # 文号
    "effective_date",   # 生效日期
    "issuing_authority", # 发文机关
]

# Non-critical fields (acceptable if missing, no fallback needed)
NON_CRITICAL_FIELDS = [
    "expiry_date",      # 失效日期 (many policies have none)
    "followup_url",     # 后续文件链接
]


def classify_gap_type(
    fields: dict,
    critical_keys: Optional[list[str]] = None,
) -> dict:
    """
    Classify the gap type of an extraction result.
    Replaces the natural-language fallback trigger in E2_collector.md §5.

    Args:
        fields: Extracted policy fields dict (e.g., from LLM extraction).
        critical_keys: Override critical field list (default: CRITICAL_FIELDS).

    Returns:
        Dict with gap_type, missing_critical, missing_non_critical, and action.

    >>> classify_gap_type({"doc_number": "京[2023]5号", "effective_date": "2023-05-01", "issuing_authority": "北京局", "expiry_date": "N/A", "followup_url": ""})["gap_type"]
    'MINOR_GAP'

    >>> classify_gap_type({"doc_number": "京[2023]5号", "effective_date": "2023-05-01", "issuing_authority": "北京局", "expiry_date": "2025-12-31", "followup_url": "http://x"})["gap_type"]
    'COMPLETE'

    >>> r = classify_gap_type({"doc_number": "", "effective_date": "2023-05-01", "issuing_authority": ""})
    >>> r["gap_type"]
    'CRITICAL_GAP'
    >>> "doc_number" in r["missing_critical"]
    True

    >>> classify_gap_type({})["gap_type"]
    'EMPTY_EXTRACTION'
    """
    crit = critical_keys or CRITICAL_FIELDS

    missing_critical = []
    missing_non_critical = []

    # No fields at all → empty extraction
    if not fields or all(v == "" or v is None for v in fields.values()):
        return {
            "gap_type": GapType.EMPTY_EXTRACTION,
            "missing_critical": crit,
            "missing_non_critical": NON_CRITICAL_FIELDS,
            "action": "重新提取或更换源文件 — 当前提取完全失败",
        }

    # Check critical fields
    for k in crit:
        val = fields.get(k, "")
        if val is None or (isinstance(val, str) and val.strip() == ""):
            missing_critical.append(k)

    # Check non-critical fields
    for k in NON_CRITICAL_FIELDS:
        val = fields.get(k, "")
        if val is None or (isinstance(val, str) and val.strip() == ""):
            missing_non_critical.append(k)

    if not missing_critical and not missing_non_critical:
        gap_type = GapType.COMPLETE
        action = "无需补全"
    elif not missing_critical:
        gap_type = GapType.MINOR_GAP
        action = "非关键字段缺失，可容忍或手动补充"
    else:
        gap_type = GapType.CRITICAL_GAP
        action = f"触发搜索补全 — 缺失关键字段: {', '.join(missing_critical)}"

    return {
        "gap_type": gap_type,
        "missing_critical": missing_critical,
        "missing_non_critical": missing_non_critical,
        "action": action,
    }


# ============================================================
# DF-04: Search Fallback Trigger
# Replaces: E2_collector.md §5 L125-128
#   Original: "LLM 提取后，核心字段为空 → web_search → 二次 LLM 提取"
# ============================================================

def should_trigger_search_fallback(province_data: dict) -> dict:
    """
    Determine if search-augmented completion should be triggered for a province.
    Replaces the natural-language decision in E2_collector.md §5.

    Args:
        province_data: Dict with 'province', 'fields' (extracted data),
                       and optional 'search_attempts' (int, default 0).

    Returns:
        Dict with 'should_search', 'reason', 'search_query_hint'.

    >>> should_trigger_search_fallback({
    ...     "province": "北京", "fields": {"doc_number": "京[2023]5号", "effective_date": "2023-05-01", "issuing_authority": "北京局"}
    ... })["should_search"]
    False

    >>> r = should_trigger_search_fallback({
    ...     "province": "贵州", "fields": {"doc_number": "", "effective_date": "", "issuing_authority": "贵州省医保局"}
    ... })
    >>> r["should_search"]
    True
    >>> "贵州" in r["search_query_hint"]
    True

    >>> should_trigger_search_fallback({
    ...     "province": "海南", "fields": {"doc_number": "", "effective_date": ""},
    ...     "search_attempts": 3
    ... })["should_search"]
    False
    """
    province = province_data.get("province", "未知")
    fields = province_data.get("fields", {})
    attempts = province_data.get("search_attempts", 0)
    max_attempts = province_data.get("max_search_attempts", 2)

    # Check gap type
    gap = classify_gap_type(fields)

    # Already exhausted search attempts
    if attempts >= max_attempts:
        return {
            "should_search": False,
            "reason": f"已达搜索上限 ({attempts}/{max_attempts})，标记 needs_manual_review",
            "search_query_hint": "",
            "gap_analysis": gap,
        }

    # No critical gaps → no need to search
    if gap["gap_type"] in (GapType.COMPLETE, GapType.MINOR_GAP):
        return {
            "should_search": False,
            "reason": "无关键字段缺失，无需搜索补全",
            "search_query_hint": "",
            "gap_analysis": gap,
        }

    # Critical gap or empty → trigger search
    missing = gap.get("missing_critical", [])
    field_hints = " ".join(
        {"doc_number": "文号", "effective_date": "生效日期", "issuing_authority": "发文机关"}
        .get(f, f) for f in missing
    )
    return {
        "should_search": True,
        "reason": f"关键字段缺失 ({', '.join(missing)})，触发搜索补全",
        "search_query_hint": f"{province}省医疗保障局 {field_hints} 集中带量采购",
        "gap_analysis": gap,
    }


# ============================================================
# DF-05: Truncation Threshold Calculation
# Replaces: E2_collector.md §5 L116-119
#   Original: "截断阈值 = max(file_sizes) × 1.3"
# ============================================================

def calculate_truncation_threshold(
    file_sizes: list[int],
    multiplier: float = 1.3,
    min_threshold: int = 5000,
    max_threshold: int = 50000,
) -> dict:
    """
    Calculate the content truncation threshold for LLM extraction.
    Replaces the natural-language rule in E2_collector.md §5.

    Args:
        file_sizes: List of file sizes (in bytes) from the current batch.
        multiplier: Safety margin multiplier (default 1.3 = 130%).
        min_threshold: Floor value to prevent under-truncation.
        max_threshold: Ceiling to prevent context overflow.

    Returns:
        Dict with threshold, max_file_size, multiplier, clamped flag.

    >>> calculate_truncation_threshold([3000, 5000, 8000])["threshold"]
    10400

    >>> calculate_truncation_threshold([100, 200])["threshold"]
    5000

    >>> calculate_truncation_threshold([80000, 90000])["threshold"]
    50000
    """
    if not file_sizes:
        return {
            "threshold": min_threshold,
            "max_file_size": 0,
            "multiplier": multiplier,
            "clamped": True,
            "reason": "无文件，使用最小阈值",
        }

    max_size = max(file_sizes)
    raw = int(max_size * multiplier)
    clamped = False

    if raw < min_threshold:
        threshold = min_threshold
        clamped = True
    elif raw > max_threshold:
        threshold = max_threshold
        clamped = True
    else:
        threshold = raw

    return {
        "threshold": threshold,
        "max_file_size": max_size,
        "multiplier": multiplier,
        "clamped": clamped,
        "reason": f"max({file_sizes}) × {multiplier} = {raw}"
                  + (f" → clamped to [{min_threshold}, {max_threshold}]" if clamped else ""),
    }


# ============================================================
# DF-06: URL Fallback Level Decision
# Replaces: E2_collector.md §3 L87-92
#   Original: "省级原文不可达 → 尝试 3 个替代路径"
# ============================================================

class FallbackLevel:
    """URL fallback escalation levels."""
    PRIMARY = "PRIMARY"           # Original provincial source
    FORWARDED = "FORWARDED"       # Municipal forwarded version
    ARCHIVE = "ARCHIVE"           # Wayback Machine
    NATIONAL = "NATIONAL"         # National-level equivalent
    MANUAL = "MANUAL"             # Human review needed


def decide_url_fallback(
    province: str,
    primary_url: str,
    primary_status: str,
    current_level: str = FallbackLevel.PRIMARY,
) -> dict:
    """
    Decide which fallback URL strategy to try next.
    Replaces the natural-language fallback chain in E2_collector.md §3.

    Args:
        province: Province name (Chinese).
        primary_url: The original URL that was attempted.
        primary_status: One of 'success', 'timeout', '404', 'blocked', 'empty'.
        current_level: Current fallback level being attempted.

    Returns:
        Dict with next_level, search_query, and instructions.

    >>> decide_url_fallback("山东", "https://ybj.sd.gov.cn/404", "404")["next_level"]
    'FORWARDED'

    >>> decide_url_fallback("山东", "https://ybj.sd.gov.cn/404", "404", FallbackLevel.FORWARDED)["next_level"]
    'ARCHIVE'

    >>> decide_url_fallback("山东", "...", "timeout", FallbackLevel.NATIONAL)["next_level"]
    'MANUAL'
    """
    LEVEL_CHAIN = [
        FallbackLevel.PRIMARY,
        FallbackLevel.FORWARDED,
        FallbackLevel.ARCHIVE,
        FallbackLevel.NATIONAL,
        FallbackLevel.MANUAL,
    ]

    if primary_status == "success":
        return {
            "next_level": current_level,
            "search_query": "",
            "instructions": "抓取成功，无需 fallback",
        }

    # Find next level in chain
    try:
        idx = LEVEL_CHAIN.index(current_level)
    except ValueError:
        idx = 0
    next_idx = idx + 1

    if next_idx >= len(LEVEL_CHAIN):
        return {
            "next_level": FallbackLevel.MANUAL,
            "search_query": "",
            "instructions": f"{province}: 所有自动化路径耗尽，标记 needs_manual_review",
        }

    next_level = LEVEL_CHAIN[next_idx]

    # Generate search query based on next level
    queries = {
        FallbackLevel.FORWARDED: f'"{province}" 转发 口腔种植体 集中带量采购 通知 site:gov.cn',
        FallbackLevel.ARCHIVE: f'site:web.archive.org {primary_url}',
        FallbackLevel.NATIONAL: f'国家医保局 口腔种植体 集中带量采购 "{province}"',
        FallbackLevel.MANUAL: "",
    }

    instructions_map = {
        FallbackLevel.FORWARDED: f"搜索{province}地市级转发版本 [LRN-002]",
        FallbackLevel.ARCHIVE: "搜索 archive.org Wayback Machine [LRN-003]",
        FallbackLevel.NATIONAL: "搜索国家医保局/国务院门户同文件",
        FallbackLevel.MANUAL: "人工标记 needs_manual_review",
    }

    return {
        "next_level": next_level,
        "search_query": queries.get(next_level, ""),
        "instructions": instructions_map.get(next_level, ""),
    }


# ============================================================
# DF-07: E5 Mid-check Hook Trigger
# Replaces: E2_collector.md §2.3 L57
#   Original: "每完成 1 个 Batch，暂停触发 E5 抽检"
# ============================================================

def should_trigger_e5_midcheck(
    completed_batches: int,
    total_batches: int,
    check_interval: int = 1,
) -> dict:
    """
    Determine if E5 mid-check should be triggered after batch completion.
    Replaces the natural-language hook in E2_collector.md §2.3.

    Args:
        completed_batches: Number of batches completed so far.
        total_batches: Total number of batches in this run.
        check_interval: Trigger E5 every N batches (default: 1 = every batch).

    Returns:
        Dict with should_check, batch_number, and message.

    >>> should_trigger_e5_midcheck(1, 6)["should_check"]
    True

    >>> should_trigger_e5_midcheck(0, 6)["should_check"]
    False

    >>> should_trigger_e5_midcheck(3, 6, check_interval=2)["should_check"]
    False
    """
    if completed_batches <= 0:
        return {
            "should_check": False,
            "batch_number": completed_batches,
            "message": "尚无完成的 batch",
        }

    if completed_batches % check_interval == 0:
        return {
            "should_check": True,
            "batch_number": completed_batches,
            "message": f"Batch {completed_batches}/{total_batches} 完成 → 暂停触发 E5 抽检",
        }

    return {
        "should_check": False,
        "batch_number": completed_batches,
        "message": f"Batch {completed_batches}/{total_batches} 完成，下次 E5 检查在 Batch {completed_batches + (check_interval - completed_batches % check_interval)}",
    }


# ============================================================
# DF-08: Deliverable Existence Check
# Replaces: E2_collector.md §8 L199-204
#   Original: Product checklist table with validation conditions
# ============================================================

def check_deliverables(project_dir: str, target_provinces: list[str]) -> dict:
    """
    Check existence and basic validity of E2 deliverables.
    Replaces the natural-language checklist in E2_collector.md §8.

    Args:
        project_dir: Path to the project directory (e.g., projects/ievbp-dental-implant/).
        target_provinces: List of pinyin province names (e.g., ["beijing", "sichuan"]).

    Returns:
        Dict with overall_pass, checks (list of individual results).

    >>> # These tests verify the function signature and return structure
    >>> r = check_deliverables("/nonexistent", ["beijing"])
    >>> r["overall_pass"]
    False
    >>> isinstance(r["checks"], list)
    True
    >>> len(r["checks"]) >= 1
    True
    """
    checks = []
    data_dir = Path(project_dir) / "data"

    # Check 1: raw MD files for each province
    for prov in target_provinces:
        md_path = data_dir / "raw" / prov / f"{prov}.md"
        if md_path.exists():
            vr = validate_md_content(str(md_path))
            checks.append({
                "item": f"data/raw/{prov}/{prov}.md",
                "pass": vr.is_valid,
                "detail": vr.failure_reason or f"{vr.file_size}B",
            })
        else:
            checks.append({
                "item": f"data/raw/{prov}/{prov}.md",
                "pass": False,
                "detail": "文件不存在",
            })

    # Check 2: policy_fields.json
    pf_path = data_dir / "cleaned" / "policy_fields.json"
    if pf_path.exists():
        try:
            with open(pf_path, "r", encoding="utf-8") as f:
                pf = json.load(f)
            checks.append({
                "item": "data/cleaned/policy_fields.json",
                "pass": isinstance(pf, (list, dict)) and len(pf) > 0,
                "detail": f"{len(pf)} entries" if isinstance(pf, list) else "loaded",
            })
        except (json.JSONDecodeError, IOError) as e:
            checks.append({
                "item": "data/cleaned/policy_fields.json",
                "pass": False,
                "detail": str(e),
            })
    else:
        checks.append({
            "item": "data/cleaned/policy_fields.json",
            "pass": False,
            "detail": "文件不存在",
        })

    # Check 3: policy_fields.csv
    csv_path = data_dir / "cleaned" / "policy_fields.csv"
    if csv_path.exists():
        checks.append({
            "item": "data/cleaned/policy_fields.csv",
            "pass": csv_path.stat().st_size > 100,
            "detail": f"{csv_path.stat().st_size}B",
        })
    else:
        checks.append({
            "item": "data/cleaned/policy_fields.csv",
            "pass": False,
            "detail": "文件不存在",
        })

    overall = all(c["pass"] for c in checks)
    return {"overall_pass": overall, "checks": checks}


# ============================================================
# DF-09: Policy Source Classification
# Replaces: E2_collector.md §3 (Policy Source Classification)
#   Original: "E2 在获取政策URL后，必须首先分析政策来源类型"
# ============================================================

class PolicySourceType:
    """Policy source type constants for classification."""
    OFFICIAL_DIRECT = "OFFICIAL_DIRECT"           # 省级医保局官方直发
    MUNICIPAL_FORWARDED = "MUNICIPAL_FORWARDED"   # 市级政府转发
    THIRD_PARTY_REPUBLISH = "THIRD_PARTY_REPUBLISH"  # 第三方网站转载
    PROCUREMENT_PLATFORM = "PROCUREMENT_PLATFORM"  # 采购平台收录
    UNKNOWN = "UNKNOWN"                           # 未知来源


@dataclass
class SourceClassification:
    """Result of policy source classification."""
    source_type: str
    confidence: float  # 0.0 - 1.0
    domain: str
    is_gov_cn: bool
    is_provincial: bool
    reasons: list[str] = field(default_factory=list)

    def __repr__(self) -> str:
        return f"SourceClassification({self.source_type}, confidence={self.confidence:.2f})"


def classify_policy_source(
    url: str,
    province_name: Optional[str] = None,
    title: Optional[str] = None,
) -> SourceClassification:
    """
    Classify the source type of a policy URL.

    E2 must analyze the policy source before scraping to determine
    credibility and processing strategy.

    Args:
        url: The policy URL to classify.
        province_name: Expected province name (for provincial check).
        title: Policy title (optional, for forwarded detection).

    Returns:
        SourceClassification with type, confidence, and reasons.

    Classification Rules:
        OFFICIAL_DIRECT: .gov.cn + provincial medical insurance bureau domain
        MUNICIPAL_FORWARDED: .gov.cn + city-level domain + "转发" in title
        THIRD_PARTY_REPUBLISH: non-.gov.cn domain
        PROCUREMENT_PLATFORM: ylqxzb.com or similar platforms

    >>> classify_policy_source("https://ybj.sc.gov.cn/doc/123", "四川").source_type
    'OFFICIAL_DIRECT'

    >>> classify_policy_source("https://www.cd.gov.cn/forward/123", "四川", "转发通知").source_type
    'MUNICIPAL_FORWARDED'

    >>> classify_policy_source("https://www.ylqxzb.com/project/123").source_type
    'PROCUREMENT_PLATFORM'

    >>> classify_policy_source("https://news.sina.com.cn/article/123").source_type
    'THIRD_PARTY_REPUBLISH'
    """
    parsed = urlparse(url)
    hostname = parsed.hostname or ""
    domain_parts = hostname.split(".")

    # Initialize result
    result = SourceClassification(
        source_type=PolicySourceType.UNKNOWN,
        confidence=0.0,
        domain=hostname,
        is_gov_cn=hostname.endswith(".gov.cn"),
        is_provincial=False,
    )

    # Rule 1: Procurement platform detection
    PLATFORM_DOMAINS = {
        "ylqxzb.com", "www.ylqxzb.com",
        "ggzy.gov.cn", "www.ggzy.gov.cn",  # 公共资源交易平台
    }
    if hostname in PLATFORM_DOMAINS:
        result.source_type = PolicySourceType.PROCUREMENT_PLATFORM
        result.confidence = 0.95
        result.reasons.append("Known procurement platform domain")
        return result

    # Rule 2: Non-.gov.cn = third party
    if not result.is_gov_cn:
        result.source_type = PolicySourceType.THIRD_PARTY_REPUBLISH
        result.confidence = 0.8
        result.reasons.append("Non-.gov.cn domain")
        return result

    # Rule 3: Provincial medical insurance bureau detection
    # Common patterns: ybj.{province}.gov.cn, {province}.gov.cn/ybj
    PROVINCIAL_PATTERNS = [
        r"ybj\.",  # 医保局子域名
        r"ylbz\.",  # 医疗保障局
        r"hsa\.",   # Healthcare Security Administration
    ]

    is_provincial = False
    for pattern in PROVINCIAL_PATTERNS:
        if re.search(pattern, hostname):
            is_provincial = True
            break

    # Check if province name in domain
    if province_name:
        province_pinyin = {
            "北京": "beijing", "天津": "tianjin", "河北": "hebei",
            "山西": "shanxi", "内蒙古": "neimenggu", "辽宁": "liaoning",
            "吉林": "jilin", "黑龙江": "heilongjiang", "上海": "shanghai",
            "江苏": "jiangsu", "浙江": "zhejiang", "安徽": "anhui",
            "福建": "fujian", "江西": "jiangxi", "山东": "shandong",
            "河南": "henan", "湖北": "hubei", "湖南": "hunan",
            "广东": "guangdong", "广西": "guangxi", "海南": "hainan",
            "重庆": "chongqing", "四川": "sichuan", "贵州": "guizhou",
            "云南": "yunnan", "西藏": "xizang", "陕西": "shaanxi",
            "甘肃": "gansu", "青海": "qinghai", "宁夏": "ningxia",
            "新疆": "xinjiang",
        }.get(province_name, "")

        if province_pinyin and province_pinyin in hostname:
            is_provincial = True
            result.reasons.append(f"Province '{province_name}' in domain")

    result.is_provincial = is_provincial

    # Rule 4: Municipal forwarded detection
    # City-level domains: {city}.gov.cn (not provincial)
    MUNICIPAL_INDICATORS = [
        "转发", "贯彻落实", "落实", "执行",
    ]

    is_municipal = False
    if title:
        for indicator in MUNICIPAL_INDICATORS:
            if indicator in title:
                is_municipal = True
                result.reasons.append(f"Title contains '{indicator}'")
                break

    # Check for city-level domain pattern
    if not is_provincial and len(domain_parts) >= 3:
        # Pattern: city.province.gov.cn or www.city.gov.cn
        city_indicators = ["city", "shi", "市"]
        for part in domain_parts:
            if any(ind in part.lower() for ind in city_indicators):
                is_municipal = True
                result.reasons.append("City-level domain pattern")
                break

    # Final classification
    if is_provincial and not is_municipal:
        result.source_type = PolicySourceType.OFFICIAL_DIRECT
        result.confidence = 0.95
    elif is_municipal or (result.is_gov_cn and not is_provincial):
        result.source_type = PolicySourceType.MUNICIPAL_FORWARDED
        result.confidence = 0.85
    else:
        result.source_type = PolicySourceType.OFFICIAL_DIRECT
        result.confidence = 0.7  # Lower confidence for ambiguous cases

    return result


# ============================================================
# DF-10: Should Use Procurement Platform
# Replaces: E2_collector.md §3 (医疗器械专用渠道)
# ============================================================

def should_use_procurement_platform(
    procurement_type: str,
    category: str,
    keywords: list[str],
) -> dict:
    """
    Determine if procurement platform should be used for URL discovery.

    Medical device procurement policies are often better indexed
    on specialized platforms like ylqxzb.com.

    Args:
        procurement_type: Type of procurement (药品/耗材/试剂/设备).
        category: Product category (e.g., "口腔种植体").
        keywords: Search keywords.

    Returns:
        Dict with 'should_use', 'platform', 'reason'.

    >>> should_use_procurement_platform("医疗器械", "口腔种植体", [])["should_use"]
    True

    >>> should_use_procurement_platform("药品", "阿司匹林", [])["should_use"]
    False

    >>> should_use_procurement_platform("耗材", "人工关节", [])["should_use"]
    True
    """
    # Medical device categories that benefit from platform search
    DEVICE_CATEGORIES = {
        "医疗器械", "耗材", "试剂", "设备",
        "口腔种植体", "人工关节", "心脏支架", "人工晶体",
        "骨科", "牙科", "眼科", "介入",
    }

    # Check procurement type
    is_device = any(
        device_type in procurement_type
        for device_type in ["医疗器械", "耗材", "试剂", "设备"]
    )

    # Check category
    is_device_category = any(
        device_cat in category
        for device_cat in DEVICE_CATEGORIES
    ) if category else False

    should_use = is_device or is_device_category

    return {
        "should_use": should_use,
        "platform": "ylqxzb.com" if should_use else None,
        "reason": "医疗器械集采政策在专业平台收录更完整" if should_use else "非医疗器械集采，使用标准搜索链",
        "search_url": "https://www.ylqxzb.com/ZbProject/index.html" if should_use else None,
    }


# ============================================================
# Self-Test Runner
# ============================================================

def _run_self_test() -> bool:
    """Run all doctests and report results."""
    import doctest
    results = doctest.testmod(verbose=False)
    total = results.attempted
    failed = results.failed
    passed = total - failed

    print(f"\n{'=' * 60}")
    print(f"Decision Functions Self-Test Results: {passed}/{total} passed, {failed}/{total} failed")
    if failed == 0:
        print("🎉 All tests passed!")
    else:
        print("❌ Some tests failed. Run with -v for details:")
        print("   python decision_functions.py --self-test -v")
    print(f"{'=' * 60}")

    return failed == 0


def main():
    """CLI entry point."""
    if "--self-test" in sys.argv:
        verbose = "-v" in sys.argv
        if verbose:
            import doctest
            doctest.testmod(verbose=True)
        success = _run_self_test()
        sys.exit(0 if success else 1)

    elif "--check-deliverables" in sys.argv:
        # Usage: python decision_functions.py --check-deliverables <project_dir> <prov1> <prov2> ...
        args = [a for a in sys.argv[1:] if not a.startswith("--")]
        if len(args) < 2:
            print("Usage: python decision_functions.py --check-deliverables <project_dir> <province1> ...")
            sys.exit(1)
        project_dir = args[0]
        provinces = args[1:]
        result = check_deliverables(project_dir, provinces)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        sys.exit(0 if result["overall_pass"] else 1)

    else:
        print("IEVBP Decision Functions v1.0")
        print("Usage:")
        print("  python decision_functions.py --self-test [-v]")
        print("  python decision_functions.py --check-deliverables <dir> <prov1> ...")
        sys.exit(0)


if __name__ == "__main__":
    main()
