#!/usr/bin/env python3
"""
search_completer.py — IEVBP Search-Augmented Field Completion Pipeline (S3.5)
==============================================================================

4-Stage Pipeline:
  Stage 1: Gap Detection — identify missing L1/L2 fields, classify gap type
  Stage 2: Search-Augmented Completion — use Lemon API (Gemini 2.5 Flash Search)
  Stage 3: Dual Validation — cross-check against Golden Master + authority check
  Stage 4: Merge & Output — produce completed dataset + conflict isolation

Usage:
  python3 search_completer.py --dry-run              # Gap report only, no API calls
  python3 search_completer.py --province beijing      # Single province test
  python3 search_completer.py                         # Full run, all provinces

Designed to align with:
  - province_worker.py (architecture reference)
  - e5_midcheck.py (audit integration)
  - cleaning_playbook.md §6 (Search-Augmented Completion v1.0)

References: ERR-011, ERR-012, LRN-013, LRN-014
"""

import json
import os
import sys
import ssl
import urllib.request
import copy
import time
from datetime import datetime
from pathlib import Path

# ─── Path Resolution (LRN-012: pathlib.parents[N] > chained dirname) ───
SCRIPT_DIR = Path(__file__).resolve().parent       # scripts/
EXPERT_DIR = SCRIPT_DIR.parent                      # IEVBP/
PROJECT_ROOT = EXPERT_DIR.parents[4]                # BOT100/
DATA_DIR = PROJECT_ROOT / 'projects' / 'ievbp-dental-implant' / 'data' / 'raw'

# ─── Input Files ───
POLICY_FIELDS_PATH = DATA_DIR / 'policy_fields.json'
GOLDEN_MASTER_PATH = DATA_DIR / 'policy_extract_v2.json'

# ─── Output Files ───
COMPLETED_PATH = DATA_DIR / 'policy_fields_completed.json'
CONFLICTS_PATH = DATA_DIR / 'completion_conflicts.json'
REPORT_PATH = DATA_DIR / 'completion_report.md'

# ─── Lemon API Config (LRN-014) ───
LEMON_API_KEY = os.environ.get('LEMON_API_KEY', '')
LEMON_API_URL = 'https://new.lemonapi.site/v1/chat/completions'
LEMON_MODEL = '[L]gemini-2.5-flash-search'  # default; override with --model

_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE

# ─── L1 + L2 Field Schema (synced with province_worker.py) ───
L1_FIELDS = ['title', 'doc_number', 'issue_date', 'effective_date',
             'issuing_authority', 'policy_type', 'source_url']
L2_FIELDS = ['tripartite_agreement', 'non_selected_listing', 'priority_use',
             'bundled_procurement', 'prepayment', 'settlement', 'surplus_retention',
             'reimbursement', 'supervision', 'procurement_cycle', 'price_control']

# Critical fields that trigger search fallback
# source_url excluded: structurally absent (cleaning_playbook §2.4)
# prepayment/surplus_retention/reimbursement excluded: low-coverage by policy design
SEARCH_PRIORITY_FIELDS = {
    'L1': ['doc_number', 'effective_date', 'source_url'],
    'L2': ['tripartite_agreement', 'non_selected_listing', 'priority_use',
            'bundled_procurement', 'settlement', 'supervision',
            'procurement_cycle', 'price_control'],
}

# Province name mapping for authority cross-check (ERR-009)
PROVINCE_KEYWORDS = {
    '北京': ['北京'], '天津': ['天津'], '河北': ['河北'],
    '山西': ['山西'], '内蒙古': ['内蒙古'], '辽宁': ['辽宁'],
    '吉林': ['吉林'], '黑龙江': ['黑龙江'], '上海': ['上海'],
    '江苏': ['江苏'], '浙江': ['浙江'], '安徽': ['安徽'],
    '福建': ['福建'], '江西': ['江西'], '山东': ['山东'],
    '河南': ['河南'], '湖北': ['湖北'], '湖南': ['湖南'],
    '广东': ['广东'], '广西': ['广西'], '海南': ['海南'],
    '重庆': ['重庆'], '四川': ['四川'], '贵州': ['贵州'],
    '云南': ['云南'], '西藏': ['西藏'], '陕西': ['陕西'],
    '甘肃': ['甘肃'], '青海': ['青海'], '宁夏': ['宁夏'],
    '新疆': ['新疆'], '新疆兵团': ['兵团', '新疆生产建设兵团'],
}

# source_gap threshold (ERR-005, ERR-012)
SOURCE_GAP_THRESHOLD = 2000  # bytes


# ═══════════════════════════════════════════════════════════════
# Stage 1: Gap Detection
# ═══════════════════════════════════════════════════════════════

def load_json(path):
    """Load JSON file, return list of province dicts."""
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def classify_gap(province_entry, field_name, field_layer):
    """
    Classify why a field is empty. Returns one of:
      - 'source_gap': file_size < 2KB, document itself is thin
      - 'extraction_gap': document is large enough but field is empty (potential LLM miss)
      - 'search_candidate': field is in SEARCH_PRIORITY_FIELDS and worth searching
      - 'policy_absent': field is known low-coverage by policy design
      - None: field is not empty (no gap)
    """
    file_size = province_entry.get('file_size_bytes', 0)

    # Get the field value
    if field_layer == 'L1':
        value = province_entry.get('metadata', {}).get(field_name, '')
    else:
        value = province_entry.get('provisions', {}).get(field_name, '')

    # Not a gap
    if value and value.strip():
        return None

    # source_gap: thin document (ERR-012)
    if file_size < SOURCE_GAP_THRESHOLD:
        return 'source_gap'

    # Check if in search priority list
    priority_fields = SEARCH_PRIORITY_FIELDS.get(field_layer, [])
    if field_name in priority_fields:
        return 'search_candidate'

    # Low-coverage policy fields — gap is expected
    policy_absent_fields = ['prepayment', 'surplus_retention', 'reimbursement']
    if field_name in policy_absent_fields:
        return 'policy_absent'

    return 'extraction_gap'


def detect_gaps(data):
    """
    Stage 1: Scan all provinces × all fields, classify each gap.

    Returns:
      gap_report: {province_en: {field_name: gap_type, ...}, ...}
      search_targets: [(province_entry, [field_names])]  -- only search_candidate + source_gap
    """
    gap_report = {}
    search_targets = []

    for entry in data:
        prov_en = entry['province_en']
        prov_zh = entry['province']
        gaps = {}

        # L1 fields
        for field in L1_FIELDS:
            gap_type = classify_gap(entry, field, 'L1')
            if gap_type:
                gaps[field] = gap_type

        # L2 fields
        for field in L2_FIELDS:
            gap_type = classify_gap(entry, field, 'L2')
            if gap_type:
                gaps[field] = gap_type

        if gaps:
            gap_report[prov_en] = {
                'province_zh': prov_zh,
                'file_size': entry.get('file_size_bytes', 0),
                'gaps': gaps,
            }

        # Filter searchable targets
        searchable = [f for f, t in gaps.items()
                      if t in ('search_candidate', 'source_gap')]
        if searchable:
            search_targets.append((entry, searchable))

    return gap_report, search_targets


def print_gap_summary(gap_report):
    """Print human-readable gap detection summary."""
    total_gaps = sum(len(v['gaps']) for v in gap_report.values())
    search_count = sum(
        1 for v in gap_report.values()
        for g in v['gaps'].values()
        if g in ('search_candidate', 'source_gap')
    )

    print(f"\n{'='*60}")
    print(f" Stage 1: Gap Detection Summary")
    print(f"{'='*60}")
    print(f" Provinces with gaps: {len(gap_report)}")
    print(f" Total empty fields:  {total_gaps}")
    print(f" Search candidates:   {search_count}")
    print(f"{'='*60}\n")

    # Per-type summary
    type_counts = {}
    for v in gap_report.values():
        for g_type in v['gaps'].values():
            type_counts[g_type] = type_counts.get(g_type, 0) + 1

    print(" Gap classification:")
    for gtype, count in sorted(type_counts.items(), key=lambda x: -x[1]):
        icon = {'source_gap': '📄', 'search_candidate': '🔍',
                'extraction_gap': '⚠️', 'policy_absent': '📋'}.get(gtype, '?')
        print(f"   {icon} {gtype}: {count}")

    print()

    # Per-province detail
    for prov_en, info in sorted(gap_report.items()):
        searchable = [f for f, t in info['gaps'].items()
                      if t in ('search_candidate', 'source_gap')]
        if searchable:
            print(f"  {info['province_zh']} ({prov_en}) "
                  f"[{info['file_size']}B] → search: {searchable}")


# ═══════════════════════════════════════════════════════════════
# Stage 2: Search-Augmented Completion
# ═══════════════════════════════════════════════════════════════

# Prompt template (uses __PLACEHOLDER__ per LRN-007, ERR-003)
SEARCH_SYSTEM_MSG = """你是中国医疗保障政策领域的研究专家，擅长从互联网搜索结果中提取省级政策文件的结构化信息。
你只从省级医保局或省卫健委官方网站和正式文件提取信息。
如果搜索不到省级正式文件或对应字段，用空字符串 "" 表示，绝不猜测或编造。
输出必须严格为纯 JSON 格式。"""

SEARCH_USER_TEMPLATE = """请搜索 __PROVINCE__ 关于口腔种植体集中带量采购实施细则/落地执行/价格治理的省级正式通知文件，
并从中提取以下字段:

__FIELD_LIST__

## 要求
1. 只从省级医保局或省卫健委官方通知/实施方案中提取
2. 如搜索不到省级正式文件，所有字段返回空字符串
3. 对于每个有值字段，提供原文引用（不超过200字）
4. 标注搜索到的文件来源 URL

## 输出格式

只输出纯JSON:
{"fields": {"field1": "值或空字符串", ...}, "source_url": "搜索到的文件URL或空字符串", "source_title": "搜索到的文件标题或空字符串"}"""


def build_field_description(field_name):
    """Map field name to Chinese description for the search prompt."""
    desc_map = {
        'title': '文件标题',
        'doc_number': '发文字号（如"X医保函〔2023〕XX号"）',
        'issue_date': '发文日期',
        'effective_date': '执行/生效日期',
        'issuing_authority': '发文机关全称',
        'policy_type': '政策类型（正式通知/实施方案/转发通知）',
        'source_url': '原文链接URL',
        'tripartite_agreement': '三方协议签订要求',
        'non_selected_listing': '非中选品种挂网规则',
        'priority_use': '中选产品优先使用规则',
        'bundled_procurement': '组套采购规则',
        'prepayment': '医保预付货款规则',
        'settlement': '货款结算周期/方式',
        'surplus_retention': '结余留用政策',
        'reimbursement': '医保报销规则',
        'supervision': '监督检查措施',
        'procurement_cycle': '采购周期',
        'price_control': '调控价格/全流程调控目标',
    }
    return f"**{field_name}** ({desc_map.get(field_name, field_name)})"


def call_search_api(province_zh, missing_fields):
    """
    Call Lemon API with search-grounded Gemini to find missing policy data.

    Returns:
      dict: {"fields": {field: value}, "source_url": str, "source_title": str}
      or None on failure
    """
    if not LEMON_API_KEY:
        print(f"  ⚠️  LEMON_API_KEY not set, skipping search for {province_zh}")
        return None

    field_list = '\n'.join(
        f"  - {build_field_description(f)}" for f in missing_fields
    )
    user_msg = (SEARCH_USER_TEMPLATE
                .replace('__PROVINCE__', province_zh)
                .replace('__FIELD_LIST__', field_list))

    payload = json.dumps({
        "model": LEMON_MODEL,
        "messages": [
            {"role": "system", "content": SEARCH_SYSTEM_MSG},
            {"role": "user", "content": user_msg},
        ],
        "temperature": 0.1,
        "max_tokens": 2048,
    }).encode('utf-8')

    req = urllib.request.Request(
        LEMON_API_URL,
        data=payload,
        headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {LEMON_API_KEY}',
        }
    )

    # Pro models need longer timeout; retry once on timeout
    api_timeout = 300 if 'pro' in LEMON_MODEL.lower() else 120
    max_retries = 2

    for attempt in range(max_retries):
        try:
            with urllib.request.urlopen(req, timeout=api_timeout, context=_SSL_CTX) as resp:
                result = json.loads(resp.read().decode('utf-8'))

            raw = result['choices'][0]['message']['content'].strip()

            # Strip markdown fences (same pattern as province_worker.py)
            if raw.startswith('```'):
                raw = raw.split('\n', 1)[-1]
            if raw.endswith('```'):
                raw = raw.rsplit('\n', 1)[0]
            if raw.startswith('json'):
                raw = raw[4:].strip()

            return json.loads(raw)

        except Exception as e:
            if attempt < max_retries - 1:
                wait = 5 * (attempt + 1)
                print(f"  ⚠️  Attempt {attempt+1} failed: {e}. Retrying in {wait}s...")
                time.sleep(wait)
                # Rebuild request (urlopen consumes the data)
                req = urllib.request.Request(
                    LEMON_API_URL, data=payload,
                    headers={
                        'Content-Type': 'application/json',
                        'Authorization': f'Bearer {LEMON_API_KEY}',
                    })
            else:
                print(f"  ❌ Search API error for {province_zh}: {e}")
                return None


def run_search_completion(search_targets, delay=3):
    """
    Stage 2: Execute search-augmented completion for all targets.

    Returns:
      search_results: {province_en: {"fields": {...}, "source_url": ...}}
    """
    search_results = {}
    total = len(search_targets)

    print(f"\n{'='*60}")
    print(f" Stage 2: Search-Augmented Completion ({total} provinces)")
    print(f"{'='*60}\n")

    for i, (entry, fields) in enumerate(search_targets, 1):
        prov_en = entry['province_en']
        prov_zh = entry['province']

        print(f"  [{i}/{total}] {prov_zh} ({prov_en}) — "
              f"searching {len(fields)} fields: {fields}")

        result = call_search_api(prov_zh, fields)

        if result and result.get('fields'):
            filled = {k: v for k, v in result['fields'].items()
                      if v and v.strip()}
            print(f"    ✅ Found {len(filled)}/{len(fields)} fields")
            search_results[prov_en] = result
        else:
            print(f"    ⚠️  No results")

        # Rate limiting
        if i < total:
            time.sleep(delay)

    return search_results


# ═══════════════════════════════════════════════════════════════
# Stage 3: Dual Validation
# ═══════════════════════════════════════════════════════════════

def load_golden_master():
    """Load Golden Master (policy_extract_v2.json) indexed by province_en."""
    if not GOLDEN_MASTER_PATH.exists():
        print(f"  ⚠️  Golden Master not found: {GOLDEN_MASTER_PATH}")
        return {}
    data = load_json(GOLDEN_MASTER_PATH)
    return {entry['province_en']: entry for entry in data}


def validate_authority_consistency(province_zh, search_result):
    """
    Check if search result's issuing_authority is consistent with province.
    Returns (is_valid, detail_message).
    Ref: ERR-009, E5-M1
    """
    fields = search_result.get('fields', {})
    authority = fields.get('issuing_authority', '')
    if not authority:
        return True, ""

    keywords = PROVINCE_KEYWORDS.get(province_zh, [])
    if not keywords:
        return True, "province_keywords_missing"

    # Check if authority mentions this province
    has_own = any(kw in authority for kw in keywords)

    # Check if authority mentions a DIFFERENT province
    cross_province = None
    for other_prov, other_kws in PROVINCE_KEYWORDS.items():
        if other_prov == province_zh:
            continue
        if any(kw in authority for kw in other_kws):
            cross_province = other_prov
            break

    if cross_province:
        return False, f"authority '{authority}' mentions {cross_province}, expected {province_zh}"

    if not has_own and province_zh != '天津':
        # Relaxed: some authorities use abbreviations
        return True, f"authority '{authority}' does not explicitly mention {province_zh} (may be abbreviated)"

    return True, ""


def dual_validate(search_results, golden_master, current_data):
    """
    Stage 3: Dual Validation.

    For each search result field:
      1. Compare with Golden Master value → high/low/conflict
      2. Authority consistency check → conflict if cross-province

    Returns:
      validated: {province_en: {field: {"value": str, "confidence": str, "reason": str}}}
      conflicts: [{province_en, field, search_value, golden_value, reason}]
    """
    validated = {}
    conflicts = []

    current_idx = {e['province_en']: e for e in current_data}

    print(f"\n{'='*60}")
    print(f" Stage 3: Dual Validation")
    print(f"{'='*60}\n")

    for prov_en, result in search_results.items():
        prov_entry = current_idx.get(prov_en, {})
        prov_zh = prov_entry.get('province', prov_en)
        golden = golden_master.get(prov_en, {})
        fields_result = result.get('fields', {})

        validated[prov_en] = {}

        # Authority check first (ERR-009)
        auth_valid, auth_msg = validate_authority_consistency(prov_zh, result)
        if not auth_valid:
            print(f"  ❌ {prov_zh}: authority cross-province — {auth_msg}")
            # Mark ALL fields as conflict if authority fails
            for field, value in fields_result.items():
                if value and value.strip():
                    conflicts.append({
                        'province_en': prov_en,
                        'province_zh': prov_zh,
                        'field': field,
                        'search_value': value,
                        'golden_value': '',
                        'reason': f'authority_cross_province: {auth_msg}',
                    })
                    validated[prov_en][field] = {
                        'value': value,
                        'confidence': 'conflict',
                        'reason': f'authority_cross_province: {auth_msg}',
                    }
            continue

        # Per-field validation
        for field, search_value in fields_result.items():
            if not search_value or not search_value.strip():
                continue

            # Get Golden Master value
            if field in L1_FIELDS:
                gm_value = golden.get('metadata', {}).get(field, '')
            elif field in L2_FIELDS:
                gm_value = golden.get('provisions', {}).get(field, '')
            else:
                gm_value = ''

            # Determine confidence
            if gm_value and gm_value.strip():
                # Both have values — check consistency
                # Simple heuristic: if core keywords overlap, treat as match
                gm_chars = set(gm_value.replace(' ', ''))
                search_chars = set(search_value.replace(' ', ''))
                overlap = len(gm_chars & search_chars) / max(len(gm_chars), 1)

                if overlap > 0.3:
                    confidence = 'high'
                    reason = f'golden_master_match (overlap={overlap:.0%})'
                else:
                    confidence = 'conflict'
                    reason = f'golden_master_mismatch (overlap={overlap:.0%})'
                    conflicts.append({
                        'province_en': prov_en,
                        'province_zh': prov_zh,
                        'field': field,
                        'search_value': search_value[:200],
                        'golden_value': gm_value[:200],
                        'reason': reason,
                    })
            else:
                # Golden Master has no value — search-only
                confidence = 'low'
                reason = 'search_grounded_only'

            validated[prov_en][field] = {
                'value': search_value,
                'confidence': confidence,
                'reason': reason,
            }

        # Summary for this province
        conf_dist = {}
        for v in validated[prov_en].values():
            c = v['confidence']
            conf_dist[c] = conf_dist.get(c, 0) + 1
        if conf_dist:
            print(f"  {prov_zh}: {conf_dist}")

    print(f"\n  Total conflicts found: {len(conflicts)}")
    return validated, conflicts


# ═══════════════════════════════════════════════════════════════
# Stage 4: Merge & Output
# ═══════════════════════════════════════════════════════════════

def merge_results(current_data, validated):
    """
    Stage 4: Merge validated search results into current data.

    Rules (cleaning_playbook §6.3):
      - high → merge directly
      - low → merge with source_type annotation
      - conflict → NEVER merge (ERR-011)
    """
    merged = copy.deepcopy(current_data)
    merged_idx = {e['province_en']: e for e in merged}

    stats = {'high_merged': 0, 'low_merged': 0, 'conflict_blocked': 0}

    print(f"\n{'='*60}")
    print(f" Stage 4: Merge & Output")
    print(f"{'='*60}\n")

    for prov_en, field_results in validated.items():
        entry = merged_idx.get(prov_en)
        if not entry:
            continue

        for field, info in field_results.items():
            conf = info['confidence']
            value = info['value']

            if conf == 'conflict':
                stats['conflict_blocked'] += 1
                continue

            # Determine target dict
            if field in L1_FIELDS:
                target = entry.setdefault('metadata', {})
            elif field in L2_FIELDS:
                target = entry.setdefault('provisions', {})
            else:
                continue

            # Only merge if current value is empty
            current_val = target.get(field, '')
            if current_val and current_val.strip():
                continue

            target[field] = value

            if conf == 'high':
                stats['high_merged'] += 1
            elif conf == 'low':
                stats['low_merged'] += 1
                # Add source annotation
                annotations = entry.setdefault('_search_annotations', {})
                annotations[field] = {
                    'source_type': 'search_grounded',
                    'confidence': 'low',
                    'timestamp': datetime.now().isoformat(),
                }

    print(f"  Merged: {stats['high_merged']} high + {stats['low_merged']} low")
    print(f"  Blocked: {stats['conflict_blocked']} conflicts")

    return merged, stats


def write_outputs(merged_data, conflicts, gap_report, stats, validated):
    """Write all output files."""
    # 1. Completed dataset
    with open(COMPLETED_PATH, 'w', encoding='utf-8') as f:
        json.dump(merged_data, f, ensure_ascii=False, indent=2)
    print(f"  ✅ Written: {COMPLETED_PATH}")

    # 2. Conflicts
    with open(CONFLICTS_PATH, 'w', encoding='utf-8') as f:
        json.dump(conflicts, f, ensure_ascii=False, indent=2)
    print(f"  ✅ Written: {CONFLICTS_PATH}")

    # 3. Report
    write_report(gap_report, stats, validated, conflicts)
    print(f"  ✅ Written: {REPORT_PATH}")


def write_report(gap_report, stats, validated, conflicts):
    """Generate completion_report.md."""
    now = datetime.now().strftime('%Y-%m-%d %H:%M')

    lines = [
        f"# Search-Augmented Completion Report",
        f"",
        f"> Generated: {now}",
        f"> Script: `search_completer.py` (S3.5)",
        f"",
        f"## Summary",
        f"",
        f"| Metric | Count |",
        f"|--------|-------|",
        f"| Provinces with gaps | {len(gap_report)} |",
        f"| High-confidence merges | {stats.get('high_merged', 0)} |",
        f"| Low-confidence merges | {stats.get('low_merged', 0)} |",
        f"| Conflicts (blocked) | {stats.get('conflict_blocked', 0)} |",
        f"",
    ]

    # Gap classification breakdown
    lines.extend([
        f"## Gap Classification",
        f"",
        f"| Province | File Size | Gap Type | Fields |",
        f"|----------|-----------|----------|--------|",
    ])
    for prov_en, info in sorted(gap_report.items()):
        for field, gtype in sorted(info['gaps'].items()):
            lines.append(
                f"| {info['province_zh']} ({prov_en}) | {info['file_size']}B "
                f"| {gtype} | {field} |"
            )

    lines.append("")

    # Validation detail
    if validated:
        lines.extend([
            f"## Validation Results",
            f"",
            f"| Province | Field | Confidence | Reason |",
            f"|----------|-------|------------|--------|",
        ])
        for prov_en, field_results in sorted(validated.items()):
            for field, info in sorted(field_results.items()):
                lines.append(
                    f"| {prov_en} | {field} | {info['confidence']} "
                    f"| {info['reason'][:60]} |"
                )
        lines.append("")

    # Conflicts detail
    if conflicts:
        lines.extend([
            f"## ⚠️ Conflicts (Manual Review Required)",
            f"",
        ])
        for c in conflicts:
            lines.extend([
                f"### {c['province_zh']} — {c['field']}",
                f"- **Search value**: {c['search_value'][:200]}",
                f"- **Golden Master**: {c['golden_value'][:200]}",
                f"- **Reason**: {c['reason']}",
                f"",
            ])

    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))


# ═══════════════════════════════════════════════════════════════
# Main Entry
# ═══════════════════════════════════════════════════════════════

def main():
    import argparse
    parser = argparse.ArgumentParser(
        description='IEVBP Search-Augmented Field Completion (S3.5)')
    parser.add_argument('--dry-run', action='store_true',
                        help='Gap detection only, no API calls')
    parser.add_argument('--province', type=str, default=None,
                        help='Run for single province (e.g., beijing)')
    parser.add_argument('--delay', type=int, default=3,
                        help='Seconds between API calls (default: 3)')
    parser.add_argument('--model', type=str, default=None,
                        help='Override search model (e.g., [L]gemini-2.5-pro-search)')
    args = parser.parse_args()

    # Apply model override
    global LEMON_MODEL
    if args.model:
        LEMON_MODEL = args.model

    print(f"\n{'='*60}")
    print(f" IEVBP Search-Augmented Completion Pipeline")
    print(f" {'--dry-run' if args.dry_run else 'LIVE RUN'}")
    print(f"{'='*60}")
    print(f"  Data dir:        {DATA_DIR}")
    print(f"  Policy fields:   {POLICY_FIELDS_PATH}")
    print(f"  Golden Master:   {GOLDEN_MASTER_PATH}")
    print(f"  API key set:     {'✅' if LEMON_API_KEY else '❌ (LEMON_API_KEY env var)'}")
    print(f"  Model:           {LEMON_MODEL}")
    print()

    # Validate inputs
    if not POLICY_FIELDS_PATH.exists():
        print(f"❌ FATAL: policy_fields.json not found: {POLICY_FIELDS_PATH}")
        sys.exit(1)

    # Load data
    current_data = load_json(POLICY_FIELDS_PATH)
    print(f"  Loaded {len(current_data)} provinces from policy_fields.json")

    # Filter to single province if specified
    if args.province:
        current_data = [e for e in current_data
                        if e['province_en'] == args.province]
        if not current_data:
            print(f"❌ Province '{args.province}' not found in policy_fields.json")
            sys.exit(1)
        print(f"  Filtered to: {args.province}")

    # ─── Stage 1: Gap Detection ───
    gap_report, search_targets = detect_gaps(current_data)
    print_gap_summary(gap_report)

    if args.dry_run:
        print(f"\n{'='*60}")
        print(f" DRY RUN complete. {len(search_targets)} provinces need search.")
        print(f" Re-run without --dry-run to execute API calls.")
        print(f"{'='*60}\n")

        # Still write gap report for reference
        write_report(gap_report, {}, {}, [])
        print(f"  ✅ Gap report written: {REPORT_PATH}")
        return

    # ─── Stage 2: Search Completion ───
    if not LEMON_API_KEY:
        print(f"\n❌ LEMON_API_KEY not set. Cannot proceed with search.")
        print(f"   Set: export LEMON_API_KEY='your-key-here'")
        sys.exit(1)

    search_results = run_search_completion(search_targets, delay=args.delay)

    if not search_results:
        print(f"\n  ⚠️  No search results obtained. Exiting.")
        write_report(gap_report, {}, {}, [])
        return

    # ─── Stage 3: Dual Validation ───
    golden_master = load_golden_master()
    validated, conflicts = dual_validate(
        search_results, golden_master, current_data)

    # ─── Stage 4: Merge & Output ───
    # Use completed file as merge base if it exists (preserves prior search results)
    # Fall back to original if no prior completion exists
    if COMPLETED_PATH.exists():
        print(f"\n  📋 Using existing completed file as merge base")
        full_data = load_json(COMPLETED_PATH)
    else:
        full_data = load_json(POLICY_FIELDS_PATH)
    merged_data, stats = merge_results(full_data, validated)

    write_outputs(merged_data, conflicts, gap_report, stats, validated)

    print(f"\n{'='*60}")
    print(f" Pipeline complete!")
    print(f"{'='*60}\n")


if __name__ == '__main__':
    main()
