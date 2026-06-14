# NHS Drug Tariff 爬虫项目结构

```
NHS_DrugTariff_Scraper/
│
├── 📄 核心文件
│   ├── scraper.py              # 主爬虫程序（核心逻辑）
│   ├── config.py               # 配置文件（所有设置）
│   └── setup_scheduler.py      # 定时任务配置工具
│
├── 🔧 工具文件
│   ├── test_config.py          # 配置验证工具
│   ├── run_scraper.bat         # Windows一键运行脚本
│   └── install.bat             # Windows一键安装脚本
│
├── 📚 文档文件
│   ├── README.md               # 完整项目文档
│   ├── QUICKSTART.md           # 快速开始指南
│   └── PROJECT_STRUCTURE.md    # 本文件
│
├── 📦 依赖文件
│   ├── requirements.txt        # Python依赖包列表
│   ├── .gitignore             # Git忽略文件
│   └── __init__.py            # Python包初始化
│
└── 📁 运行时目录（自动创建）
    └── logs/                   # 日志文件目录
        └── scraper_YYYYMMDD_HHMMSS.log

输出目录（外部）:
C:\Users\28372\OneDrive - TianMiao\_Graduation Design\数据集\RAW_DATA\UK\
└── 002_UK_Raw_YYYYMMDD.csv    # 每日输出的CSV文件
```

## 文件详细说明

### 核心文件

#### scraper.py
- **功能**: 主爬虫程序
- **主要类**: `NHSDrugTariffScraper`
- **关键方法**:
  - `setup_driver()`: 配置Chrome浏览器
  - `scroll_to_bottom()`: 滚动加载完整页面
  - `extract_table_data()`: 提取表格数据
  - `scrape_letter()`: 抓取单个字母的数据
  - `scrape_all()`: 抓取A-Z所有数据
  - `save_to_csv()`: 保存为CSV文件
- **依赖**: selenium, config.py

#### config.py
- **功能**: 集中管理所有配置项
- **配置类别**:
  - 路径配置（输出目录、日志目录）
  - 文件命名规则
  - 爬虫参数（URL、字母范围）
  - 浏览器设置
  - 时间配置（等待时间、延迟）
  - 定时任务设置
  - CSV格式配置
  - 日志配置
- **优势**: 修改配置无需改动代码

#### setup_scheduler.py
- **功能**: 创建Windows计划任务
- **主要函数**:
  - `create_scheduled_task()`: 创建定时任务
  - `check_task_exists()`: 检查任务是否存在
  - `delete_task()`: 删除现有任务
- **使用**: 需要管理员权限运行

### 工具文件

#### test_config.py
- **功能**: 验证所有配置是否正确
- **测试项目**:
  - Python环境检查
  - 路径配置验证
  - URL配置测试
  - 时间参数检查
  - 调度器配置验证
  - CSV配置测试
  - 浏览器配置检查
  - 日志配置验证
- **使用场景**: 
  - 首次安装后验证
  - 修改配置后测试
  - 故障排查

#### run_scraper.bat
- **功能**: Windows批处理脚本，一键运行爬虫
- **特点**: 
  - 自动切换到脚本目录
  - 设置UTF-8编码
  - 显示执行进度
  - 完成后暂停查看结果
- **使用**: 双击运行

#### install.bat
- **功能**: 自动化安装脚本
- **执行步骤**:
  1. 检查Python环境
  2. 安装依赖包
  3. 运行配置测试
- **使用**: 双击运行（首次设置）

### 文档文件

#### README.md
- **内容**: 完整的项目文档
- **章节**:
  - 项目信息
  - 数据字段说明
  - 文件结构
  - 安装指南
  - 使用说明
  - 配置修改
  - 任务管理
  - 故障排除
  - 更新日志

#### QUICKSTART.md
- **内容**: 快速开始指南
- **特点**: 简洁明了，3步上手
- **适用**: 快速部署和日常参考

#### PROJECT_STRUCTURE.md
- **内容**: 本文件，项目结构说明
- **用途**: 理解项目架构和文件关系

### 依赖文件

#### requirements.txt
```
selenium>=4.16.0
webdriver-manager>=4.0.1
```
- **用途**: pip安装依赖包
- **命令**: `pip install -r requirements.txt`

#### .gitignore
- **用途**: Git版本控制忽略文件
- **忽略内容**:
  - Python缓存文件
  - 日志文件
  - IDE配置
  - 临时文件

#### __init__.py
- **用途**: 标识为Python包
- **内容**: 版本号定义

## 数据流程

```
┌─────────────────┐
│  用户触发运行   │ (手动/定时任务)
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  scraper.py     │
│  读取 config.py │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  启动Chrome     │
│  (Selenium)     │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  循环A-Z字母    │
│  访问26个页面   │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  滚动加载页面   │
│  提取表格数据   │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  汇总所有数据   │
│  保存为CSV      │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  输出到指定目录 │
│  记录日志       │
└─────────────────┘
```

## 配置流程

```
┌─────────────────┐
│  install.bat    │ (首次安装)
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ pip install     │ (安装依赖)
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ test_config.py  │ (验证配置)
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ run_scraper.bat │ (测试运行)
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│setup_scheduler  │ (配置定时)
└─────────────────┘
```

## 日志系统

### 日志位置
```
logs/scraper_YYYYMMDD_HHMMSS.log
```

### 日志级别
- **INFO**: 正常运行信息
- **WARNING**: 警告信息（如记录数少于预期）
- **ERROR**: 错误信息（如页面加载失败）

### 日志内容
- 每个字母的抓取进度
- 提取的记录数量
- 错误和异常详情
- 文件保存信息
- 总耗时统计

## 定时任务

### 任务名称
```
NHS_DrugTariff_Daily_Scraper
```

### 任务属性
- **触发器**: 每日
- **时间**: 凌晨2:00
- **权限**: 最高权限
- **操作**: 运行Python脚本

### 管理位置
```
Windows任务计划程序 → 任务计划程序库
```

## 扩展性

### 添加新功能
1. 在 `config.py` 添加配置项
2. 在 `scraper.py` 实现功能
3. 在 `test_config.py` 添加测试
4. 更新 `README.md` 文档

### 修改数据字段
1. 编辑 `config.py` 中的 `CSV_FIELDNAMES`
2. 修改 `scraper.py` 中的 `extract_table_data()` 方法
3. 更新文档说明

### 更改调度频率
1. 编辑 `config.py` 中的 `SCHEDULE_TYPE`
2. 可选值: DAILY, WEEKLY, MONTHLY
3. 重新运行 `setup_scheduler.py`

## 维护建议

1. **定期检查**:
   - 每周查看日志文件
   - 确认CSV文件正常生成
   - 验证数据完整性

2. **版本更新**:
   - 定期更新Selenium版本
   - 检查Chrome浏览器更新
   - 测试网站结构变化

3. **备份策略**:
   - 保留历史CSV文件
   - 备份配置文件
   - 归档日志文件

4. **性能优化**:
   - 根据网络情况调整等待时间
   - 优化滚动加载策略
   - 考虑并发抓取（高级）
