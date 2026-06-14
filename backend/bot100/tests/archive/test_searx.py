import requests


def search(prov):
    query = f"口腔种植体 集中带量采购 医疗保障局 site:gov.cn {prov}"
    url = "https://searx.be/search"
    params = {
        'q': query,
        'format': 'json'
    }
    try:
        resp = requests.get(url, params=params, timeout=10)
        print(resp.json()['results'][0]['url'])
    except Exception as e:
        print("Failed:", e)

search('北京')
