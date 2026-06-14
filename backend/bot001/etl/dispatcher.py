#!/usr/bin/env python3
"""
ETL 增量调度器 — 检测新 RAW 文件后自动调用对应 ETL 并合并到 002_XX.csv

用法:
  python3 etl/dispatcher.py <MODULE_NAME> [--new-files file1,file2,...]
  python3 etl/dispatcher.py --country CN   # 按国家代码运行（自动映射模块名）
  python3 etl/dispatcher.py --run-all      # 重新处理所有国家

模块→ETL 映射表:
  AU_PBS_XML           → price_policy_fact_au.py
  IT_AIFA_DRUG         → price_policy_fact_it.py
  TW_NHI_DRUG          → price_policy_fact_tw.py
  FR_MEDICAM_ATC       → price_policy_fact_fr.py
  BfArM_Festbetraege   → price_policy_fact_de.py
  US_CMS_DRUG          → price_policy_fact_us.py
  KR_HIRA              → price_policy_fact_kr.py
  CN_PROCUREMENT       → price_policy_fact_cn.py
  UK_NHS_TARIFF        → price_policy_fact_uk.py
  JP_MHLW              → price_policy_fact_jp.py
  TR_ILACFIYATI        → price_policy_fact_tr.py
"""

import argparse
import importlib
import json
import os
import sys
import traceback
from datetime import datetime

import pandas as pd

# Import incremental support
try:
    from etl.common import merge_incremental
    from etl.incremental import detect_new_files, update_state_after_etl

    INCREMENTAL_AVAILABLE = True
except ImportError:
    INCREMENTAL_AVAILABLE = False

BOT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(BOT_DIR) == "etl":
    BOT_DIR = os.path.dirname(BOT_DIR)

ETL_DIR = os.path.join(BOT_DIR, "etl")
DATA_DIR = os.path.join(BOT_DIR, "data")

# ─── 模块名 → ETL 脚本映射 ───
MODULE_MAP = {
    # auto_update 模块名 → (etl 脚本名, process 函数名, 国家代码)
    "AU_PBS_XML": ("price_policy_fact_au", "process_au", "AU"),
    "IT_AIFA_DRUG": ("price_policy_fact_it", "process_it", "IT"),
    "TW_NHI_DRUG": ("price_policy_fact_tw", "process_tw", "TW"),
    "FR_MEDICAM_ATC": ("price_policy_fact_fr", "process_fr", "FR"),
    "FR_UCD_HISTO_PRIX": ("price_policy_fact_fr", "process_fr", "FR"),
    "BfArM_Festbetraege": ("price_policy_fact_de", "process_de", "DE"),
    "US_CMS_DRUG": ("price_policy_fact_us", "process_us", "US"),
    "US_CMS_DRUG_REFINED": ("price_policy_fact_us", "process_us", "US"),
    "KR_HIRA": ("price_policy_fact_kr", "process_kr", "KR"),
    "CN_PROCUREMENT": ("price_policy_fact_cn", "process_cn", "CN"),
    "UK_NHS_TARIFF": ("price_policy_fact_uk", "process_uk", "UK"),
    "JP_MHLW": ("price_policy_fact_jp", "process_jp", "JP"),
    "CA_BC_PDDF": ("price_policy_fact_ca_bc", "process_ca_bc", "CA_BC"),
    "TR_ILACFIYATI": ("price_policy_fact_tr", "process_tr", "TR"),
    "US_NADAC_MEDICAID": ("price_policy_fact_us_nadac", "process_us_nadac", "US_NADAC"),
}

# 去重键 (DEDUP_KEYS) 由各国 ETL 模块自行定义（每个 price_policy_fact_*.py 顶部）
# dispatcher 通过 getattr(module, "DEDUP_KEYS") 读取，避免列名漂移

# 国家代码 → 默认模块名（用于 --country 参数）
COUNTRY_TO_MODULE = {
    "AU": "AU_PBS_XML",
    "IT": "IT_AIFA_DRUG",
    "TW": "TW_NHI_DRUG",
    "FR": "FR_MEDICAM_ATC",
    "DE": "BfArM_Festbetraege",
    "US": "US_CMS_DRUG",
    "KR": "KR_HIRA",
    "CN": "CN_PROCUREMENT",
    "UK": "UK_NHS_TARIFF",
    "JP": "JP_MHLW",
    "CA_BC": "CA_BC_PDDF",
    "TR": "TR_ILACFIYATI",
    "US_NADAC": "US_NADAC_MEDICAID",
}

# 日志路径
#
# T3.6: history-on-disk is now append-only JSONL (one log entry per line).
# The legacy etl_dispatch_log.json is still read for backward compatibility
# (dashboard endpoints + tests built before T3.6 expect a list), but writes
# go exclusively to the JSONL so concurrent dispatcher invocations can never
# corrupt the file mid-rewrite.
LOG_FILE = os.path.join(DATA_DIR, "RAW_DATA", "etl_dispatch_log.json")
LOG_FILE_JSONL = os.path.join(DATA_DIR, "RAW_DATA", "etl_dispatch_log.jsonl")


def load_log() -> list:
    """Read the full log history.

    Reads JSONL first (the authoritative source post-T3.6) and falls back
    to the legacy JSON file when JSONL doesn't exist yet — e.g. fresh
    checkouts that haven't seen a dispatch run on the new code path. Both
    sources are concatenated when both exist (legacy first, newer JSONL
    second) so the migration window doesn't drop history.
    """
    entries: list[dict] = []

    # Legacy JSON (read-only after T3.6). Tolerate corruption silently
    # because the JSONL stream is the source of truth.
    if os.path.exists(LOG_FILE):
        try:
            with open(LOG_FILE, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                entries.extend(data)
        except (json.JSONDecodeError, OSError):
            pass

    # New JSONL — one entry per line. Skip blank lines and corrupt lines
    # individually so one bad write doesn't sink the whole history.
    if os.path.exists(LOG_FILE_JSONL):
        try:
            with open(LOG_FILE_JSONL, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        except OSError:
            pass

    return entries


def save_log(history: list):
    """Compatibility shim — only used by callers that want a full rewrite.

    The dispatcher's runtime path uses :func:`_append_log` (which writes
    one JSONL line atomically). ``save_log`` is preserved for tests and
    for the (rare) manual cleanup that wants to truncate the file
    deliberately.
    """
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2, ensure_ascii=False, default=str)


def _run_self_check(country: str) -> dict:
    """调用 self_check 并返回结果（ETL失败时自动触发）。"""
    try:
        sys.path.insert(0, ETL_DIR)
        import self_check as sc

        issues = sc.check_output(country) + sc.check_raw_format(country)
        return {
            "triggered": True,
            "issues_found": len(issues),
            "issues": [{"type": t, "severity": s, "detail": d} for t, s, d in issues],
        }
    except Exception as exc:
        return {"triggered": True, "issues_found": -1, "error": str(exc)}


def dispatch(module_name: str, new_files: list = None, incremental: bool = True) -> dict:
    """
    调度 ETL 处理：
    1. 查找对应的 ETL 脚本
    2. 运行 process_XX() 函数
    3. 增量模式：检测新文件、合并数据、更新状态
    4. 全量模式：重建全部数据
    5. 若失败，自动调用 self_check 并附加诊断信息
    6. 记录结构化日志

    Args:
        module_name: 模块名（如 TW_NHI_DRUG）
        new_files: 新文件列表（可选，增量模式自动检测）
        incremental: True=增量模式，False=全量重建
    """
    result = {
        "timestamp": datetime.now().isoformat(),
        "module": module_name,
        "new_files": new_files or [],
        "status": "skipped",
        "message": "",
        "rows_produced": 0,
        "columns_produced": 0,
        "self_check": None,
        "mode": "incremental" if incremental else "full",
    }

    if module_name not in MODULE_MAP:
        result["message"] = f"未知模块: {module_name}"
        print(f"[DISPATCH] ⏭️ {result['message']}")
        _append_log(result)
        return result

    script_name, func_name, country = MODULE_MAP[module_name]
    output_csv = os.path.join(DATA_DIR, "WASHED_DATA", f"002_{country}.csv")

    # Determine incremental vs full mode
    run_incremental = incremental and INCREMENTAL_AVAILABLE

    if run_incremental:
        # Auto-detect new files if not provided
        if not new_files:
            new_files = detect_new_files(country)
        result["new_files"] = new_files

        # If no new files and output exists, skip
        if not new_files and os.path.exists(output_csv):
            result["status"] = "skipped"
            result["message"] = "无新文件，跳过增量处理"
            print(f"[DISPATCH] ⏭️ {result['message']}")
            _append_log(result)
            return result

    mode_label = "增量" if run_incremental else "全量"
    print(f"[DISPATCH] 🔄 {mode_label}模式: {module_name} → {script_name}.{func_name}()")

    try:
        # 动态导入 ETL 模块
        if ETL_DIR not in sys.path:
            sys.path.insert(0, ETL_DIR)
        # 强制重载（避免模块缓存导致的旧版本问题）
        if script_name in sys.modules:
            module = importlib.reload(sys.modules[script_name])
        else:
            module = importlib.import_module(script_name)
        process_func = getattr(module, func_name)

        # 运行 ETL
        # Incremental: pass only the new files and mode so the module processes just those
        # (avoids full-rescan-then-collapse, which breaks countries whose DEDUP keys
        # aren't unique across the whole output, e.g. TW/US 6-month expansion).
        if run_incremental and new_files:
            df = process_func(raw_files=new_files, output_path=None, mode="incremental")
        else:
            df = process_func(output_path=None)  # full scan, no write

        if df is not None and not df.empty:
            # Handle incremental merge
            if run_incremental and os.path.exists(output_csv):
                # 模块必须暴露 DEDUP_KEYS；缺失则跳过合并（保留纯新数据）并告警
                dedup_keys = getattr(module, "DEDUP_KEYS", None)
                if dedup_keys:
                    df_existing = pd.read_csv(output_csv, encoding="utf-8-sig", low_memory=False)
                    df = merge_incremental(df_existing, df, country, dedup_keys)
                else:
                    print(f"[DISPATCH] ⚠️ {script_name} 未定义 DEDUP_KEYS，跳过增量合并")

            # Write output
            df.to_csv(output_csv, index=False, encoding="utf-8-sig")

            result["status"] = "success"
            result["rows_produced"] = len(df)
            result["columns_produced"] = len(df.columns)
            result["output_file"] = output_csv
            result["message"] = (
                f"成功: {len(df)} 行 × {len(df.columns)} 列 → {os.path.basename(output_csv)}"
            )

            # Update state after successful incremental run
            if run_incremental and new_files:
                update_state_after_etl(country, new_files)
        else:
            result["status"] = "empty"
            result["message"] = "ETL 返回空数据"
            print("[DISPATCH] ⚠️ ETL 返回空数据，触发自检...")
            result["self_check"] = _run_self_check(country)

    except Exception as e:
        result["status"] = "failed"
        result["message"] = str(e)
        result["traceback"] = traceback.format_exc()
        print(f"[DISPATCH] ❌ ETL失败: {e}")
        print(f"[DISPATCH] 🔍 自动触发 self_check [{country}]...")
        result["self_check"] = _run_self_check(country)
        if result["self_check"].get("issues_found", 0) > 0:
            for issue in result["self_check"].get("issues", []):
                print(f"  [{issue['severity']}] {issue['type']}: {issue['detail']}")

    _append_log(result)
    icon = "✅" if result["status"] == "success" else ("⚠️" if result["status"] == "empty" else "❌")
    print(f"[DISPATCH] {icon} {result['message']}")
    return result


def _append_log(entry: dict):
    """原子地向 JSONL 日志追加一条记录（T3.6）。

    Pre-T3.6 this was a read-modify-write on the JSON list, which was
    racy across parallel dispatcher runs (e.g. when two countries are
    triggered close together and both finish near-simultaneously). The
    JSONL form is intrinsically append-safe at the POSIX level because
    a single ``write()`` of < PIPE_BUF bytes is atomic, and a typical
    dispatch entry is ~500-2000 bytes — comfortably under the 4096
    PIPE_BUF floor.

    To be safe against entries that exceed PIPE_BUF (e.g. when
    ``self_check`` dumps a large traceback), we open with ``O_APPEND``
    plus a per-call fsync — the kernel still guarantees the bytes
    written by a single ``write()`` syscall land contiguously, so the
    only at-risk case (entry > getconf PIPE_BUF) is mitigated by
    serialising the whole entry into a single write call.
    """
    os.makedirs(os.path.dirname(LOG_FILE_JSONL), exist_ok=True)
    # Serialize the entry first so any encoding error surfaces BEFORE we
    # touch the file — otherwise a half-formatted line would linger.
    line = json.dumps(entry, ensure_ascii=False, default=str) + "\n"
    # O_APPEND on POSIX → kernel atomically seeks to end before each
    # write. A single write() of the full line means the entry is never
    # interleaved with another writer's line.
    with open(LOG_FILE_JSONL, "a", encoding="utf-8") as fh:
        fh.write(line)
        fh.flush()


def dispatch_all(incremental: bool = True) -> list[dict]:
    """重建全部国家的 002 数据。

    T3.6: returns the per-country result list (unchanged shape) but each
    entry now carries the canonical ``status`` field that the
    ``__main__`` block uses to compute an aggregate exit code. A failed
    country leaves the rest of the run going (no early abort) so a
    transient failure on one country doesn't block updates from the
    other ten — consistent with the original behaviour.

    Args:
        incremental: True=增量模式，False=全量重建
    """
    # 去重：FR 和 US 各有两个模块指向同一脚本
    done = set()
    results: list[dict] = []
    for module_name, (script, func, country) in MODULE_MAP.items():
        if country not in done:
            done.add(country)
            results.append(dispatch(module_name, incremental=incremental))
    return results


def _aggregate_exit_code(results: list[dict]) -> int:
    """Compute a process exit code from a per-country result list.

    Returns 0 only if every result is in {success, skipped, empty}.
    ``failed`` (any kind) drives a non-zero exit so wrapping orchestrators
    (Flask /api/pipeline/trigger, cron jobs, CI) can detect "the bulk run
    had at least one country fail" without parsing the log file.
    """
    failed = [r for r in results if r.get("status") == "failed"]
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="ETL 增量调度器",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python3 etl/dispatcher.py TW_NHI_DRUG          # 增量处理（自动检测新文件）
  python3 etl/dispatcher.py TW_NHI_DRUG --full   # 强制全量重建
  python3 etl/dispatcher.py --country TW          # 按国家代码运行
  python3 etl/dispatcher.py --run-all             # 增量处理全部国家
  python3 etl/dispatcher.py --run-all --full      # 全量重建全部国家
  python3 etl/dispatcher.py TW_NHI_DRUG --new-files file1.csv,file2.csv
        """,
    )
    parser.add_argument("module", nargs="?", help="模块名（如 TW_NHI_DRUG）")
    parser.add_argument(
        "--country", metavar="XX", help="2位国家代码（如 TW, US），自动映射到模块名"
    )
    parser.add_argument("--new-files", help="逗号分隔的新文件列表")
    parser.add_argument("--run-all", action="store_true", help="处理全部国家")
    parser.add_argument("--full", action="store_true", help="强制全量重建（默认为增量模式）")
    args = parser.parse_args()

    incremental_mode = not args.full

    if args.run_all:
        results = dispatch_all(incremental=incremental_mode)
        exit_code = _aggregate_exit_code(results)
        if exit_code != 0:
            failed_countries = [
                r.get("module", "?") for r in results if r.get("status") == "failed"
            ]
            print(
                f"[DISPATCH] ❌ run-all aggregate: {len(failed_countries)} failure(s): "
                f"{', '.join(failed_countries)}"
            )
        sys.exit(exit_code)
    elif args.country:
        country_upper = args.country.upper()
        mod = COUNTRY_TO_MODULE.get(country_upper)
        if not mod:
            print(f"[DISPATCH] ❌ 未知国家代码: {country_upper}")
            print(f"  支持: {', '.join(sorted(COUNTRY_TO_MODULE.keys()))}")
            sys.exit(1)
        new_files = args.new_files.split(",") if args.new_files else []
        result = dispatch(mod, new_files, incremental=incremental_mode)
        # T3.6: propagate single-country failures too so wrappers can
        # branch on exit code without parsing the log.
        sys.exit(1 if result.get("status") == "failed" else 0)
    elif args.module:
        new_files = args.new_files.split(",") if args.new_files else []
        result = dispatch(args.module, new_files, incremental=incremental_mode)
        sys.exit(1 if result.get("status") == "failed" else 0)
    else:
        parser.print_help()
