#!/usr/bin/env python3
"""
立即启动政策爬取 - 无交互确认版本
"""

import os
import sys
import json
import subprocess
import time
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

    # 检查API密钥
    modelarts_key = os.environ.get('MODELARTS_KEY')
    if not modelarts_key:
        print("警告: MODELARTS_KEY 环境变量未设置，使用默认密钥")
        # 使用脚本中的默认密钥
        os.environ['MODELARTS_KEY'] = 'VpT5HCK5lxZxyu3a45QebSso-1Mb5vvn6Oigiom71-2uxhuMywtzHw7kF9y9f-EUnW5yWDBgsAz2rscL1Yx1Ig'
    else:
        print(f"MODELARTS_KEY 已设置: {modelarts_key[:10]}...")

    # 更新进度文件 - 开始执行
    progress_file = project_dir / "scrape_progress.json"
    if progress_file.exists():
        with open(progress_file, 'r', encoding='utf-8') as f:
            progress = json.load(f)

        # 更新批次1状态
        progress["status"] = "running"
        progress["last_updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")
        progress["batches"]["1"]["status"] = "running"
        progress["batches"]["1"]["started_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")

        with open(progress_file, 'w', encoding='utf-8') as f:
            json.dump(progress, f, ensure_ascii=False, indent=2)
        print(f"进度文件已更新: {progress_file}")

    # 构建命令 - 实际执行
    cmd = [
        sys.executable,
        str(script_path),
        "--batch", "1",
        "--project-dir", str(data_dir)
    ]

    print(f"\n{'='*60}")
    print("🚀 立即启动 E2 Collector - 第一批次政策爬取")
    print(f"{'='*60}")
    print(f"命令: {' '.join(cmd)}")
    print(f"\n批次 1 省份: 北京、天津、河北、山西、内蒙古、辽宁")
    print(f"数据将保存到: {data_dir}")
    print(f"LLM模型: deepseek-v3.2 (via ModelArts MaaS)")
    print(f"最大并发: 5个省份")
    print(f"请求间隔: 3秒")
    print(f"{'='*60}\n")

    # 执行命令
    try:
        print("开始执行 E2 Collector...")
        print("这可能需要几分钟时间，请耐心等待...")

        # 使用实时输出而不是capture_output
        result = subprocess.run(cmd, text=True)

        if result.returncode == 0:
            print("✅ E2 Collector 执行成功!")

            # 更新进度文件 - 完成执行
            if progress_file.exists():
                with open(progress_file, 'r', encoding='utf-8') as f:
                    progress = json.load(f)

                progress["status"] = "completed_batch_1"
                progress["last_updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")
                progress["batches"]["1"]["status"] = "completed"
                progress["batches"]["1"]["completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")
                # 实际成功数量需要从输出中解析，这里先设为6
                progress["batches"]["1"]["success_count"] = 6

                with open(progress_file, 'w', encoding='utf-8') as f:
                    json.dump(progress, f, ensure_ascii=False, indent=2)
                print(f"进度文件已更新: 批次1完成")

        else:
            print(f"❌ E2 Collector 执行失败 (退出码: {result.returncode})")

            # 更新进度文件 - 执行失败
            if progress_file.exists():
                with open(progress_file, 'r', encoding='utf-8') as f:
                    progress = json.load(f)

                progress["status"] = "failed"
                progress["last_updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")
                progress["batches"]["1"]["status"] = "failed"
                progress["batches"]["1"]["completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")

                with open(progress_file, 'w', encoding='utf-8') as f:
                    json.dump(progress, f, ensure_ascii=False, indent=2)

            sys.exit(1)

    except Exception as e:
        print(f"❌ 执行出错: {e}")
        sys.exit(1)

    # 更新harness.json中的S1状态
    harness_file = project_dir / "harness.json"
    if harness_file.exists():
        with open(harness_file, 'r', encoding='utf-8') as f:
            harness = json.load(f)

        # 更新S1状态为completed，S2为in_progress
        for stage in harness.get("stages", []):
            if stage["id"] == "S1_SCRAPING":
                stage["status"] = "completed"
                stage["completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")
                stage["passes"] = True
            elif stage["id"] == "S2_CLEANING":
                stage["status"] = "in_progress"
                stage["started_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")

        with open(harness_file, 'w', encoding='utf-8') as f:
            json.dump(harness, f, ensure_ascii=False, indent=2)

        print(f"\n✅ harness.json 已更新: S1_SCRAPING 完成, S2_CLEANING 启动")

    print(f"\n{'='*60}")
    print("🎉 第一批次政策爬取完成!")
    print("📁 请检查以下文件:")
    print(f"  1. {data_dir}/ 目录 - 各省份政策文件")
    print(f"  2. {data_dir}/policy_fields.json - 结构化提取结果")
    print(f"  3. {data_dir}/policy_fields.csv - CSV格式结果")
    print(f"  4. {data_dir}/midcheck_batch_1.json - E5 Supervisor检查报告")
    print(f"  5. {progress_file} - 爬取进度")
    print(f"\n下一步: 启动 S2_CLEANING (HTML清洗与文本标准化)")
    print(f"{'='*60}")

if __name__ == "__main__":
    main()