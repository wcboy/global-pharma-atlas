import json
import glob
import os

# One-off helper: parse search-result dumps (output.txt per step) into URLs.
# Point SEARCH_STEPS_DIR at the directory holding the per-step `output.txt` files.
steps_dir = os.environ.get("SEARCH_STEPS_DIR", "./search_steps")
files = glob.glob(os.path.join(steps_dir, "*", "output.txt"))
files.sort()

urls = []
for f in files:
    try:
        with open(f, 'r') as file:
            data = json.load(file)
            if 'organic' in data and len(data['organic']) > 0:
                urls.append(data['organic'][0]['link'])
    except Exception as e:
        pass

for u in urls:
    print(u)
