#!/usr/bin/env python3
"""
简化版启动脚本 - 直接调用 province_worker.py
"""

import os
import sys
import subprocess
import json
from pathlib import Path

def main():
    # 项目目录
    project_dir = Path(__file__).parent.absolute()
    print(f"项目目录: {project_dir}")

    # province_worker.py 路径 — resolve via BOT100_HOME (post-merge sandbox root)
    _bot_root = Path(os.environ.get("BOT100_HOME") or Path(__file__).resolve().parents[5])
    script_path = _bot_root / ".agents/skills/prospec/experts/IEVBP/scripts/province_worker.py"

    if not script_path.exists():
        print(f"错误: 找不到 province_worker.py 在 {script_path}")
        sys.exit(1)

    print(f"使用脚本: {script_path}")

    # 检查 data/raw 目录
    data_dir = project_dir / "data" / "raw"
    data_dir.mkdir(parents=True, exist_ok=True)
    print(f"数据目录: {data_dir}")

    # 更新进度文件
    progress_file = project_dir / "scrape_progress.json"
    if progress_file.exists():
        with open(progress_file, 'r', encoding='utf-8') as f:
            progress = json.load(f)
        progress["status"] = "running"
        progress["last_updated"] = "2026-04-08T10:05:00Z"
        with open(progress_file, 'w', encoding='utf-8') as f:
            json.dump(progress, f, ensure_ascii=False, indent=2)
        print(f"进度文件已更新: {progress_file}")

    # 构建命令
    cmd = [
        sys.executable,
        str(script_path),
        "--batch", "1",
        "--project-dir", str(data_dir),
        "--dry-run"  # 先使用dry-run测试
    ]

    print(f"\n{'='*60}")
    print("启动 E2 Collector - 第一批次政策爬取")
    print(f"{'='*60}")
    print(f"命令: {' '.join(cmd)}")
    print(f"\n批次 1 省份: 北京、天津、河北、山西、内蒙古、辽宁")
    print(f"数据将保存到: {data_dir}")
    print(f"{'='*60}\n")

    # 执行命令
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        print("✅ 命令执行成功!")
        print(f"\n标准输出:\n{result.stdout}")

        if result.stderr:
            print(f"\n标准错误:\n{result.stderr}")

    except subprocess.CalledProcessError as e:
        print(f"❌ 命令执行失败 (退出码: {e.returncode}):")
        print(f"\n标准输出:\n{e.stdout}")
        print(f"\n标准错误:\n{e.stderr}")
        sys.exit(1)
    except Exception as e:
        print(f"❌ 执行出错: {e}")
        sys.exit(1)

    # 更新harness.json中的S1状态
    harness_file = project_dir / "harness.json"
    if harness_file.exists():
        with open(harness_file, 'r', encoding='utf-8') as f:
            harness = json.load(f)

        # 更新S1状态
        for stage in harness.get("stages", []):
            if stage["id"] == "S1_SCRAPING":
                stage["status"] = "in_progress"
                stage["started_at"] = "2026-04-08T10:05:00Z"
                break

        with open(harness_file, 'w', encoding='utf-8') as f:
            json.dump(harness, f, ensure_ascii=False, indent=2)

        print(f"\n✅ harness.json 已更新: S1_SCRAPING 状态改为 in_progress")

    print(f"\n{'='*60}")
    print("E2 Collector 启动完成!")
    print("下一步: 检查 data/raw/ 目录中的爬取结果")
    print(f"{'='*60}")

if __name__ == "__main__":
    main()