# BfArM Festbeträge 自动更新系统

## 📋 项目简介

本项目用于自动监控并下载德国联邦药品和医疗器械研究所（BfArM）发布的 Festbeträge（固定金额）PDF 文件。

- **数据源**: https://www.bfarm.de/DE/Arzneimittel/Arzneimittelinformationen/Festbetraege-und-Zuzahlungen/Festbetraege/Archiv/_node.html
- **更新频率**: 每月 1 日和 15 日
- **覆盖年份**: 2024-2026 年
- **文件总数**: 51 个 PDF 文件

## 📁 文件结构

```
BfArM_Festbetraege_AutoUpdate/
├── festbetraege_updater.py          # 主程序脚本
├── config.json                       # 配置文件
├── pdf_links.json                    # PDF 文件链接数据
├── update_log.txt                    # 运行日志
├── download_all_files.bat            # 下载所有历史文件
├── run_daily_update.bat              # 每日更新检查
├── install_task_scheduler.bat        # 安装定时任务
├── task_scheduler_config.xml         # 任务计划配置
└── README.md                         # 本说明文档
```

## 🚀 快速开始

### 1️⃣ 首次使用 - 下载历史文件

1. **启动 LetsVPN** 并确保连接成功
2. 双击运行 `download_all_files.bat`
3. 等待所有历史文件下载完成（约 10-20 分钟）

下载的文件将保存到：
```
C:\Users\28372\OneDrive - TianMiao\_Graduation Design\数据集\RAW_DATA\DE\
├── 2024\
│   ├── festbetraege-20240101.pdf
│   ├── festbetraege-20240115.pdf
│   └── ... (共 24 个文件)
├── 2025\
│   ├── festbetraege-20250101.pdf
│   └── ... (共 24 个文件)
└── 2026\
    ├── festbetraege-20260101.pdf
    ├── festbetraege-20260115.pdf
    └── festbetraege-20260201.pdf
```

### 2️⃣ 设置每日自动更新

#### 方法一：使用 Windows 任务计划程序（推荐）

1. **右键点击** `install_task_scheduler.bat`
2. 选择 **"以管理员身份运行"**
3. 任务将自动安装，每天上午 9:00 执行

#### 方法二：手动运行检查

双击运行 `run_daily_update.bat` 即可手动检查更新

## 🔧 系统要求

- **操作系统**: Windows 10/11
- **Python**: 3.7 或更高版本
- **网络**: 需要 LetsVPN 连接
- **Python 依赖**:
  - requests
  - beautifulsoup4

依赖会在首次运行时自动安装。

## 📝 使用说明

### 手动运行 Python 脚本

```bash
# 下载所有历史文件
python festbetraege_updater.py download_all

# 检查更新（增量下载）
python festbetraege_updater.py update
```

### 查看日志

所有运行日志保存在 `update_log.txt` 文件中，包括：
- 下载记录
- 错误信息
- 网络状态
- 文件统计

### 管理定时任务

1. 按 `Win + R`，输入 `taskschd.msc`，打开任务计划程序
2. 在任务列表中找到 `BfArM_Festbetraege_DailyUpdate`
3. 可以查看、修改、禁用或删除任务

## ⚙️ 配置说明

### config.json

```json
{
  "task_name": "BfArM_Festbetraege_AutoUpdate",
  "description": "自动监控并下载德国 BfArM Festbeträge PDF 文件",
  "source_url": "https://www.bfarm.de/...",
  "download_directory": "C:\\Users\\28372\\...",
  "check_interval_hours": 24,
  "last_check_time": "2026-02-05T09:00:00",
  "downloaded_files": [...]
}
```

### 修改下载路径

编辑 `festbetraege_updater.py` 中的 `DOWNLOAD_DIR` 变量：

```python
DOWNLOAD_DIR = Path(r"你的自定义路径")
```

### 修改检查时间

编辑 `task_scheduler_config.xml` 中的时间设置：

```xml
<StartBoundary>2026-02-05T09:00:00</StartBoundary>
```

## 🔍 功能特性

✅ **自动检测更新**: 每日自动检查网站是否有新文件发布  
✅ **增量下载**: 只下载新文件，避免重复下载  
✅ **断点续传**: 支持网络中断后继续下载  
✅ **日志记录**: 详细记录所有操作和错误信息  
✅ **VPN 检测**: 自动检测网络连接状态  
✅ **文件组织**: 按年份自动分类存储  
✅ **任务调度**: 支持 Windows 任务计划程序  

## 🛠️ 故障排除

### 问题 1: 下载失败

**原因**: VPN 未连接或网络不稳定  
**解决**: 
1. 确保 LetsVPN 已启动并连接
2. 检查网络连接
3. 查看 `update_log.txt` 了解详细错误

### 问题 2: Python 未找到

**原因**: Python 未安装或未添加到 PATH  
**解决**: 
1. 下载并安装 Python 3.7+
2. 安装时勾选 "Add Python to PATH"

### 问题 3: 任务计划无法创建

**原因**: 权限不足  
**解决**: 
右键点击 `install_task_scheduler.bat`，选择"以管理员身份运行"

### 问题 4: 文件下载不完整

**原因**: 网络中断  
**解决**: 
删除不完整的文件，重新运行脚本

## 📊 数据统计

- **2024 年**: 24 个文件（每月 1 日和 15 日）
- **2025 年**: 24 个文件
- **2026 年**: 3 个文件（截至 2 月 1 日）
- **总计**: 51 个 PDF 文件
- **单个文件大小**: 约 4-5 MB
- **总大小**: 约 200-250 MB

## 📧 联系方式

如有问题或建议，请查看项目日志文件或联系项目维护者。

## 📄 许可证

本项目仅用于学术研究和毕业设计，请遵守数据来源网站的使用条款。

---

**最后更新**: 2026-02-05  
**版本**: 1.0.0
