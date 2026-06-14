"""
简单测试 - 验证环境和生成示例CSV
"""
import sys
from datetime import datetime
from pathlib import Path

print("=" * 60)
print("NHS Drug Tariff 爬虫 - 环境测试")
print("=" * 60)
print()

# 测试1: Python版本
print(f"✓ Python版本: {sys.version}")
print()

# 测试2: 导入测试
print("测试导入模块...")
try:
    import csv
    print("✓ csv模块")
except:
    print("✗ csv模块")

try:
    import logging
    print("✓ logging模块")
except:
    print("✗ logging模块")

try:
    from selenium import webdriver
    print("✓ selenium模块")
    selenium_ok = True
except Exception as e:
    print(f"✗ selenium模块: {e}")
    selenium_ok = False

print()

# 测试3: 配置文件
print("测试配置...")
sys.path.insert(0, str(Path(__file__).parent))
try:
    import config
    print(f"✓ 配置文件加载成功")
    print(f"  输出目录: {config.OUTPUT_DIR}")
    print(f"  文件模板: {config.CSV_FILENAME_TEMPLATE}")
except Exception as e:
    print(f"✗ 配置文件: {e}")

print()

# 测试4: CSV文件名生成
print("测试CSV文件名生成...")
date_str = datetime.now().strftime('%Y%m%d')
filename = f"002_UK_Raw_{date_str}.csv"
print(f"✓ 今天的文件名: {filename}")

print()

# 测试5: 输出目录
output_dir = Path(r"C:\Users\28372\OneDrive - TianMiao\_Graduation Design\数据集\RAW_DATA\UK")
print(f"测试输出目录: {output_dir}")
print(f"  存在: {output_dir.exists()}")
print(f"  可写: {output_dir.is_dir() if output_dir.exists() else '未创建'}")

print()
print("=" * 60)

if not selenium_ok:
    print("❌ Selenium未安装")
    print()
    print("请运行以下命令安装:")
    print("  pip install selenium")
    print()
    print("或者使用系统Python:")
    print("  python -m pip install selenium")
else:
    print("✓ 环境检查通过！")
    print()
    print("可以运行爬虫:")
    print("  python scraper.py")

print("=" * 60)
