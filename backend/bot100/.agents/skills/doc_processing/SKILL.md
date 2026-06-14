---
name: doc_processing
description: "多格式文档读取与处理（PDF/DOCX/XLSX/CSV/JSON/HTML/TXT/MD）。提供统一的 Python API 进行文件加载、文本提取、关键词搜索和结构概览。"
trigger: "on-demand | 需要读取任意格式文件内容时自动使用"
entry_point: "python3 -c 'from src.tools_io import DataStorage; ...'"
python_api:
  module: src.tools_io
  class: DataStorage
  methods: [read_json, write_json, write_csv]
supported_formats: [.pdf, .docx, .xlsx, .xls, .csv, .txt, .md, .json, .jsonl, .html]
outputs: "str (text content) | dict (parsed data) | DataFrame"
dependencies: ["pdfplumber", "PyPDF2", "openpyxl", "pandas"]
---

# Document Processing Skill

## 概述
提供统一的多格式文档读取接口，使 BOT100 能够处理所有常见的政策文档格式。基于已部署的 `src/tools_io.py` DataStorage 类提供安全的文件 I/O。

## 支持格式

| 格式 | 引擎 | 读取能力 | 写入能力 |
|------|------|---------|---------|
| `.csv` | pandas | ✅ DataFrame | ✅ DictWriter |
| `.json` | json | ✅ dict/list | ✅ indent=2 |
| `.xlsx` | openpyxl + pandas | ✅ 多 Sheet | ❌ |
| `.pdf` | pdfplumber / PyMuPDF | ✅ 文本+表格 | ❌ |
| `.docx` | python-docx | ✅ 段落+表格 | ❌ |
| `.html` | BeautifulSoup + lxml | ✅ 文本提取 | ❌ |
| `.txt/.md` | 内置 open() | ✅ 纯文本 | ✅ |

## Python API
```python
from src.tools_io import DataStorage

# JSON 读写
data = DataStorage.read_json("policy_results.json")
DataStorage.write_json("output.json", {"key": "value"})

# CSV 写入
DataStorage.write_csv("summary.csv", [{"col1": "v1", "col2": "v2"}])
```

## 安全机制
- 所有文件操作强制限定在 `data/` 目录内（`_secure_path` 防目录穿越）
- 写入操作自动创建目标目录

## 集成点
- 被所有其他技能调用进行数据持久化
- `worker_daemon.py` 通过此技能读写中间数据
