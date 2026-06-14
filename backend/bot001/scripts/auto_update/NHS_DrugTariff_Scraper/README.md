# NHS Drug Tariff Part VIIIA 自动爬虫

自动抓取NHS电子药品价目表Part VIIIA（基础药品价格）的A-Z所有产品信息，并按日期保存为CSV文件。

## 📋 项目信息

- **数据源**: [NHS Electronic Drug Tariff](https://www.drugtariff.nhsbsa.nhs.uk/)
- **目标数据**: Part VIIIA - Basic Prices of Drugs Product List (A-Z)
- **输出格式**: CSV文件
- **更新频率**: 每日自动执行（凌晨2:00）

## 📊 数据字段

| 字段名 | 说明 | 示例 |
|--------|------|------|
| Drug | 药品名称（含剂型、规格、制造商） | Abacavir 600mg tablets |
| Quantity | 包装数量 | 30, 168, 5ml |
| Basic_Price_Pence | 基本价格（便士） | 35225 (= £352.25) |
| Category | 分类 | A=通用药, C=品牌药, M=多来源 |
| Letter | 字母分类 | A-Z |
| Scrape_Date | 抓取日期 | 2026-02-09 |
| Scrape_Time | 抓取时间 | 15:30:45 |

## 📁 文件结构

```
NHS_DrugTariff_Scraper/
├── scraper.py              # 主爬虫脚本
├── setup_scheduler.py      # 定时任务配置工具
├── run_scraper.bat         # 一键运行批处理
├── requirements.txt        # Python依赖
├── README.md              # 说明文档
└── logs/                  # 日志目录（自动创建）
    └── scraper_YYYYMMDD_HHMMSS.log
```

## 🚀 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

**注意**: 需要安装Chrome浏览器，Selenium会自动下载匹配的ChromeDriver。

### 2. 手动运行

**方法一：双击批处理文件**
```
双击 run_scraper.bat
```

**方法二：命令行运行**
```bash
python scraper.py
```

### 3. 配置自动任务

**以管理员权限运行**：
```bash
python setup_scheduler.py
```

这将创建Windows计划任务，每天凌晨2:00自动执行爬虫。

## 📂 输出位置

CSV文件保存路径：
```
C:\Users\28372\OneDrive - TianMiao\_Graduation Design\数据集\RAW_DATA\UK\
```

文件命名规则：
```
002_UK_Raw_YYYYMMDD.csv
```

示例：
```
002_UK_Raw_20260209.csv
```

## 🔧 配置说明

### 修改输出路径

编辑 `scraper.py` 第17行：
```python
OUTPUT_DIR = Path(r"你的目标路径")
```

### 修改执行时间

编辑 `setup_scheduler.py` 第25行：
```python
start_time = "02:00"  # 修改为你想要的时间（24小时制）
```

### 无头模式切换

编辑 `scraper.py` 第195行：
```python
scraper = NHSDrugTariffScraper(headless=True)  # False=显示浏览器
```

## 📝 日志管理

日志文件位置：
```
NHS_DrugTariff_Scraper/logs/scraper_YYYYMMDD_HHMMSS.log
```

日志包含：
- 每个字母的抓取进度
- 提取的记录数量
- 错误和异常信息
- 总耗时统计

## 🛠️ 任务管理命令

### 查看任务状态
```bash
schtasks /Query /TN NHS_DrugTariff_Daily_Scraper
```

### 手动触发任务
```bash
schtasks /Run /TN NHS_DrugTariff_Daily_Scraper
```

### 删除任务
```bash
schtasks /Delete /TN NHS_DrugTariff_Daily_Scraper /F
```

### 修改任务时间
```bash
schtasks /Change /TN NHS_DrugTariff_Daily_Scraper /ST 03:00
```

## 🔍 数据说明

### 价格换算
- 数据中的价格以**便士（pence）**为单位
- 换算公式：英镑 = 便士 ÷ 100
- 示例：35225 pence = £352.25

### 分类代码
- **A**: 通用药品（Generic）
- **C**: 品牌药品（Branded）
- **M**: 多来源药品（Multi-source）

### 特殊符号
表格中可能出现的标记：
- **S**: 特殊包装
- **R**: 需冷藏储存
- **L**: 液体制剂
- **$**: Schedule 4 管制药物

## ⚠️ 注意事项

1. **网络连接**: 确保网络稳定，抓取全部A-Z数据需要较长时间
2. **Chrome浏览器**: 必须安装Chrome浏览器
3. **管理员权限**: 配置定时任务需要管理员权限
4. **磁盘空间**: 确保输出目录有足够空间
5. **执行时间**: 完整抓取约需10-20分钟（取决于网络速度）

## 🐛 故障排除

### 问题1: ChromeDriver版本不匹配
**解决方案**: 更新Selenium
```bash
pip install --upgrade selenium
```

### 问题2: 页面加载超时
**解决方案**: 增加等待时间，编辑 `scraper.py` 第52行：
```python
self.driver.implicitly_wait(20)  # 增加到20秒
```

### 问题3: 数据不完整
**解决方案**: 检查日志文件，查看哪些字母抓取失败，手动重新运行

### 问题4: 计划任务未执行
**解决方案**: 
1. 检查任务计划程序中任务状态
2. 确认Python路径正确
3. 查看任务历史记录

## 📞 技术支持

如遇问题，请检查：
1. `logs/` 目录下的日志文件
2. Windows事件查看器（任务计划程序日志）
3. 确认网站结构未发生变化

## 📅 更新日志

### v1.0.0 (2026-02-09)
- ✅ 初始版本发布
- ✅ 支持A-Z全字母抓取
- ✅ 自动滚动加载完整数据
- ✅ CSV格式输出
- ✅ 日志记录功能
- ✅ Windows定时任务支持

## 📄 许可证

本项目仅用于学术研究和毕业设计，请遵守NHS网站使用条款。
