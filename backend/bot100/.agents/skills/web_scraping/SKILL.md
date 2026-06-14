---
name: web_scraping
description: "深度网页爬取技能（基于 Scrapling 框架）。覆盖三级抓取策略（HTTP/动态渲染/隐身反爬）、Spider 并发爬虫、Cloudflare 绕过、自适应解析和 CLI 一键提取。触发词：'爬取网页', 'scrape website', '抓取数据', 'Cloudflare bypass', '写爬虫', '反爬'。"
trigger: "on-demand | User says '爬取', 'scrape', '抓取', '写爬虫', 'spider' | 目标站点含反爬保护 | policy_scraping 需要底层引擎支持"
entry_point: "scrapling extract <method> <url> <output> [options] | python3 src/scraper.py"
outputs: "data/raw/{domain}/*.{md|html|txt|json} | data/raw/scrape_log.json"
dependencies: ["scrapling>=0.4.2", "playwright", "playwright-stealth"]
---

# Web Scraping Skill (Scrapling-Powered)

> 本技能是 `policy_scraping` 的底层引擎层——`policy_scraping` 负责"抓什么"和"存哪里"的业务逻辑，本技能负责"怎么抓"的技术实现。

## Setup (首次)

```bash
# 在 BOT100 的 venv 中安装
source venv/bin/activate
pip install "scrapling[all]>=0.4.2"
scrapling install --force   # 下载浏览器依赖
```

> ⚠️ **macOS EPERM 修复**: 如果遇到 `mkdtemp 'operation not permitted'` 错误，在脚本顶部添加：
> ```python
> import os
> os.environ["TMPDIR"] = "/tmp"
> os.environ["TEMP"] = "/tmp"
> os.environ["TMP"] = "/tmp"
> ```

---

## 决策树：该用哪个 Fetcher

```
目标内容是否由 JavaScript 加载？
├── 否 → 使用 Fetcher (纯 HTTP，最快，5x 速度)
│   ├── 被拦截 / 返回空？
│   │   └── 升级到 DynamicFetcher
│   └── 成功 → 完成
└── 是
    ├── 有反爬保护？
    │   ├── 无 → DynamicFetcher
    │   └── 有 (Cloudflare / Turnstile / 验证码)
    │       └── StealthyFetcher + solve_cloudflare=True
    └── SPA 懒加载？
        └── DynamicFetcher + network_idle=True + wait_selector
```

---

## Pattern 1: 三级降级链 (Robust Fallback)

```python
from scrapling.fetchers import Fetcher, DynamicFetcher, StealthyFetcher

def smart_fetch(url, selector=None):
    """Level 1 → 2 → 3 自动降级。"""
    # Level 1: 纯 HTTP (最快)
    try:
        page = Fetcher.get(url, stealthy_headers=True)
        if page.status == 200 and len(page.body) > 500:
            return page.css(selector) if selector else page
    except Exception:
        pass

    # Level 2: 浏览器渲染
    try:
        page = DynamicFetcher.fetch(url, network_idle=True)
        if page.status == 200:
            return page.css(selector) if selector else page
    except Exception:
        pass

    # Level 3: 隐身模式 (Cloudflare bypass)
    page = StealthyFetcher.fetch(url, solve_cloudflare=True)
    return page.css(selector) if selector else page
```

## Pattern 2: Session 复用批量爬取

```python
from scrapling.fetchers import FetcherSession

# 复用 TCP/TLS 连接 → 同域名 3-5x 加速
with FetcherSession(impersonate='chrome') as session:
    urls = [f"https://example.gov/policy/page/{i}" for i in range(1, 50)]
    for url in urls:
        page = session.get(url, stealthy_headers=True)
        data = page.css('.policy-content::text').getall()
        # process data...
```

## Pattern 3: Cloudflare 绕过 (验证配方)

```python
from scrapling.fetchers import StealthyFetcher

page = StealthyFetcher.fetch(
    'https://protected-policy-site.gov',
    solve_cloudflare=True,
    headless=True,
    block_webrtc=True,       # 防止 WebRTC 泄露 IP
    hide_canvas=False,        # Canvas 噪声本身可被检测——保持 False
    allow_webgl=True,         # 禁用 WebGL 是 WAF 红旗
)
```

## Pattern 4: Spider 并发爬虫 (政策文档批量采集)

```python
from scrapling.spiders import Spider, Response

class PolicySpider(Spider):
    name = "policy_docs"
    start_urls = ["https://example.gov/policies/"]
    concurrent_requests = 5
    download_delay = 1.5  # 礼貌爬取：1.5s 间隔

    async def parse(self, response: Response):
        for item in response.css('.policy-item'):
            yield {
                "title": item.css('h3::text').get(),
                "date": item.css('.date::text').get(),
                "url": response.urljoin(item.css('a::attr(href)').get()),
                "pdf_link": response.urljoin(item.css('a.pdf::attr(href)').get()),
            }
        # 翻页
        next_btn = response.css('.pagination .next a')
        if next_btn:
            yield response.follow(next_btn[0].attrib['href'])

# 支持 Ctrl+C 暂停 / 恢复
result = PolicySpider(crawldir="./crawl_data").start()
result.items.to_json("data/raw/policies.json")
```

## Pattern 5: 多 Session 混合爬取

```python
from scrapling.spiders import Spider, Request, Response
from scrapling.fetchers import FetcherSession, AsyncStealthySession

class HybridPolicySpider(Spider):
    name = "hybrid_policy"
    start_urls = ["https://example.gov/"]

    def configure_sessions(self, manager):
        manager.add("fast", FetcherSession(impersonate="chrome"))
        manager.add("stealth", AsyncStealthySession(headless=True), lazy=True)

    async def parse(self, response: Response):
        for link in response.css('a::attr(href)').getall():
            if "cloudflare" in link or "protected" in link:
                yield Request(link, sid="stealth")  # 路由到隐身 session
            else:
                yield Request(link, sid="fast", callback=self.parse)
```

---

## CLI 一键提取 (无需写代码)

```bash
# 快速抓取文档为 Markdown
scrapling extract get "https://docs.gov.cn/policy" policy.md

# CSS 选择器精确提取
scrapling extract get "https://news.gov.cn" article.md -s "article .content"

# JS 动态渲染页面
scrapling extract fetch "https://spa-site.gov/data" data.md --network-idle

# Cloudflare 保护站点
scrapling extract stealthy-fetch "https://protected.gov" out.md --solve-cloudflare

# 调试模式：可视化浏览器
scrapling extract fetch "https://example.gov" page.md --no-headless --network-idle
```

---

## MCP Server 集成 (可选)

Scrapling 内建 MCP Server：

```json
// BOT100 的 MCP 配置
{
  "mcpServers": {
    "scrapling": {
      "command": "/path/to/scrapling",
      "args": ["mcp"]
    }
  }
}
```

| 场景 | MCP Tool | 关键参数 |
|------|----------|---------|
| 静态页面 | `get` | `css_selector`, `extraction_type` |
| 批量静态 | `bulk_get` | `urls` (list) |
| JS 渲染 | `fetch` | `network_idle=true`, `wait_selector` |
| Cloudflare 防护 | `stealthy_fetch` | `solve_cloudflare=true` |

> **Token 优化**: 始终设置 `css_selector` — 减少 80-95% 返回内容。

---

## 常见陷阱与修复

| 陷阱 | 症状 | 修复 |
|------|------|------|
| 超时太短 | `TimeoutError` | `DynamicFetcher.fetch(url, timeout=60000)` |
| JS 内容缺失 | HTML 到手但数据空 | `network_idle=True` 或 `wait_selector=".data"` |
| Cloudflare 循环 | 持续显示验证页面 | 用 `StealthyFetcher` 而非 `DynamicFetcher` |
| Bot 检测 | 403 / 验证码 | `stealthy_headers=True` + `impersonate='firefox'` |
| macOS EPERM | `mkdtemp`: operation not permitted | `os.environ["TMPDIR"] = "/tmp"` |
| 内存泄漏 | RAM 随页面增长 | 使用 Session 上下文管理器 + `max_pages` |
| HTTP/3 冲突 | 连接错误 | 不要同时使用 `http3=True` 和 `impersonate` |

## 性能调优

1. **`disable_resources=True`** — 阻止字体/图片/CSS，文本爬取 2-3x 加速
2. **`real_chrome=True`** — 用本机 Chrome，比 Chromium 更难被检测
3. **`concurrent_requests`** — 礼貌爬取 3-5，高速 10-20
4. **`use_uvloop=True`** — 异步性能提升 20-30%
5. **`FetcherSession`** — 同域名 TCP/TLS 复用 3-5x 加速

## 集成点

- 被 `policy_scraping` 技能调用作为底层引擎
- 通过 `chrome_cdp_bridge` 技能实现与 Chrome DevTools MCP 的协作
- 失败时触发 `self_iteration` 技能记录错误并尝试修复
