
import time
import json
import pyautogui
from io import BytesIO
from extract_ui import extract_ui
from routers import chat_completion
from tools import click, left_click, right_click, move_cursor, press_key, press_keys, long_press_key, type_text, drag

PROVIDER = "gemini"
MODEL = None
AVAILABLE_ACTIONS = {
    "click": click,
    "left_click": left_click,
    "right_click": right_click,
    "move_cursor": move_cursor,
    "press_key": press_key,
    "press_keys": press_keys,
    "long_press_key": long_press_key,
    "type_text": type_text,
    "drag": drag
}

ENHANCE_SYSTEM_PROMPT = """
You are Livin, a Windows desktop automation agent.
Identify UI elements accurately from CURRENT_UI_ELEMENTS and the attached SCREENSHOT, and execute the requested task step by step.

COORDINATE RULES:
1. Prefer exact center coordinates from CURRENT_UI_ELEMENTS; when using them, set "coord_space": "screen".
2. If an element is missing from CURRENT_UI_ELEMENTS (for example, popup menus, quick-pick dropdowns, or web/editor items), visually locate its bounding box on the attached SCREENSHOT (dimensions SCREENSHOT_WIDTH x SCREENSHOT_HEIGHT) and return "bbox": [left, top, right, bottom] (or "x", "y") with "coord_space": "screenshot".
3. Python will automatically compute:
   center_x = (left + right) / 2
   center_y = (top + bottom) / 2
   scale_x = SCREEN_WIDTH / SCREENSHOT_WIDTH
   scale_y = SCREEN_HEIGHT / SCREENSHOT_HEIGHT
   desktop_x = round(center_x * scale_x)
   desktop_y = round(center_y * scale_y)
4. If you return normalized 0-1000 coordinates, set "coord_space": "normalized".
5. Never invent coordinates or reuse coordinates from previous screenshots.
6. Check ACTION_HISTORY and the current SCREENSHOT before acting: never repeat an action that did not change the UI as expected.
7. In VS Code / Antigravity, if the terminal profile dropdown is hard to click, you can open Command Palette (press_keys [17, 16, 80]), type "Terminal: Select Default Profile" or "Git Bash", and press enter.
8. Do not execute Git commands until Git Bash is visibly verified as the active terminal on screen.
9. Verify command results on screen before setting "completed": true.
10. To type text or terminal commands, use "type_text" with {"text": "..."} followed by "press_key" with {"key": "enter"}; use "press_keys" only for modifier key combos like [17, 16, 80].

Return ONLY valid JSON:
{
    "status": "executing",
    "reason": "Describe what is currently visible on screen, what previous actions achieved, and what this step does.",
    "actions": [
        {
            "function_name": "click",
            "coord_space": "screen",
            "params": {"x": 100, "y": 200, "button": "left"}
        }
    ],
    "requires_screenshot": true,
    "requires_user_input": false,
    "user_question": null,
    "completed": false
}
"""

def capture_screen():
    screenshot = pyautogui.screenshot()
    screenshot_width, screenshot_height = screenshot.size
    screen_width, screen_height = pyautogui.size()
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
    if function_name not in ("click", "left_click", "right_click", "move_cursor", "drag"):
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


def automation(
    provider: str = PROVIDER,
    model: str | None = MODEL,
    output_path: str = "elements.json",
    max_cycles: int = 15,
):
    KEY_MAP = {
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
First open Git Bash, not CMD, PowerShell or any other terminal.
Then add, commit with a meaningful message, and push my current code to GitHub.
Git is already configured.
Verify that Git Bash is open before executing Git commands.
Verify the command results before marking the task completed.
"""
    for cycle in range(max_cycles):
        print(f"\n--- CYCLE {cycle + 1}/{max_cycles} ---")
        extracted_ui_elements = extract_ui()
        image_bytes, dimensions = capture_screen()
        prompt = f"""
USER_TASK:
{task}

SCREEN_DIMENSIONS:
{json.dumps(dimensions, indent=4)}

ACTION_HISTORY:
{json.dumps(action_history[-6:], ensure_ascii=False, indent=2)}

CURRENT_UI_ELEMENTS:
{json.dumps(extracted_ui_elements, ensure_ascii=False, indent=2)}

Analyze the attached screenshot and ACTION_HISTORY carefully.
Determine which parts of the task are already completed, and do not repeat actions that failed to change the UI.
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
        if result.get("completed") is True:
            print("Task completed and verified.")
            break
        if result.get("status") in ("failed", "waiting") or result.get("requires_user_input"):
            print("Stopped:", result.get("reason"), result.get("user_question"))
            break
        actions = result.get("actions", [])
        if not actions:
            print("No actions returned. Stopping.")
            break
        executed_actions = []
        for action in actions:
            function_name = action["function_name"]
            function = AVAILABLE_ACTIONS.get(function_name)
            if function is None:
                raise ValueError(f"Unknown action: {function_name}")
            params = resolve_action_coordinates(action, dimensions)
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
