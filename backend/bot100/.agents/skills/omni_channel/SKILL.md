---
name: omni_channel
description: "全渠道消息分发。将分析结果（图表、CSV 摘要、文字报告）推送到 Telegram Bot、飞书 Webhook、小红书图文。支持按平台自动适配内容格式。"
trigger: "on-demand | User says '分发结果', 'broadcast', '推送到飞书' | worker_daemon action='broadcast_findings'"
entry_point: "python3 src/broadcaster.py --channel <telegram|feishu|xhs|all> --content <file_or_text>"
outputs: "发送成功/失败状态回传"
dependencies: ["requests"]
env_vars: ["TG_BOT100_TOKEN", "FEISHU_WEBHOOK", "XHS_COOKIE"]
---

# Omni-Channel Broadcast Skill

## 概述
将 BOT100 的分析产出（ITS 图表、政策提取 CSV、文字摘要）分发到多个外部平台。

## 支持渠道

### 1. Telegram (绑定你自己的 Bot)
- **协议**: Telegram Bot API (`sendMessage` / `sendPhoto` / `sendDocument`)
- **格式适配**: 精简 Markdown 文字 + 关键图表（PNG）
- **配置**: 环境变量 `TG_BOT100_TOKEN`

### 2. 飞书 (Feishu/Lark)
- **协议**: Lark Open API Webhook (`POST /open-apis/bot/v2/hook/<id>`)
- **格式适配**: 结构化卡片消息（Interactive Card），含数据表格和按钮
- **配置**: 环境变量 `FEISHU_WEBHOOK` (webhook URL) 或 `FEISHU_APP_ID` + `FEISHU_APP_SECRET` (OpenAPI)

### 3. 小红书 (Xiaohongshu)
- **协议**: Creator Studio 自动化 (Playwright) 或非官方 API
- **格式适配**: 科普口吻正文 + 信息图封面（matplotlib 生成 → 裁剪为 3:4 比例）
- **配置**: 环境变量 `XHS_COOKIE` (登录态 cookie)

## 格式适配规则
| 平台 | 文字长度 | 图片 | 特殊要求 |
|------|---------|------|---------|
| Telegram | ≤4096 chars | PNG/JPG | Markdown 转义 |
| 飞书 | 卡片标题 ≤128 chars | 需先上传获取 image_key | JSON 卡片模板 |
| 小红书 | 500-1000 字 | 封面 3:4 比例 | 科普友好口吻 |

## 使用方法
```bash
source venv/bin/activate
# 发送到所有渠道
python3 src/broadcaster.py --channel all --text "政策分析结果..." --image data/reports/plot.png

# 仅发送到飞书
python3 src/broadcaster.py --channel feishu --text "药品集采政策 ITS 分析完成"
```

## 集成点
- 接收 `its_analysis` 输出的图表和回归报告
- 通过 `worker_daemon.py` 的 `broadcast_findings` action 统一调度
