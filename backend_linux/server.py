import display_fix  # noqa: F401
import json
import os
import queue
import subprocess
import sys
import threading
import time
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import llm_
import routers
from setup_store import (
    CONFIG_FILE,
    PERMISSION_FILE,
    get_screen_permission,
    get_stored_api_key,
    has_screen_permission,
    save_api_key,
    save_screen_permission,
)

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
HISTORY_FILE = BASE_DIR / "chat_history.json"
SCREENSHOT_FILE = BASE_DIR / "screenshot.png"
TELEGRAM_CANDIDATES = (
    BASE_DIR / "telegram" / "telegram_bot.py",
    BASE_DIR / "telegram" / "telegram.py",
    PROJECT_ROOT / "telegram" / "telegram_bot.py",
    PROJECT_ROOT / "telegram" / "telegram.py",
    PROJECT_ROOT / "telegram.py",
)
PORT = int(os.getenv("LIVIN_PORT", "47321"))

history_lock = threading.RLock()
runs_lock = threading.RLock()
desktop_run_lock = threading.Lock()
active_runs: dict[str, dict] = {}
telegram_lock = threading.RLock()
telegram_proc: subprocess.Popen | None = None
telegram_messages: list[dict] = []
telegram_msg_seq = 0


def _is_telegram_running() -> bool:
    with telegram_lock:
        return telegram_proc is not None and telegram_proc.poll() is None


def _start_telegram_bot_managed() -> dict:
    global telegram_proc
    with telegram_lock:
        if telegram_proc is not None and telegram_proc.poll() is None:
            return {"ok": True, "running": True, "pid": telegram_proc.pid, "status": "already_running"}
        for script in TELEGRAM_CANDIDATES:
            if script.exists():
                telegram_proc = subprocess.Popen(
                    [sys.executable, str(script)],
                    cwd=str(BASE_DIR),
                )
                print(f"Telegram bot activated: {script} (pid={telegram_proc.pid})")
                return {"ok": True, "running": True, "pid": telegram_proc.pid, "script": str(script)}
        return {"ok": False, "running": False, "error": "telegram_bot.py not found."}


def _stop_telegram_bot_managed() -> dict:
    global telegram_proc
    with telegram_lock:
        proc = telegram_proc
        telegram_proc = None
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    return {"ok": True, "running": False}


def _stop_all_runs() -> list[str]:
    stopped = []
    with runs_lock:
        for rid, run in active_runs.items():
            run["stopEvent"].set()
            if run.get("status") != "stopped":
                run["status"] = "stopped"
                _push_run_event(run, {
                    "type": "stopped",
                    "status": "stopped",
                    "message": "Cancelled by /stop.",
                    "timestamp": _now_iso(),
                })
                _push_run_event(run, {
                    "type": "done",
                    "status": "stopped",
                    "message": "Cancelled by /stop.",
                    "timestamp": _now_iso(),
                })
                stopped.append(rid)
    return stopped


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _load_history() -> list[dict]:
    with history_lock:
        if not HISTORY_FILE.exists():
            return []
        try:
            data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []


def _save_history(conversations: list[dict]) -> None:
    with history_lock:
        HISTORY_FILE.write_text(
            json.dumps(conversations, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )


def _summarize_conversation(convo: dict) -> dict:
    return {
        "id": convo["id"],
        "title": convo.get("title", "New chat"),
        "provider": convo.get("provider", llm_.PROVIDER),
        "model": convo.get("model"),
        "createdAt": convo.get("createdAt"),
        "updatedAt": convo.get("updatedAt"),
        "messageCount": len(convo.get("messages", [])),
    }


def _find_conversation(conversations: list[dict], convo_id: str) -> dict | None:
    for convo in conversations:
        if convo["id"] == convo_id:
            return convo
    return None


def _derive_title(text: str) -> str:
    clean = " ".join(text.strip().split())
    if not clean:
        return "New chat"
    return clean if len(clean) <= 44 else clean[:41].rstrip() + "..."


def _provider_list() -> list[dict]:
    items = []
    for key, cfg in routers.PROVIDERS.items():
        configured = False
        if key == "ollama":
            configured = True
        elif get_stored_api_key(key):
            configured = True
        else:
            for env_key in cfg.get("env_keys", ()):
                if os.getenv(env_key):
                    configured = True
                    break
        items.append({
            "id": key,
            "defaultModel": cfg.get("default_model"),
            "configured": configured,
        })
    return items


def _push_run_event(run: dict, event: dict) -> None:
    with runs_lock:
        run["events"].append(event)
        for q in list(run["subscribers"]):
            try:
                q.put_nowait(event)
            except Exception:
                pass


def _update_assistant_message(
    convo_id: str,
    message_id: str,
    updater,
) -> None:
    with history_lock:
        conversations = _load_history()
        convo = _find_conversation(conversations, convo_id)
        if convo is None:
            return
        for msg in convo.get("messages", []):
            if msg.get("id") == message_id:
                updater(msg)
                break
        convo["updatedAt"] = _now_iso()
        _save_history(conversations)


def _start_automation_run(
    convo_id: str,
    assistant_msg_id: str,
    task: str,
    provider: str,
    model: str | None,
    max_cycles: int,
) -> str:
    run_id = uuid.uuid4().hex
    stop_event = threading.Event()
    run = {
        "id": run_id,
        "conversationId": convo_id,
        "messageId": assistant_msg_id,
        "stopEvent": stop_event,
        "status": "running",
        "events": [],
        "subscribers": [],
        "startedAt": _now_iso(),
    }
    with runs_lock:
        for existing_id, existing in active_runs.items():
            if existing.get("status") == "running" and not existing["stopEvent"].is_set():
                existing["stopEvent"].set()
                existing["status"] = "stopped"
                _push_run_event(existing, {
                    "type": "stopped",
                    "status": "stopped",
                    "message": "Cancelled by a newer task.",
                    "timestamp": _now_iso(),
                })
                print(f"[Server] Cancelled previous active run {existing_id} for new run {run_id}.")
        active_runs[run_id] = run

    def on_event(event: dict):
        event = {**event, "timestamp": _now_iso()}
        _push_run_event(run, event)

        def apply(msg: dict):
            cycles = msg.setdefault("cycles", [])
            etype = event.get("type")
            cnum = event.get("cycle")
            if etype == "cycle_start":
                cycles.append({
                    "cycle": cnum,
                    "maxCycles": event.get("max_cycles"),
                    "status": "running",
                    "reason": "",
                    "actions": [],
                    "verificationEvidence": None,
                })
                msg["status"] = "running"
            elif etype == "plan" and cycles:
                res = event.get("result", {})
                cur = cycles[-1]
                cur["status"] = res.get("status", "executing")
                cur["reason"] = res.get("reason", "")
                cur["verificationEvidence"] = res.get("verification_evidence")
                cur["completed"] = bool(res.get("completed"))
                if cur["reason"]:
                    msg["content"] = cur["reason"]
            elif etype == "action" and cycles:
                cycles[-1].setdefault("actions", []).append(event.get("action"))
            elif etype == "action_error" and cycles:
                cycles[-1].setdefault("actions", []).append({
                    "function_name": event.get("function_name"),
                    "error": event.get("error"),
                })
            elif etype == "waiting" and cycles:
                cycles[-1]["status"] = "waiting"
                cycles[-1]["reason"] = event.get("message", "Waiting...")
                msg["content"] = cycles[-1]["reason"]
            elif etype == "error":
                msg.setdefault("errors", []).append(event.get("message"))
            elif etype == "completed":
                msg["status"] = "completed"
                msg["content"] = event.get("message") or event.get("reason") or "Task completed and verified."
                if cycles:
                    cycles[-1]["status"] = "completed"
            elif etype == "stopped":
                msg["status"] = event.get("status") or "stopped"
                msg["content"] = event.get("user_question") or event.get("message") or "Stopped."
                if cycles and cycles[-1]["status"] == "running":
                    cycles[-1]["status"] = msg["status"]

        _update_assistant_message(convo_id, assistant_msg_id, apply)

    def worker():
        try:
            with desktop_run_lock:
                if stop_event.is_set():
                    with runs_lock:
                        run["status"] = "stopped"
                    _push_run_event(run, {
                        "type": "done",
                        "status": "stopped",
                        "message": "Cancelled by a newer task.",
                        "timestamp": _now_iso(),
                    })
                    return
                outcome = llm_.automation(
                    provider=provider,
                    model=model or None,
                    max_cycles=max_cycles,
                    task=task,
                    on_event=on_event,
                    stop_event=stop_event,
                )
            final_status = (outcome or {}).get("status", "completed")
            final_msg = (outcome or {}).get("message", "")
            with runs_lock:
                run["status"] = final_status
            _push_run_event(run, {
                "type": "done",
                "status": final_status,
                "message": final_msg,
                "timestamp": _now_iso(),
            })
        except Exception as exc:
            err_text = str(exc)
            with runs_lock:
                run["status"] = "error"

            def apply_err(msg: dict):
                msg["status"] = "error"
                msg["content"] = f"Error: {err_text}"
                msg.setdefault("errors", []).append(err_text)

            _update_assistant_message(convo_id, assistant_msg_id, apply_err)
            _push_run_event(run, {
                "type": "done",
                "status": "error",
                "message": err_text,
                "timestamp": _now_iso(),
            })

    threading.Thread(target=worker, daemon=True).start()
    return run_id


class LivinHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        return

    def _send_cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send_json(self, payload, status=HTTPStatus.OK):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._send_cors()
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw) if raw.strip() else {}

    def do_OPTIONS(self):
        self.send_response(HTTPStatus.NO_CONTENT)
        self._send_cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"

        if path == "/api/status":
            with runs_lock:
                running = [r["id"] for r in active_runs.values() if r["status"] == "running"]
            return self._send_json({
                "ok": True,
                "defaultProvider": llm_.PROVIDER,
                "activeRunIds": running,
                "telegramRunning": _is_telegram_running(),
            })

        if path == "/api/telegram/status":
            with telegram_lock:
                running = telegram_proc is not None and telegram_proc.poll() is None
                pid = telegram_proc.pid if running else None
            return self._send_json({"ok": True, "running": running, "pid": pid})

        if path == "/api/telegram/messages":
            query = parsed.query or ""
            since_id = 0
            for part in query.split("&"):
                if part.startswith("since="):
                    try:
                        since_id = int(part.split("=", 1)[1])
                    except ValueError:
                        since_id = 0
            with telegram_lock:
                items = [m for m in telegram_messages if m["id"] > since_id]
            return self._send_json({"ok": True, "messages": items})

        if path == "/api/providers":
            return self._send_json({
                "defaultProvider": llm_.PROVIDER,
                "providers": _provider_list(),
            })

        if path == "/api/setup":
            return self._send_json({
                "defaultProvider": llm_.PROVIDER,
                "providers": _provider_list(),
                "configFile": str(CONFIG_FILE),
                "permissionFile": str(PERMISSION_FILE),
                "screenPermission": get_screen_permission(),
                "hasScreenPermission": has_screen_permission(),
                "hasSerperKey": bool(get_stored_api_key("serper")),
                "hasStoredApiKey": (
                    True if llm_.PROVIDER == "ollama" else bool(get_stored_api_key(llm_.PROVIDER))
                ),
            })

        if path == "/api/setup/api-key":
            body = self._read_json()
            provider = (body.get("provider") or llm_.PROVIDER).strip().lower()
            api_key = (body.get("apiKey") or "").strip()
            if not api_key:
                return self._send_json({"error": "API key is required"}, HTTPStatus.BAD_REQUEST)
            save_api_key(provider, api_key)
            return self._send_json({"ok": True, "provider": provider, "configFile": str(CONFIG_FILE)})

        if path == "/api/setup/permission":
            body = self._read_json()
            granted = bool(body.get("granted", False))
            record = save_screen_permission(granted, method="web_ui")
            return self._send_json({"ok": True, "screenPermission": record})

        if path == "/api/conversations":
            conversations = _load_history()
            conversations.sort(key=lambda c: c.get("updatedAt", ""), reverse=True)
            return self._send_json({
                "conversations": [_summarize_conversation(c) for c in conversations]
            })

        if path.startswith("/api/conversations/"):
            convo_id = path.split("/")[3]
            conversations = _load_history()
            convo = _find_conversation(conversations, convo_id)
            if convo is None:
                return self._send_json({"error": "Conversation not found"}, HTTPStatus.NOT_FOUND)
            return self._send_json(convo)

        if path == "/api/screenshot":
            if not SCREENSHOT_FILE.exists():
                return self._send_json({"error": "No screenshot captured yet"}, HTTPStatus.NOT_FOUND)
            data = SCREENSHOT_FILE.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self._send_cors()
            self.end_headers()
            self.wfile.write(data)
            return

        if path.startswith("/api/runs/") and path.endswith("/events"):
            run_id = path.split("/")[3]
            with runs_lock:
                run = active_runs.get(run_id)
                if run is None:
                    return self._send_json({"error": "Run not found"}, HTTPStatus.NOT_FOUND)
                sub_q: queue.Queue = queue.Queue()
                backlog = list(run["events"])
                run["subscribers"].append(sub_q)

            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self._send_cors()
            self.end_headers()

            try:
                for ev in backlog:
                    chunk = f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode("utf-8")
                    self.wfile.write(chunk)
                    self.wfile.flush()
                    if ev.get("type") == "done":
                        return

                while True:
                    try:
                        ev = sub_q.get(timeout=15)
                        chunk = f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode("utf-8")
                        self.wfile.write(chunk)
                        self.wfile.flush()
                        if ev.get("type") == "done":
                            break
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                with runs_lock:
                    if sub_q in run["subscribers"]:
                        run["subscribers"].remove(sub_q)
            return

        return self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")

        if path == "/api/setup/api-key":
            body = self._read_json()
            provider = (body.get("provider") or llm_.PROVIDER).strip().lower()
            api_key = (body.get("apiKey") or "").strip()
            if not api_key:
                return self._send_json({"error": "API key is required"}, HTTPStatus.BAD_REQUEST)
            save_api_key(provider, api_key)
            return self._send_json({"ok": True, "provider": provider, "configFile": str(CONFIG_FILE)})

        if path == "/api/setup/permission":
            body = self._read_json()
            granted = bool(body.get("granted", False))
            record = save_screen_permission(granted, method="web_ui")
            return self._send_json({"ok": True, "screenPermission": record})

        if path == "/api/conversations":
            body = self._read_json()
            now = _now_iso()
            convo = {
                "id": uuid.uuid4().hex,
                "title": body.get("title") or "New chat",
                "provider": body.get("provider") or llm_.PROVIDER,
                "model": body.get("model") or None,
                "createdAt": now,
                "updatedAt": now,
                "messages": [],
            }
            with history_lock:
                conversations = _load_history()
                conversations.insert(0, convo)
                _save_history(conversations)
            return self._send_json(convo, HTTPStatus.CREATED)

        if path.startswith("/api/conversations/") and path.endswith("/messages"):
            convo_id = path.split("/")[3]
            body = self._read_json()
            task = (body.get("content") or "").strip()
            if not task:
                return self._send_json({"error": "Message content is required"}, HTTPStatus.BAD_REQUEST)
            provider = body.get("provider") or llm_.PROVIDER
            model = (body.get("model") or "").strip() or None
            max_cycles = max(1, min(100, int(body.get("maxCycles", 100))))
            now = _now_iso()

            user_msg = {
                "id": uuid.uuid4().hex,
                "role": "user",
                "content": task,
                "createdAt": now,
            }
            assistant_msg = {
                "id": uuid.uuid4().hex,
                "role": "assistant",
                "content": "Starting automation...",
                "status": "running",
                "provider": provider,
                "model": model,
                "cycles": [],
                "errors": [],
                "createdAt": now,
            }

            with history_lock:
                conversations = _load_history()
                convo = _find_conversation(conversations, convo_id)
                if convo is None:
                    return self._send_json({"error": "Conversation not found"}, HTTPStatus.NOT_FOUND)
                if not convo.get("messages") or convo.get("title") == "New chat":
                    convo["title"] = _derive_title(task)
                convo["provider"] = provider
                convo["model"] = model
                convo["updatedAt"] = now
                convo["messages"].extend([user_msg, assistant_msg])
                _save_history(conversations)

            run_id = _start_automation_run(
                convo_id=convo_id,
                assistant_msg_id=assistant_msg["id"],
                task=task,
                provider=provider,
                model=model,
                max_cycles=max_cycles,
            )
            assistant_msg["runId"] = run_id

            return self._send_json({
                "runId": run_id,
                "userMessage": user_msg,
                "assistantMessage": assistant_msg,
                "title": convo["title"],
            }, HTTPStatus.ACCEPTED)

        if path == "/api/telegram/start":
            res = _start_telegram_bot_managed()
            code = HTTPStatus.OK if res.get("ok") else HTTPStatus.NOT_FOUND
            return self._send_json(res, code)

        if path == "/api/telegram/stop":
            return self._send_json(_stop_telegram_bot_managed())

        if path == "/api/telegram/incoming":
            global telegram_msg_seq
            body = self._read_json()
            text = str(body.get("text") or "").strip()
            chat_id = body.get("chatId")
            if text:
                with telegram_lock:
                    telegram_msg_seq += 1
                    entry = {
                        "id": telegram_msg_seq,
                        "chatId": chat_id,
                        "text": text,
                        "timestamp": _now_iso(),
                    }
                    telegram_messages.append(entry)
                    if len(telegram_messages) > 50:
                        del telegram_messages[:-50]
                print(f"[Telegram {chat_id}] {text}")
            return self._send_json({"ok": True, "id": telegram_msg_seq})

        if path == "/api/runs/stop-all":
            stopped = _stop_all_runs()
            return self._send_json({"ok": True, "stoppedRunIds": stopped})

        if path.startswith("/api/runs/") and path.endswith("/stop"):
            run_id = path.split("/")[3]
            with runs_lock:
                run = active_runs.get(run_id)
                if run is None:
                    return self._send_json({"error": "Run not found"}, HTTPStatus.NOT_FOUND)
                run["stopEvent"].set()
                run["status"] = "stopped"
                _push_run_event(run, {
                    "type": "stopped",
                    "status": "stopped",
                    "message": "Stopped by user.",
                    "timestamp": _now_iso(),
                })
            return self._send_json({"ok": True, "runId": run_id})

        return self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_PATCH(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        if path.startswith("/api/conversations/"):
            convo_id = path.split("/")[3]
            body = self._read_json()
            with history_lock:
                conversations = _load_history()
                convo = _find_conversation(conversations, convo_id)
                if convo is None:
                    return self._send_json({"error": "Conversation not found"}, HTTPStatus.NOT_FOUND)
                if "title" in body and isinstance(body["title"], str) and body["title"].strip():
                    convo["title"] = body["title"].strip()
                if "provider" in body and isinstance(body["provider"], str):
                    convo["provider"] = body["provider"]
                if "model" in body:
                    convo["model"] = body["model"] or None
                convo["updatedAt"] = _now_iso()
                _save_history(conversations)
            return self._send_json(_summarize_conversation(convo))
        return self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        if path.startswith("/api/conversations/"):
            convo_id = path.split("/")[3]
            with history_lock:
                conversations = _load_history()
                new_list = [c for c in conversations if c["id"] != convo_id]
                if len(new_list) == len(conversations):
                    return self._send_json({"error": "Conversation not found"}, HTTPStatus.NOT_FOUND)
                _save_history(new_list)
            return self._send_json({"ok": True})
        return self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)


def _start_telegram_bot():
    """Start the Telegram bot script in the background when server.py launches."""
    for script in TELEGRAM_CANDIDATES:
        if script.exists():
            proc = subprocess.Popen(
                [sys.executable, str(script)],
                cwd=str(PROJECT_ROOT),
            )
            print(f"Telegram bot activated: {script} (pid={proc.pid})")
            return proc
    print("Telegram bot script not found; skipping auto-start.")
    return None


def main():
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass
    # Telegram bot stays OFF by default until started via /teleConnect (POST /api/telegram/start).
    server = ThreadingHTTPServer(("127.0.0.1", PORT), LivinHandler)
    print(f"Livin backend server running at http://127.0.0.1:{PORT}")
    print("Telegram bot is OFF by default. Run /teleConnect to start it.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
    finally:
        _stop_all_runs()
        _stop_telegram_bot_managed()
        server.server_close()


if __name__ == "__main__":
    main()
