import requests

MINIMAX_API_KEY = "sk-cp-CUZ7Da4xkRFdM-I39oMQYH3PSR88IkhFZ5qg3vts9eYMQOWlVhuCzvgXeNLinAbAhzqD6kD_gYioJrgoPtR1eLUYHkyO2mTCIhPPB45yxYPbMzYqkzNmGHQ"
url = "https://api.minimax.chat/v1/text/chatcompletion_v2"
for m in ["MiniMax-Text-01", "abab6.5g-chat"]:
    print(m)
    payload = {
        "model": m,
        "messages": [{"role": "user", "content": "hello"}],
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {MINIMAX_API_KEY}"
    }
    resp = requests.post(url, json=payload, headers=headers)
    print(resp.json())
