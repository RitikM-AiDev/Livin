import requests
from dotenv import load_dotenv
import os
import time
load_dotenv()
TOKEN = os.getenv("Telegram")
URL = f"https://api.telegram.org/bot{TOKEN}"
offset = 0
while True:
    response = requests.get(f"{URL}/getUpdates", params={"offset": offset, "timeout": 30}).json()
    for update in response["result"]:
        offset = update["update_id"] + 1
        if "message" not in update:
            continue
        message = update["message"]
        chat_id = message["chat"]["id"]
        text = message.get("text", "")
        print(text)
        requests.post(f"{URL}/sendMessage", json={"chat_id": chat_id, "text": f"Received: {text}"})