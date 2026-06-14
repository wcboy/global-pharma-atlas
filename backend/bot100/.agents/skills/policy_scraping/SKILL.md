---
name: policy_scraping
description: "政策网站自动化爬取。支持动态渲染页面（Playwright）和静态页面（requests/lxml），内建反爬策略（UA轮换、延迟、代理）。输出原始 HTML/PDF/TXT 到 data/ 目录。"
trigger: "on-demand | User says '爬取政策', 'scrape policy', '抓取XX网站' | worker_daemon action='scrape_policy'"
entry_point: "python3 src/scraper.py --url <URL> [--headless] [--output data/raw/]"
outputs: "data/raw/{domain}/{YYYY-MM-DD}_{filename}.{html|pdf|txt}"
dependencies: ["playwright", "playwright-stealth", "requests", "lxml", "beautifulsoup4"]
---

# Policy Scraping Skill

## 概述
从目标政策网站获取原始文档（HTML 页面、PDF 附件、Word 文档），支持 JavaScript 动态渲染和反爬虫对抗。

## 触发条件
1. **用户指令** — "帮我爬取XXX网站的政策文件"
2. **Ticket 派发** — `worker_daemon.py` 收到 `action="scrape_policy"`
3. **定时触发** — 配置 cron 后定期检查数据源更新

## 处理流程

### Step 1: 站点评估
```
评估维度:
  - 反爬等级: 低 (静态HTML) | 中 (JS渲染) | 高 (Cloudflare/验证码)
  - 数据格式: HTML表格 | PDF附件 | API接口
  - 更新频率: 实时 | 月度 | 季度 | 年度
```

### Step 2: 执行策略选择
| 站点类型 | 引擎 | 策略 |
|---------|------|------|
| 静态 HTML | requests + lxml | 直连解析 |
| JS 动态渲染 | Playwright (headless) | 等待渲染完成后提取 |
| 强反爬 | Scrapling (stealth) | UA/IP 轮换 + 延迟 |
| PDF 下载 | requests + 重定向跟踪 | 直接下载二进制文件 |

### Step 3: 输出规范
- 原文件存储: `data/raw/{domain}/{YYYY-MM-DD}_{slug}.{ext}`
- 元数据日志: `data/raw/scrape_log.json`
- 失败记录: 写入 `memory/learnings/ERRORS.md`

## 使用方法
```bash
# 爬取单个 URL
source venv/bin/activate
python3 src/scraper.py --url "https://example.gov/policy" --output data/raw/

# 批量爬取（从 URL 列表）
python3 src/scraper.py --urls-file data/url_list.txt --headless
```

## 集成点
- `worker_daemon.py` 中的 `scrape_policy` action
- 输出文件供 `pdf_extraction` 技能后续处理
