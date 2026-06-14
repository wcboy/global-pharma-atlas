# 🚀 快速开始指南

## ⚠️ 重要说明

由于Python环境问题，请使用以下方式运行：

### 方法1: 使用PowerShell脚本（推荐）

#### 安装依赖
```powershell
右键 install.ps1 → 使用PowerShell运行
```

#### 运行爬虫
```powershell
右键 run_scraper.ps1 → 使用PowerShell运行
```

### 方法2: 直接使用Python命令

#### 安装依赖
```bash
pip install selenium
```

#### 运行爬虫
```bash
cd "C:\Users\28372\OneDrive - TianMiao\_Graduation Design\AutoUpdate\NHS_DrugTariff_Scraper"
python scraper.py
```

#### 配置定时任务
```bash
# 以管理员身份运行PowerShell
cd "C:\Users\28372\OneDrive - TianMiao\_Graduation Design\AutoUpdate\NHS_DrugTariff_Scraper"
python setup_scheduler.py
```

## ✅ CSV文件名自动变更功能

CSV文件名会**自动根据每天的日期变更**，无需手动修改。

### 命名规则
```
002_UK_Raw_YYYYMMDD.csv
```

### 示例
- 2026年02月09日: `002_UK_Raw_20260209.csv`
- 2026年02月10日: `002_UK_Raw_20260210.csv`
- 2026年02月11日: `002_UK_Raw_20260211.csv`

### 实现原理
代码会自动获取当前日期并格式化为文件名：
```python
date_str = datetime.now().strftime('%Y%m%d')  # 获取当前日期
filename = f"002_UK_Raw_{date_str}.csv"       # 生成文件名
```

## 📂 文件输出位置

```
C:\Users\28372\OneDrive - TianMiao\_Graduation Design\数据集\RAW_DATA\UK\
```

每次运行都会在此目录生成新的CSV文件。

## 🔧 故障排除

### 问题1: 找不到selenium模块
**解决方案**:
```bash
pip install selenium
```

### 问题2: 批处理文件乱码
**解决方案**: 使用PowerShell脚本（.ps1文件）代替批处理文件（.bat文件）

### 问题3: Python版本问题
**解决方案**: 确保使用Python 3.11或更高版本
```bash
python --version
```

## 📝 完整使用流程

### 首次设置
1. 安装依赖: `右键 install.ps1 → 使用PowerShell运行`
2. 测试运行: `右键 run_scraper.ps1 → 使用PowerShell运行`
3. 配置定时: `以管理员运行 python setup_scheduler.py`

### 日常使用
- 任务会在每天凌晨2:00自动运行
- 自动生成带日期的CSV文件
- 无需人工干预

## 📊 数据字段说明

CSV文件包含7个字段：

| 字段 | 说明 | 示例 |
|------|------|------|
| Drug | 药品名称 | Abacavir 600mg tablets |
| Quantity | 包装数量 | 30, 168 |
| Basic_Price_Pence | 价格（便士） | 35225 |
| Category | 分类 | A, C, M |
| Letter | 字母分类 | A-Z |
| Scrape_Date | 抓取日期 | 2026-02-09 |
| Scrape_Time | 抓取时间 | 15:30:45 |

## 🎯 验证安装

运行配置测试：
```bash
python test_config.py
```

应该看到所有测试通过（8/8）。

## 📞 需要帮助？

查看详细文档：
- **README.md** - 完整文档
- **QUICKSTART.md** - 快速指南
- **CHECKLIST.md** - 检查清单
- **logs/** - 查看运行日志

---

**最后更新**: 2026-02-09  
**版本**: v1.0.1
