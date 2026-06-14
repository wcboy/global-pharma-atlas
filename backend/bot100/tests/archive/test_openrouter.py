import os

import requests
from dotenv import load_dotenv

load_dotenv()

key = os.environ.get("OPENROUTER_API_KEY")
url = "https://openrouter.ai/api/v1/chat/completions"
prov = "北京"
payload = {
    "model": "perplexity/llama-3.1-sonar-small-128k-online",
    "messages": [
        {"role": "user", "content": f"搜索并定位【{prov}】省级医疗保障局关于'口腔种植体集中带量采购'的通知官方链接。只返回纯JSON格式，包含找到的最佳链接URL：{{\"url\": \"...\"}}"}
    ]
}
headers = {
    "Content-Type": "application/json",
    "Authorization": f"Bearer {key}"
}
resp = requests.post(url, json=payload, headers=headers)
print(resp.json())
