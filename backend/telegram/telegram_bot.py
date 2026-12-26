import json
import os
import sys
import threading
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(PROJECT_ROOT / ".env", override=True)

try:
    from setup_store import get_telegram_token
    _stored_tg_token = get_telegram_token()
except Exception:
    _stored_tg_token = None

TOKEN = _stored_tg_token or os.getenv("Telegram") or os.getenv("TELEGRAM_BOT_TOKEN")
if not TOKEN:
    raise ValueError(
        "Telegram bot token not found in .livin_data/config.json or .env "
        "(expected 'Telegram' or 'TELEGRAM_BOT_TOKEN')"
    )

URL = f"https://api.telegram.org/bot{TOKEN}"
SERVER_URL = os.getenv("LIVIN_SERVER_URL", "http://127.0.0.1:47321").rstrip("/")
_LOCAL_HTTP = requests.Session()
_LOCAL_HTTP.trust_env = False

chat_conversations: dict[int, str] = {}
active_runs: dict[int, str] = {}
direct_stop_events: list[threading.Event] = []
stop_lock = threading.RLock()


def _verify_bot_token() -> None:
    try:
        resp = requests.get(f"{URL}/getMe", timeout=15)
        resp.raise_for_status()
        data = resp.json()
        if data.get("ok"):
            bot = data.get("result", {})
            print(f"Telegram connected: @{bot.get('username')} ({bot.get('first_name')})")
        else:
            print(f"Telegram getMe warning: {data}")
    except requests.RequestException as exc:
        print(f"Telegram token verification failed: {exc}")


def _cancel_all_tasks(chat_id: int | None = None) -> None:
    try:
        _LOCAL_HTTP.post(f"{SERVER_URL}/api/runs/stop-all", timeout=5)
    except Exception as exc:
        print(f"[Telegram] stop-all request failed: {exc}")
    with stop_lock:
        for ev in list(direct_stop_events):
            ev.set()
        direct_stop_events.clear()
    if chat_id is not None:
        active_runs.pop(chat_id, None)
    else:
        active_runs.clear()


def _wait_for_server(retries: int = 8, delay: float = 0.5) -> bool:
    for _ in range(retries):
        try:
            r = requests.get(f"{SERVER_URL}/api/status", timeout=2)
            if r.ok:
                return True
        except requests.RequestException:
            time.sleep(delay)
    return False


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
        except requests.RequestException as exc:
            print(f"Failed to send Telegram message: {exc}")


def send_telegram_photo_proof(chat_id: int, caption: str) -> bool:
    """Capture a fresh in-memory screenshot and send it to Telegram as proof."""
    try:
        from tools import screenshot as capture_png
        png_bytes = capture_png(region=None, save_path=None)
        if not png_bytes:
            return False
        short_caption = str(caption or "Done.").strip()[:1000]
        resp = requests.post(
            f"{URL}/sendPhoto",
            data={"chat_id": chat_id, "caption": short_caption},
            files={"photo": ("proof.png", png_bytes, "image/png")},
            timeout=25,
        )
        return resp.ok
    except Exception as exc:
        print(f"Failed to send Telegram proof screenshot: {exc}")
        return False


def _run_via_server(chat_id: int, text: str) -> None:
    if not _wait_for_server():
        raise requests.ConnectionError(f"Backend server unreachable at {SERVER_URL}")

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
        if active_runs.get(chat_id) == run_id:
            active_runs.pop(chat_id, None)

    body = final_message or last_reason or "Your task is done."
    if final_status == "completed":
        reply = f"✅ Done: {body}"
        if not send_telegram_photo_proof(chat_id, reply):
            send_telegram_message(chat_id, reply)
    elif final_status == "stopped":
        reply = "■ Task stopped."
        send_telegram_message(chat_id, reply)
    else:
        reply = f"⚠ Could not finish: {body}"
        send_telegram_message(chat_id, reply)
    print(f"[Telegram {chat_id}] {reply}")
    try:
        _LOCAL_HTTP.post(
            f"{SERVER_URL}/api/telegram/incoming",
            json={"chatId": chat_id, "text": reply},
            timeout=2,
        )
    except requests.RequestException:
        pass


def _run_direct(chat_id: int, text: str, stop_event: threading.Event) -> None:
    import llm_

    outcome = llm_.automation(task=text, stop_event=stop_event)
    status = (outcome or {}).get("status", "completed")
    message = (outcome or {}).get("message", "Task finished.")
    if status == "completed":
        reply = f"✅ Done: {message}"
        if not send_telegram_photo_proof(chat_id, reply):
            send_telegram_message(chat_id, reply)
    elif status == "stopped":
        send_telegram_message(chat_id, "■ Task stopped.")
    else:
        send_telegram_message(chat_id, f"⚠ Could not finish: {message}")


def handle_task(chat_id: int, text: str, stop_event: threading.Event) -> None:
    send_telegram_message(chat_id, "Working on it...")
    try:
        _run_via_server(chat_id, text)
    except requests.RequestException as exc:
        print(f"[Telegram {chat_id}] Server unavailable ({exc}); running directly...")
        try:
            _run_direct(chat_id, text, stop_event=stop_event)
        except Exception as inner_exc:
            print(f"[Telegram {chat_id}] Direct run error: {inner_exc}")
            send_telegram_message(chat_id, f"[ERROR] {inner_exc}")
    except Exception as exc:
        print(f"[Telegram {chat_id}] Task error: {exc}")
        send_telegram_message(chat_id, f"[ERROR] {exc}")
    finally:
        with stop_lock:
            if stop_event in direct_stop_events:
                direct_stop_events.remove(stop_event)


def main() -> None:
    _verify_bot_token()
    offset = 0
    print("Telegram bot polling started...")
    while True:
        try:
            response = requests.get(
                f"{URL}/getUpdates",
                params={"offset": offset, "timeout": 30},
                timeout=40,
            )
            response.raise_for_status()
            for update in response.json().get("result", []):
                offset = update["update_id"] + 1
                message = update.get("message", {})
                if "text" not in message:
                    continue
                text = (message.get("text") or "").strip()
                if not text:
                    continue
                chat_id = message["chat"]["id"]
                print("Chat ID:", chat_id)
                print("Message:", text)
                try:
                    requests.post(
                        f"{SERVER_URL}/api/telegram/incoming",
                        json={"chatId": chat_id, "text": text},
                        timeout=2,
                    )
                except requests.RequestException:
                    pass

                if text.lower() == "/new":
                    chat_conversations.pop(chat_id, None)
                    send_telegram_message(chat_id, "Started a new conversation.")
                    continue
                if text.lower() == "/stop":
                    _cancel_all_tasks(chat_id)
                    send_telegram_message(chat_id, "Stopped all running and queued tasks.")
                    continue

                # Cancel all previous tasks before starting the new message's task.
                _cancel_all_tasks(chat_id)
                stop_event = threading.Event()
                with stop_lock:
                    direct_stop_events.append(stop_event)
                threading.Thread(target=handle_task, args=(chat_id, text, stop_event), daemon=True).start()
        except requests.RequestException as e:
            print("Error:", e)
            time.sleep(3)
        except Exception as e:
            print("Telegram loop error:", e)
            time.sleep(3)


if __name__ == "__main__":
    main()
