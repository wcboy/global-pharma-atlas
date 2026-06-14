#!/usr/bin/env python3
"""
ETL 健康检查接口 — 供外部调度Bot调用，返回标准化 JSON 状态报告

用法:
  python3 etl/health_check.py          # 检查所有国家
  python3 etl/health_check.py --quiet  # 只输出JSON不打印详情

退出码:
  0 — healthy (所有国家正常)
  1 — degraded (部分国家有 warning)
  2 — unhealthy (有 error 级别问题)
"""

import os
import sys
import json
import csv
from datetime import datetime

BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(BOT_DIR) == "etl":
    BOT_DIR = os.path.dirname(BOT_DIR)

DATA_DIR = os.path.join(BOT_DIR, "data")
WASHED_DIR = os.path.join(DATA_DIR, "WASHED_DATA")
RAW_DIR = os.path.join(DATA_DIR, "RAW_DATA")

# 配置：各国期望输出文件规格
COUNTRY_SPECS = {
    "AU": {"expected_cols": 18, "min_rows": 1000},
    "CN": {"expected_cols": 28, "min_rows": 100},
    "DE": {"expected_cols": 17, "min_rows": 1000},
    "FR": {"expected_cols": 18, "min_rows": 100},
    "IT": {"expected_cols": 17, "min_rows": 1000},
    "JP": {"expected_cols": 18, "min_rows": 1000},
    "KR": {"expected_cols": 9,  "min_rows": 100},
    "TW": {"expected_cols": 26, "min_rows": 1000},
    "UK": {"expected_cols": 14, "min_rows": 100},
    "US": {"expected_cols": 26, "min_rows": 1000},
}

COL_TOLERANCE = 2


def _check_one(country: str, spec: dict) -> dict:
    """检查单个国家，返回状态字典。"""
    result = {
        "country": country,
        "status": "ok",
        "issues": [],
        "rows": None,
        "cols": None,
        "file_mtime": None,
    }

    csv_path = os.path.join(WASHED_DIR, f"002_{country}.csv")

    if not os.path.exists(csv_path):
        result["status"] = "error"
        result["issues"].append(f"002_{country}.csv 不存在")
        return result

    # 文件修改时间
    mtime = os.path.getmtime(csv_path)
    result["file_mtime"] = datetime.fromtimestamp(mtime).isoformat()

    # 读取行列数
    try:
        with open(csv_path, 'r', encoding='utf-8-sig') as f:
            reader = csv.reader(f)
            header = next(reader, [])
            rows = sum(1 for _ in reader)

        result["cols"] = len(header)
        result["rows"] = rows

        # 列数检查
        exp_cols = spec["expected_cols"]
        if abs(len(header) - exp_cols) > COL_TOLERANCE:
            result["issues"].append(f"列数 {len(header)} vs 预期 {exp_cols}")
            if result["status"] == "ok":
                result["status"] = "warning"

        # 行数检查
        min_rows = spec.get("min_rows", 0)
        if rows == 0:
            result["issues"].append("文件为空 (0行)")
            result["status"] = "error"
        elif rows < min_rows:
            result["issues"].append(f"行数 {rows} 低于期望 {min_rows}")
            if result["status"] == "ok":
                result["status"] = "warning"

        # 前5列规范检查
        expected_first_cols = ["country", "currency", "source", "year", "month"]
        actual_first = [c.lower() for c in header[:5]]
        if actual_first != expected_first_cols:
            result["issues"].append(f"前5列不符合规范: {header[:5]}")
            if result["status"] == "ok":
                result["status"] = "warning"

    except Exception as e:
        result["status"] = "error"
        result["issues"].append(str(e))

    return result


def run_health_check(quiet: bool = False) -> dict:
    """执行全量健康检查，返回标准JSON报告。"""
    ts = datetime.now().isoformat()
    country_results = {}
    has_error = False
    has_warning = False

    for country, spec in sorted(COUNTRY_SPECS.items()):
        cr = _check_one(country, spec)
        country_results[country] = cr
        if cr["status"] == "error":
            has_error = True
        elif cr["status"] == "warning":
            has_warning = True

        if not quiet:
            icon = {"ok": "✅", "warning": "⚠️", "error": "❌"}.get(cr["status"], "?")
            rows_str = f"{cr['rows']} rows × {cr['cols']} cols" if cr["rows"] is not None else "N/A"
            print(f"  {icon} {country}: {rows_str}" + (f" | {'; '.join(cr['issues'])}" if cr["issues"] else ""))

    # 判断整体状态
    if has_error:
        overall = "unhealthy"
        exit_code = 2
    elif has_warning:
        overall = "degraded"
        exit_code = 1
    else:
        overall = "healthy"
        exit_code = 0

    # 读取最新 ETL 调度日志摘要
    last_etl_run = None
    dispatch_log = os.path.join(RAW_DIR, "etl_dispatch_log.json")
    if os.path.exists(dispatch_log):
        try:
            with open(dispatch_log, 'r', encoding='utf-8') as f:
                log = json.load(f)
            if log:
                last = log[-1]
                last_etl_run = {
                    "timestamp": last.get("timestamp"),
                    "module": last.get("module"),
                    "status": last.get("status"),
                }
        except Exception:
            pass

    report = {
        "bot_id": "BOT001",
        "timestamp": ts,
        "status": overall,
        "countries": {
            c: {"status": r["status"], "rows": r["rows"], "cols": r["cols"],
                "file_mtime": r["file_mtime"], "issues": r["issues"]}
            for c, r in country_results.items()
        },
        "summary": {
            "total": len(COUNTRY_SPECS),
            "healthy": sum(1 for r in country_results.values() if r["status"] == "ok"),
            "warnings": sum(1 for r in country_results.values() if r["status"] == "warning"),
            "errors": sum(1 for r in country_results.values() if r["status"] == "error"),
        },
        "last_etl_run": last_etl_run,
    }

    return report, exit_code


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="BOT001 健康检查接口")
    parser.add_argument("--quiet", action="store_true", help="安静模式（只输出JSON）")
    args = parser.parse_args()

    if not args.quiet:
        print(f"\n{'='*50}")
        print(f"🔍 BOT001 Health Check — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"{'='*50}")

    report, exit_code = run_health_check(quiet=args.quiet)

    # 始终输出 JSON（最后一行，便于程序解析 stdout）
    print(json.dumps(report, ensure_ascii=False, indent=2))

    if not args.quiet:
        status_icon = {"healthy": "✅", "degraded": "⚠️", "unhealthy": "❌"}[report["status"]]
        print(f"\n{status_icon} 整体状态: {report['status'].upper()}")
        s = report["summary"]
        print(f"  {s['healthy']}/{s['total']} 正常 | {s['warnings']} 警告 | {s['errors']} 错误")

    sys.exit(exit_code)
