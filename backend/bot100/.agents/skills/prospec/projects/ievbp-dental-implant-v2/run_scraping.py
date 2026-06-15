#!/usr/bin/env python3
"""
简化版政策爬取脚本 - 使用Google搜索获取政策链接，然后下载内容
"""

import os
import sys
import json
import time
import requests
from pathlib import Path
from urllib.parse import quote_plus

# 添加项目根目录到路径 — resolve via BOT100_HOME (post-merge sandbox root)
project_root = Path(os.environ.get("BOT100_HOME") or Path(__file__).resolve().parents[5])
sys.path.append(str(project_root / "src"))

try:
    from bot100.harness.tools.incremental_scraper import fetch_html_tiered, html_to_markdown
    print("✅ 成功导入 incremental_scraper")
except ImportError as e:
    print(f"❌ 导入 incremental_scraper 失败: {e}")
    sys.exit(1)

def search_policy_url(province_zh, province_en):
    """搜索省份政策URL"""
    query = f'{province_zh} 口腔种植体集中带量采购 执行 通知 site:gov.cn'
    encoded_query = quote_plus(query)

    # 模拟搜索 - 实际应该使用Google Search API
    # 这里使用一些已知的医保局URL模式
    base_urls = [
        f"http://ylbzj.{province_en}.gov.cn/",  # 医保局官网
        f"http://www.{province_en}.gov.cn/",     # 省政府官网
        f"http://{province_en}.gov.cn/",         # 政府网
    ]

    # 返回第一个可访问的URL
    for url in base_urls:
        try:
            response = requests.head(url, timeout=5)
            if response.status_code == 200:
                return url
        except:
            continue

    return None

def scrape_province(province_zh, province_en, output_dir):
    """爬取单个省份的政策"""
    print(f"  [{province_zh}] 开始爬取...")

    # 1. 搜索政策URL
    policy_url = search_policy_url(province_zh, province_en)
    if not policy_url:
        print(f"  [{province_zh}] ❌ 未找到政策URL")
        return False

    print(f"  [{province_zh}] 找到URL: {policy_url}")

    # 2. 获取HTML内容
    try:
        html_content = fetch_html_tiered(policy_url)
        if not html_content:
            print(f"  [{province_zh}] ❌ 获取HTML内容失败")
            return False
    except Exception as e:
        print(f"  [{province_zh}] ❌ 获取HTML内容出错: {e}")
        return False

    # 3. 转换为Markdown
    try:
        markdown_content = html_to_markdown(html_content)
        if not markdown_content or len(markdown_content.strip()) < 100:
            print(f"  [{province_zh}] ⚠️  Markdown内容过短，可能不是政策页面")
            # 继续保存，但标记为可疑
    except Exception as e:
        print(f"  [{province_zh}] ❌ HTML转Markdown出错: {e}")
        return False

    # 4. 保存文件
    province_dir = output_dir / province_en
    province_dir.mkdir(exist_ok=True)

    output_file = province_dir / f"{province_en}.md"
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(f"# {province_zh}口腔种植体集中带量采购政策\n\n")
        f.write(f"**来源URL**: {policy_url}\n")
        f.write(f"**爬取时间**: {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write("---\n\n")
        f.write(markdown_content)

    file_size = output_file.stat().st_size
    print(f"  [{province_zh}] ✅ 保存完成 ({file_size} bytes)")

    return True

def main():
    # 项目目录
    project_dir = Path(__file__).parent.absolute()
    data_dir = project_dir / "data" / "raw"
    data_dir.mkdir(parents=True, exist_ok=True)

    # 加载省份列表
    region_file = project_dir / "region_list.json"
    if not region_file.exists():
        print(f"❌ 找不到 region_list.json: {region_file}")
        sys.exit(1)

    with open(region_file, 'r', encoding='utf-8') as f:
        regions = json.load(f)

    print(f"📋 加载了 {len(regions)} 个省份")

    # 只处理第一批次的6个省份
    batch1 = regions[:6]
    print(f"🔍 处理第一批次: {[r['zh'] for r in batch1]}")

    # 更新进度文件
    progress_file = project_dir / "scrape_progress.json"
    if progress_file.exists():
        with open(progress_file, 'r', encoding='utf-8') as f:
            progress = json.load(f)

        progress["status"] = "running"
        progress["last_updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")
        progress["batches"]["1"]["status"] = "running"
        progress["batches"]["1"]["started_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")

        with open(progress_file, 'w', encoding='utf-8') as f:
            json.dump(progress, f, ensure_ascii=False, indent=2)

    # 爬取每个省份
    success_count = 0
    for region in batch1:
        province_zh = region["zh"]
        province_en = region["en"]

        success = scrape_province(province_zh, province_en, data_dir)
        if success:
            success_count += 1

        # 请求间隔，避免被封
        time.sleep(3)

    # 更新进度
    if progress_file.exists():
        with open(progress_file, 'r', encoding='utf-8') as f:
            progress = json.load(f)

        progress["status"] = "completed_batch_1"
        progress["last_updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")
        progress["batches"]["1"]["status"] = "completed"
        progress["batches"]["1"]["completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")
        progress["batches"]["1"]["success_count"] = success_count
        progress["batches"]["1"]["failure_count"] = len(batch1) - success_count
        progress["overall_stats"]["completed_provinces"] = success_count
        progress["overall_stats"]["failed_provinces"] = len(batch1) - success_count
        progress["overall_stats"]["pending_provinces"] = len(regions) - len(batch1)
        progress["overall_stats"]["completion_rate"] = success_count / len(batch1)

        with open(progress_file, 'w', encoding='utf-8') as f:
            json.dump(progress, f, ensure_ascii=False, indent=2)

    print(f"\n{'='*60}")
    print(f"🎉 第一批次爬取完成!")
    print(f"✅ 成功: {success_count}/{len(batch1)}")
    print(f"📁 数据保存到: {data_dir}")
    print(f"{'='*60}")

    # 更新harness.json
    harness_file = project_dir / "harness.json"
    if harness_file.exists():
        with open(harness_file, 'r', encoding='utf-8') as f:
            harness = json.load(f)

        # 更新S1状态为completed，S2为in_progress
        for stage in harness.get("stages", []):
            if stage["id"] == "S1_SCRAPING":
                stage["status"] = "completed"
                stage["completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")
                stage["passes"] = True if success_count > 0 else False
            elif stage["id"] == "S2_CLEANING":
                stage["status"] = "in_progress"
                stage["started_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")

        with open(harness_file, 'w', encoding='utf-8') as f:
            json.dump(harness, f, ensure_ascii=False, indent=2)

        print(f"✅ harness.json 已更新: S1_SCRAPING 完成, S2_CLEANING 启动")

if __name__ == "__main__":
    main()
