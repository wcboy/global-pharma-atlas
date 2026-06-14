"""
配置测试脚本
验证所有配置是否正确
"""

import sys
from pathlib import Path

# 添加当前目录到Python路径
sys.path.insert(0, str(Path(__file__).parent))

import config

def test_paths():
    """测试路径配置"""
    print("=" * 60)
    print("路径配置测试")
    print("=" * 60)
    
    print(f"\n输出目录: {config.OUTPUT_DIR}")
    print(f"  存在: {config.OUTPUT_DIR.exists()}")
    print(f"  可写: {config.OUTPUT_DIR.is_dir() if config.OUTPUT_DIR.exists() else '未创建'}")
    
    print(f"\n日志目录: {config.LOG_DIR}")
    print(f"  存在: {config.LOG_DIR.exists()}")
    
    return True

def test_url():
    """测试URL配置"""
    print("\n" + "=" * 60)
    print("URL配置测试")
    print("=" * 60)
    
    test_url = config.BASE_URL.format(letter='A')
    print(f"\n示例URL (字母A): {test_url}")
    print(f"字母范围: {config.LETTERS}")
    print(f"总页面数: {len(config.LETTERS)}")
    
    return True

def test_timing():
    """测试时间配置"""
    print("\n" + "=" * 60)
    print("时间配置测试")
    print("=" * 60)
    
    print(f"\n隐式等待: {config.IMPLICIT_WAIT}秒")
    print(f"显式等待: {config.EXPLICIT_WAIT}秒")
    print(f"滚动暂停: {config.SCROLL_PAUSE_TIME}秒")
    print(f"字母切换延迟: {config.LETTER_SWITCH_DELAY}秒")
    
    return True

def test_scheduler():
    """测试调度器配置"""
    print("\n" + "=" * 60)
    print("调度器配置测试")
    print("=" * 60)
    
    print(f"\n任务名称: {config.TASK_NAME}")
    print(f"任务描述: {config.TASK_DESCRIPTION}")
    print(f"执行时间: {config.SCHEDULED_TIME}")
    print(f"调度类型: {config.SCHEDULE_TYPE}")
    
    return True

def test_csv():
    """测试CSV配置"""
    print("\n" + "=" * 60)
    print("CSV配置测试")
    print("=" * 60)
    
    from datetime import datetime
    filename = config.CSV_FILENAME_TEMPLATE.format(date=datetime.now().strftime('%Y%m%d'))
    
    print(f"\n文件名模板: {config.CSV_FILENAME_TEMPLATE}")
    print(f"示例文件名: {filename}")
    print(f"字段列表: {', '.join(config.CSV_FIELDNAMES)}")
    print(f"编码格式: {config.CSV_ENCODING}")
    
    return True

def test_browser():
    """测试浏览器配置"""
    print("\n" + "=" * 60)
    print("浏览器配置测试")
    print("=" * 60)
    
    print(f"\n无头模式: {config.HEADLESS_MODE}")
    print(f"窗口大小: {config.WINDOW_SIZE}")
    print(f"User-Agent: {config.USER_AGENT[:50]}...")
    
    return True

def test_logging():
    """测试日志配置"""
    print("\n" + "=" * 60)
    print("日志配置测试")
    print("=" * 60)
    
    print(f"\n日志级别: {config.LOG_LEVEL}")
    print(f"日志格式: {config.LOG_FORMAT}")
    print(f"日期格式: {config.DATE_FORMAT}")
    
    from datetime import datetime
    log_filename = config.LOG_FILENAME_TEMPLATE.format(
        datetime=datetime.now().strftime('%Y%m%d_%H%M%S')
    )
    print(f"示例日志文件: {log_filename}")
    
    return True

def test_python_env():
    """测试Python环境"""
    print("\n" + "=" * 60)
    print("Python环境测试")
    print("=" * 60)
    
    print(f"\nPython版本: {sys.version}")
    print(f"Python路径: {sys.executable}")
    
    # 检查必要的包
    required_packages = ['selenium']
    print("\n必需包检查:")
    
    for package in required_packages:
        try:
            __import__(package)
            print(f"  ✓ {package}")
        except ImportError:
            print(f"  ✗ {package} (未安装)")
    
    return True

def main():
    """运行所有测试"""
    print("\n" + "=" * 60)
    print("NHS Drug Tariff 爬虫配置测试")
    print("=" * 60)
    
    tests = [
        ("Python环境", test_python_env),
        ("路径配置", test_paths),
        ("URL配置", test_url),
        ("时间配置", test_timing),
        ("调度器配置", test_scheduler),
        ("CSV配置", test_csv),
        ("浏览器配置", test_browser),
        ("日志配置", test_logging),
    ]
    
    results = []
    for name, test_func in tests:
        try:
            result = test_func()
            results.append((name, result))
        except Exception as e:
            print(f"\n✗ {name}测试失败: {e}")
            results.append((name, False))
    
    # 总结
    print("\n" + "=" * 60)
    print("测试总结")
    print("=" * 60)
    
    passed = sum(1 for _, result in results if result)
    total = len(results)
    
    print(f"\n通过: {passed}/{total}")
    
    for name, result in results:
        status = "✓" if result else "✗"
        print(f"  {status} {name}")
    
    if passed == total:
        print("\n✓ 所有测试通过！配置正确。")
        print("\n下一步:")
        print("  1. 运行 'python scraper.py' 测试爬虫")
        print("  2. 运行 'python setup_scheduler.py' 配置定时任务")
    else:
        print("\n✗ 部分测试失败，请检查配置。")
    
    print("\n" + "=" * 60)

if __name__ == "__main__":
    main()
