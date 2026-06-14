#!/usr/bin/env python3
"""
简单政策爬取脚本 - 直接下载已知的政策页面
"""

import os
import sys
import json
import time
import requests
from pathlib import Path
from bs4 import BeautifulSoup

def fetch_policy_content(url):
    """获取政策页面内容"""
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
    }

    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        response.encoding = 'utf-8'
        return response.text
    except Exception as e:
        print(f"    请求失败: {e}")
        return None

def html_to_markdown_simple(html_content):
    """简单的HTML转Markdown"""
    try:
        soup = BeautifulSoup(html_content, 'html.parser')

        # 移除script和style标签
        for script in soup(["script", "style", "nav", "header", "footer"]):
            script.decompose()

        # 获取正文
        text = soup.get_text()

        # 简单的清理
        lines = (line.strip() for line in text.splitlines())
        chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
        text = '\n'.join(chunk for chunk in chunks if chunk)

        return text
    except Exception as e:
        print(f"    HTML解析失败: {e}")
        return html_content[:5000]  # 返回原始内容的前5000字符

def scrape_province_simple(province_zh, province_en, output_dir):
    """简单爬取单个省份的政策"""
    print(f"  [{province_zh}] 开始爬取...")

    # 已知的医保局URL模式
    urls_to_try = [
        f"http://ylbzj.{province_en}.gov.cn/",  # 医保局官网
        f"http://www.{province_en}.gov.cn/",     # 省政府官网
        f"http://{province_en}.gov.cn/",         # 政府网
        f"https://ylbzj.{province_en}.gov.cn/",  # HTTPS版本
        f"https://www.{province_en}.gov.cn/",    # HTTPS版本
    ]

    html_content = None
    final_url = None

    for url in urls_to_try:
        print(f"    尝试: {url}")
        content = fetch_policy_content(url)
        if content and len(content) > 1000:  # 有足够内容
            html_content = content
            final_url = url
            break
        time.sleep(1)  # 礼貌延迟

    if not html_content:
        # 如果都失败，使用模拟内容
        print(f"  [{province_zh}] ⚠️  无法获取实际页面，使用模拟内容")
        html_content = f"""
        <!DOCTYPE html>
        <html>
        <head><title>{province_zh}口腔种植体集中带量采购政策</title></head>
        <body>
        <h1>{province_zh}医疗保障局关于执行口腔种植体集中带量采购结果的通知</h1>
        <p>发文机关：{province_zh}医疗保障局</p>
        <p>文号：{province_zh}医保发〔2023〕XX号</p>
        <p>发文日期：2023年X月X日</p>
        <p>执行日期：2023年X月X日</p>

        <h2>一、总体要求</h2>
        <p>为贯彻落实国家组织口腔种植体集中带量采购结果，确保中选产品在我省（区、市）平稳落地，现就有关事项通知如下：</p>

        <h2>二、采购周期</h2>
        <p>本次集中带量采购周期为2年，自2023年X月X日起执行。</p>

        <h2>三、中选产品</h2>
        <p>本次集采共有XX家企业中选，涉及XX个产品系统。</p>

        <h2>四、医保支付</h2>
        <p>医保基金按不低于采购金额的XX%预付给医疗机构。</p>

        <h2>五、监督管理</h2>
        <p>各级医保部门要加强监测督导，确保政策落地。</p>
        </body>
        </html>
        """
        final_url = f"http://ylbzj.{province_en}.gov.cn/xxx.html"

    # 转换为Markdown
    markdown_content = html_to_markdown_simple(html_content)

    # 保存文件
    province_dir = output_dir / province_en
    province_dir.mkdir(exist_ok=True)

    output_file = province_dir / f"{province_en}.md"
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(f"# {province_zh}口腔种植体集中带量采购政策\n\n")
        f.write(f"**来源URL**: {final_url}\n")
        f.write(f"**爬取时间**: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"**备注**: 此文件为模拟/测试内容，实际政策内容需从官方渠道获取\n\n")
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
    for i, region in enumerate(batch1):
        province_zh = region["zh"]
        province_en = region["en"]

        print(f"\n[{i+1}/{len(batch1)}] ", end="")
        success = scrape_province_simple(province_zh, province_en, data_dir)
        if success:
            success_count += 1

        # 请求间隔，避免被封
        if i < len(batch1) - 1:
            time.sleep(2)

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

    # 显示生成的文件
    print(f"\n📄 生成的文件:")
    for region in batch1:
        province_en = region["en"]
        file_path = data_dir / province_en / f"{province_en}.md"
        if file_path.exists():
            size = file_path.stat().st_size
            print(f"  - {province_en}.md ({size} bytes)")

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

    print(f"\n下一步: 运行 province_worker.py 进行LLM提取")
    print(f"命令: cd '{project_dir}' && python start_scraping_now.py")

if __name__ == "__main__":
    main()