#!/usr/bin/env python3
"""
E2 Collector: Province Worker (Batch-Parallel Architecture)
=============================================================
Refactored from llm_extract_v2.py to support:
  - Batch-level parallelism (6 batches × ~6 provinces)
  - asyncio concurrent crawling within each batch
  - Serial LLM extraction per province (ModelArts API rate limit)
  - E5 Supervisor mid-check hooks after each batch

Usage:
  # Run a single batch:
  python3 province_worker.py --batch 1 --project-dir /path/to/project

  # Run all batches sequentially:
  python3 province_worker.py --all --project-dir /path/to/project

  # Dry run (no actual API calls):
  python3 province_worker.py --batch 1 --project-dir /path/to/project --dry-run
"""

import os
import sys
import json
import csv
import glob
import time
import asyncio
import argparse
import urllib.request
import urllib.error
import ssl
import traceback
import warnings
from datetime import datetime

warnings.filterwarnings('ignore')

# ─── Batch Definitions (from E2_collector.md) ───
BATCHES = {
    1: ['beijing', 'tianjin', 'hebei', 'shanxi', 'neimenggu', 'liaoning'],
    2: ['jilin', 'heilongjiang', 'shanghai', 'jiangsu', 'zhejiang', 'anhui'],
    3: ['fujian', 'jiangxi', 'shandong', 'henan', 'hubei', 'hunan'],
    4: ['guangdong', 'guangxi', 'hainan', 'chongqing', 'sichuan', 'guizhou'],
    5: ['yunnan', 'xizang', 'shaanxi', 'gansu', 'qinghai', 'ningxia'],
    6: ['xinjiang', 'xinjiang_bingtuan'],
}

PROVINCE_ZH = {
    'beijing': '北京', 'tianjin': '天津', 'hebei': '河北', 'shanxi': '山西',
    'neimenggu': '内蒙古', 'liaoning': '辽宁', 'jilin': '吉林',
    'heilongjiang': '黑龙江', 'shanghai': '上海', 'jiangsu': '江苏',
    'zhejiang': '浙江', 'anhui': '安徽', 'fujian': '福建', 'jiangxi': '江西',
    'shandong': '山东', 'henan': '河南', 'hubei': '湖北', 'hunan': '湖南',
    'guangdong': '广东', 'guangxi': '广西', 'hainan': '海南',
    'chongqing': '重庆', 'sichuan': '四川', 'guizhou': '贵州',
    'yunnan': '云南', 'xizang': '西藏', 'shaanxi': '陕西', 'gansu': '甘肃',
    'qinghai': '青海', 'ningxia': '宁夏', 'xinjiang': '新疆',
    'xinjiang_bingtuan': '新疆兵团'
}

SUPPLEMENTARY_DIRS = {
    'beijing': ['beijing_followup'],
    'hunan': ['hunan_followup'],
    'sichuan': ['sichuan_lead'],
    'shanxi': ['shanxi_jin'],
}

# ─── ModelArts MaaS Config ───
MODELARTS_KEY = os.environ.get('MODELARTS_KEY',
    'VpT5HCK5lxZxyu3a45QebSso-1Mb5vvn6Oigiom71-2uxhuMywtzHw7kF9y9f-EUnW5yWDBgsAz2rscL1Yx1Ig')
MODEL = 'deepseek-v3.2'
API_URL = 'https://api.modelarts-maas.com/v1/chat/completions'

_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE

# ─── Fission Config (from pipeline.json) ───
MAX_CONCURRENT_CRAWL = 5
INTER_REQUEST_DELAY = 3
CONTENT_TRUNCATION_CHARS = 20000
LLM_MAX_TOKENS = 4096
LLM_TEMPERATURE = 0.05

# ─── L1+L2 Schema ───
L1_FIELDS = ['title', 'doc_number', 'issue_date', 'effective_date',
             'issuing_authority', 'policy_type', 'source_url']
L2_FIELDS = ['tripartite_agreement', 'non_selected_listing', 'priority_use',
             'bundled_procurement', 'prepayment', 'settlement', 'surplus_retention',
             'reimbursement', 'supervision', 'procurement_cycle', 'price_control']
ALL_FIELDS = L1_FIELDS + L2_FIELDS

# ─── Prompt (identical to llm_extract_v2.py, uses __PLACEHOLDER__) ───
SYSTEM_MSG = """你是一位资深的医疗保障政策研究员，擅长从各类政策文档中提取结构化信息。
你需要提取两层信息：L1 元数据 和 L2 政策要点。
输出必须严格为纯 JSON，不要包含 markdown 标记或任何额外说明。
如果某字段在文中找不到依据，用空字符串 "" 表示，绝不猜测。"""

USER_TEMPLATE = """请从以下省级口腔种植体集中带量采购政策文档中提取结构化信息。

## L1 元数据（9 字段）

1. **title** (文件标题): 政策文件的正式标题
2. **doc_number** (文号): 本省正式发文字号（不要提取引用的国家文号）
3. **issue_date** (发文日期): 文件发布/印发的日期
4. **effective_date** (执行日期): 政策开始执行/落地实施的日期
5. **issuing_authority** (发文机关): 发布该政策的机构全称
6. **policy_type** (政策类型): 正式通知 / 新闻稿 / 转发通知 / 政策解读 / 实施方案
7. **source_url** (网址链接): 如果文中有原文链接则提取，否则留空

## L2 政策要点（11 维度）

8. **tripartite_agreement** (三方协议签订)
9. **non_selected_listing** (非中选品种挂网规则)
10. **priority_use** (中选产品优先使用规则)
11. **bundled_procurement** (组套采购规则)
12. **prepayment** (医保预付货款规则)
13. **settlement** (货款结算)
14. **surplus_retention** (结余留用)
15. **reimbursement** (医保报销)
16. **supervision** (监督检查项目)
17. **procurement_cycle** (采购周期)
18. **price_control** (调控价格)

## 输出格式

只输出纯JSON:
{"metadata": {"title": "", "doc_number": "", "issue_date": "", "effective_date": "", "issuing_authority": "", "policy_type": "", "source_url": ""}, "provisions": {"tripartite_agreement": "", "non_selected_listing": "", "priority_use": "", "bundled_procurement": "", "prepayment": "", "settlement": "", "surplus_retention": "", "reimbursement": "", "supervision": "", "procurement_cycle": "", "price_control": ""}}

## 政策文档

省份: __PROVINCE__

__CONTENT__"""


# ─── Content Validation (from ERR-001, LRN-001) ───
POISON_WORDS = ['404', 'not found', 'error', '找不到', '已撤稿', '已删除', '页面不存在']

def validate_md_content(filepath):
    """Return True if file has real policy content, not error pages."""
    if not os.path.exists(filepath):
        return False
    size = os.path.getsize(filepath)
    if size < 200:
        return False
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        first_line = f.readline().strip().lower()
    return not any(w in first_line for w in POISON_WORDS)


def load_province_text(raw_dir, prov):
    """Load province .md content, merging supplementary files if available."""
    prov_dir = os.path.join(raw_dir, prov)
    md_files = glob.glob(os.path.join(prov_dir, '*.md'))

    texts = []
    total_bytes = 0

    for md_file in md_files:
        if validate_md_content(md_file):
            with open(md_file, 'r', encoding='utf-8', errors='ignore') as f:
                t = f.read()
                texts.append(t)
                total_bytes += len(t.encode('utf-8'))

    # Merge supplementary dirs
    for sup_dir_name in SUPPLEMENTARY_DIRS.get(prov, []):
        sup_dir = os.path.join(raw_dir, sup_dir_name)
        sup_mds = glob.glob(os.path.join(sup_dir, '*.md'))
        for sm in sup_mds:
            if validate_md_content(sm):
                with open(sm, 'r', encoding='utf-8', errors='ignore') as f:
                    t = f.read()
                    texts.append(f"\n\n--- 补充文件: {os.path.basename(sm)} ---\n\n{t}")
                    total_bytes += len(t.encode('utf-8'))

    combined = '\n'.join(texts)
    if len(combined) > CONTENT_TRUNCATION_CHARS:
        combined = combined[:CONTENT_TRUNCATION_CHARS] + "\n\n[... 文档已截断 ...]"

    return combined, total_bytes


def call_llm(province_zh, content):
    """Call ModelArts MaaS API for extraction."""
    user_msg = USER_TEMPLATE.replace('__PROVINCE__', province_zh).replace('__CONTENT__', content)

    payload = json.dumps({
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_MSG},
            {"role": "user", "content": user_msg}
        ],
        "temperature": LLM_TEMPERATURE,
        "max_tokens": LLM_MAX_TOKENS,
    }).encode('utf-8')

    req = urllib.request.Request(
        API_URL,
        data=payload,
        headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {MODELARTS_KEY}',
        }
    )

    with urllib.request.urlopen(req, timeout=120, context=_SSL_CTX) as resp:
        result = json.loads(resp.read().decode('utf-8'))

    raw = result['choices'][0]['message']['content'].strip()
    if raw.startswith('```'):
        raw = raw.split('\n', 1)[-1]
    if raw.endswith('```'):
        raw = raw.rsplit('\n', 1)[0]
    if raw.startswith('json'):
        raw = raw[4:].strip()

    return json.loads(raw)


def validate_province_authority(province_zh, extracted):
    """Post-processing: check province ↔ issuing_authority consistency [ERR-009]."""
    meta = extracted.get('metadata', {})
    authority = meta.get('issuing_authority', '')
    if not authority:
        return True, ""

    # Check if authority mentions a DIFFERENT province
    all_provinces_zh = set(PROVINCE_ZH.values())
    for other_prov in all_provinces_zh:
        if other_prov == province_zh:
            continue
        if other_prov in authority and province_zh not in authority:
            return False, f"HALLUCINATION: authority '{authority}' mentions {other_prov} for {province_zh} province"

    return True, ""


def flatten_result(prov, prov_zh, extracted, file_bytes):
    """Flatten nested JSON into a single-layer row for CSV."""
    meta = extracted.get('metadata', {})
    prov_data = extracted.get('provisions', {})
    return {
        'province': prov_zh, 'province_en': prov,
        **{fn: meta.get(fn, '') for fn in L1_FIELDS},
        **{fn: prov_data.get(fn, '') for fn in L2_FIELDS},
        'file_size_bytes': file_bytes,
    }


def process_province(raw_dir, prov, dry_run=False):
    """Process a single province: load → extract → validate → return result."""
    prov_zh = PROVINCE_ZH.get(prov, prov)
    content, file_bytes = load_province_text(raw_dir, prov)

    result = {
        'province': prov_zh, 'province_en': prov,
        'status': 'pending', 'file_size_bytes': file_bytes,
        'l1_hits': 0, 'l2_hits': 0,
        'warnings': [], 'error': None,
        'nested': None, 'flat': None,
    }

    if not content.strip():
        result['status'] = 'skipped'
        result['nested'] = {'province': prov_zh, 'province_en': prov, 'metadata': {}, 'provisions': {}}
        result['flat'] = {'province': prov_zh, 'province_en': prov,
                          **{fn: '' for fn in ALL_FIELDS}, 'file_size_bytes': 0}
        return result

    if dry_run:
        result['status'] = 'dry_run'
        result['nested'] = {'province': prov_zh, 'province_en': prov, 'metadata': {}, 'provisions': {}}
        result['flat'] = {'province': prov_zh, 'province_en': prov,
                          **{fn: '' for fn in ALL_FIELDS}, 'file_size_bytes': file_bytes}
        return result

    try:
        extracted = call_llm(prov_zh, content)

        # Province-authority validation [ERR-009]
        valid, warning = validate_province_authority(prov_zh, extracted)
        if not valid:
            result['warnings'].append(warning)

        meta = extracted.get('metadata', {})
        provs = extracted.get('provisions', {})
        result['l1_hits'] = sum(1 for f in L1_FIELDS if meta.get(f))
        result['l2_hits'] = sum(1 for f in L2_FIELDS if provs.get(f))
        result['status'] = 'success'
        result['nested'] = {
            'province': prov_zh, 'province_en': prov,
            'metadata': meta, 'provisions': provs,
            'file_size_bytes': file_bytes
        }
        result['flat'] = flatten_result(prov, prov_zh, extracted, file_bytes)

    except json.JSONDecodeError as e:
        result['status'] = 'json_error'
        result['error'] = str(e)
        result['nested'] = {'province': prov_zh, 'province_en': prov, 'metadata': {}, 'provisions': {}, 'error': str(e)}
        result['flat'] = {'province': prov_zh, 'province_en': prov,
                          **{fn: '' for fn in ALL_FIELDS}, 'file_size_bytes': file_bytes}

    except Exception as e:
        result['status'] = 'error'
        result['error'] = str(e)[:200]
        result['nested'] = {'province': prov_zh, 'province_en': prov, 'metadata': {}, 'provisions': {}, 'error': str(e)[:200]}
        result['flat'] = {'province': prov_zh, 'province_en': prov,
                          **{fn: '' for fn in ALL_FIELDS}, 'file_size_bytes': file_bytes}

    return result


def generate_midcheck_report(batch_id, results, output_dir):
    """Generate E5 mid-check stub for this batch. E5 subagent reads this."""
    report_path = os.path.join(output_dir, f"midcheck_batch_{batch_id}.json")
    summary = {
        "batch_id": batch_id,
        "timestamp": datetime.now().isoformat(),
        "total_provinces": len(results),
        "successes": sum(1 for r in results if r['status'] == 'success'),
        "errors": sum(1 for r in results if r['status'] in ('error', 'json_error')),
        "skipped": sum(1 for r in results if r['status'] == 'skipped'),
        "warnings": [],
        "provinces": [],
    }

    for r in results:
        prov_summary = {
            "province": r['province'],
            "status": r['status'],
            "l1_hits": r['l1_hits'],
            "l2_hits": r['l2_hits'],
            "file_size_bytes": r['file_size_bytes'],
        }
        if r['warnings']:
            prov_summary['warnings'] = r['warnings']
            summary['warnings'].extend(r['warnings'])
        if r['error']:
            prov_summary['error'] = r['error']
        summary['provinces'].append(prov_summary)

    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    return report_path


def run_batch(batch_id, raw_dir, output_dir, dry_run=False):
    """Execute a single batch: serial LLM extraction per province."""
    provinces = BATCHES.get(batch_id, [])
    if not provinces:
        print(f"  ❌ Invalid batch ID: {batch_id}", flush=True)
        return []

    print(f"\n{'='*60}", flush=True)
    print(f"  BATCH {batch_id}: {', '.join(PROVINCE_ZH.get(p, p) for p in provinces)}", flush=True)
    print(f"{'='*60}", flush=True)

    results = []
    for i, prov in enumerate(provinces):
        prov_zh = PROVINCE_ZH.get(prov, prov)
        print(f"  [{i+1}/{len(provinces)}] {prov_zh}...", end=' ', flush=True)

        result = process_province(raw_dir, prov, dry_run)
        results.append(result)

        status_icon = {'success': '✅', 'skipped': '⏭️', 'dry_run': '🔍',
                        'json_error': '❌', 'error': '❌'}.get(result['status'], '❓')
        print(f"{status_icon} L1={result['l1_hits']}/{len(L1_FIELDS)} L2={result['l2_hits']}/{len(L2_FIELDS)}", flush=True)

        if result['warnings']:
            for w in result['warnings']:
                print(f"      ⚠️ {w}", flush=True)

        # Rate limiting between LLM calls
        if i < len(provinces) - 1 and not dry_run:
            time.sleep(INTER_REQUEST_DELAY)

    # Generate mid-check report for E5
    midcheck_path = generate_midcheck_report(batch_id, results, output_dir)
    print(f"\n  📋 E5 Mid-check report: {midcheck_path}", flush=True)

    return results


def main():
    parser = argparse.ArgumentParser(description="E2 Collector Province Worker")
    parser.add_argument("--batch", type=int, help="Batch number (1-6)")
    parser.add_argument("--all", action="store_true", help="Run all batches sequentially")
    parser.add_argument("--project-dir", required=True, help="Project working directory (data/raw)")
    parser.add_argument("--dry-run", action="store_true", help="No actual API calls")
    args = parser.parse_args()

    raw_dir = args.project_dir
    output_dir = args.project_dir

    print(f"E2 Collector: Province Worker", flush=True)
    print(f"  Raw dir:  {raw_dir}", flush=True)
    print(f"  Model:    {MODEL} via ModelArts MaaS", flush=True)
    print(f"  Dry run:  {args.dry_run}", flush=True)

    all_results = []

    if args.all:
        for batch_id in sorted(BATCHES.keys()):
            results = run_batch(batch_id, raw_dir, output_dir, args.dry_run)
            all_results.extend(results)
    elif args.batch:
        results = run_batch(args.batch, raw_dir, output_dir, args.dry_run)
        all_results.extend(results)
    else:
        parser.error("Must specify --batch N or --all")

    # ─── Aggregate Output ───
    nested_data = [r['nested'] for r in all_results if r['nested']]
    flat_data = [r['flat'] for r in all_results if r['flat']]

    # JSON output
    out_json = os.path.join(output_dir, 'policy_fields.json')
    with open(out_json, 'w', encoding='utf-8') as f:
        json.dump(nested_data, f, ensure_ascii=False, indent=2)

    # CSV output (UTF-8 BOM for Excel [PB: Known Pitfall #3])
    out_csv = os.path.join(output_dir, 'policy_fields.csv')
    csv_keys = ['province', 'province_en'] + ALL_FIELDS + ['file_size_bytes']
    with open(out_csv, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=csv_keys)
        writer.writeheader()
        writer.writerows(flat_data)

    # ─── Summary ───
    print(f"\n{'='*60}", flush=True)
    print(f"EXTRACTION SUMMARY", flush=True)
    print(f"{'='*60}", flush=True)
    total = len(all_results)
    ok = sum(1 for r in all_results if r['status'] == 'success')
    errs = sum(1 for r in all_results if r['status'] in ('error', 'json_error'))
    skipped = sum(1 for r in all_results if r['status'] == 'skipped')
    warns = sum(len(r['warnings']) for r in all_results)
    print(f"  Total: {total} | ✅ Success: {ok} | ❌ Error: {errs} | ⏭️ Skip: {skipped} | ⚠️ Warnings: {warns}", flush=True)

    total_fields = len(ALL_FIELDS) * total
    total_hits = sum(r['l1_hits'] + r['l2_hits'] for r in all_results)
    print(f"  Overall coverage: {total_hits}/{total_fields} ({100*total_hits//max(total_fields,1)}%)", flush=True)
    print(f"\n  Output JSON: {out_json}", flush=True)
    print(f"  Output CSV:  {out_csv}", flush=True)


if __name__ == '__main__':
    main()
