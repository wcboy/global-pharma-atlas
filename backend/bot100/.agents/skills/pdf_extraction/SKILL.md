---
name: pdf_extraction
description: "从非结构化政策 PDF/Word 文档中提取结构化字段（金额、时间、主体、准入条件）。支持双轨模式：Vision-LLM（Gemini Pro 长上下文）和本地解析（pdfplumber/PyMuPDF）。"
trigger: "on-demand | User says '解析PDF', 'extract from PDF' | worker_daemon action='parse_pdf'"
entry_point: "python3 src/pdf_parser.py --input <file.pdf> [--mode llm|local] [--output data/parsed/]"
outputs: "data/parsed/{filename}.json | data/parsed/{filename}.csv"
dependencies: ["pdfplumber", "PyPDF2", "PyMuPDF", "openpyxl"]
---

# PDF Extraction Skill

## 概述
从政策 PDF、Word 等非结构化文档中提取关键属性字段，输出标准化 JSON/CSV。

## 双轨模式

### Track A: Vision-LLM 模式 (推荐)
- 将 PDF 页面转为图像，通过 Gemini Pro Vision 或类似长上下文模型提取语义化字段
- 适用于复杂排版、扫描件、含章节嵌套的法规文本
- Prompt 模板存于 `src/prompts/policy_extraction.txt`

### Track B: 本地解析模式
- 使用 pdfplumber 提取表格，PyMuPDF 提取文本块
- 适用于表格型政策文档（药品目录、价格清单）
- 正则 + 规则引擎提取关键字段

## 输出 Schema
```json
{
  "source_file": "policy_2024_01.pdf",
  "source_url": "https://...",
  "extracted_at": "2026-04-01T10:00:00",
  "fields": {
    "policy_title": "关于促进生物医药产业高质量发展的若干政策",
    "issuing_authority": "国务院办公厅",
    "issue_date": "2024-01-15",
    "effective_date": "2024-03-01",
    "support_amount": "最高500万元",
    "target_entities": ["创新药企业", "CRO/CDMO"],
    "key_requirements": ["GMP 认证", "III 期临床完成"]
  },
  "confidence": 0.92,
  "uncertain_fields": ["support_amount"]
}
```

## 集成点
- 接收 `policy_scraping` 输出的 PDF 原文件
- 输出 JSON 供 `its_analysis` 或 `doc_processing` 消费
- 提取失败时记录到 `memory/learnings/ERRORS.md`
