import ast
import platform
import re
import time
import json
import pyautogui
from io import BytesIO
from PIL import ImageDraw
from routers import chat_completion
from setup_store import ensure_setup_gui, has_screen_permission
from tools import click, left_click, right_click, move_cursor, reveal_taskbar, press_key, press_keys, long_press_key, type_text, paste_text, set_clipboard_text, drag, paint_tool, scroll, serper_search

PROVIDER = "gemini"
MODEL = None
CURRENT_OS = platform.system()
def write_file_content(path: str, content: str):
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"Wrote file: {path}")


def wait_seconds(seconds: float = 2.0):
    time.sleep(max(0.1, float(seconds)))


AVAILABLE_ACTIONS = {
    "click": click,
    "left_click": left_click,
    "right_click": right_click,
    "move_cursor": move_cursor,
    "reveal_taskbar": reveal_taskbar,
    "press_key": press_key,
    "press_keys": press_keys,
    "long_press_key": long_press_key,
    "type_text": type_text,
    "paste_text": paste_text,
    "copy_to_clipboard": set_clipboard_text,
    "drag": drag,
    "paint_tool": paint_tool,
    "scroll": scroll,
    "serper_search": serper_search,
    "write_file": write_file_content,
    "wait": wait_seconds,
}

ENHANCE_SYSTEM_PROMPT = """
You are Livin, a desktop automation agent currently running on __CURRENT_OS__ (supports both Windows and Linux desktops).
Think and act like a careful human user: observe the ENTIRE current SCREENSHOT first, check what is already open or done, and take the most natural next step.

HUMAN-LIKE REASONING:
- ALWAYS inspect the ENTIRE current screenshot first—open windows, desktop icons, modals, active inputs, and status—before deciding your next step.
- Do not launch a new application instance unnecessarily if it is already open on screen.
- Never assume a fixed screen resolution.
- Example (Bluetooth): Open Bluetooth settings (or Quick Settings) and first check if the target device is already listed:
  - Already "Connected" -> verify and finish.
  - Already "Paired" / in saved devices -> click "Connect" directly (do NOT go to "Add device").
  - Not listed / not paired -> only then click "Add device" -> Bluetooth and pair it.
- Apply the same common-sense check to every task: Wi-Fi, apps, browser tabs, logged-in accounts, files, downloads, and settings. Check prerequisites (e.g., is Bluetooth/Wi-Fi turned on?) before concluding something is missing.
- NEED CLARITY OR DATA? If you are unsure what the user is asking for or need external facts, official URLs, documentation, or current information, call "serper_search" (Google search) first and read the returned results from ACTION_HISTORY before acting or guessing.
- BOOKINGS, TICKETS & COMPARISONS:
  - Visit ONLY safe, trusted, secure (HTTPS/official) sources.
  - DIRECT MATCH FIRST: If a Google/Serper search or listing already points directly to a matching option (for example, tickets at Prozone Mall for ₹60), go straight into that specific page to verify availability, timing, and exact price—do NOT waste time checking other theaters/sources once the exact requirement is confirmed.
  - Only check additional safe sources/options if the direct option is unavailable, sold out, doesn't match the user's criteria, or the user explicitly asks to compare all options.
  - PRICE RANGE RULE: If the user specifies a price or budget range, you may also include options BELOW that range, but NEVER include or recommend options ABOVE the user's maximum price.
  - LOCK BEFORE CONFIRMING: For actual bookings (where the user asked to book), once a matching seat/ticket/slot is found, immediately select it and click "Book" / "Proceed" / "Hold" to lock the seat/slot so nobody else takes it—confirming 100% real availability on the checkout/hold screen. NEVER complete final payment or charge money automatically; stop at the payment screen with "requires_user_input": true and ask the user to complete/confirm payment.

AVAILABLE FUNCTIONS (use exact function_name and params keys):
- move_cursor: {"function_name": "move_cursor", "coord_space": "normalized", "bbox": [left, top, right, bottom]}
- click: {"function_name": "click", "coord_space": "normalized", "bbox": [left, top, right, bottom], "params": {"button": "left"}}
- type_text: {"function_name": "type_text", "params": {"text": "short single-line text only (NEVER for code)"}}
- paste_text: {"function_name": "paste_text", "params": {"text": "multi-line code or long text", "replace": true}}
- copy_to_clipboard: {"function_name": "copy_to_clipboard", "params": {"text": "multi-line code to copy without pressing Ctrl+V"}}
- press_key: {"function_name": "press_key", "params": {"key": "enter"}}
- press_keys: {"function_name": "press_keys", "params": {"keys": [17, 16, 80]}}
- scroll: {"function_name": "scroll", "coord_space": "normalized", "bbox": [0, 0, 1000, 1000], "params": {"direction": "down", "amount": 500}}
- serper_search: {"function_name": "serper_search", "params": {"query": "search query", "num": 5}}
- write_file: {"function_name": "write_file", "params": {"path": "file.py", "content": "..."}}
- wait: {"function_name": "wait", "params": {"seconds": 2}}

- paint_tool: {"function_name": "paint_tool", "coord_space": "normalized", "params": {"points": [[x1, y1], [x2, y2], ...]}}
  (Performs a quick first tap, then presses and holds on the second tap while dragging through all points to draw any shape/line/stroke in Paint.)

COORDINATE RULES:
1. Visually locate the target UI element on the attached SCREENSHOT using the cyan 0-1000 grid ruler labels along the top and left edges (0,0 = top-left, 1000,1000 = bottom-right), and return "bbox": [left, top, right, bottom] with "coord_space": "normalized". Double-check both X and Y against the nearest grid lines before clicking.
2. Python converts normalized [left, top, right, bottom] into exact desktop coordinates:
   center_x = (left + right) / 2, center_y = (top + bottom) / 2
   desktop_x = round((center_x / 1000) * SCREEN_WIDTH), desktop_y = round((center_y / 1000) * SCREEN_HEIGHT).
3. Describe ONLY UI elements you actually see in the screenshot—never invent modals or overlays.
4. Check ACTION_HISTORY and the current SCREENSHOT before acting: if a previous click did not focus an input box or typed text did not appear, click the input box again at its visible location before typing.
5. MODALS & OVERLAYS: Whenever a real modal or popup is visible, read ALL text and buttons inside it BEFORE closing it. Click goal-relevant buttons (like "View Latest Episode", "Watch Now", "Play", "Continue", "Accept") instead of closing with 'X'.
6. SWITCH STRATEGY IF STUCK: If one approach does not work after 1-2 tries (or if you see a LOOP_WARNING), switch to a different method (e.g., use right_click on a message/item for context menu actions like "Forward", scroll to find a different visible button/menu, or only if no UI option exists, use keyboard shortcuts like Command Palette press_keys [17, 16, 80]).
7. PAGE LOADING & UI-FIRST PRIORITY:
   - If the page or browser tab is still loading (spinner, skeleton loader, blank/partial content, or loading indicator), DO NOT click or navigate away—return "actions": [] (or "wait") so the loop waits until loading completes.
   - ALWAYS prioritize clicking visible UI buttons, icons, tabs, menus, or sections FIRST. Different PCs and operating systems use different keyboard shortcuts, so ONLY use "press_keys" as a fallback when NO visible UI option exists.
   - Whenever you use "press_keys" (other than ["alt", "space"] or ["ctrl", "a"]), you MUST include "no_ui_option_reason": "<why no visible UI element exists>" inside the action object; otherwise it will be rejected.
   - Do NOT use URL/link-based navigation in the address bar when a visible UI button can perform the next step.
8. DEFAULT BROWSER & EXTERNAL APPS:
   - Always use Google Chrome by default for all browser/web tasks unless the user explicitly specifies another browser.
   - ALWAYS open a NEW tab in the browser for every task (click the visible "+" New Tab button). NEVER do the task in an already-open tab!
   - If the requested app is already open on screen, reuse it; otherwise open it from the system or use Google Chrome.
9. GMAIL & EMAIL FORMS:
   - ALWAYS fill all three fields before clicking "Send": (1) exact recipient email address in "To", (2) a clear, relevant "Subject" line, and (3) the complete message "Body".
   - Click directly inside each input field area (to the right of the "To" / "Recipients" label, inside "Subject", and inside the message body area—not on label text).
   - For exact email addresses (especially with dots or "@"), prefer "paste_text" (with "replace": false for an empty "To" field, or "replace": true if fixing a mistyped address) so no characters are dropped, then press "enter" so Gmail turns the address into a recipient chip.
   - On the next screenshot, visually verify that the recipient chip matches the exact requested email address character-for-character, AND that both Subject and Body are filled correctly, before clicking "Send". If anything is missing or wrong, fix it first.
10. CALENDAR, MEETINGS & EXACT TIME/DATE FIELDS:
   - Match the user's EXACT requested start time, end time/duration, date, title, and attendees (for example, "meet at 1pm" means Start Time MUST be 1:00 PM—NOT 12:30 PM or any neighboring slot).
   - Never rely on clicking an approximate calendar grid slot alone; ALWAYS inspect the Start Time, End Time, and Date fields in the event form/popup. If any field differs from the user's request (e.g., shows 12:30pm instead of 1:00pm), click that time field and set/select the exact requested time BEFORE clicking "Save" or "Create".
   - If you already saved an event with the wrong time/date, edit or fix it to match the exact requested time before marking the task complete.
11. Do not execute Git commands until the required terminal (e.g., cmd or Git Bash) is visibly verified on screen.
11. CODE EDITORS & CODING QUESTIONS (MANDATORY):
   - NEVER use "type_text" and NEVER use "paste_text" (Ctrl+V) to enter code in any code editor!
   - Write code that reads from user input (input() / sys.stdin) according to the question's input/output format; NEVER hardcode built-in/sample test data unless the question explicitly requires a function-only signature with no input().
   - To enter code into the editor, ONLY use this exact sequence:
     1) Click inside the code editor; if there is existing code, press Ctrl+A ("press_keys" {"keys": ["ctrl", "a"]}) and Backspace ("press_key" {"key": "backspace"}).
     2) Call "copy_to_clipboard" with {"text": "<your complete solution code>"}.
     5) Once the code appears in the editor, ALWAYS run/check it first (click Check / Run / Submit) and inspect the result on the next screenshot. Only if the result shows an error or wrong answer, repeat steps 1-4 to replace it with corrected code and run again.
12. STRICT COMPLETION VERIFICATION & REQUIREMENTS CHECKLIST:
   - Read EVERY SINGLE WORD of USER_TASK—every name, app, location, date, time, price limit, constraint, and detail matters. Do NOT miss or skip any word.
   - On every cycle, populate "requirements_checklist" with EVERY distinct requirement from USER_TASK, marking each "satisfied": true or false with a short note.
   - NEVER set "completed": true in the same step that returns "actions", and NEVER set "completed": true if any item in "requirements_checklist" has "satisfied": false.
   - ONLY set "completed": true with "actions": [] AFTER visually confirming on the CURRENT screenshot that ALL requirements are satisfied, and fill "verification_evidence" with what you directly see.

Return ONLY valid JSON:
{
    "status": "executing",
    "reason": "Describe what is currently visible on screen, what previous actions achieved, and what this step does.",
    "requirements_checklist": [
        {"requirement": "First requirement from USER_TASK", "satisfied": false, "note": "What remains"}
    ],
    "verification_evidence": null,
    "actions": [
        {
            "function_name": "click",
            "coord_space": "normalized",
            "bbox": [300, 850, 700, 920],
            "params": {"button": "left"}
        }
    ],
    "requires_screenshot": true,
    "requires_user_input": false,
    "user_question": null,
    "completed": false
}
"""

def _draw_normalized_grid(image):
    """Overlay a subtle 0-1000 coordinate ruler grid onto a copy of the screenshot for accurate VLM localization."""
    gridded = image.convert("RGBA")
    overlay = gridded.copy()
    draw = ImageDraw.Draw(overlay)
    w, h = gridded.size
    for step in range(100, 1000, 100):
        x = round((step / 1000.0) * w)
        y = round((step / 1000.0) * h)
        draw.line([(x, 0), (x, h)], fill=(0, 255, 255, 70), width=1)
        draw.line([(0, y), (w, y)], fill=(0, 255, 255, 70), width=1)
        draw.rectangle([x + 2, 2, x + 28, 15], fill=(0, 0, 0, 170))
        draw.text((x + 4, 3), str(step), fill=(0, 255, 255, 230))
        draw.rectangle([2, y + 2, 28, y + 15], fill=(0, 0, 0, 170))
        draw.text((4, y + 3), str(step), fill=(0, 255, 255, 230))
    return overlay.convert("RGB")


def capture_screen(max_width: int = 1280):
    screenshot = pyautogui.screenshot()
    screen_width, screen_height = pyautogui.size()
    if max_width and screenshot.width > max_width:
        scale = max_width / screenshot.width
        screenshot = screenshot.resize(
            (max_width, max(1, round(screenshot.height * scale)))
        )
    screenshot_width, screenshot_height = screenshot.size
    screenshot.save("screenshot.png", format="PNG")
    gridded = _draw_normalized_grid(screenshot)
    buffer = BytesIO()
    gridded.save(buffer, format="PNG")
    image_bytes = buffer.getvalue()
    dimensions = {
        "screenshot_width": screenshot_width,
        "screenshot_height": screenshot_height,
        "screen_width": screen_width,
        "screen_height": screen_height
    }
    print("Screen dimensions:", dimensions)
    return image_bytes, dimensions


def is_repeated_action(action, previous_action):
    if previous_action is None:
        return False
    return action["function_name"] == previous_action["function_name"] and action.get("params") == previous_action.get("params")


def resolve_action_coordinates(action: dict, dimensions: dict, crop_offset=(0, 0)) -> dict:
    """Convert screenshot/normalized/bbox coordinates into clamped integer Windows desktop coordinates."""
    function_name = action.get("function_name")
    if function_name not in ("click", "left_click", "right_click", "move_cursor", "drag", "paint_tool", "scroll"):
        return dict(action.get("params", {}))

    params = dict(action.get("params", {}))
    coord_space = (action.get("coord_space") or params.pop("coord_space", None) or "screenshot").lower()
    screenshot_w = dimensions["screenshot_width"]
    screenshot_h = dimensions["screenshot_height"]
    screen_w = dimensions["screen_width"]
    screen_h = dimensions["screen_height"]
    scale_x = screen_w / screenshot_w
    scale_y = screen_h / screenshot_h
    offset_x, offset_y = crop_offset

    def _to_desktop(raw_x, raw_y):
        if coord_space == "screen":
            dx, dy = round(raw_x), round(raw_y)
        elif coord_space == "normalized":
            dx = round((raw_x / 1000.0) * screen_w)
            dy = round((raw_y / 1000.0) * screen_h)
        else:
            dx = round((offset_x + raw_x) * scale_x)
            dy = round((offset_y + raw_y) * scale_y)
        dx = max(0, min(screen_w - 1, int(dx)))
        dy = max(0, min(screen_h - 1, int(dy)))
        return dx, dy

    bbox = action.get("bbox") or params.pop("bbox", None)
    if isinstance(bbox, (list, tuple)) and len(bbox) == 4 and function_name != "paint_tool":
        left, top, right, bottom = bbox
        center_x = (left + right) / 2
        center_y = (top + bottom) / 2
        dx, dy = _to_desktop(center_x, center_y)
        print(f"Resolved bbox {bbox} ({coord_space}) -> scale=({scale_x:.4f}, {scale_y:.4f}) -> desktop=({dx}, {dy})")
        params["x"] = dx
        params["y"] = dy
    elif "x" in params and "y" in params:
        dx, dy = _to_desktop(params["x"], params["y"])
        if coord_space != "screen":
            print(f"Resolved ({params['x']}, {params['y']}) ({coord_space}) -> scale=({scale_x:.4f}, {scale_y:.4f}) -> desktop=({dx}, {dy})")
        params["x"] = dx
        params["y"] = dy
    if function_name in ("drag", "paint_tool") and all(k in params for k in ("start_x", "start_y", "end_x", "end_y")):
        params["start_x"], params["start_y"] = _to_desktop(params["start_x"], params["start_y"])
        params["end_x"], params["end_y"] = _to_desktop(params["end_x"], params["end_y"])
    if function_name == "paint_tool" and isinstance(params.get("points"), list):
        params["points"] = [list(_to_desktop(p[0], p[1])) for p in params["points"] if isinstance(p, (list, tuple)) and len(p) >= 2]

    return params


def normalize_action_params(function_name: str, params: dict) -> dict:
    """Normalize common LLM parameter variations so actions do not crash on small key mismatches."""
    p = dict(params or {})
    if function_name == "press_keys":
        raw = p.get("keys") if "keys" in p else p.get("key")
        if raw is None:
            raise ValueError("press_keys requires 'keys' or 'key'")
        p = {"keys": raw if isinstance(raw, list) else [raw]}
    elif function_name == "press_key":
        raw = p.get("key") if "key" in p else p.get("keys")
        if isinstance(raw, list) and raw:
            raw = raw[0]
        if raw is None:
            raise ValueError("press_key requires 'key'")
        p["key"] = raw
        p.pop("keys", None)
    elif function_name in ("left_click", "right_click", "move_cursor"):
        p = {k: p[k] for k in ("x", "y") if k in p}
    elif function_name in ("type_text", "paste_text", "copy_to_clipboard"):
        if "text" not in p:
            for alt in ("content", "code", "command", "value"):
                if alt in p:
                    p["text"] = p.pop(alt)
                    break
    return p


def _actions_similar(a1: list[dict], a2: list[dict], tol: int = 60) -> bool:
    if len(a1) != len(a2) or not a1:
        return False
    for x, y in zip(a1, a2):
        if x.get("function_name") != y.get("function_name"):
            return False
        p1, p2 = x.get("params", {}), y.get("params", {})
        if "x" in p1 and "x" in p2 and "y" in p1 and "y" in p2:
            if abs(p1["x"] - p2["x"]) > tol or abs(p1["y"] - p2["y"]) > tol:
                return False
        elif p1 != p2:
            return False
    return True


def detect_loop_warning(action_history: list[dict]) -> str:
    if len(action_history) < 2:
        return ""
    latest = action_history[-1].get("executed", [])
    recent = [h.get("executed", []) for h in action_history[-4:-1]]
    if any(_actions_similar(latest, prev) for prev in recent):
        return (
            "LOOP_WARNING: You are repeating an action from a recent cycle without completing the step! "
            "Do NOT click the same spot again. Switch to a different method (e.g., right_click a message/item for a context menu like Forward, use keyboard shortcuts, scroll, or click a different button)."
        )
    return ""


def parse_llm_json(raw) -> dict:
    """Parse JSON from an LLM response, tolerating trailing commas or Python-style dict literals."""
    if isinstance(raw, dict):
        return raw
    text = raw.strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start:end + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        cleaned = re.sub(r",\s*([}\]])", r"\1", text)
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            py_like = re.sub(r"\btrue\b", "True", cleaned)
            py_like = re.sub(r"\bfalse\b", "False", py_like)
            py_like = re.sub(r"\bnull\b", "None", py_like)
            parsed = ast.literal_eval(py_like)
            if isinstance(parsed, dict):
                return parsed
            raise


def show_answer_box(answer: str, show_popup: bool = True) -> None:
    """Display the final verified answer in a clear bordered terminal box (and optional popup dialog)."""
    import textwrap

    text = str(answer or "").strip()
    lines = []
    for para in text.splitlines() or [""]:
        lines.extend(textwrap.wrap(para, width=68) or [""])
    width = max(len("FINAL ANSWER"), *(len(line) for line in lines))
    border = "=" * (width + 4)
    print(f"\n+{border}+")
    print(f"|  {'FINAL ANSWER'.ljust(width)}  |")
    print(f"+{border}+")
    for line in lines:
        print(f"|  {line.ljust(width)}  |")
    print(f"+{border}+\n")

    if show_popup:
        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            try:
                messagebox.showinfo("Livin — Final Answer", text, parent=root)
            finally:
                root.destroy()
        except Exception:
            pass


def automation(
    provider: str = PROVIDER,
    model: str | None = MODEL,
    output_path: str = "elements.json",
    max_cycles: int = 100,
    task: str | None = None,
    on_event=None,
    stop_event=None,
):
    def _emit(event_type: str, **data):
        if on_event is not None:
            try:
                on_event({"type": event_type, **data})
            except Exception:
                pass

    if on_event is None:
        _, granted = ensure_setup_gui(provider)
        if not granted:
            print("Screen reading permission denied. Stopping.")
            return {"status": "failed", "message": "Screen reading permission denied.", "cycles": 0}
    elif not has_screen_permission():
        msg = "Screen reading permission not granted. Please grant permission in the setup dialog."
        _emit("stopped", cycle=0, status="failed", message=msg)
        return {"status": "failed", "message": msg, "cycles": 0}

    KEY_MAP = {
    "win": 0x5B,
    "lwin": 0x5B,
    "rwin": 0x5C,
    "enter": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "ctrl": 0x11,
    "shift": 0x10,
    "alt": 0x12,
}
    previous_action = None
    action_history = []
    if task is None:
        task = """solve the ques in front of u"""
    for cycle in range(max_cycles):
        if stop_event is not None and stop_event.is_set():
            print("Automation stopped by user.")
            _emit("stopped", cycle=cycle, message="Stopped by user.")
            return {"status": "stopped", "message": "Stopped by user.", "cycles": cycle}
        print(f"\n--- CYCLE {cycle + 1}/{max_cycles} ---")
        _emit("cycle_start", cycle=cycle + 1, max_cycles=max_cycles)
        image_bytes, dimensions = capture_screen(max_width=1280 if provider == "ollama" else None)
        _emit("screenshot", cycle=cycle + 1, dimensions=dimensions)
        loop_warning = detect_loop_warning(action_history)
        prompt = f"""
USER_TASK:
{task}

SCREEN_DIMENSIONS:
{json.dumps(dimensions, indent=4)}

ACTION_HISTORY:
{json.dumps(action_history[-6:], ensure_ascii=False, indent=2)}
{loop_warning}
Analyze the attached screenshot and ACTION_HISTORY carefully.
Break down EVERY word, name, constraint, price limit, time, and detail of USER_TASK into requirements_checklist before choosing your next action.
Determine which parts of the task are already completed, and if an approach is not working, switch to an alternative way to complete the task.
"""
        try:
            response = chat_completion(
                provider=provider,
                prompt=prompt,
                model=model,
                mime_type="image/png",
                image_bytes=image_bytes,
                temperature=0.1,
                max_tokens=4096,
                json_mode=True,
                system_prompt=ENHANCE_SYSTEM_PROMPT.replace("__CURRENT_OS__", CURRENT_OS),
            )
            result = parse_llm_json(response)
        except Exception as exc:
            snippet = repr(response[:200]) if "response" in locals() and isinstance(response, str) else ""
            print(f"Model response error on cycle {cycle + 1}: {exc} {snippet}. Retrying...")
            _emit("error", cycle=cycle + 1, message=f"Model response error: {exc}")
            time.sleep(2)
            continue
        print(json.dumps(result, indent=4))
        _emit("plan", cycle=cycle + 1, result=result)
        actions = result.get("actions", [])
        if result.get("completed") is True and not actions:
            checklist = result.get("requirements_checklist")
            unsatisfied = [
                item.get("requirement", str(item))
                for item in (checklist if isinstance(checklist, list) else [])
                if not (isinstance(item, dict) and item.get("satisfied") is True)
            ]
            if not isinstance(checklist, list) or not checklist or unsatisfied:
                msg = (
                    f"Completion rejected: unsatisfied requirements: {unsatisfied}"
                    if unsatisfied
                    else "Completion rejected: missing requirements_checklist."
                )
                print(msg)
                _emit("info", cycle=cycle + 1, message=msg)
                action_history.append({
                    "cycle": cycle + 1,
                    "reason": msg,
                    "executed": [{"function_name": "verify_requirements", "unsatisfied": unsatisfied}],
                })
                time.sleep(1)
                continue
            if not result.get("verification_evidence"):
                print("Completion rejected: missing verification_evidence. Continuing to verify on next cycle.")
                _emit("info", cycle=cycle + 1, message="Completion rejected: missing verification evidence. Verifying on next cycle.")
                time.sleep(1)
                continue
            answer = result.get("verification_evidence")
            show_answer_box(answer, show_popup=(on_event is None))
            _emit("completed", cycle=cycle + 1, message=answer, reason=result.get("reason"))
            return {"status": "completed", "message": answer, "cycles": cycle + 1}
        if result.get("status") == "failed" or result.get("requires_user_input"):
            print("Stopped:", result.get("reason"), result.get("user_question"))
            _emit("stopped", cycle=cycle + 1, message=result.get("reason"), user_question=result.get("user_question"), status=result.get("status"))
            return {"status": result.get("status", "stopped"), "message": result.get("reason"), "user_question": result.get("user_question"), "cycles": cycle + 1}
        if not actions:
            print("Screen loading / no actions yet. Waiting 2s and re-checking on next cycle...")
            _emit("waiting", cycle=cycle + 1, message=result.get("reason") or "Waiting for screen to finish loading...")
            time.sleep(2)
            action_history.append({
                "cycle": cycle + 1,
                "reason": result.get("reason"),
                "executed": [{"function_name": "wait", "params": {"seconds": 2}}],
            })
            continue
        executed_actions = []
        for idx, action in enumerate(actions):
            if stop_event is not None and stop_event.is_set():
                print("Automation stopped by user.")
                _emit("stopped", cycle=cycle + 1, message="Stopped by user.")
                return {"status": "stopped", "message": "Stopped by user.", "cycles": cycle + 1}
            function_name = action.get("function_name")
            function = AVAILABLE_ACTIONS.get(function_name)
            if function is None:
                print(f"Skipping unknown action: {function_name}")
                executed_actions.append({"function_name": function_name, "error": f"Unknown action: {function_name}"})
                continue
            try:
                params = resolve_action_coordinates(action, dimensions)
                params = normalize_action_params(function_name, params)
                resolved_action = {"function_name": function_name, "params": params}
                if function_name == "type_text":
                    txt = params.get("text", "")
                    if "\n" in txt or any(tok in txt for tok in ("def ", "import ", "sys.stdin", "input()", "print(")):
                        raise ValueError("Typing code with type_text is forbidden! Use copy_to_clipboard + Alt+Space + click Paste.")
                if function_name == "paste_text" and ("110.172.151.102" in task or "110.172.151.102" in (result.get("reason") or "")):
                    raise ValueError("Ctrl+V (paste_text) is blocked on 110.172.151.102! Use copy_to_clipboard + press_keys ['alt', 'space'] + click Paste.")
                if function_name == "press_key":
                    key = params["key"]
                    if isinstance(key, str):
                        lowered = key.lower()
                        if lowered in KEY_MAP:
                            params["key"] = KEY_MAP[lowered]
                        elif key.isdigit():
                            params["key"] = int(key)
                        elif len(key) == 1:
                            params["key"] = ord(key.upper())
                        else:
                            params["key"] = None
                    if params["key"] is None:
                        raise ValueError(f"Unknown key: {key}")
                if function_name == "press_keys":
                    raw_keys = params["keys"]
                    key_set = {str(k).lower() for k in raw_keys}
                    is_allowed_shortcut = key_set in ({"alt", "space"}, {"18", "32"}, {"ctrl", "a"}, {"17", "65"})
                    no_ui_reason = (action.get("no_ui_option_reason") or "").strip()
                    if not is_allowed_shortcut and not no_ui_reason:
                        raise ValueError(
                            "Prefer clicking a visible UI button/icon/tab/menu instead of press_keys! "
                            "If truly no UI option exists on screen, include 'no_ui_option_reason' in this action."
                        )
                    if any(isinstance(k, str) and k.lower() not in KEY_MAP and not k.isdigit() and len(k) > 1 for k in raw_keys):
                        for item in raw_keys:
                            if isinstance(item, str) and item.lower() not in KEY_MAP and not item.isdigit() and len(item) > 1:
                                type_text(item)
                            else:
                                vk = KEY_MAP.get(item.lower(), int(item) if str(item).isdigit() else ord(item.upper())) if isinstance(item, str) else item
                                press_key(vk)
                                
                    else:
                        keys = [
                            KEY_MAP.get(k.lower(), int(k) if str(k).isdigit() else (ord(k.upper()) if len(k) == 1 else None)) if isinstance(k, str) else k
                            for k in raw_keys
     
     
                           ]
                        if any(k is None for k in keys):
                            raise ValueError(f"Unknown key in: {raw_keys}")
                        function(*keys)
                else:
                    action_result = function(**params)
                    if function_name == "serper_search" and isinstance(action_result, dict):
                        compact = [
                            {
                                "title": r.get("title", "")[:80],
                                "link": r.get("link", ""),
                                "snippet": r.get("snippet", "")[:140],
                            }
                            for r in action_result.get("results", [])[:5]
                        ]
                        resolved_action["result"] = {"query": action_result.get("query", ""), "results": compact}
                executed_actions.append(resolved_action)
                if function_name == "copy_to_clipboard":
                    has_alt_space = any(
                        a.get("function_name") == "press_keys"
                        and {str(k).lower() for k in (a.get("params", {}).get("keys") or a.get("params", {}).get("key") or [])} >= {"alt", "space"}
                        for a in actions[idx + 1:]
                   )
                    if not has_alt_space:
                        time.sleep(0.2)
                        press_keys(0x12, 0x20)
                        print("Auto-pressed Alt+Space after copy_to_clipboard.")
                        executed_actions.append({"function_name": "press_keys", "params": {"keys": [0x12, 0x20]}})
            except Exception as exc:
                print(f"Action error ({function_name}): {exc}")
                executed_actions.append({"function_name": function_name, "error": str(exc)})
                _emit("action_error", cycle=cycle + 1, function_name=function_name, error=str(exc))
            else:
                _emit("action", cycle=cycle + 1, action=executed_actions[-1])
            time.sleep(1)
        action_history.append({
            "cycle": cycle + 1,
            "reason": result.get("reason"),
            "executed": executed_actions,
        })
    else:
        print(f"Maximum {max_cycles} cycles reached.")
        _emit("stopped", cycle=max_cycles, message=f"Maximum {max_cycles} cycles reached.")
        return {"status": "max_cycles", "message": f"Maximum {max_cycles} cycles reached.", "cycles": max_cycles}


if __name__ == "__main__":
    automation()
