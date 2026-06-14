# 🎯 NHS Drug Tariff 爬虫 - 使用检查清单

## ✅ 安装前检查

- [ ] Windows操作系统
- [ ] Python 3.11+ 已安装
- [ ] Chrome浏览器已安装
- [ ] 网络连接正常
- [ ] 有管理员权限（用于配置定时任务）

## 📦 安装步骤

### 步骤1: 安装依赖
- [ ] 双击运行 `install.bat`
- [ ] 或手动执行: `pip install -r requirements.txt`
- [ ] 确认selenium安装成功

### 步骤2: 验证配置
- [ ] 运行 `python test_config.py`
- [ ] 检查所有测试通过（8/8）
- [ ] 确认输出目录存在且可写

### 步骤3: 测试运行
- [ ] 双击 `run_scraper.bat`
- [ ] 观察浏览器启动（如果HEADLESS_MODE=False）
- [ ] 等待完成（约10-20分钟）
- [ ] 检查输出文件生成

### 步骤4: 配置定时任务
- [ ] 右键PowerShell，选择"以管理员身份运行"
- [ ] 执行: `cd "C:\Users\28372\OneDrive - TianMiao\_Graduation Design\AutoUpdate\NHS_DrugTariff_Scraper"`
- [ ] 执行: `python setup_scheduler.py`
- [ ] 确认任务创建成功

## 🔍 验证检查

### 文件检查
- [ ] 项目目录存在: `C:\Users\28372\OneDrive - TianMiao\_Graduation Design\AutoUpdate\NHS_DrugTariff_Scraper`
- [ ] 输出目录存在: `C:\Users\28372\OneDrive - TianMiao\_Graduation Design\数据集\RAW_DATA\UK`
- [ ] 日志目录已创建: `NHS_DrugTariff_Scraper/logs/`

### 数据检查
- [ ] CSV文件已生成: `002_UK_Raw_YYYYMMDD.csv`
- [ ] 文件大小合理（>50KB）
- [ ] 打开CSV文件，检查数据格式正确
- [ ] 确认包含7个字段列
- [ ] 记录数量>100条

### 日志检查
- [ ] 日志文件已生成: `logs/scraper_YYYYMMDD_HHMMSS.log`
- [ ] 日志包含26个字母的处理记录
- [ ] 无严重错误（ERROR级别）
- [ ] 总记录数统计正确

### 任务检查
- [ ] 打开"任务计划程序"
- [ ] 找到任务: `NHS_DrugTariff_Daily_Scraper`
- [ ] 检查任务状态: "就绪"
- [ ] 确认触发器: 每天02:00
- [ ] 测试手动运行: `schtasks /Run /TN NHS_DrugTariff_Daily_Scraper`

## 📋 日常维护检查

### 每日检查（可选）
- [ ] 检查新CSV文件是否生成
- [ ] 文件命名格式正确
- [ ] 文件大小正常

### 每周检查
- [ ] 查看最新日志文件
- [ ] 确认无错误信息
- [ ] 检查数据完整性
- [ ] 清理旧日志文件（可选）

### 每月检查
- [ ] 验证任务计划状态
- [ ] 更新Chrome浏览器
- [ ] 更新Selenium: `pip install --upgrade selenium`
- [ ] 测试手动运行确保正常

## 🐛 故障排查检查

### 如果爬虫失败
- [ ] 检查网络连接
- [ ] 确认NHS网站可访问
- [ ] 查看日志文件错误信息
- [ ] 检查Chrome浏览器版本
- [ ] 尝试设置HEADLESS_MODE=False观察

### 如果定时任务未执行
- [ ] 打开任务计划程序查看任务历史
- [ ] 检查任务是否被禁用
- [ ] 确认Python路径正确
- [ ] 查看Windows事件查看器
- [ ] 手动运行测试

### 如果数据不完整
- [ ] 查看日志中哪些字母失败
- [ ] 增加等待时间（config.py）
- [ ] 检查网络稳定性
- [ ] 手动访问失败的页面确认

## 🔧 配置调整检查

### 修改执行时间
- [ ] 编辑 `config.py` 中的 `SCHEDULED_TIME`
- [ ] 重新运行 `setup_scheduler.py`
- [ ] 验证任务计划中的时间已更新

### 修改输出路径
- [ ] 编辑 `config.py` 中的 `OUTPUT_DIR`
- [ ] 确保新路径存在且可写
- [ ] 测试运行验证

### 调试模式
- [ ] 设置 `HEADLESS_MODE = False`
- [ ] 设置 `LOG_LEVEL = "DEBUG"`
- [ ] 手动运行观察详细过程

## 📊 数据质量检查

### CSV文件检查
- [ ] 文件编码: UTF-8-sig
- [ ] 包含表头行
- [ ] 字段数量: 7列
- [ ] 无空行或格式错误
- [ ] 日期格式正确: YYYY-MM-DD

### 数据内容检查
- [ ] Drug字段非空
- [ ] Quantity字段合理
- [ ] Basic_Price_Pence为数字
- [ ] Category为A/C/M之一
- [ ] Letter为A-Z之一
- [ ] 时间戳正确

## 🎓 学习检查（可选）

### 理解项目结构
- [ ] 阅读 `README.md`
- [ ] 阅读 `QUICKSTART.md`
- [ ] 阅读 `PROJECT_STRUCTURE.md`
- [ ] 阅读 `PROJECT_SUMMARY.md`

### 理解代码逻辑
- [ ] 查看 `scraper.py` 主要函数
- [ ] 理解 `config.py` 配置项
- [ ] 了解 `setup_scheduler.py` 工作原理

### 实践操作
- [ ] 修改配置参数
- [ ] 查看日志分析问题
- [ ] 手动触发任务
- [ ] 导出和分析数据

## ✨ 完成确认

### 基础功能
- [ ] ✅ 爬虫可以正常运行
- [ ] ✅ 数据可以正确提取
- [ ] ✅ CSV文件正确生成
- [ ] ✅ 日志记录完整

### 自动化功能
- [ ] ✅ 定时任务已配置
- [ ] ✅ 任务可以自动执行
- [ ] ✅ 数据每日更新

### 文档和工具
- [ ] ✅ 所有文档已阅读
- [ ] ✅ 工具脚本可用
- [ ] ✅ 配置测试通过

## 📞 需要帮助？

### 检查这些资源
1. **README.md** - 完整文档
2. **QUICKSTART.md** - 快速指南
3. **logs/** - 日志文件
4. **PROJECT_STRUCTURE.md** - 项目结构

### 常见问题位置
- 安装问题 → README.md "故障排除"
- 配置问题 → QUICKSTART.md "常用配置"
- 运行问题 → logs/最新日志文件
- 任务问题 → Windows任务计划程序

---

**检查清单版本**: v1.0  
**最后更新**: 2026-02-09  
**适用项目版本**: v1.0.0

## 🎉 全部完成！

如果以上所有检查项都已完成，恭喜你！项目已成功部署并可以投入使用。

**下一步**:
- 等待明天凌晨2:00自动执行
- 或手动触发任务测试
- 定期检查数据和日志

**祝使用愉快！** 🚀
