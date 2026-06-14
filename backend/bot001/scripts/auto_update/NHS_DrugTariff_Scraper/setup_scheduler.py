"""
定时任务调度器
使用Windows任务计划程序实现每日自动执行
"""

import sys
import subprocess
from pathlib import Path

# 添加当前目录到Python路径
sys.path.insert(0, str(Path(__file__).parent))

import config

def create_scheduled_task():
    """创建Windows计划任务"""
    
    # 脚本路径
    script_path = Path(__file__).parent / "scraper.py"
    python_exe = sys.executable
    
    # 从配置文件读取
    task_name = config.TASK_NAME
    description = config.TASK_DESCRIPTION
    start_time = config.SCHEDULED_TIME
    schedule_type = config.SCHEDULE_TYPE
    
    # 构建schtasks命令
    cmd = [
        "schtasks",
        "/Create",
        "/SC", schedule_type,     # 调度类型
        "/TN", task_name,         # 任务名称
        "/TR", f'"{python_exe}" "{script_path}"',  # 要执行的命令
        "/ST", start_time,        # 开始时间
        "/F",                     # 强制创建（覆盖已存在的任务）
        "/RL", "HIGHEST"          # 以最高权限运行
    ]
    
    try:
        print("正在创建Windows计划任务...")
        print(f"任务名称: {task_name}")
        print(f"执行时间: 每天 {start_time}")
        print(f"脚本路径: {script_path}")
        print(f"Python路径: {python_exe}")
        print()
        
        result = subprocess.run(cmd, capture_output=True, text=True, encoding='gbk')
        
        if result.returncode == 0:
            print("✓ 计划任务创建成功!")
            print(f"\n任务将在每天 {start_time} 自动执行")
            print("\n查看任务: 打开'任务计划程序' -> '任务计划程序库'")
            print(f"手动运行: schtasks /Run /TN {task_name}")
            print(f"删除任务: schtasks /Delete /TN {task_name} /F")
            return True
        else:
            print("✗ 创建失败:")
            print(result.stderr)
            return False
            
    except Exception as e:
        print(f"✗ 创建失败: {e}")
        return False

def check_task_exists():
    """检查任务是否已存在"""
    task_name = config.TASK_NAME
    
    try:
        result = subprocess.run(
            ["schtasks", "/Query", "/TN", task_name],
            capture_output=True,
            text=True,
            encoding='gbk'
        )
        return result.returncode == 0
    except:
        return False

def delete_task():
    """删除现有任务"""
    task_name = config.TASK_NAME
    
    try:
        result = subprocess.run(
            ["schtasks", "/Delete", "/TN", task_name, "/F"],
            capture_output=True,
            text=True,
            encoding='gbk'
        )
        return result.returncode == 0
    except:
        return False

def main():
    """主函数"""
    print("=" * 60)
    print("NHS Drug Tariff 定时任务配置工具")
    print("=" * 60)
    print()
    
    # 检查是否已存在任务
    if check_task_exists():
        print("⚠ 检测到已存在同名任务")
        response = input("是否覆盖? (y/n): ").strip().lower()
        if response != 'y':
            print("操作已取消")
            return
        
        print("正在删除旧任务...")
        if delete_task():
            print("✓ 旧任务已删除")
        else:
            print("✗ 删除失败，但将尝试覆盖")
        print()
    
    # 创建新任务
    success = create_scheduled_task()
    
    if success:
        print("\n" + "=" * 60)
        print("配置完成!")
        print("=" * 60)
    else:
        print("\n请以管理员权限运行此脚本")

if __name__ == "__main__":
    main()
