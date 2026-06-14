#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试脚本 - 验证网络连接和文件列表获取
"""

import sys
import requests
from pathlib import Path

# 添加脚本目录到路径
SCRIPT_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPT_DIR))

from festbetraege_updater import FestbetraegeUpdater

def test_connection():
    """测试网络连接"""
    print("=" * 60)
    print("测试 1: 网络连接")
    print("=" * 60)
    
    updater = FestbetraegeUpdater()
    result = updater.check_vpn_connection()
    
    if result:
        print("✓ 网络连接测试通过")
        return True
    else:
        print("✗ 网络连接测试失败")
        print("提示: 请确保 LetsVPN 已启动并连接")
        return False

def test_scrape():
    """测试网页爬取"""
    print("\n" + "=" * 60)
    print("测试 2: 网页爬取")
    print("=" * 60)
    
    updater = FestbetraegeUpdater()
    files = updater.scrape_latest_files()
    
    if files:
        print(f"✓ 成功获取 {len(files)} 个文件链接")
        print("\n最新的 5 个文件:")
        for i, file_info in enumerate(files[:5], 1):
            print(f"  {i}. {file_info['filename']}")
        return True
    else:
        print("✗ 未能获取文件列表")
        return False

def test_config():
    """测试配置文件"""
    print("\n" + "=" * 60)
    print("测试 3: 配置文件")
    print("=" * 60)
    
    updater = FestbetraegeUpdater()
    
    print(f"✓ 配置文件加载成功")
    print(f"  任务名称: {updater.config.get('task_name', 'N/A')}")
    print(f"  下载目录: {updater.config.get('download_directory', 'N/A')}")
    print(f"  已下载文件数: {len(updater.config.get('downloaded_files', []))}")
    
    print(f"\n✓ PDF 链接数据加载成功")
    total = sum(len(files) for files in updater.pdf_links.values())
    print(f"  总文件数: {total}")
    for year, files in updater.pdf_links.items():
        print(f"  {year} 年: {len(files)} 个文件")
    
    return True

def main():
    """运行所有测试"""
    print("\n" + "=" * 60)
    print("BfArM Festbeträge 自动更新器 - 功能测试")
    print("=" * 60)
    
    tests = [
        ("网络连接", test_connection),
        ("网页爬取", test_scrape),
        ("配置文件", test_config),
    ]
    
    results = []
    for name, test_func in tests:
        try:
            result = test_func()
            results.append((name, result))
        except Exception as e:
            print(f"\n✗ 测试失败: {e}")
            import traceback
            traceback.print_exc()
            results.append((name, False))
    
    # 汇总结果
    print("\n" + "=" * 60)
    print("测试结果汇总")
    print("=" * 60)
    
    for name, result in results:
        status = "✓ 通过" if result else "✗ 失败"
        print(f"{name}: {status}")
    
    passed = sum(1 for _, r in results if r)
    total = len(results)
    
    print(f"\n总计: {passed}/{total} 测试通过")
    
    if passed == total:
        print("\n✓ 所有测试通过！系统可以正常使用。")
        print("\n下一步:")
        print("  1. 运行 download_all_files.bat 下载历史文件")
        print("  2. 运行 install_task_scheduler.bat 安装定时任务")
    else:
        print("\n✗ 部分测试失败，请检查配置和网络连接。")
    
    print("=" * 60)

if __name__ == "__main__":
    main()
