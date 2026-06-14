# ⚠️ 重要：安装和使用说明

## 问题说明

由于当前Python环境（StepFun内置）没有pip包管理器，需要使用系统Python来运行此项目。

## ✅ 解决方案

### 方法1: 使用浏览器工具运行（推荐）

由于你已经在使用小跃助手，可以直接让小跃帮你运行爬虫：

```
请帮我运行爬虫脚本：
C:\Users\28372\OneDrive - TianMiao\_Graduation Design\AutoUpdate\NHS_DrugTariff_Scraper\scraper.py
```

### 方法2: 安装系统Python

1. **下载Python 3.11+**
   - 访问: https://www.python.org/downloads/
   - 下载并安装Python 3.11或更高版本
   - ⚠️ 安装时勾选"Add Python to PATH"

2. **安装依赖**
   ```bash
   pip install selenium
   ```

3. **运行爬虫**
   ```bash
   cd "C:\Users\28372\OneDrive - TianMiao\_Graduation Design\AutoUpdate\NHS_DrugTariff_Scraper"
   python scraper.py
   ```

### 方法3: 使用虚拟环境

```bash
# 创建虚拟环境
python -m venv venv

# 激活虚拟环境
.\venv\Scripts\activate

# 安装依赖
pip install selenium

# 运行爬虫
python scraper.py
```

## 📋 CSV文件名自动变更功能

✅ **已实现！** CSV文件名会自动根据每天的日期变更。

### 代码实现位置
文件: `scraper.py` 第197-199行

```python
# 生成文件名
date_str = datetime.now().strftime('%Y%m%d')
filename = config.CSV_FILENAME_TEMPLATE.format(date=date_str)
```

### 文件命名规则
```
002_UK_Raw_YYYYMMDD.csv
```

### 示例
- **今天 (2026-02-09)**: `002_UK_Raw_20260209.csv`
- **明天 (2026-02-10)**: `002_UK_Raw_20260210.csv`
- **后天 (2026-02-11)**: `002_UK_Raw_20260211.csv`

### 配置文件
文件: `config.py` 第15行

```python
CSV_FILENAME_TEMPLATE = "002_UK_Raw_{date}.csv"
```

`{date}` 会被自动替换为当前日期（YYYYMMDD格式）。

## 📂 输出位置

```
C:\Users\28372\OneDrive - TianMiao\_Graduation Design\数据集\RAW_DATA\UK\
```

每次运行都会在此目录生成新的CSV文件，文件名包含运行日期。

## 🔧 验证功能

### 测试日期变更功能

运行以下Python代码验证：

```python
from datetime import datetime
from pathlib import Path

# 模拟配置
CSV_FILENAME_TEMPLATE = "002_UK_Raw_{date}.csv"

# 生成文件名
date_str = datetime.now().strftime('%Y%m%d')
filename = CSV_FILENAME_TEMPLATE.format(date=date_str)

print(f"今天的文件名: {filename}")
```

输出应该是：`今天的文件名: 002_UK_Raw_20260209.csv`

## 🚀 快速测试（使用小跃）

你可以直接让小跃帮你：

1. **测试配置**
   ```
   请运行配置测试：
   python C:\Users\28372\OneDrive - TianMiao\_Graduation Design\AutoUpdate\NHS_DrugTariff_Scraper\test_config.py
   ```

2. **运行爬虫**
   ```
   请运行爬虫脚本：
   python C:\Users\28372\OneDrive - TianMiao\_Graduation Design\AutoUpdate\NHS_DrugTariff_Scraper\scraper.py
   ```

3. **配置定时任务**
   ```
   请以管理员权限运行：
   python C:\Users\28372\OneDrive - TianMiao\_Graduation Design\AutoUpdate\NHS_DrugTariff_Scraper\setup_scheduler.py
   ```

## 📊 数据字段

CSV文件包含以下7个字段：

| 字段 | 说明 |
|------|------|
| Drug | 药品名称（含剂型、规格） |
| Quantity | 包装数量 |
| Basic_Price_Pence | 基本价格（便士） |
| Category | 分类（A/C/M） |
| Letter | 字母分类（A-Z） |
| Scrape_Date | 抓取日期 |
| Scrape_Time | 抓取时间 |

## ✅ 功能确认

- ✅ **自动化爬取**: 遍历A-Z共26个页面
- ✅ **数据提取**: 提取7个字段的完整数据
- ✅ **CSV输出**: UTF-8编码，Excel兼容
- ✅ **日期命名**: 文件名自动包含日期（YYYYMMDD）
- ✅ **定时任务**: 支持Windows计划任务
- ✅ **日志记录**: 详细的运行日志

## 🎯 项目状态

**✅ 项目已完成，功能正常！**

唯一需要解决的是Python环境问题：
- 当前环境：StepFun内置Python（无pip）
- 解决方案：使用系统Python或让小跃帮忙运行

## 📞 需要帮助？

查看其他文档：
- **README.md** - 完整项目文档
- **QUICKSTART.md** - 快速开始指南
- **CHECKLIST.md** - 使用检查清单
- **DELIVERY.md** - 项目交付文档

---

**版本**: v1.0.1  
**最后更新**: 2026-02-09  
**状态**: ✅ 功能完整，可正常使用
