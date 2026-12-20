
import time
import json
import pyautogui
from io import BytesIO
from routers import chat_completion
from tools import click, left_click, right_click, move_cursor, press_key, press_keys, long_press_key, type_text, drag, scroll

PROVIDER = "ollama"
MODEL = None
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
    "press_key": press_key,
    "press_keys": press_keys,
    "long_press_key": long_press_key,
    "type_text": type_text,
    "drag": drag,
    "scroll": scroll,
    "write_file": write_file_content,
    "wait": wait_seconds,
}

ENHANCE_SYSTEM_PROMPT = """
You are Livin, a Windows desktop automation agent.
Look carefully at the attached SCREENSHOT and execute the requested task step by step.

AVAILABLE FUNCTIONS (use exact function_name and params keys):
- click: {"function_name": "click", "coord_space": "normalized", "bbox": [left, top, right, bottom], "params": {"button": "left"}}
- type_text: {"function_name": "type_text", "params": {"text": "text to type"}}
- press_key: {"function_name": "press_key", "params": {"key": "enter"}}
- press_keys: {"function_name": "press_keys", "params": {"keys": [17, 16, 80]}}
- scroll: {"function_name": "scroll", "coord_space": "normalized", "bbox": [0, 0, 1000, 1000], "params": {"direction": "down", "amount": 500}}
- write_file: {"function_name": "write_file", "params": {"path": "file.py", "content": "..."}}
- wait: {"function_name": "wait", "params": {"seconds": 2}}

COORDINATE RULES:
1. Visually locate the target UI element on the attached SCREENSHOT using normalized 0-1000 coordinates (0,0 = top-left, 1000,1000 = bottom-right) and return "bbox": [left, top, right, bottom] with "coord_space": "normalized".
2. Python converts normalized [left, top, right, bottom] into exact desktop coordinates:
   center_x = (left + right) / 2, center_y = (top + bottom) / 2
   desktop_x = round((center_x / 1000) * SCREEN_WIDTH), desktop_y = round((center_y / 1000) * SCREEN_HEIGHT).
3. Describe ONLY UI elements you actually see in the screenshot—never invent modals or overlays.
4. Check ACTION_HISTORY and the current SCREENSHOT before acting: if a previous click did not focus an input box or typed text did not appear, click the input box again at its visible location before typing.
5. MODALS & OVERLAYS: Whenever a real modal or popup is visible, read ALL text and buttons inside it BEFORE closing it. Click goal-relevant buttons (like "View Latest Episode", "Watch Now", "Play", "Continue", "Accept") instead of closing with 'X'.
6. SWITCH STRATEGY IF STUCK: If one approach does not work after 1-2 tries (or if you see a LOOP_WARNING), switch to a different method (e.g., use Command Palette press_keys [17, 16, 80], keyboard shortcuts, search bar, or a different visible button).
7. Do not execute Git commands until the required terminal (e.g., cmd or Git Bash) is visibly verified on screen.
8. STRICT COMPLETION VERIFICATION:
   - NEVER set "completed": true in the same step that returns "actions". Always return "completed": false when executing actions, then verify on the NEXT cycle's fresh screenshot.
   - ONLY set "completed": true with "actions": [] AFTER visually confirming on the CURRENT screenshot that the entire task succeeded, and fill "verification_evidence" with what you directly see.

Return ONLY valid JSON:
{
    "status": "executing",
    "reason": "Describe what is currently visible on screen, what previous actions achieved, and what this step does.",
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

def capture_screen(max_width: int = 1280):
    screenshot = pyautogui.screenshot()
    screen_width, screen_height = pyautogui.size()
    if max_width and screenshot.width > max_width:
        scale = max_width / screenshot.width
        screenshot = screenshot.resize(
            (max_width, max(1, round(screenshot.height * scale)))
        )
    screenshot_width, screenshot_height = screenshot.size
    buffer = BytesIO()
    screenshot.save(buffer, format="PNG")
    image_bytes = buffer.getvalue()
    with open("screenshot.png", "wb") as f:
        f.write(image_bytes)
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
    if function_name not in ("click", "left_click", "right_click", "move_cursor", "drag", "scroll"):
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
    if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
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
    elif function_name == "drag" and all(k in params for k in ("start_x", "start_y", "end_x", "end_y")):
        params["start_x"], params["start_y"] = _to_desktop(params["start_x"], params["start_y"])
        params["end_x"], params["end_y"] = _to_desktop(params["end_x"], params["end_y"])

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
    elif function_name == "type_text":
        if "text" not in p:
            for alt in ("content", "command", "value"):
                if alt in p:
                    p["text"] = p.pop(alt)
                    break
    return p


def _actions_similar(a1: list[dict], a2: list[dict], tol: int = 25) -> bool:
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
    if len(action_history) >= 2 and _actions_similar(action_history[-1].get("executed", []), action_history[-2].get("executed", [])):
        return "LOOP_WARNING: Your last two cycles repeated the same action without completing the step. Do NOT repeat it—try a different button or alternative method!"
    if len(action_history) >= 4:
        e1 = action_history[-4].get("executed", [])
        e2 = action_history[-3].get("executed", [])
        e3 = action_history[-2].get("executed", [])
        e4 = action_history[-1].get("executed", [])
        if _actions_similar(e1, e3) and _actions_similar(e2, e4):
            return "LOOP_WARNING: You are stuck in an A->B->A->B loop! Stop alternating between those two clicks and choose a completely different action (e.g., click an action button inside the modal like 'View Latest Episode' / 'Watch', scroll, or use keyboard/search)."
    return ""


def automation(
    provider: str = PROVIDER,
    model: str | None = MODEL,
    output_path: str = "elements.json",
    max_cycles: int = 100,
):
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
    task = """
    open new cmd and git add,commit with a meaning full message by seeing the all modified files and   push current all code to github 
     """
    for cycle in range(max_cycles):
        print(f"\n--- CYCLE {cycle + 1}/{max_cycles} ---")
        image_bytes, dimensions = capture_screen()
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
Determine which parts of the task are already completed, and if an approach is not working, switch to an alternative way to complete the task.
"""
        response = chat_completion(
            provider=provider,
            prompt=prompt,
            model=model,
            mime_type="image/png",
            image_bytes=image_bytes,
            temperature=0.1,
            max_tokens=4096,
            json_mode=True,
            system_prompt=ENHANCE_SYSTEM_PROMPT,
        )
        result = json.loads(response) if isinstance(response, str) else response
        print(json.dumps(result, indent=4))
        actions = result.get("actions", [])
        if result.get("completed") is True and not actions:
            if not result.get("verification_evidence"):
                print("Completion rejected: missing verification_evidence. Continuing to verify on next cycle.")
                time.sleep(1)
                continue
            print("Task completed and verified:", result.get("verification_evidence"))
            break
        if result.get("status") == "failed" or result.get("requires_user_input"):
            print("Stopped:", result.get("reason"), result.get("user_question"))
            break
        if not actions:
            print("Screen loading / no actions yet. Waiting 2s and re-checking on next cycle...")
            time.sleep(2)
            action_history.append({
                "cycle": cycle + 1,
                "reason": result.get("reason"),
                "executed": [{"function_name": "wait", "params": {"seconds": 2}}],
            })
            continue
        executed_actions = []
        for action in actions:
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
                    function(**params)
                executed_actions.append(resolved_action)
            except Exception as exc:
                print(f"Action error ({function_name}): {exc}")
                executed_actions.append({"function_name": function_name, "error": str(exc)})
            time.sleep(1)
        action_history.append({
            "cycle": cycle + 1,
            "reason": result.get("reason"),
            "executed": executed_actions,
        })
    else:
        print(f"Maximum {max_cycles} cycles reached.")


if __name__ == "__main__":
    automation()
