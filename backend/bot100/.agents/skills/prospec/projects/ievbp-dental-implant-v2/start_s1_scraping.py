#!/usr/bin/env python3
"""
启动 S1_SCRAPING 阶段 - 政策文件爬取

这个脚本启动 E2 Collector 的省份批次爬取流程。
根据 pipeline.json 配置，E2 Collector 使用真裂变 (True Fission) 并行执行。

使用方式:
    python start_s1_scraping.py [--batch N] [--all] [--dry-run]

参数:
    --batch N     执行指定批次 (1-6)
    --all         顺序执行所有批次
    --dry-run     模拟运行，不实际调用API
    --project-dir 项目目录路径 (默认: 当前目录)
"""

import os
import sys
import json
import argparse
import subprocess
import time
from pathlib import Path

def load_harness(project_dir):
    """加载 harness.json 配置"""
    harness_path = Path(project_dir) / "harness.json"
    if not harness_path.exists():
        print(f"错误: 找不到 harness.json 在 {harness_path}")
        sys.exit(1)

    with open(harness_path, 'r', encoding='utf-8') as f:
        return json.load(f)

def get_e2_config(harness):
    """从 harness 获取 E2 Collector 配置"""
    council = harness.get("council", {})
    members = council.get("members", {})
    e2_config = members.get("E2_collector", {})

    if not e2_config:
        print("错误: 在 harness.json 中找不到 E2_collector 配置")
        sys.exit(1)

    return e2_config.get("fission_config", {})

def run_batch(batch_num, project_dir, dry_run=False):
    """运行指定批次的省份爬取"""
    print(f"\n{'='*60}")
    print(f"启动批次 {batch_num} 爬取")
    print(f"{'='*60}")

    # 构建 province_worker.py 命令
    # 计算相对于项目目录的路径 — resolve via BOT100_HOME (post-merge sandbox root)
    project_root = Path(os.environ.get("BOT100_HOME") or Path(__file__).resolve().parents[5])
    script_path = project_root / ".agents" / "skills" / "prospec" / "experts" / "IEVBP" / "scripts" / "province_worker.py"

    if not script_path.exists():
        print(f"错误: 找不到 province_worker.py 在 {script_path}")
        # 尝试查找文件
        import subprocess
        result = subprocess.run(["find", str(project_root), "-name", "province_worker.py", "-type", "f"],
                              capture_output=True, text=True)
        if result.stdout:
            print(f"找到文件在: {result.stdout.strip()}")
            script_path = Path(result.stdout.strip())
        else:
            sys.exit(1)

    cmd = [
        sys.executable,
        str(script_path),
        "--batch", str(batch_num),
        "--project-dir", str(project_dir)
    ]

    if dry_run:
        cmd.append("--dry-run")
        print(f"模拟运行: {' '.join(cmd)}")
    else:
        print(f"执行命令: {' '.join(cmd)}")

    # 执行命令
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        print(f"批次 {batch_num} 完成:")
        print(f"标准输出:\n{result.stdout}")
        if result.stderr:
            print(f"标准错误:\n{result.stderr}")
        return True
    except subprocess.CalledProcessError as e:
        print(f"批次 {batch_num} 失败 (退出码: {e.returncode}):")
        print(f"标准输出:\n{e.stdout}")
        print(f"标准错误:\n{e.stderr}")
        return False
    except Exception as e:
        print(f"执行批次 {batch_num} 时出错: {e}")
        return False

def main():
    parser = argparse.ArgumentParser(description="启动 S1_SCRAPING 阶段 - 政策文件爬取")
    parser.add_argument("--batch", type=int, help="执行指定批次 (1-6)")
    parser.add_argument("--all", action="store_true", help="顺序执行所有批次")
    parser.add_argument("--dry-run", action="store_true", help="模拟运行，不实际调用API")
    parser.add_argument("--project-dir", default=".", help="项目目录路径")

    args = parser.parse_args()

    if not args.batch and not args.all:
        parser.error("必须指定 --batch N 或 --all")

    # 加载配置
    project_dir = Path(args.project_dir).absolute()
    print(f"项目目录: {project_dir}")

    harness = load_harness(project_dir)
    e2_config = get_e2_config(harness)

    print(f"E2 Collector 配置:")
    print(f"  批次大小: {e2_config.get('batch_size', 6)}")
    print(f"  最大并发爬取: {e2_config.get('max_concurrent_crawl', 5)}")
    print(f"  请求间隔: {e2_config.get('inter_request_delay_sec', 3)}秒")
    print(f"  LLM模式: {e2_config.get('llm_mode', 'serial_within_batch')}")
    print(f"  LLM模型: {e2_config.get('llm_model', 'deepseek-v3.2')}")

    # 检查环境变量
    if not args.dry_run:
        modelarts_key = os.environ.get('MODELARTS_KEY')
        if not modelarts_key:
            print("警告: MODELARTS_KEY 环境变量未设置")
            print("提示: export MODELARTS_KEY='your-api-key'")
        else:
            print(f"MODELARTS_KEY 已设置: {modelarts_key[:10]}...")

    # 执行批次
    if args.all:
        batches = range(1, 7)  # 1-6
        success_count = 0
        for batch_num in batches:
            success = run_batch(batch_num, project_dir, args.dry_run)
            if success:
                success_count += 1
            else:
                print(f"批次 {batch_num} 失败，停止执行")
                break

            # 批次间延迟
            if batch_num < 6 and not args.dry_run:
                delay = 10  # 批次间延迟10秒
                print(f"等待 {delay} 秒后继续下一个批次...")
                time.sleep(delay)

        print(f"\n{'='*60}")
        print(f"批次执行完成: {success_count}/6 成功")
        print(f"{'='*60}")

    elif args.batch:
        if args.batch < 1 or args.batch > 6:
            print(f"错误: 批次号必须在 1-6 范围内，当前: {args.batch}")
            sys.exit(1)

        success = run_batch(args.batch, project_dir, args.dry_run)
        if success:
            print(f"\n✅ 批次 {args.batch} 执行成功")
        else:
            print(f"\n❌ 批次 {args.batch} 执行失败")
            sys.exit(1)

    # 更新进度文件
    if not args.dry_run:
        progress_file = project_dir / "scrape_progress.json"
        progress_data = {
            "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "last_updated": time.strftime("%Y-%m-%d %H:%M:%S"),
            "batches_completed": args.batch if args.batch else (6 if args.all else 0),
            "status": "in_progress" if args.all else f"batch_{args.batch}_completed",
            "config": e2_config
        }

        with open(progress_file, 'w', encoding='utf-8') as f:
            json.dump(progress_data, f, ensure_ascii=False, indent=2)

        print(f"\n进度已保存到: {progress_file}")

        # 更新 harness.json 中的 S1 状态
        harness_path = project_dir / "harness.json"
        with open(harness_path, 'r', encoding='utf-8') as f:
            harness = json.load(f)

        # 找到 S1_SCRAPING 阶段
        for stage in harness.get("stages", []):
            if stage["id"] == "S1_SCRAPING":
                stage["status"] = "in_progress"
                stage["started_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")
                break

        with open(harness_path, 'w', encoding='utf-8') as f:
            json.dump(harness, f, ensure_ascii=False, indent=2)

        print(f"harness.json 已更新: S1_SCRAPING 状态改为 in_progress")

if __name__ == "__main__":
    main()