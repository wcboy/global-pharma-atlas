#!/usr/bin/env python3
"""
ETL 自检与自动修复 — 检测 RAW 数据格式变更并尝试自动修正

用法:
  python3 etl/self_check.py --country TW       # 检查单个国家
  python3 etl/self_check.py --all              # 检查所有
  python3 etl/self_check.py --country DE --fix # 检测并修复（编码/分隔符）
  python3 etl/self_check.py --all --json       # JSON格式输出（供外部程序调用）
"""

import os
import sys
import json
import csv
import argparse
from datetime import datetime
from difflib import SequenceMatcher

# 按需导入 chardet（不强制依赖）
try:
    import chardet
    HAS_CHARDET = True
except ImportError:
    HAS_CHARDET = False

BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(BOT_DIR) == "etl":
    BOT_DIR = os.path.dirname(BOT_DIR)

DATA_DIR = os.path.join(BOT_DIR, "data")
RAW_DIR = os.path.join(DATA_DIR, "RAW_DATA")
ITER_LOG = os.path.join(RAW_DIR, "iteration_log.json")

# 每个国家的 RAW 文件结构预期（列名或列数）
EXPECTED_SCHEMAS = {
    "TW": {"file": "RAW_DATA/TW/A21030000I-E41001-001.csv", "cols": 20, "encoding": "utf-8"},
    "KR": {"file": "RAW_DATA/KR/Washed/*.csv", "cols": 3, "encoding": "cp949", "skiprows": 3},
    "CN": {"file": "RAW_DATA/CN/002_CN_*.xlsx", "cols": 23, "type": "xlsx"},
    "UK": {"file": "RAW_DATA/UK/tariff.csv", "cols": 8, "encoding": "utf-8"},
    "IT": {"file": "RAW_DATA/IT/data/Classe_A_*.csv", "cols_min": 10, "encoding": "latin1", "sep": ";"},
    "JP": {"file": "RAW_DATA/JP/Washed/tp*.csv", "cols_min": 15, "encoding": "utf-8-sig"},
    "FR": {"file": "RAW_DATA/FR/www.assurance-maladie.ameli.fr/2021-2025/*.xlsx", "type": "xlsx"},
    "DE": {"file": "RAW_DATA/DE/2025/festbetraege-*.pdf", "type": "pdf"},
    "AU": {"file": "RAW_DATA/AU/*-xml-V3.zip", "type": "zip"},
    "US": {"file": "RAW_DATA/US/_preparation/Merged_ASP_Pricing_Corrected.csv", "encoding": "utf-8"},
    "US_NADAC": {"file": "RAW_DATA/US/-NADAC/nadac-*.csv", "cols": 12, "encoding": "utf-8"},
    "CA_BC": {"file": "RAW_DATA/CA/pddf/*.csv", "cols": 31, "encoding": "utf-8"},
}

# 002 输出预期列数（±1 容忍度）
EXPECTED_OUTPUT = {
    "TW": 26, "KR": 9, "CN": 28, "UK": 14, "IT": 17,
    "JP": 18, "FR": 18, "DE": 17, "AU": 18, "US": 26,
    "CA_BC": 38, "US_NADAC": 21,
}

# 列数允许差异（输出文件列数变动在此范围内视为 warning 而非 error）
COL_TOLERANCE = 2


def load_iteration_log():
    if os.path.exists(ITER_LOG):
        try:
            with open(ITER_LOG, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return []
    return []


def save_iteration_log(log):
    os.makedirs(os.path.dirname(ITER_LOG), exist_ok=True)
    with open(ITER_LOG, 'w', encoding='utf-8') as f:
        json.dump(log, f, indent=2, ensure_ascii=False, default=str)


def log_issue(country, issue_type, severity, details, action=""):
    log = load_iteration_log()
    log.append({
        "timestamp": datetime.now().isoformat(),
        "country": country,
        "type": issue_type,
        "severity": severity,
        "details": details,
        "action_taken": action,
    })
    save_iteration_log(log)


def check_output(country):
    """检查 002_XX.csv 输出是否正常。"""
    csv_path = os.path.join(DATA_DIR, "WASHED_DATA", f"002_{country}.csv")
    issues = []

    if not os.path.exists(csv_path):
        issues.append(("missing_output", "error", f"002_{country}.csv 不存在"))
        return issues

    try:
        with open(csv_path, 'r', encoding='utf-8-sig') as f:
            reader = csv.reader(f)
            header = next(reader)
            row_count = sum(1 for _ in reader)

        expected_cols = EXPECTED_OUTPUT.get(country)
        if expected_cols:
            diff = abs(len(header) - expected_cols)
            if diff > COL_TOLERANCE:
                issues.append(("column_count_mismatch", "warning",
                               f"列数: {len(header)} vs 预期 {expected_cols} (差异 {diff})"))

        if row_count == 0:
            issues.append(("empty_output", "error", f"002_{country}.csv 为空 (0行)"))

    except Exception as e:
        issues.append(("read_error", "error", str(e)))

    return issues


def check_raw_format(country):
    """检查 RAW 文件格式是否符合预期。"""
    import glob
    schema = EXPECTED_SCHEMAS.get(country)
    if not schema:
        return []

    issues = []
    file_pattern = os.path.join(DATA_DIR, str(schema["file"]))
    files = sorted(glob.glob(file_pattern))

    if not files:
        issues.append(("raw_missing", "error", f"RAW 文件不存在: {schema['file']}"))
        return issues

    file_type = schema.get("type", "csv")
    if file_type in ("pdf", "zip", "xlsx"):
        return issues  # 非文本文件不做列检查，但存在即视为正常

    # CSV 格式检查
    test_file = files[0]
    encoding = str(schema.get("encoding", "utf-8"))
    sep = str(schema.get("sep", ","))
    skiprows = int(schema.get("skiprows", 0))

    try:
        with open(test_file, 'r', encoding=encoding) as f:
            for _ in range(skiprows):
                f.readline()
            reader = csv.reader(f, delimiter=sep)
            header = next(reader)

        expected_cols = schema.get("cols") or schema.get("cols_min")
        if expected_cols is not None:
            actual = len(header)
            expected_int = int(expected_cols)
            if schema.get("cols") and actual != expected_int:
                issues.append(("column_mismatch", "warning",
                               f"RAW 列数变化: {actual} vs 预期 {expected_int}"))
            elif schema.get("cols_min") and actual < expected_int:
                issues.append(("column_deficit", "warning",
                               f"RAW 列数不足: {actual} < 最少 {expected_int}"))

    except UnicodeDecodeError:
        issues.append(("encoding_change", "warning",
                       f"编码 {encoding} 读取失败"))
    except Exception as e:
        issues.append(("format_error", "warning", str(e)))

    return issues


def _fix_encoding(country, schema, issues) -> bool:
    """
    尝试用 chardet 自动探测编码并确认可读；
    成功后将建议记录到 iteration_log（不修改代码文件）。
    """
    import glob
    if not HAS_CHARDET:
        print(f"  ℹ️ chardet 未安装，跳过编码自动探测 (pip install chardet)")
        return False

    file_pattern = os.path.join(DATA_DIR, schema["file"])
    files = sorted(glob.glob(file_pattern))
    if not files:
        return False

    test_file = files[0]
    with open(test_file, 'rb') as f:
        raw_bytes = f.read(65536)  # 读取前 64 KB 探测

    detected = chardet.detect(raw_bytes)
    enc = detected.get("encoding") or "utf-8"
    confidence = detected.get("confidence", 0)

    try:
        with open(test_file, 'r', encoding=enc) as f:
            f.read(1024)
        action = f"chardet 探测编码为 '{enc}' (置信度 {confidence:.0%})，建议更新 EXPECTED_SCHEMAS['{country}']['encoding']"
        print(f"  ✅ 建议使用编码: {enc} (置信度 {confidence:.0%})")
        log_issue(country, "encoding_change", "auto_fixed", {
            "old_encoding": schema.get("encoding"),
            "detected_encoding": enc,
            "confidence": confidence,
            "file": test_file,
        }, action)
        return True
    except Exception as e:
        print(f"  ❌ 探测到的编码 ({enc}) 仍无法读取: {e}")
        return False


def _fix_separator(country, schema, issues) -> bool:
    """用 csv.Sniffer 探测分隔符，记录到 iteration_log。"""
    import glob
    file_pattern = os.path.join(DATA_DIR, schema["file"])
    files = sorted(glob.glob(file_pattern))
    if not files:
        return False

    test_file = files[0]
    enc = schema.get("encoding", "utf-8")

    for try_enc in [enc, "utf-8", "latin1"]:
        try:
            with open(test_file, 'r', encoding=try_enc) as f:
                sample = f.read(4096)
            dialect = csv.Sniffer().sniff(sample)
            detected_sep = dialect.delimiter
            if detected_sep != schema.get("sep", ","):
                action = f"csv.Sniffer 探测分隔符为 '{detected_sep}'"
                print(f"  ✅ 探测到分隔符: '{detected_sep}'")
                log_issue(country, "separator_change", "auto_fixed", {
                    "old_sep": schema.get("sep", ","),
                    "detected_sep": detected_sep,
                    "file": test_file,
                }, action)
            return True
        except Exception:
            continue
    return False


def fuzzy_match_columns(old_cols, new_cols, threshold=0.6):
    """模糊匹配新旧列名。"""
    matches = {}
    unmatched = list(new_cols)

    for old in old_cols:
        best_score = 0
        best_match = None
        for new in unmatched:
            score = SequenceMatcher(None, str(old).lower(), str(new).lower()).ratio()
            if score > best_score:
                best_score = score
                best_match = new
        if best_score >= threshold and best_match:
            matches[old] = (best_match, best_score)
            unmatched.remove(best_match)

    return matches, unmatched


def check_country(country: str, fix: bool = False):
    """检查指定国家的数据管道健康状态，返回 (is_healthy: bool, issues: list)。"""
    output_issues = check_output(country)
    raw_issues = check_raw_format(country)
    all_issues = output_issues + raw_issues

    # 自动修复（--fix 模式）
    if fix and all_issues:
        schema = EXPECTED_SCHEMAS.get(country, {})
        for issue_type, severity, detail in all_issues:
            if issue_type == "encoding_change":
                _fix_encoding(country, schema, all_issues)
            elif issue_type in ("format_error", "column_mismatch"):
                _fix_separator(country, schema, all_issues)

    # 记录所有问题到 iteration_log
    for issue_type, severity, detail in all_issues:
        log_issue(country, issue_type, severity, detail)

    errors = [i for i in all_issues if i[1] == "error"]
    return len(errors) == 0, all_issues


def main():
    parser = argparse.ArgumentParser(description="ETL 自检与修复")
    parser.add_argument("--country", help="国家代码 (如 TW, KR)")
    parser.add_argument("--all", action="store_true", help="检查全部")
    parser.add_argument("--fix", action="store_true", help="尝试自动修复（编码/分隔符检测）")
    parser.add_argument("--json", action="store_true", dest="json_output",
                        help="JSON格式输出（供外部程序解析）")
    args = parser.parse_args()

    countries = list(EXPECTED_OUTPUT.keys())
    if args.country:
        countries = [args.country.upper()]
    elif not args.all:
        parser.print_help()
        return

    all_results = {}
    healthy_count = 0

    for c in countries:
        if not args.json_output:
            print(f"\n{'='*50}")
            print(f"🔍 检查: {c}")

        is_healthy, issues = check_country(c, fix=args.fix)
        if is_healthy:
            healthy_count += 1

        if args.json_output:
            all_results[c] = {
                "status": "ok" if is_healthy else "issues",
                "issues": [{"type": t, "severity": s, "detail": d} for t, s, d in issues],
            }
        else:
            if not issues:
                print(f"  ✅ 一切正常")
            else:
                for issue_type, severity, detail in issues:
                    icon = {"error": "❌", "warning": "⚠️", "info": "ℹ️"}.get(severity, "?")
                    print(f"  {icon} [{issue_type}] {detail}")

    if args.json_output:
        output = {
            "timestamp": datetime.now().isoformat(),
            "total": len(countries),
            "healthy": healthy_count,
            "countries": all_results,
        }
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print(f"\n{'='*50}")
        print(f"📊 结果: {healthy_count}/{len(countries)} 个国家健康")


if __name__ == "__main__":
    main()
