---
name: mineru_parser
description: MinerU API 高保真文档提取与清洗工具链，解决复杂网页与 PDF 的版面问题并将文件转化为 Markdown。
---

# MinerU 高保真文档处理技能 (MinerU Parser)

## 技能背景
本技能封装了基于 MinerU 的前沿文档理解能力。通过连接官方提供的 API 接口，实现以下目标：
1. **纯净网页爬壳**（`MinerU-HTML` 模型）：针对政府/企业官网，滤除页面上的 CSS、广告、侧边导航，直接生成纯净的结构化 Markdown。
2. **多模态清洗**（`vlm` 模型）：对 PDF、DOCX 或图像类政策文件，保留原有目录、特殊表格与签章，高保真还原为文本。
3. **附件深度提取向下兼容**：分析获取下来的文献包含的独立附件并能够自动递归下载与二级解析。

## 使用场景与触发条件
- 当需要深度且高度净化的目标站文章或政策，而无需页面冗杂元素时。
- `解析pdf`，`转换markdown`，`从链接抽取正文`，`图片OCR`，`解析政策文件` 等需求。

## 如何使用此技能

由于包含 API Token 配置，建议直接调用底层封装的类对象 `MinerUAdvancedParser`：

```python
import sys
import os
sys.path.append(os.path.abspath("./.agents/skills/mineru_parser/scripts"))
from mineru_advanced_parser import MinerUAdvancedParser

token = os.getenv("MINERU_TOKEN", "YOUR_TOKEN_HERE")
parser = MinerUAdvancedParser(token)

# 方式一：传入网页 URL，模型将自动发起后台清洗任务，提取纯净正文
result = parser.extract_from_url("https://example.com/policy", model_version="MinerU-HTML")
if result and "full_zip_url" in result:
    parser.download_zip_and_extract_md(result["full_zip_url"], "output/", "policy")

# 方式二：本地非结构化文件上传，异步转换为 Markdown
file_result = parser.extract_from_local_file("/path/to/local/policy.pdf", model_version="vlm")
```
