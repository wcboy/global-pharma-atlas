# FR_UCD_HISTO_PRIX 自动更新任务

## 📋 任务概述

**任务名称**: FR_UCD_HISTO_PRIX  
**功能**: 每日自动检查并下载法国医保网站的 UCD_HISTO_PRIX DBF 文件更新  
**目标网站**: http://www.codage.ext.cnamts.fr/codif/bdm_it/index_tele_ucd.php?p_site=AMELI  
**监控文件**: UCD_HISTO_PRIX (ucd_histo_prix_*.dbf)  
**文件说明**: 包含所有 UCD 代码药品的价格历史记录  
**执行时间**: 每天早上 9:00  
**创建日期**: 2026-02-04

---

## 📁 文件结构

```
C:\Users\28372\OneDrive - TianMiao\_Graduation Design\AutoUpdate\FR_UCD_HISTO_PRIX\
│
├── check_update.py          # 主检查脚本
├── run_check.bat            # 启动批处理
├── setup_task.ps1           # PowerShell 定时任务配置脚本
├── README.md                # 本说明文档
├── 快速参考.md              # 快速参考卡
├── 如何启用补运行功能.md    # 补运行功能配置指南
└── update_check.log         # 运行日志（自动生成）
```

**数据文件保存位置**:
```
C:\Users\28372\OneDrive - TianMiao\_Graduation Design\数据集\RAW_DATA\FR\www.codage.ext.cnamts.fr codif bdm_it index_tele_ucd.phpp_site=AMELI\
└── ucd_histo_prix_*.dbf     # 下载的 DBF 文件
```

---

## 🚀 快速开始

### 1️⃣ 首次配置

任务已自动配置完成，下次运行时间：**2026年2月5日 9:00**

### 2️⃣ 验证配置

查看任务状态：
```powershell
schtasks /Query /TN "AutoUpdate_FR_UCD_HISTO_PRIX" /FO LIST
```

### 3️⃣ 测试运行

立即测试任务：
```powershell
schtasks /Run /TN "AutoUpdate_FR_UCD_HISTO_PRIX"
```

---

## ⚙️ 功能特性

### ✅ 自动检查更新
- 每天早上 9:00 自动执行
- 访问目标网站获取最新 UCD_HISTO_PRIX 文件信息
- 智能比较版本号和日期

### ✅ 错过时间补运行（需手动启用）
**重要**: 如果早上 9:00 电脑未开机，可以配置开机后自动补运行

**启用方法**:
1. 打开任务计划程序 (`Win + R` → `taskschd.msc`)
2. 找到任务 `AutoUpdate_FR_UCD_HISTO_PRIX`
3. 右键 → 属性 → 设置选项卡
4. ✅ 勾选「如果过了计划开始时间，立即启动任务」
5. 点击确定

详细步骤见「如何启用补运行功能.md」

### ✅ VPN 连接检测
- 自动检测 VPN 连接状态
- 支持重试机制（最多 3 次，每次间隔 10 秒）
- 连接失败时记录详细日志

### ✅ 智能版本对比
- 比较版本号（如 00774）
- 比较日期（如 20260128）
- 仅在有新版本时下载，避免重复下载

### ✅ 详细日志记录
- 记录每次运行的详细信息
- 包含时间戳、状态、错误信息
- 便于追踪和排查问题

---

## 📊 查看日志

**日志文件位置**:
```
C:\Users\28372\OneDrive - TianMiao\_Graduation Design\AutoUpdate\FR_UCD_HISTO_PRIX\update_check.log
```

**查看最新日志**:
```powershell
Get-Content "C:\Users\28372\OneDrive - TianMiao\_Graduation Design\AutoUpdate\FR_UCD_HISTO_PRIX\update_check.log" -Tail 50
```

**日志示例**:
```
================================================================================
任务: FR_UCD_HISTO_PRIX
开始时间: 2026-02-04 21:25:23
================================================================================
等待 5 秒，确保 VPN 已完全启动...
正在检查 VPN 连接... (尝试 1/3)
✓ VPN 连接正常，可以访问目标网站
正在获取远程文件信息...
✓ 发现远程文件: ucd_histo_prix_00774_20260128.dbf (版本: 00774, 日期: 20260128)
✓ 本地最新版本: ucd_histo_prix_00774_20260128.dbf (版本: 00774, 日期: 20260128)
✓ 本地文件已是最新版本，无需下载
✓ 任务完成: 无需更新
================================================================================
结束时间: 2026-02-04 21:25:32
================================================================================
```

---

## 🔧 任务管理

### 查看任务状态
```powershell
schtasks /Query /TN "AutoUpdate_FR_UCD_HISTO_PRIX"
```

### 手动运行任务
```powershell
schtasks /Run /TN "AutoUpdate_FR_UCD_HISTO_PRIX"
```

### 禁用任务
```powershell
schtasks /Change /TN "AutoUpdate_FR_UCD_HISTO_PRIX" /DISABLE
```

### 启用任务
```powershell
schtasks /Change /TN "AutoUpdate_FR_UCD_HISTO_PRIX" /ENABLE
```

### 删除任务
```powershell
schtasks /Delete /TN "AutoUpdate_FR_UCD_HISTO_PRIX" /F
```

### 修改执行时间
例如改为下午 2:00：
```powershell
schtasks /Change /TN "AutoUpdate_FR_UCD_HISTO_PRIX" /ST 14:00
```

---

## 🔍 故障排查

### ❌ 问题 1: VPN 连接失败

**现象**: 日志显示 "VPN 连接检查失败"

**解决方案**:
1. 确认 LetsVPN 已启动并连接成功
2. 手动访问目标网站测试: http://www.codage.ext.cnamts.fr/codif/bdm_it/index_tele_ucd.php?p_site=AMELI
3. 检查 VPN 设置中的开机自启动选项
4. 增加 VPN 等待时间（修改脚本中的 `VPN_WAIT_TIME`）

### ❌ 问题 2: 任务未执行

**现象**: 到了执行时间但没有运行

**解决方案**:
1. 检查任务状态: `schtasks /Query /TN "AutoUpdate_FR_UCD_HISTO_PRIX"`
2. 确认任务状态为 "Ready" 或"就绪"
3. 查看日志文件确认是否有执行记录
4. 检查 Windows 任务计划程序服务是否运行

### ❌ 问题 3: 错过时间后未补运行

**现象**: 早上 9:00 未开机，开机后任务没有自动运行

**解决方案**:
1. 按照「如何启用补运行功能.md」中的步骤启用补运行功能
2. 或者手动运行任务: `schtasks /Run /TN "AutoUpdate_FR_UCD_HISTO_PRIX"`

### ❌ 问题 4: 下载失败

**现象**: 日志显示 "下载失败"

**解决方案**:
1. 手动访问目标网站确认文件存在
2. 检查网络连接和 VPN 状态
3. 查看详细错误日志
4. 增加下载超时时间（修改脚本中的 `DOWNLOAD_TIMEOUT`）

### ❌ 问题 5: Python 模块缺失

**现象**: 提示 "No module named 'requests'" 或 "No module named 'bs4'"

**解决方案**:
```powershell
C:\Users\28372\AppData\Local\Microsoft\WindowsApps\python.exe -m pip install requests beautifulsoup4
```

---

## ⚙️ 高级配置

### 修改执行时间

编辑 `setup_task.ps1` 文件，修改以下行：
```powershell
$Trigger = New-ScheduledTaskTrigger -Daily -At 9:00AM  # 改为你想要的时间
```
然后以管理员身份运行 PowerShell 执行该脚本。

### 修改 VPN 等待时间

编辑 `check_update.py` 文件，修改以下行：
```python
VPN_WAIT_TIME = 5  # 改为更长的等待时间（秒），如 10
```

### 修改下载超时时间

编辑 `check_update.py` 文件，修改以下行：
```python
DOWNLOAD_TIMEOUT = 120  # 改为更长的超时时间（秒），如 300
```

---

## 📝 关于 UCD_HISTO_PRIX 文件

### 文件说明
- **文件名格式**: ucd_histo_prix_[版本号]_[日期].dbf
- **示例**: ucd_histo_prix_00774_20260128.dbf
- **内容**: 包含所有 UCD 代码药品的价格历史记录
- **更新频率**: 每周更新（根据 JO 公告）

### 与其他文件的区别
- **UCD_TOTAL**: 当前有效的所有 UCD 药品数据（不含历史）
- **UCD_MAJ**: 仅包含本次更新的药品数据
- **UCD_HISTO_PRIX**: 包含价格历史记录 ✅ **本任务监控此文件**
- **RETRO_HISTO_TAUX**: 包含退药率历史记录
- **RETRO_HISTO_COUT_SUPP**: 包含额外成本历史记录

---

## 🔄 工作流程

```
┌─────────────────────────────────────────┐
│  每天 9:00 或开机后（如启用补运行）      │
└─────────────────┬───────────────────────┘
                  │
                  ▼
┌─────────────────────────────────────────┐
│  等待 5 秒，确保 VPN 完全启动           │
└─────────────────┬───────────────────────┘
                  │
                  ▼
┌─────────────────────────────────────────┐
│  检查 VPN 连接（最多重试 3 次）         │
└─────────────────┬───────────────────────┘
                  │
                  ▼
┌─────────────────────────────────────────┐
│  访问目标网站获取 UCD_HISTO_PRIX 信息   │
└─────────────────┬───────────────────────┘
                  │
                  ▼
┌─────────────────────────────────────────┐
│  解析文件名、版本号、日期               │
└─────────────────┬───────────────────────┘
                  │
                  ▼
┌─────────────────────────────────────────┐
│  读取本地文件，获取当前版本             │
└─────────────────┬───────────────────────┘
                  │
                  ▼
┌─────────────────────────────────────────┐
│  比较版本号和日期                       │
└─────────────────┬───────────────────────┘
                  │
         ┌────────┴────────┐
         │                 │
         ▼                 ▼
    有新版本          无新版本
         │                 │
         ▼                 ▼
    下载文件          记录日志
         │                 │
         ▼                 │
    保存到数据目录          │
         │                 │
         └────────┬────────┘
                  │
                  ▼
┌─────────────────────────────────────────┐
│  记录详细日志，任务完成                 │
└─────────────────────────────────────────┘
```

---

## 📞 技术信息

### 依赖项
- Python 3.7+
- requests
- beautifulsoup4

### 系统要求
- Windows 10/11
- LetsVPN（已安装并配置开机自启动）
- 网络连接

### 任务计划程序配置
- **任务名称**: AutoUpdate_FR_UCD_HISTO_PRIX
- **触发器**: 每天 9:00
- **操作**: 运行批处理文件
- **条件**: 可配置错过时间后补运行
- **权限**: 当前用户权限

---

## 📅 版本历史

### v1.0 (2026-02-04)
- ✅ 初始版本
- ✅ 实现自动检查和下载 UCD_HISTO_PRIX 文件
- ✅ 配置每日定时任务
- ✅ 支持错过时间补运行（需手动启用）
- ✅ 添加 VPN 连接检测和重试
- ✅ 添加详细日志记录
- ✅ 文件整理到专门目录

---

## 📧 联系方式

如有问题或建议，请查看日志文件或联系管理员。

**日志文件**: `C:\Users\28372\OneDrive - TianMiao\_Graduation Design\AutoUpdate\FR_UCD_HISTO_PRIX\update_check.log`

---

**创建日期**: 2026-02-04  
**最后更新**: 2026-02-04  
**维护者**: 用户 28372  
**任务名称**: AutoUpdate_FR_UCD_HISTO_PRIX
