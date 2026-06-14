import json
import glob
import re
import os

# One-off helper: parse search-result dumps (output.txt per step) into a
# region -> best-URL map. Point SEARCH_STEPS_DIR at the directory holding the
# per-step `output.txt` files.
steps_dir = os.environ.get("SEARCH_STEPS_DIR", "./search_steps")
files = glob.glob(os.path.join(steps_dir, "*", "output.txt"))

regions = [
  { 'en': 'beijing', 'zh': '北京' }, { 'en': 'tianjin', 'zh': '天津' }, { 'en': 'hebei', 'zh': '河北' },
  { 'en': 'shanxi', 'zh': '山西' }, { 'en': 'neimenggu', 'zh': '内蒙古' }, { 'en': 'liaoning', 'zh': '辽宁' },
  { 'en': 'jilin', 'zh': '吉林' }, { 'en': 'heilongjiang', 'zh': '黑龙江' }, { 'en': 'shanghai', 'zh': '上海' },
  { 'en': 'jiangsu', 'zh': '江苏' }, { 'en': 'zhejiang', 'zh': '浙江' }, { 'en': 'anhui', 'zh': '安徽' },
  { 'en': 'fujian', 'zh': '福建' }, { 'en': 'jiangxi', 'zh': '江西' }, { 'en': 'shandong', 'zh': '山东' },
  { 'en': 'henan', 'zh': '河南' }, { 'en': 'hubei', 'zh': '湖北' }, { 'en': 'hunan', 'zh': '湖南' },
  { 'en': 'guangdong', 'zh': '广东' }, { 'en': 'guangxi', 'zh': '广西' }, { 'en': 'hainan', 'zh': '海南' },
  { 'en': 'chongqing', 'zh': '重庆' }, { 'en': 'sichuan', 'zh': '四川' }, { 'en': 'guizhou', 'zh': '贵州' },
  { 'en': 'yunnan', 'zh': '云南' }, { 'en': 'xizang', 'zh': '西藏' }, { 'en': 'shaanxi', 'zh': '陕西' },
  { 'en': 'gansu', 'zh': '甘肃' }, { 'en': 'qinghai', 'zh': '青海' }, { 'en': 'ningxia', 'zh': '宁夏' },
  { 'en': 'xinjiang', 'zh': '新疆' }, { 'en': 'xinjiang_bingtuan', 'zh': '兵团' }
]

out = {}
for r in regions:
    out[r['en']] = None

global_org = []
for f in files:
    try:
        with open(f, 'r') as file:
            data = json.load(file)
            if 'organic' in data:
                global_org.extend(data['organic'])
    except Exception:
        pass

for r in regions:
    zh = r['zh']
    best_link = None
    for item in global_org:
        title = item.get('title', '')
        snippet = item.get('snippet', '')
        link = item.get('link', '')
        if zh in title or zh in snippet:
            if 'gov.cn' in link:
                best_link = link
                break
    if not best_link:
        for item in global_org:
            title = item.get('title', '')
            snippet = item.get('snippet', '')
            link = item.get('link', '')
            if zh in title or zh in snippet:
                best_link = link
                break
    out[r['en']] = best_link

import os
from pathlib import Path
_bot_root = Path(os.environ.get("BOT100_HOME") or Path(__file__).resolve().parents[1])
with open(_bot_root / 'projects/ievbp-dental-implant/scripts/urls.json', 'w') as outf:
    json.dump(out, outf, ensure_ascii=False, indent=2)

print("Parsed and written to urls.json")
