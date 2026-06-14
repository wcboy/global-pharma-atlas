"""
启动脚本 - 使用系统Python运行爬虫
"""
import subprocess
import sys
from pathlib import Path

# 尝试找到系统Python
system_pythons = [
    r"C:\Users\28372\AppData\Local\Programs\Python\Python313\python.exe",
    r"C:\Users\28372\AppData\Local\Programs\Python\Python312\python.exe",
    r"C:\Users\28372\AppData\Local\Programs\Python\Python311\python.exe",
    r"C:\Python313\python.exe",
    r"C:\Python312\python.exe",
    r"C:\Python311\python.exe",
]

# 查找可用的Python
python_exe = None
for py in system_pythons:
    if Path(py).exists():
        python_exe = py
        break

if not python_exe:
    # 尝试使用PATH中的python
    try:
        result = subprocess.run(["where", "python"], capture_output=True, text=True)
        if result.returncode == 0:
            pythons = result.stdout.strip().split('\n')
            # 过滤掉StepFun的Python
            for py in pythons:
                if 'StepFun' not in py and 'WindowsApps' not in py:
                    python_exe = py.strip()
                    break
    except:
        pass

if not python_exe:
    print("❌ 未找到系统Python")
    print("\n请安装Python 3.11+:")
    print("https://www.python.org/downloads/")
    print("\n或者手动运行:")
    print("pip install selenium")
    print("python scraper.py")
    input("\n按回车键退出...")
    sys.exit(1)

print(f"✓ 找到Python: {python_exe}")
print()

# 检查selenium是否安装
print("检查selenium...")
result = subprocess.run(
    [python_exe, "-c", "import selenium; print(selenium.__version__)"],
    capture_output=True,
    text=True
)

if result.returncode != 0:
    print("❌ selenium未安装")
    print("\n正在安装selenium...")
    subprocess.run([python_exe, "-m", "pip", "install", "selenium"])
    print()

# 运行爬虫
print("=" * 60)
print("开始运行爬虫...")
print("=" * 60)
print()

script_dir = Path(__file__).parent
scraper_path = script_dir / "scraper.py"

result = subprocess.run(
    [python_exe, str(scraper_path)],
    cwd=str(script_dir)
)

print()
print("=" * 60)
if result.returncode == 0:
    print("✓ 执行完成")
else:
    print("❌ 执行失败")
print("=" * 60)

input("\n按回车键退出...")
