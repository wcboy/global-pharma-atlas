#!/usr/bin/env python3
"""
IEVBP Policy Title Filter — Three-Level Classifier (v1.0)
=========================================================
Framework-level gatekeeper: classifies policy document titles into
ACCEPT / REJECT / REVIEW before any scraping or extraction occurs.

Design Principles:
    - Zero LLM dependency: Pure regex + keyword matching
    - Project-agnostic: All category-specific keywords loaded from project_config.json
    - Auditable: Every classification decision returns full evidence chain

Usage:
    # Standalone test
    python policy_title_filter.py --config ../projects/<project>/project_config.json \
                                  --title "XX省关于做好口腔种植体系统省际联盟集中带量采购和使用工作的通知"

    # Batch mode (reads titles from stdin, one per line)
    cat titles.txt | python policy_title_filter.py --config project_config.json --batch

    # As library
    from policy_title_filter import TitleClassifier
    clf = TitleClassifier("project_config.json")
    result = clf.classify("某省关于做好口腔种植体系统省际联盟集中带量采购...")
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
from typing import Optional


# ============================================================
# Enums & Data Classes
# ============================================================

class Verdict(str, Enum):
    """Three-level classification verdict."""
    ACCEPT = "ACCEPT"
    REJECT = "REJECT"
    REVIEW = "REVIEW"


class PolicyType(str, Enum):
    """Policy type taxonomy. See doc.md Decision 6."""
    VBP_IMPL = "VBP_IMPL"          # 集采落地执行 (target)
    PRICE_REG = "PRICE_REG"        # 价格规范/治理 (noise)
    VBP_CONT = "VBP_CONT"          # 接续采购 (future)
    PUBLIC_LIST = "PUBLIC_LIST"     # 机构名单/公示 (not policy text)
    HYBRID = "HYBRID"              # 混合型
    OFF_TOPIC = "OFF_TOPIC"        # 非目标品种
    UNKNOWN = "UNKNOWN"            # 无法判断


@dataclass
class ClassificationResult:
    """Immutable result of title classification with full evidence chain."""
    verdict: str
    policy_type: str
    matched_positive: list[str] = field(default_factory=list)
    matched_negative: list[str] = field(default_factory=list)
    matched_category: list[str] = field(default_factory=list)
    confidence: float = 0.0
    reason: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


# ============================================================
# Default Keyword Patterns (Framework-Level)
# ============================================================
# These are VBP-generic patterns. Category-specific keywords
# (e.g., "口腔种植体") are loaded from project_config.json.

# Positive indicators: title SHOULD contain these for ACCEPT
DEFAULT_VBP_POSITIVE = [
    "集中带量采购",
    "带量采购",
    "集中采购",
]

# Action phrases that strengthen ACCEPT when co-occurring with VBP_POSITIVE
DEFAULT_VBP_ACTION = [
    "使用工作",
    "落地执行",
    "执行工作",
    "实施方案",
    "实施工作",
    "实施意见",
    "中选结果",
    "落实",
    "执行",
    "挂网结果",
]

# Negative indicators: title containing these (without VBP_POSITIVE) → REJECT
DEFAULT_REJECT_PATTERNS = [
    r"规范.{0,10}(?:价格|服务项目)",           # 价格规范类
    r"治理(?:和规范)?.{0,10}(?:价格|服务)",    # 价格治理类
    r"价格(?:专项)?治理",                       # 价格专项治理
    r"专项治理",                                # 独立专项治理 (e.g., 口腔种植专项治理)
    r"服务项目及价格",                          # 服务项目及价格
    r"机构名单",                                # 公示名单 (非政策正文)
    r"公示(?:.{0,5})名单",                      # 公示XX名单
    r"公告(?:.{0,5})名单",                      # 公告XX名单
]

# Continuation procurement indicators → REJECT-FUTURE
DEFAULT_CONTINUATION_PATTERNS = [
    r"接续(?:采购|集采|工作)",
    r"协议期满.{0,10}接续",
    r"到期(?:续签|接续|延续)",
]

# Off-topic indicators: completely irrelevant category
DEFAULT_OFF_TOPIC_PATTERNS = [
    r"心脏介入",
    r"电生理",
    r"人工关节",                 # different VBP category
    r"脊柱",                     # different VBP category
    r"药品",                     # drug VBP, not device
]


# ============================================================
# TitleClassifier
# ============================================================

class TitleClassifier:
    """
    Three-level policy title classifier.

    Classification Logic (executed in priority order):
        1. OFF_TOPIC check  → if title mentions irrelevant medical category → REJECT
        2. CONTINUATION check → if title matches continuation procurement → REJECT (type=VBP_CONT)
        3. PUBLIC_LIST check → if title is a name list/announcement → REVIEW (type=PUBLIC_LIST)
        4. VBP_POSITIVE check → core VBP keyword matching
        5. REJECT_NEGATIVE check → pricing regulation patterns
        6. HYBRID detection → both positive AND negative present → REVIEW
        7. Default → UNKNOWN → REVIEW

    Args:
        config_path: Path to project_config.json. If None, uses framework defaults only.
    """

    def __init__(self, config_path: Optional[str] = None):
        # Load framework defaults
        self.vbp_positive = list(DEFAULT_VBP_POSITIVE)
        self.vbp_action = list(DEFAULT_VBP_ACTION)
        self.reject_patterns = [re.compile(p) for p in DEFAULT_REJECT_PATTERNS]
        self.continuation_patterns = [re.compile(p) for p in DEFAULT_CONTINUATION_PATTERNS]
        self.off_topic_patterns = [re.compile(p) for p in DEFAULT_OFF_TOPIC_PATTERNS]

        # Category-specific keywords (from project config)
        self.category_keywords: list[str] = []
        self.project_name: str = "unknown"

        # Load project config overrides
        if config_path:
            self._load_config(config_path)

    def _load_config(self, config_path: str) -> None:
        """Load category-specific keywords from project_config.json."""
        path = Path(config_path)
        if not path.exists():
            raise FileNotFoundError(
                f"Project config not found: {path}\n"
                f"Hint: Create project_config.json with 'category_keywords' field."
            )

        with open(path, "r", encoding="utf-8") as f:
            config = json.load(f)

        self.project_name = config.get("project_name", "unknown")

        # Category keywords: e.g., ["口腔种植体", "口腔种植", "种植牙", "牙冠"]
        self.category_keywords = config.get("title_filter", {}).get(
            "category_keywords", config.get("category_keywords", [])
        )

        # Project-level overrides (optional)
        title_filter_cfg = config.get("title_filter", {})
        if "extra_positive" in title_filter_cfg:
            self.vbp_positive.extend(title_filter_cfg["extra_positive"])
        if "extra_action" in title_filter_cfg:
            self.vbp_action.extend(title_filter_cfg["extra_action"])
        if "extra_reject_patterns" in title_filter_cfg:
            self.reject_patterns.extend(
                re.compile(p) for p in title_filter_cfg["extra_reject_patterns"]
            )
        if "extra_off_topic_patterns" in title_filter_cfg:
            self.off_topic_patterns.extend(
                re.compile(p) for p in title_filter_cfg["extra_off_topic_patterns"]
            )

    def classify(self, title: str) -> ClassificationResult:
        """
        Classify a single policy title.

        Args:
            title: Full title string (e.g., "XX省医疗保障局关于做好口腔种植体系统省际联盟集中带量采购...")

        Returns:
            ClassificationResult with verdict, type, evidence, and confidence.

        >>> clf = TitleClassifier()
        >>> clf.classify("安徽省关于做好口腔种植体系统省际联盟集中带量采购和使用工作的通知").verdict
        'ACCEPT'
        >>> clf.classify("福建省关于规范口腔种植医疗服务项目及价格的通知").verdict
        'REJECT'
        >>> clf.classify("关于开展集中带量采购协议期满医用耗材接续工作的通知").verdict
        'REJECT'
        """
        # Normalize: strip whitespace, remove markdown heading markers
        title = re.sub(r'^#+\s*', '', title.strip())

        if not title:
            return ClassificationResult(
                verdict=Verdict.REVIEW.value,
                policy_type=PolicyType.UNKNOWN.value,
                confidence=0.0,
                reason="空标题，无法分类。"
            )

        # Collect evidence
        pos_hits: list[str] = []
        action_hits: list[str] = []
        neg_hits: list[str] = []
        cat_hits: list[str] = []

        # --- Step 1: Off-topic check (highest priority reject) ---
        for pattern in self.off_topic_patterns:
            m = pattern.search(title)
            if m:
                # But first check if any category keyword is present
                # (e.g., "心脏介入" is off-topic for dental, but we should
                #  only reject if the title does NOT contain our category keywords)
                has_category = any(kw in title for kw in self.category_keywords)
                if not has_category:
                    return ClassificationResult(
                        verdict=Verdict.REJECT.value,
                        policy_type=PolicyType.OFF_TOPIC.value,
                        matched_negative=[m.group()],
                        confidence=0.95,
                        reason=f"标题含非目标品种关键词'{m.group()}'，且不含本项目品种关键词。"
                    )

        # --- Step 2: Continuation procurement check ---
        for pattern in self.continuation_patterns:
            m = pattern.search(title)
            if m:
                neg_hits.append(m.group())
                return ClassificationResult(
                    verdict=Verdict.REJECT.value,
                    policy_type=PolicyType.VBP_CONT.value,
                    matched_negative=[m.group()],
                    confidence=0.90,
                    reason=f"标题含接续采购特征'{m.group()}'，属于后续轮次采购而非第一轮集采执行。"
                )

        # --- Step 3: Collect positive evidence ---
        for kw in self.vbp_positive:
            if kw in title:
                pos_hits.append(kw)

        for kw in self.vbp_action:
            if kw in title:
                action_hits.append(kw)

        # --- Step 4: Collect category keywords ---
        for kw in self.category_keywords:
            if kw in title:
                cat_hits.append(kw)

        # --- Step 5: Collect negative evidence ---
        for pattern in self.reject_patterns:
            m = pattern.search(title)
            if m:
                neg_hits.append(m.group())

        # --- Step 6: Public list / announcement check ---
        # Titles that are just name lists, not policy directives
        is_list_announcement = bool(
            re.search(r'(?:公示|公告|公布).{0,5}(?:名单|名录|清单)', title) or
            re.search(r'(?:医疗机构|定点|参与).{0,5}名单', title)
        )

        # --- Step 7: Decision logic ---

        has_positive = len(pos_hits) > 0
        has_action = len(action_hits) > 0
        has_negative = len(neg_hits) > 0
        has_category = len(cat_hits) > 0

        # Case 7a: Pure positive (VBP + action phrase, no negative)
        if has_positive and has_action and not has_negative and not is_list_announcement:
            confidence = 0.95 if has_category else 0.85
            return ClassificationResult(
                verdict=Verdict.ACCEPT.value,
                policy_type=PolicyType.VBP_IMPL.value,
                matched_positive=pos_hits + action_hits,
                matched_category=cat_hits,
                confidence=confidence,
                reason=f"标题含VBP正向词{pos_hits}和行动词{action_hits}，分类为集采落地执行。"
            )

        # Case 7b: Positive VBP keyword + list announcement → REVIEW
        if has_positive and is_list_announcement:
            return ClassificationResult(
                verdict=Verdict.REVIEW.value,
                policy_type=PolicyType.PUBLIC_LIST.value,
                matched_positive=pos_hits,
                matched_negative=neg_hits,
                matched_category=cat_hits,
                confidence=0.60,
                reason="标题含VBP正向词但同时为机构名单/公示类文件，需人工确认是否含政策正文。"
            )

        # Case 7c: HYBRID — both positive and negative
        if has_positive and has_negative:
            return ClassificationResult(
                verdict=Verdict.REVIEW.value,
                policy_type=PolicyType.HYBRID.value,
                matched_positive=pos_hits + action_hits,
                matched_negative=neg_hits,
                matched_category=cat_hits,
                confidence=0.50,
                reason=f"标题同时含正向词{pos_hits}和负向词{neg_hits}，为混合型文件，需人工判断。"
            )

        # Case 7d: Positive VBP keyword only (no action phrase, no negative)
        if has_positive and not has_negative:
            confidence = 0.80 if has_category else 0.65
            return ClassificationResult(
                verdict=Verdict.ACCEPT.value,
                policy_type=PolicyType.VBP_IMPL.value,
                matched_positive=pos_hits + action_hits,
                matched_category=cat_hits,
                confidence=confidence,
                reason=f"标题含VBP正向词{pos_hits}，虽无明确行动词但无负向信号，倾向为集采文件。"
            )

        # Case 7e: Negative + action words but no positive → HYBRID (e.g., 河北 "价格专项治理落地执行")
        if has_negative and not has_positive and has_action:
            return ClassificationResult(
                verdict=Verdict.REVIEW.value,
                policy_type=PolicyType.HYBRID.value,
                matched_positive=action_hits,
                matched_negative=neg_hits,
                matched_category=cat_hits,
                confidence=0.45,
                reason=f"标题含负向词{neg_hits}和行动词{action_hits}但无VBP正向词，为混合型文件，需人工判断。"
            )

        # Case 7f: Only negative, no positive, no action → REJECT (pricing regulation)
        if has_negative and not has_positive:
            return ClassificationResult(
                verdict=Verdict.REJECT.value,
                policy_type=PolicyType.PRICE_REG.value,
                matched_negative=neg_hits,
                matched_category=cat_hits,
                confidence=0.90,
                reason=f"标题含价格规范/治理特征词{neg_hits}，且不含集中带量采购正向词，分类为价格规范文件。"
            )

        # Case 7f: Standalone list announcement without VBP keywords
        if is_list_announcement and not has_positive:
            return ClassificationResult(
                verdict=Verdict.REJECT.value,
                policy_type=PolicyType.PUBLIC_LIST.value,
                matched_negative=["名单/公示类"],
                matched_category=cat_hits,
                confidence=0.70,
                reason="标题为机构名单/公示类文件且不含集中带量采购关键词。"
            )

        # Case 7g: Default — uncertain
        return ClassificationResult(
            verdict=Verdict.REVIEW.value,
            policy_type=PolicyType.UNKNOWN.value,
            matched_positive=pos_hits + action_hits,
            matched_negative=neg_hits,
            matched_category=cat_hits,
            confidence=0.30,
            reason="标题无法通过关键词模式明确分类，需人工审查。"
        )

    def batch_classify(self, titles: list[str]) -> list[ClassificationResult]:
        """Classify a batch of titles."""
        return [self.classify(t) for t in titles]

    def summary_report(self, results: list[ClassificationResult]) -> dict:
        """Generate a summary report from batch classification results."""
        from collections import Counter
        verdict_counts = Counter(r.verdict for r in results)
        type_counts = Counter(r.policy_type for r in results)
        avg_confidence = sum(r.confidence for r in results) / len(results) if results else 0.0

        return {
            "total": len(results),
            "verdict_distribution": dict(verdict_counts),
            "type_distribution": dict(type_counts),
            "avg_confidence": round(avg_confidence, 3),
            "review_items": [
                {"title": "(see batch input)", "reason": r.reason}
                for r in results
                if r.verdict == Verdict.REVIEW.value
            ],
        }


# ============================================================
# CLI Entry Point
# ============================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="IEVBP Policy Title Filter — Three-Level Classifier",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Single title
  python policy_title_filter.py --title "XX省关于做好口腔种植体系统省际联盟集中带量采购和使用工作的通知"

  # With project config (category-specific keywords)
  python policy_title_filter.py --config project_config.json --title "..."

  # Batch mode (one title per line from stdin)
  cat titles.txt | python policy_title_filter.py --config project_config.json --batch

  # Self-test with built-in test suite
  python policy_title_filter.py --self-test
        """,
    )
    parser.add_argument("--config", type=str, help="Path to project_config.json")
    parser.add_argument("--title", type=str, help="Single title to classify")
    parser.add_argument("--batch", action="store_true", help="Read titles from stdin (one per line)")
    parser.add_argument("--self-test", action="store_true", help="Run built-in test suite")
    parser.add_argument("--json", action="store_true", help="Output as JSON (for pipeline integration)")

    args = parser.parse_args()

    if args.self_test:
        _run_self_test()
        return

    clf = TitleClassifier(args.config)

    if args.title:
        result = clf.classify(args.title)
        if args.json:
            print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
        else:
            _print_result(args.title, result)

    elif args.batch:
        titles = [line.strip() for line in sys.stdin if line.strip()]
        results = clf.batch_classify(titles)
        if args.json:
            output = {
                "results": [
                    {"title": t, **r.to_dict()}
                    for t, r in zip(titles, results)
                ],
                "summary": clf.summary_report(results),
            }
            print(json.dumps(output, ensure_ascii=False, indent=2))
        else:
            for title, result in zip(titles, results):
                _print_result(title, result)
            print("\n" + "=" * 60)
            report = clf.summary_report(results)
            print(f"Summary: {report['total']} titles | "
                  f"ACCEPT={report['verdict_distribution'].get('ACCEPT', 0)} | "
                  f"REJECT={report['verdict_distribution'].get('REJECT', 0)} | "
                  f"REVIEW={report['verdict_distribution'].get('REVIEW', 0)}")
    else:
        parser.print_help()


def _print_result(title: str, result: ClassificationResult) -> None:
    """Pretty-print a classification result."""
    verdict_icons = {"ACCEPT": "✅", "REJECT": "❌", "REVIEW": "⚠️"}
    icon = verdict_icons.get(result.verdict, "?")
    print(f"\n{icon} [{result.verdict}] ({result.policy_type}, conf={result.confidence:.2f})")
    print(f"   Title: {title[:80]}{'...' if len(title) > 80 else ''}")
    if result.matched_positive:
        print(f"   +Positive: {result.matched_positive}")
    if result.matched_negative:
        print(f"   -Negative: {result.matched_negative}")
    if result.matched_category:
        print(f"   ~Category: {result.matched_category}")
    print(f"   Reason: {result.reason}")


def _run_self_test() -> None:
    """
    Built-in test suite using real titles from IEVBP dental implant project.
    Tests against known-correct classifications from ERR-021/022 post-mortem.
    """
    # Create classifier with dental implant category keywords (hardcoded for test only)
    clf = TitleClassifier()
    clf.category_keywords = ["口腔种植体", "口腔种植", "种植牙", "牙冠"]

    # Test cases: (title, expected_verdict, expected_type)
    test_cases = [
        # === ACCEPT cases ===
        (
            "安徽省医疗保障局关于做好口腔种植体系统省际联盟集中带量采购和使用工作的通知",
            "ACCEPT", "VBP_IMPL"
        ),
        (
            "广东省医疗保障局关于做好口腔种植体系统省际联盟集中带量采购和使用工作的通知",
            "ACCEPT", "VBP_IMPL"
        ),
        (
            "北京市医疗保障局关于执行口腔种植相关耗材集中带量采购和限价挂网结果的通知",
            "ACCEPT", "VBP_IMPL"
        ),
        (
            "关于做好口腔种植体系统省际联盟集中带量采购中选结果落地执行工作的通知",
            "ACCEPT", "VBP_IMPL"
        ),
        (
            "四川省医疗保障局关于做好口腔种植体系统集中带量采购中选结果落地执行工作的通知",
            "ACCEPT", "VBP_IMPL"
        ),
        (
            "陕西省医疗保障局关于做好省际联盟口腔种植体系统集中带量采购和使用工作的通知",
            "ACCEPT", "VBP_IMPL"
        ),
        (
            "关于落实口腔种植体集中带量采购和牙冠类耗材限价挂网结果有关工作的通知",
            "ACCEPT", "VBP_IMPL"
        ),
        (
            "关于做好口腔种植体系统省际联盟集中带量采购和执行工作的通知",
            "ACCEPT", "VBP_IMPL"
        ),
        (
            "关于做好省际联盟口腔种植体系统集中带量采购中选结果执行和四川单颗种植牙竞价挂网入围结果联动工作的通知",
            "ACCEPT", "VBP_IMPL"
        ),
        (
            "关于转发省医保局《关于执行口腔种植体系统省际联盟集中带量采购中选结果和山东省口腔牙冠竞价挂网结果的通知》的通知",
            "ACCEPT", "VBP_IMPL"
        ),

        # === REJECT cases (pricing regulation) ===
        (
            "福建省医疗保障局关于规范口腔种植医疗服务项目及价格的通知",
            "REJECT", "PRICE_REG"
        ),
        (
            "甘肃省医疗保障局关于治理和规范口腔种植医疗服务价格项目有关事项的通知",
            "REJECT", "PRICE_REG"
        ),
        (
            "重庆市医疗保障局关于开展口腔种植体价格专项治理的通知",
            "REJECT", "PRICE_REG"
        ),
        (
            "上海市医疗保障局关于口腔种植专用耗材价格治理的通知",
            "REJECT", "PRICE_REG"
        ),

        # === REJECT cases (off-topic) ===
        (
            "云南省医疗保障局关于心脏介入电生理类耗材集中带量采购的通知",
            "REJECT", "OFF_TOPIC"
        ),

        # === REJECT cases (continuation procurement) ===
        (
            "关于开展国家组织和省际联盟集中带量采购协议期满医用耗材接续工作的通知",
            "REJECT", "VBP_CONT"
        ),

        # === REVIEW cases (hybrid) ===
        (
            "自治区医保局关于口腔种植体系统集中带量采购结果执行暨口腔种植专项治理工作的通知",
            "REVIEW", "HYBRID"
        ),

        # === REVIEW cases (public list) ===
        (
            "青海省医疗保障局办公室关于青海省参与口腔种植体系统集中带量采购医疗机构名单的公告",
            "REVIEW", "PUBLIC_LIST"
        ),
        (
            "山西省参与口腔种植体集中带量采购医疗机构名单",
            "REVIEW", "PUBLIC_LIST"
        ),

        # === REVIEW cases (mixed — pricing + execution) ===
        (
            "河北省医疗保障局 河北省卫生健康委员会关于做好口腔种植价格专项治理落地执行工作的通知",
            "REVIEW", "HYBRID"
        ),
    ]

    passed = 0
    failed = 0
    total = len(test_cases)

    print("=" * 60)
    print(f"IEVBP Policy Title Filter — Self-Test ({total} cases)")
    print("=" * 60)

    for i, (title, expected_verdict, expected_type) in enumerate(test_cases, 1):
        result = clf.classify(title)
        verdict_ok = result.verdict == expected_verdict
        type_ok = result.policy_type == expected_type

        if verdict_ok and type_ok:
            passed += 1
            status = "PASS"
        else:
            failed += 1
            status = "FAIL"

        if status == "FAIL" or "-v" in sys.argv:
            icon = "✅" if status == "PASS" else "❌"
            print(f"\n{icon} Test {i}/{total}: {status}")
            print(f"   Title: {title[:70]}...")
            print(f"   Expected: {expected_verdict}/{expected_type}")
            print(f"   Got:      {result.verdict}/{result.policy_type}")
            if status == "FAIL":
                print(f"   Reason:   {result.reason}")
                print(f"   +Positive: {result.matched_positive}")
                print(f"   -Negative: {result.matched_negative}")

    print("\n" + "=" * 60)
    print(f"Results: {passed}/{total} passed, {failed}/{total} failed")
    if failed == 0:
        print("🎉 All tests passed!")
    else:
        print(f"⚠️  {failed} test(s) FAILED — review classification logic.")
    print("=" * 60)

    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
