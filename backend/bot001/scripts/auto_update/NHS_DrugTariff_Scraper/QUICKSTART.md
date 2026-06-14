# 快速使用指南

## 🚀 快速开始（3步完成）

### 步骤1: 安装依赖
双击运行 `install.bat` 或在命令行执行：
```bash
pip install -r requirements.txt
```

### 步骤2: 测试运行
双击 `run_scraper.bat` 进行首次测试运行

### 步骤3: 配置自动任务
右键以**管理员身份**运行PowerShell，然后执行：
```bash
cd "C:\Users\28372\OneDrive - TianMiao\_Graduation Design\AutoUpdate\NHS_DrugTariff_Scraper"
python setup_scheduler.py
```

## 📋 文件说明

| 文件 | 用途 |
|------|------|
| `scraper.py` | 主爬虫程序 |
| `config.py` | 配置文件（修改设置） |
| `setup_scheduler.py` | 定时任务配置 |
| `test_config.py` | 配置验证工具 |
| `run_scraper.bat` | 一键运行（双击） |
| `install.bat` | 一键安装（双击） |
| `requirements.txt` | Python依赖列表 |

## ⚙️ 常用配置修改

### 修改执行时间
编辑 `config.py` 第42行：
```python
SCHEDULED_TIME = "02:00"  # 改为你想要的时间
```

### 修改输出路径
编辑 `config.py` 第12行：
```python
OUTPUT_DIR = Path(r"你的路径")
```

### 显示浏览器窗口（调试用）
编辑 `config.py` 第23行：
```python
HEADLESS_MODE = False  # 改为False可看到浏览器
```

## 📊 数据输出

### 文件位置
```
C:\Users\28372\OneDrive - TianMiao\_Graduation Design\数据集\RAW_DATA\UK\
```

### 文件命名
```
002_UK_Raw_20260209.csv  (格式: 002_UK_Raw_YYYYMMDD.csv)
```

### 数据字段
- **Drug**: 药品名称
- **Quantity**: 包装数量
- **Basic_Price_Pence**: 价格（便士）
- **Category**: 分类（A/C/M）
- **Letter**: 字母分类（A-Z）
- **Scrape_Date**: 抓取日期
- **Scrape_Time**: 抓取时间

## 🔧 任务管理

### 查看任务
```bash
schtasks /Query /TN NHS_DrugTariff_Daily_Scraper
```

### 立即运行
```bash
schtasks /Run /TN NHS_DrugTariff_Daily_Scraper
```

### 删除任务
```bash
schtasks /Delete /TN NHS_DrugTariff_Daily_Scraper /F
```

### 修改时间
```bash
schtasks /Change /TN NHS_DrugTariff_Daily_Scraper /ST 03:00
```

## 🐛 常见问题

### Q: ChromeDriver错误
**A**: 确保已安装Chrome浏览器，Selenium会自动下载匹配的驱动

### Q: 数据不完整
**A**: 检查 `logs/` 目录下的日志文件，查看哪个字母失败

### Q: 计划任务不执行
**A**: 
1. 检查任务计划程序中的任务状态
2. 确认以管理员权限创建任务
3. 查看任务历史记录

### Q: 网络超时
**A**: 编辑 `config.py` 增加等待时间：
```python
IMPLICIT_WAIT = 20  # 增加到20秒
EXPLICIT_WAIT = 30  # 增加到30秒
```

## 📞 技术支持

遇到问题请检查：
1. `logs/` 目录下的最新日志文件
2. Windows事件查看器 → 任务计划程序日志
3. 确认网站结构未变化

## 📝 注意事项

1. **首次运行**: 建议先手动运行测试，确保一切正常
2. **网络稳定**: 完整抓取需要10-20分钟
3. **Chrome浏览器**: 必须安装
4. **管理员权限**: 配置定时任务时需要
5. **磁盘空间**: 确保输出目录有足够空间

## 🎯 推荐工作流

1. **首次设置**:
   ```
   install.bat → test_config.py → run_scraper.bat → setup_scheduler.py
   ```

2. **日常使用**:
   - 任务会自动在每天凌晨2:00运行
   - 检查输出目录确认新文件生成
   - 定期查看日志确保正常运行

3. **调试问题**:
   ```
   设置 HEADLESS_MODE = False → 手动运行观察 → 查看日志
   ```
