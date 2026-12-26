"""Simple single-threaded Telegram bot for Linux wired directly to server.run_task()."""

import os
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import requests
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import display_fix  # noqa: F401, E402

load_dotenv(PROJECT_ROOT / ".env", override=True)

from setup_store import get_telegram_token  # noqa: E402
from server import run_task  # noqa: E402
from tools import screenshot as capture_png  # noqa: E402

TOKEN = get_telegram_token() or os.getenv("Telegram") or os.getenv("TELEGRAM_BOT_TOKEN")
if not TOKEN:
    raise ValueError("Telegram bot token not found in .livin_data/config.json or .env")

URL = f"https://api.telegram.org/bot{TOKEN}"


def send_telegram_message(chat_id: int, text: str) -> int | None:
    content = str(text or "").strip() or "Done."
    print(f"[Telegram -> {chat_id}] {content}", flush=True)
    last_msg_id = None
    for start in range(0, len(content), 4000):
        try:
            resp = requests.post(
                f"{URL}/sendMessage",
                json={"chat_id": chat_id, "text": content[start:start + 4000]},
                timeout=15,
            )
            if resp.ok:
                last_msg_id = resp.json().get("result", {}).get("message_id")
        except requests.RequestException as exc:
            print(f"Failed to send Telegram message: {exc}", flush=True)
    return last_msg_id


def edit_telegram_message(chat_id: int, message_id: int | None, text: str) -> None:
    if not message_id:
        return
    clean = str(text or "").strip()[:4000]
    print(f"[Telegram Thinking {chat_id}] {clean}", flush=True)
    try:
        requests.post(
            f"{URL}/editMessageText",
            json={"chat_id": chat_id, "message_id": message_id, "text": clean},
            timeout=15,
        )
    except requests.RequestException:
        pass


def delete_telegram_message(chat_id: int, message_id: int | None) -> None:
    if not message_id:
        return
    try:
        requests.post(
            f"{URL}/deleteMessage",
            json={"chat_id": chat_id, "message_id": message_id},
            timeout=15,
        )
    except requests.RequestException:
        pass


def send_telegram_photo_proof(chat_id: int, caption: str) -> bool:
    """Capture an in-memory screenshot and send it to Telegram as proof."""
    try:
        png_bytes = capture_png(region=None, save_path=None)
        if not png_bytes:
            return False
        cap = str(caption or "Done.")[:1000]
        print(f"[Telegram Photo -> {chat_id}] {cap}", flush=True)
        resp = requests.post(
            f"{URL}/sendPhoto",
            data={"chat_id": chat_id, "caption": cap},
            files={"photo": ("proof.png", png_bytes, "image/png")},
            timeout=25,
        )
        return resp.ok
    except Exception as exc:
        print(f"Failed to send proof screenshot: {exc}", flush=True)
        return False


def _is_stop_command(text: str) -> bool:
    low = " ".join(str(text or "").strip().lower().split())
    return low in ("/stop", "stop", "stop agent", "/stopagent", "cancel", "/cancel")


def _flush_old_updates() -> int:
    """Skip all old/queued Telegram messages on startup so stopped tasks NEVER restart."""
    try:
        resp = requests.get(f"{URL}/getUpdates", params={"offset": -1, "timeout": 0}, timeout=10)
        resp.raise_for_status()
        results = resp.json().get("result", [])
        if results:
            next_offset = results[-1]["update_id"] + 1
            # Acknowledge old updates so Telegram drops them permanently
            requests.get(f"{URL}/getUpdates", params={"offset": next_offset, "timeout": 0}, timeout=10)
            print(f"[Telegram] Cleared old pending messages (offset={next_offset}).", flush=True)
            return next_offset
    except Exception as exc:
        print(f"[Telegram] Could not flush old updates: {exc}", flush=True)
    return 0


def main() -> None:
    print("Telegram bot polling started...", flush=True)
    offset = _flush_old_updates()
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
                print(f"[Telegram {chat_id}] {text}", flush=True)

                if _is_stop_command(text):
                    offset = max(offset, _flush_old_updates())
                    send_telegram_message(chat_id, "■ Stopped all tasks. Nothing will resume.")
                    continue

                # Single compact live thinking message updated in-place (deleted when final proof is sent)
                thinking_msg_id = send_telegram_message(chat_id, "💭 Thinking...")
                last_thinking = {"text": ""}

                def on_thinking(step_text: str) -> None:
                    short = str(step_text or "").strip().replace("\n", " ")[:120]
                    if not short or short == last_thinking["text"]:
                        return
                    last_thinking["text"] = short
                    edit_telegram_message(chat_id, thinking_msg_id, f"💭 {short}")

                import threading

                task_stop_event = threading.Event()

                def ask_telegram_user(question: str) -> str:
                    nonlocal offset
                    edit_telegram_message(chat_id, thinking_msg_id, "⏳ Waiting for your reply...")
                    send_telegram_message(chat_id, f"❓ Need your help:\n{question}")
                    while True:
                        try:
                            upd_resp = requests.get(
                                f"{URL}/getUpdates",
                                params={"offset": offset, "timeout": 30},
                                timeout=40,
                            )
                            upd_resp.raise_for_status()
                            for upd in upd_resp.json().get("result", []):
                                offset = upd["update_id"] + 1
                                msg_obj = upd.get("message", {})
                                if msg_obj.get("chat", {}).get("id") != chat_id:
                                    continue
                                reply_text = (msg_obj.get("text") or "").strip()
                                if reply_text:
                                    print(f"[Telegram Reply {chat_id}] {reply_text}", flush=True)
                                    if _is_stop_command(reply_text):
                                        task_stop_event.set()
                                        offset = max(offset, _flush_old_updates())
                                        return ""
                                    edit_telegram_message(chat_id, thinking_msg_id, "💭 Continuing...")
                                    return reply_text
                        except requests.RequestException as exc:
                            print("Telegram wait error:", exc, flush=True)
                            time.sleep(2)

                try:
                    outcome = run_task(
                        message=text,
                        max_cycles=1000,
                        on_step=on_thinking,
                        ask_user=ask_telegram_user,
                        stop_event=task_stop_event,
                    )
                    delete_telegram_message(chat_id, thinking_msg_id)
                    status = outcome.get("status", "completed")
                    msg = outcome.get("message", "Task finished.")
                    if status == "completed":
                        reply = f"✅ Done: {msg}"
                        if not send_telegram_photo_proof(chat_id, reply):
                            send_telegram_message(chat_id, reply)
                    elif status == "stopped":
                        send_telegram_message(chat_id, "■ Task stopped.")
                    else:
                        send_telegram_message(chat_id, f"⚠ Could not finish: {msg}")
                except Exception as exc:
                    delete_telegram_message(chat_id, thinking_msg_id)
                    send_telegram_message(chat_id, f"⚠ Error: {exc}")
        except requests.RequestException as e:
            print("Error:", e)
            time.sleep(3)
        except Exception as e:
            print("Telegram loop error:", e)
            time.sleep(3)


if __name__ == "__main__":
    main()
