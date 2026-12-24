import json
import os
import sys
import threading
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(PROJECT_ROOT / ".env", override=True)

TOKEN = os.getenv("Telegram") or os.getenv("TELEGRAM_BOT_TOKEN")
if not TOKEN:
    raise ValueError("Telegram bot token not found in .env (expected 'Telegram' or 'TELEGRAM_BOT_TOKEN')")

URL = f"https://api.telegram.org/bot{TOKEN}"
SERVER_URL = os.getenv("LIVIN_SERVER_URL", "http://127.0.0.1:8000").rstrip("/")

chat_conversations: dict[int, str] = {}
active_runs: dict[int, str] = {}


def send_telegram_message(chat_id: int, text: str) -> None:
    content = str(text or "").strip() or "Done."
    for start in range(0, len(content), 4000):
        chunk = content[start:start + 4000]
        try:
            resp = requests.post(
                f"{URL}/sendMessage",
                json={"chat_id": chat_id, "text": chunk},
                timeout=15,
            )
            if not resp.ok:
                print(f"Telegram sendMessage failed ({resp.status_code}): {resp.text}")
        except Exception as exc:
            print(f"Failed to send Telegram message: {exc}")


def _run_via_server(chat_id: int, text: str) -> None:
    convo_id = chat_conversations.get(chat_id)
    if not convo_id:
        res = requests.post(
            f"{SERVER_URL}/api/conversations",
            json={"title": f"Telegram: {text[:32]}"},
            timeout=10,
        )
        res.raise_for_status()
        convo_id = res.json()["id"]
        chat_conversations[chat_id] = convo_id

    msg_res = requests.post(
        f"{SERVER_URL}/api/conversations/{convo_id}/messages",
        json={"content": text, "maxCycles": 100},
        timeout=10,
    )
    if msg_res.status_code == 404:
        res = requests.post(
            f"{SERVER_URL}/api/conversations",
            json={"title": f"Telegram: {text[:32]}"},
            timeout=10,
        )
        res.raise_for_status()
        convo_id = res.json()["id"]
        chat_conversations[chat_id] = convo_id
        msg_res = requests.post(
            f"{SERVER_URL}/api/conversations/{convo_id}/messages",
            json={"content": text, "maxCycles": 100},
            timeout=10,
        )
    msg_res.raise_for_status()
    run_id = msg_res.json()["runId"]
    active_runs[chat_id] = run_id
    print(f"[Telegram {chat_id}] Started run {run_id}")

    final_status = "completed"
    final_message = ""
    last_reason = ""
    try:
        with requests.get(
            f"{SERVER_URL}/api/runs/{run_id}/events",
            stream=True,
            timeout=300,
        ) as stream:
            for raw_line in stream.iter_lines(decode_unicode=True):
                if not raw_line or not raw_line.startswith("data: "):
                    continue
                ev = json.loads(raw_line[6:])
                etype = ev.get("type")
                if etype == "plan":
                    res = ev.get("result") or {}
                    if res.get("reason"):
                        last_reason = res["reason"]
                elif etype in ("completed", "stopped"):
                    if ev.get("message"):
                        final_message = ev["message"]
                    if ev.get("reason"):
                        last_reason = ev["reason"]
                elif etype == "done":
                    final_status = ev.get("status", final_status)
                    final_message = ev.get("message") or final_message or last_reason
                    break
    finally:
        active_runs.pop(chat_id, None)

    body = final_message or last_reason or "Task finished."
    if final_status == "completed":
        reply = f"✅ Completed:\n\n{body}"
    else:
        reply = f"[{final_status.upper()}]\n\n{body}"
    print(f"[Telegram {chat_id}] {reply}")
    send_telegram_message(chat_id, reply)


def _run_direct(chat_id: int, text: str) -> None:
    import llm_

    outcome = llm_.automation(task=text)
    status = (outcome or {}).get("status", "completed")
    message = (outcome or {}).get("message", "Task finished.")
    if status == "completed":
        send_telegram_message(chat_id, f"✅ Completed:\n\n{message}")
    else:
        send_telegram_message(chat_id, f"[{status.upper()}]\n\n{message}")


def handle_task(chat_id: int, text: str) -> None:
    send_telegram_message(chat_id, f"Executing: {text}")
    try:
        _run_via_server(chat_id, text)
    except requests.RequestException as exc:
        print(f"[Telegram {chat_id}] Server unavailable ({exc}); running directly...")
        try:
            _run_direct(chat_id, text)
        except Exception as inner_exc:
            print(f"[Telegram {chat_id}] Direct run error: {inner_exc}")
            send_telegram_message(chat_id, f"[ERROR] {inner_exc}")
    except Exception as exc:
        print(f"[Telegram {chat_id}] Task error: {exc}")
        send_telegram_message(chat_id, f"[ERROR] {exc}")


def main() -> None:
    offset = 0
    print("Telegram bot polling started...")
    while True:
        try:
            resp = requests.get(
                f"{URL}/getUpdates",
                params={"offset": offset, "timeout": 30},
                timeout=40,
            ).json()
        except Exception as exc:
            print(f"Telegram polling error: {exc}")
            time.sleep(3)
            continue

        for update in resp.get("result", []):
            offset = update["update_id"] + 1
            message = update.get("message")
            if not message:
                continue
            chat_id = message["chat"]["id"]
            text = (message.get("text") or "").strip()
            if not text:
                continue

            print(f"[Telegram {chat_id}] {text}")
            if text.lower() == "/new":
                chat_conversations.pop(chat_id, None)
                send_telegram_message(chat_id, "Started a new conversation.")
                continue
            if text.lower() == "/stop":
                run_id = active_runs.get(chat_id)
                if run_id:
                    try:
                        requests.post(f"{SERVER_URL}/api/runs/{run_id}/stop", timeout=5)
                        send_telegram_message(chat_id, "Stopping current task...")
                    except Exception as exc:
                        send_telegram_message(chat_id, f"Could not stop: {exc}")
                else:
                    send_telegram_message(chat_id, "No active task running.")
                continue

            threading.Thread(target=handle_task, args=(chat_id, text), daemon=True).start()


if __name__ == "__main__":
    main()
