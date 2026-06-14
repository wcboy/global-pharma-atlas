---
name: chrome_cdp_bridge
description: "Chrome DevTools Protocol (CDP) 远程调试桥接指南。指导用户开启 Chrome 远程调试端口，用于 MCP chrome-devtools 工具链、Playwright connectOverCDP、以及 Scrapling real_chrome 模式的底层连接。触发词：'Chrome 远程调试', 'CDP 连接', 'remote debugging', 'MCP chrome', '开启调试端口', 'chrome://inspect'。"
trigger: "on-demand | User says 'Chrome 远程调试', 'CDP 连接', '开启调试端口' | 首次使用 MCP chrome-devtools 工具 | Playwright connectOverCDP 连接失败"
entry_point: "用户手动操作 Chrome + Agent 指导"
outputs: "ws://127.0.0.1:9222/devtools/browser/<id> (WebSocket 调试端点)"
dependencies: []
---

# Chrome CDP Bridge — 远程调试桥接指南

## 概述

Chrome DevTools Protocol (CDP) 是 Chrome/Chromium 浏览器提供的远程调试协议。通过开启 CDP 端口，BOT100 可以：

1. **MCP chrome-devtools**: 直接使用 `take_snapshot`, `click`, `fill`, `evaluate_script` 等工具操控页面
2. **Playwright connectOverCDP**: Python 自动化脚本连接到已有的 Chrome 实例
3. **Scrapling real_chrome**: 使用用户本机已登录的 Chrome，继承真实 session/cookie

这三者共享同一个 CDP 连接，但**不能同时操作同一个 page**。

---

## 🌟 Step 0: IDE 内置浏览器配置最佳实践 (防反爬 & 进程防死锁)

当新设备上安装并使用 Antigravity IDE / BOT100 时，**强烈推荐**在 IDE 的 `Advanced` 设置中进行以下预配置，以提升自动化爬虫体验（大幅降低 403 频率）并彻底解决与本地日常浏览器的冲突锁死现象：

在 **IDE -> Settings -> Advanced** 菜单中：
1. **Chrome Binary Path**：填写本机原生安装路径（例 macOS：`/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`）。
   - *原理*：利用官方原生 Chrome 完整的指纹、解码器和私有组件，极大增强真实度应对 Cloudflare/Akamai 等反爬检测，且能避开随用随下的沙盒写缓存问题，秒杀被剥离的测试版 Chromium。
2. **Browser User Profile Path**：设定为一个专属隔离数据目录（例：`~/.gemini/antigravity-scraper-profile` 或 `~/.chrome-scraper-profile`）。
   - *原理*：物理隔离系统。让爬虫能与你日常主力使用的 Chrome 做到同开同用，不仅绝对不会再报错“进程已锁定”，并且独立登录后（切记**绝不要**开启此配置里的 Google 全自动数据同步）还能彻底规避云端插件下载后干扰底层执行流。
3. **Browser CDP Port**：填写端口（默认 `9222`，易冲突时则填如 `9224` 等自定义安全端口）。

> [!TIP]
> 提示用户：如果之后在处理复杂站点或者 Playwright/Scrapling 爬虫里遇到了 `mkdtemp operation not permitted` EPERM 权限报错，换用这套**原生+隔离专属配置**一般能从根本上药到病除。

---

## 🔧 Step 1: 启动 Chrome 远程调试端口

### 方法 A: 命令行启动 Chrome (推荐)

```bash
# macOS
/Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome \
  --remote-debugging-port=9222 \
  --user-data-dir="/tmp/chrome-debug-profile"
```

> ⚠️ **注意**: `--user-data-dir` 如果指定一个新目录则启动干净的 Chrome 实例（无登录态）。
> 如果需要继承已有的 Chrome profile（含 cookie/登录态），请使用用户默认 profile 路径：
> ```bash
> # 使用默认 profile（继承所有登录态）
> /Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome \
>   --remote-debugging-port=9222
> ```

### 方法 B: 手动在已运行的 Chrome 中确认远程调试

如果 Chrome 已经在运行，且你不想关闭重启，可以通过以下方式确认调试端口是否已开启：

1. 在 Chrome 地址栏输入: **`chrome://inspect/#devices`**
2. 如果看到 **"Discover network targets"** 选项勾选，点击 **"Configure..."**
3. 添加 `localhost:9222`
4. 你会看到已打开的 tab 列表

> 🔴 **关键**: 如果在 `chrome://inspect` 中看不到任何 target，说明 Chrome **不是**以 `--remote-debugging-port` 启动的。你必须**关闭所有 Chrome 窗口**，然后用方法 A 重新启动。

---

## 🔧 Step 2: 验证 CDP 端口可用

```bash
# 检查端口是否监听
lsof -i :9222

# 获取调试端点信息 (应返回 JSON)
curl -s http://127.0.0.1:9222/json/version

# 预期输出:
# {
#   "Browser": "Chrome/136.0.6778.70",
#   "Protocol-Version": "1.3",
#   "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/browser/xxxxxx"
# }
```

如果 `curl` 返回 `Connection refused`，请确认：
- Chrome 确实以 `--remote-debugging-port=9222` 启动
- 没有防火墙阻止 localhost:9222
- 没有其他进程占用 9222 端口

---

## 🔧 Step 3: 连接方式

### 方式 1: MCP chrome-devtools (Agent 直接操控)

当 Chrome 以 CDP 模式运行后，MCP chrome-devtools 服务器可以直接连接。在 Antigravity / OpenClaw 中，chrome-devtools MCP 已预配置，Agent 可以直接使用以下工具：

```
mcp_chrome-devtools_navigate_page   → 导航到 URL
mcp_chrome-devtools_take_snapshot   → 获取页面 A11y 树
mcp_chrome-devtools_click           → 点击元素
mcp_chrome-devtools_fill            → 填充表单
mcp_chrome-devtools_evaluate_script → 执行 JavaScript
mcp_chrome-devtools_take_screenshot → 截图
```

### 方式 2: Playwright connectOverCDP (Python 脚本)

```python
import os
# macOS EPERM 修复 — 必须放在 import playwright 之前
os.environ["TMPDIR"] = "/tmp"
os.environ["TEMP"] = "/tmp"
os.environ["TMP"] = "/tmp"

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    # 连接到已运行的 Chrome 实例
    browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    
    # 获取已有的页面或新建
    default_context = browser.contexts[0]
    page = default_context.pages[0] if default_context.pages else default_context.new_page()
    
    page.goto("https://target-policy-site.gov")
    content = page.content()
    print(f"Page title: {page.title()}")
```

### 方式 3: Scrapling real_chrome 模式

```python
from scrapling.fetchers import DynamicFetcher

# real_chrome=True 会自动查找并使用本机安装的 Chrome
page = DynamicFetcher.fetch(
    "https://example.gov/policy",
    real_chrome=True,      # 使用本机 Chrome 而非内置 Chromium
    network_idle=True
)
data = page.css('.policy-content::text').getall()
```

---

## 🛡️ 安全注意事项

> [!WARNING]
> CDP 远程调试端口是一个**完全控制 Chrome 浏览器的后门**。绝对不要：
> - 将调试端口暴露到 0.0.0.0 (监听所有接口)
> - 在不受信任的网络中开启调试
> - 长时间保持调试端口开启但不使用

### 推荐安全配置

```bash
# ✅ 仅监听 localhost (默认行为)
--remote-debugging-port=9222

# ❌ 绝不做这个 (暴露到外网)
--remote-debugging-port=9222 --remote-debugging-address=0.0.0.0
```

### 使用后关闭

```bash
# 关闭带调试端口的 Chrome 实例
pkill -f "remote-debugging-port=9222"
```

---

## 🔀 三种连接方式的选择

| 场景 | 推荐方式 | 理由 |
|------|---------|------|
| Agent 交互式操控页面 | MCP chrome-devtools | 无需写代码，直接工具调用 |
| 批量政策爬取脚本 | Playwright connectOverCDP | Python 脚本化，可循环 |
| 需要真实浏览器指纹 | Scrapling real_chrome | 最难被反爬检测 |
| 需要已登录的 session | Playwright / 方法 A (默认 profile) | 继承 cookie |
| 调试 DOM 选择器 | MCP chrome-devtools snapshot | 查看 A11y 树 |

---

## 故障排查

| 问题 | 症状 | 解决 |
|------|------|------|
| 端口未开启 | `Connection refused` | 确认 Chrome 以 `--remote-debugging-port=9222` 启动 |
| 端口被占用 | `Address already in use` | `lsof -i :9222` 查看占用进程，`kill <PID>` |
| EPERM 错误 | `mkdtemp: operation not permitted` | 设置 `TMPDIR=/tmp` 环境变量 |
| MCP 无法连接 | `No browser found` | 确认 Chrome 正在运行且端口正确 |
| 页面列表为空 | `chrome://inspect` 无 target | Chrome 必须重启并带 `--remote-debugging-port` 参数 |
| connectOverCDP 超时 | Playwright timeout | 检查是否有多个 Chrome 实例冲突 |

## 集成点

- 为 `web_scraping` 技能提供 `real_chrome` 模式的底层连接
- 为 `policy_scraping` 提供需要登录态的站点访问能力
- MCP chrome-devtools 工具链的前置依赖
