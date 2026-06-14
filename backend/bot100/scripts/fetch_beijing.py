"""One-off Beijing dental-implant policy fetcher via Lemon proxy.

Usage:
    LEMON_API_KEY=sk-xxx python scripts/fetch_beijing.py

The hard-coded key that used to live here has been rotated.
"""

from __future__ import annotations

import os
import sys

import requests

API_KEY = os.environ.get("LEMON_API_KEY", "").strip()
if not API_KEY:
    sys.exit("LEMON_API_KEY env var is required. Export it before running.")

url = "https://new.lemonapi.site/v1/chat/completions"
headers = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json",
}
data = {
    "model": "[L]gemini-2.5-pro-search",
    "messages": [
        {
            "role": "user",
            "content": (
                "请帮我搜索并提取北京市医保局2023年4月13日发布的《关于落实京津冀联盟口腔种植体系统集中"
                "带量采购和使用有关工作》的完整政策原文（网址为 https://ybj.beijing.gov.cn/zwgk/2020_zcfg/"
                "202304/t20230413_3054173.html 的内容）。请输出该政策的完整、详细的内容原文，不要做任何省略。"
            ),
        }
    ],
}

response = requests.post(url, headers=headers, json=data, timeout=120)
if response.status_code == 200:
    out_path = "projects/ievbp-dental-implant/data/raw/beijing/beijing.md"
    with open(out_path, "w") as f:
        f.write(response.json()["choices"][0]["message"]["content"])
    print(f"Successfully fetched and saved to {out_path}")
else:
    print(f"Error: {response.status_code}")
    print(response.text)
    sys.exit(1)
