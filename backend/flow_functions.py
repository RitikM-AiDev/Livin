"""Core single-threaded agent flow functions for Livin (1000-cycle loop, memory/tasks_memory.json)."""

from __future__ import annotations

import ast
import json
import re
import time
import platform
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

import routers
import tools as livin_tools
from llm_ import (
    ENHANCE_SYSTEM_PROMPT,
    _screen_change_ratio,
    _screen_fingerprint,
    normalize_action_params,
    validate_completion,
)

KEY_MAP = {
    "win": 0x5B, "lwin": 0x5B, "rwin": 0x5C,
    "enter": 0x0D, "return": 0x0D, "tab": 0x09,
    "esc": 0x1B, "escape": 0x1B, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "ctrl": 0x11, "shift": 0x10, "alt": 0x12,
    "`": 0xC0, "backtick": 0xC0, "grave": 0xC0,
    "home": 0x24, "end": 0x23, "printscreen": 0x2C,
    "f2": 0x71, "f4": 0x73, "f11": 0x7A,
}

SHORTCUTS: dict[str, list[str]] = {
    "file_explorer": ["win", "e"],
    "run_dialog": ["win", "r"],
    "settings": ["win", "i"],
    "search": ["win", "s"],
    "show_desktop": ["win", "d"],
    "lock_screen": ["win", "l"],
    "quick_settings": ["win", "a"],
    "notifications": ["win", "n"],
    "clipboard_history": ["win", "v"],
    "system_menu": ["win", "x"],
    "project_display": ["win", "p"],
    "task_manager": ["ctrl", "shift", "esc"],
    "switch_app": ["alt", "tab"],
    "close_window": ["alt", "f4"],
    "task_view": ["win", "tab"],
    "new_tab": ["ctrl", "t"],
    "close_tab": ["ctrl", "w"],
    "reopen_tab": ["ctrl", "shift", "t"],
    "address_bar": ["ctrl", "l"],
    "refresh": ["ctrl", "r"],
    "find": ["ctrl", "f"],
    "downloads": ["ctrl", "j"],
    "history": ["ctrl", "h"],
    "next_tab": ["ctrl", "tab"],
    "previous_tab": ["ctrl", "shift", "tab"],
    "back": ["alt", "left"],
    "forward": ["alt", "right"],
    "full_screen": ["f11"],
    "copy": ["ctrl", "c"],
    "paste": ["ctrl", "v"],
    "cut": ["ctrl", "x"],
    "select_all": ["ctrl", "a"],
    "undo": ["ctrl", "z"],
    "redo": ["ctrl", "y"],
    "save": ["ctrl", "s"],
    "print": ["ctrl", "p"],
    "document_start": ["ctrl", "home"],
    "document_end": ["ctrl", "end"],
    "next_field": ["tab"],
    "previous_field": ["shift", "tab"],
    "confirm": ["enter"],
    "cancel": ["esc"],
    "activate_focused_button": ["space"],
    "new_folder": ["ctrl", "shift", "n"],
    "rename": ["f2"],
    "properties": ["alt", "enter"],
    "parent_folder": ["alt", "up"],
    "delete": ["delete"],
    "screenshot_region": ["win", "shift", "s"],
    "save_screenshot": ["win", "printscreen"],
}


def run_shortcut(name: str) -> dict[str, Any]:
    """Execute a named Windows shortcut from SHORTCUTS."""
    key_name = str(name or "").strip().lower()
    combo = SHORTCUTS.get(key_name)
    if not combo:
        raise ValueError(f"Unknown shortcut '{name}'.")
    vks = [_to_vk(k) for k in combo]
    if len(vks) == 1:
        livin_tools.press_key(vks[0])
    else:
        livin_tools.press_keys(*vks)
    return {"shortcut": key_name, "keys": combo}


def _to_vk(key: Any) -> int:
    if isinstance(key, int):
        return key
    s = str(key).strip()
    low = s.lower()
    if low in KEY_MAP:
        return KEY_MAP[low]
    if s.isdigit():
        return int(s)
    if len(s) == 1:
        return ord(s.upper())
    raise ValueError(f"Unknown key: {key}")
from setup_store import get_active_provider

BACKEND_DIR = Path(__file__).resolve().parent
MEMORY_DIR = BACKEND_DIR / "memory"
TASKS_MEMORY_FILE = MEMORY_DIR / "tasks_memory.json"
CHAT_HISTORY_FILE = MEMORY_DIR / "chat_history.json"

SYSTEM_PROMPT = (
    ENHANCE_SYSTEM_PROMPT.replace("__CURRENT_OS__", platform.system())
    + "\n- TARGET APP NOT VISIBLE: NEVER click Minimize ('—'), Restore ('❐'), or Close ('×') buttons unless the user explicitly tells you to! FIRST press Win+Tab (run_shortcut 'task_view') on Cycle 1 to see if the target app is already running and switch to it. If it is not running there, press Win+D (run_shortcut 'show_desktop') to go to the desktop, then double_click the target app/file/document to open it.\n"
    + "- TERMINAL REQUEST IS NOT COMPLETION: Seeing 'You sent: <task>' in the Livin terminal does NOT mean the task is done. Actually execute the task and verify the real result on screen.\n"
    + "- NAMED WINDOWS SHORTCUTS: Call run_shortcut with {\"name\": \"<shortcut>\"} using any of: "
    + ", ".join(SHORTCUTS.keys())
    + ". Example: {\"function_name\": \"run_shortcut\", \"arguments\": {\"name\": \"show_desktop\"}}.\n"
)


_LAST_RAW_PNG: bytes | None = None
_ACTIVE_PROVIDER: str | None = None
_ACTIVE_MODEL: str | None = None


def _draw_grid_png(
    image_bytes: bytes,
    max_width: int = 1280,
    last_click_norm: tuple[int, int] | None = None,
    high_res: bool = False,
) -> bytes:
    """Draw a 0-1000 cyan ruler grid (+ optional red crosshair). Normal: <=1280px JPEG. high_res: full-res sharp PNG."""
    img = Image.open(BytesIO(image_bytes)).convert("RGBA")
    if not high_res and max_width and img.width > max_width:
        scale = max_width / float(img.width)
        img = img.resize((max_width, max(1, round(img.height * scale))), Image.LANCZOS)
    overlay = img.copy()
    draw = ImageDraw.Draw(overlay)
    w, h = img.size
    max_x, max_y = max(1, w - 1), max(1, h - 1)
    for step in range(50, 1000, 100):
        x, y = round((step / 1000.0) * max_x), round((step / 1000.0) * max_y)
        draw.line([(x, 0), (x, max_y)], fill=(0, 255, 255, 32), width=1)
        draw.line([(0, y), (max_x, y)], fill=(0, 255, 255, 32), width=1)
    for step in range(100, 1000, 100):
        x, y = round((step / 1000.0) * max_x), round((step / 1000.0) * max_y)
        draw.line([(x, 0), (x, max_y)], fill=(0, 255, 255, 78), width=1)
        draw.line([(0, y), (max_x, y)], fill=(0, 255, 255, 78), width=1)
        draw.rectangle([x + 2, 2, x + 28, 15], fill=(0, 0, 0, 170))
        draw.text((x + 4, 3), str(step), fill=(0, 255, 255, 230))
        draw.rectangle([2, y + 2, 28, y + 15], fill=(0, 0, 0, 170))
        draw.text((4, y + 3), str(step), fill=(0, 255, 255, 230))
    if last_click_norm is not None:
        nx, ny = last_click_norm
        cx = round((nx / 1000.0) * max_x)
        cy = round((ny / 1000.0) * max_y)
        r = 10
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 50, 50, 240), width=2)
        draw.line([(cx - r - 6, cy), (cx + r + 6, cy)], fill=(255, 50, 50, 240), width=2)
        draw.line([(cx, cy - r - 6), (cx, cy + r + 6)], fill=(255, 50, 50, 240), width=2)
    buf = BytesIO()
    if high_res:
        overlay.convert("RGB").save(buf, format="PNG")
    else:
        overlay.convert("RGB").save(buf, format="JPEG", quality=75, optimize=True)
    return buf.getvalue()


def zoom_click(
    target: str,
    region_bbox: list[float] | tuple[float, ...],
    button: str = "left",
    clicks: int = 1,
) -> dict[str, Any]:
    """2-stage full-res crop + zoom + grid click for tiny/hard-to-hit UI elements."""
    raw_png = _LAST_RAW_PNG or livin_tools.screenshot(region=None, save_path=None)
    img = Image.open(BytesIO(raw_png)).convert("RGB")
    sw, sh = img.size
    if not isinstance(region_bbox, (list, tuple)) or len(region_bbox) != 4:
        raise ValueError("region_bbox must be [left, top, right, bottom] in normalized 0-1000 space.")
    l, t, r, b = [max(0.0, min(1000.0, float(v))) for v in region_bbox]
    if r <= l or b <= t:
        raise ValueError(f"Invalid region_bbox: {region_bbox}")
    # Expand tight boxes slightly so the target is never clipped at an edge
    pad_x = max(35.0, (r - l) * 0.15)
    pad_y = max(35.0, (b - t) * 0.15)
    l, r = max(0.0, l - pad_x), min(1000.0, r + pad_x)
    t, b = max(0.0, t - pad_y), min(1000.0, b + pad_y)
    px_l, px_t = round((l / 1000.0) * (sw - 1)), round((t / 1000.0) * (sh - 1))
    px_r, px_b = round((r / 1000.0) * (sw - 1)), round((b / 1000.0) * (sh - 1))
    crop = img.crop((px_l, px_t, max(px_l + 2, px_r), max(px_t + 2, px_b)))
    cw, ch = crop.size
    # Upscale small crops sharply so tiny buttons become large and easy to read
    upscale = min(3.0, 960.0 / max(1, max(cw, ch)))
    zoomed = crop.resize((max(2, round(cw * upscale)), max(2, round(ch * upscale))), Image.LANCZOS) if upscale > 1.0 else crop
    z_buf = BytesIO()
    zoomed.save(z_buf, format="PNG")
    gridded_zoom = _draw_grid_png(z_buf.getvalue(), max_width=960, high_res=True)

    active_provider = _ACTIVE_PROVIDER or get_active_provider() or "gemini"
    raw = routers.chat_completion(
        provider=active_provider,
        model=_ACTIVE_MODEL,
        prompt=(
            f"ZOOMED CROP OF THE SCREEN. Locate the exact clickable center of: {target!r}.\n"
            "Use the cyan 0-1000 grid on this zoomed image and return ONLY JSON:\n"
            '{"found": true, "bbox": [left, top, right, bottom]}\n'
            'If not visible in this crop, return {"found": false, "bbox": null}.'
        ),
        image_bytes=gridded_zoom,
        mime_type="image/png",
        temperature=0.0,
        max_tokens=256,
        json_mode=True,
    )
    parsed = _parse_json(raw)
    zb = parsed.get("bbox")
    if not parsed.get("found") or not isinstance(zb, (list, tuple)) or len(zb) != 4:
        return {"found": False, "target": target, "error": "Target not found in zoomed crop."}
    zcx = (float(zb[0]) + float(zb[2])) / 2.0
    zcy = (float(zb[1]) + float(zb[3])) / 2.0
    desk_x = max(0, min(sw - 1, round(px_l + (zcx / 1000.0) * max(1, cw - 1))))
    desk_y = max(0, min(sh - 1, round(px_t + (zcy / 1000.0) * max(1, ch - 1))))
    if int(clicks) >= 2:
        livin_tools.double_click(desk_x, desk_y, button=button)
    else:
        livin_tools.click(desk_x, desk_y, button=button)
    return {"found": True, "target": target, "x": desk_x, "y": desk_y, "crop": [px_l, px_t, px_r, px_b]}


def _compact_tasks_history(tasks_history: list[dict[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    """Return a compact summary of the last few cycles (always preserving human_help Q&A)."""
    out = []
    for item in tasks_history[-limit:]:
        resp = item.get("llm_response") or {}
        results = item.get("tool_results") or []
        summary: dict[str, Any] = {
            "cycle": item.get("cycle"),
            "step": resp.get("current_step"),
            "completed": resp.get("completed", False),
            "tools": [
                {"name": r.get("tool"), "status": r.get("status"), "error": r.get("error")}
                for r in results
            ],
        }
        if item.get("human_help") or resp.get("human_help"):
            summary["human_help"] = True
            summary["ques_to_human"] = item.get("ques_to_human") or resp.get("ques_to_human")
            summary["human_answer"] = item.get("human_answer")
        out.append(summary)
    return out


def human_in_loop(
    cycle: int,
    user_query: str,
    response: dict[str, Any],
    ask_user: Any = None,
) -> dict[str, Any] | None:
    """When response['human_help'] (or requires_user_input) is True, ask the human via Telegram/callback or terminal and save reply to tasks_memory.json."""
    if response.get("human_help") is not True and response.get("requires_user_input") is not True:
        return None
    question = str(
        response.get("ques_to_human")
        or response.get("user_question")
        or "I need your help to continue. What should I do next?"
    ).strip()

    if callable(ask_user):
        answer = str(ask_user(question) or "").strip()
    else:
        print(f"\n[HUMAN HELP] {question}")
        answer = input("Your reply: ").strip()

    # Save question & human reply into tasks_memory.json and chat_history.json
    memory = load_tasks_memory()
    entry = {
        "cycle": cycle,
        "timestamp": _now_iso(),
        "user_query": user_query,
        "human_help": True,
        "ques_to_human": question,
        "human_answer": answer,
        "llm_response": response,
        "tool_results": [
            {"tool": "human_in_loop", "status": "success", "question": question, "answer": answer}
        ],
    }
    memory.append(entry)
    save_tasks_memory(memory)
    append_chat_history("assistant", question)
    append_chat_history("user", answer)
    return entry


def wait(seconds: float = 2.0) -> dict[str, Any]:
    """Pause execution for the given number of seconds."""
    secs = max(0.1, float(seconds))
    time.sleep(secs)
    return {"waited_seconds": secs}


# Registry of all tools imported from tools.py (+ wait helper)
tool_registry: dict[str, Any] = {
    "click": livin_tools.click,
    "zoom_click": zoom_click,
    "left_click": livin_tools.left_click,
    "right_click": livin_tools.right_click,
    "double_click": livin_tools.double_click,
    "move_cursor": livin_tools.move_cursor,
    "drag": livin_tools.drag,
    "paint_tool": livin_tools.paint_tool,
    "scroll": livin_tools.scroll,
    "type_text": livin_tools.type_text,
    "paste_text": livin_tools.paste_text,
    "set_clipboard_text": livin_tools.set_clipboard_text,
    "press_key": livin_tools.press_key,
    "press_keys": livin_tools.press_keys,
    "long_press_key": livin_tools.long_press_key,
    "reveal_taskbar": livin_tools.reveal_taskbar,
    "maximize_active_window": livin_tools.maximize_active_window,
    "screenshot": livin_tools.screenshot,
    "start_screen_recording": livin_tools.start_screen_recording,
    "stop_screen_recording": livin_tools.stop_screen_recording,
    "serper_search": livin_tools.serper_search,
    "run_shortcut": run_shortcut,
    "wait": wait,
}

# List of available tool names passed into send_to_llm()
tool_list: list[str] = list(tool_registry.keys())


def _ensure_memory_files() -> None:
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    if not TASKS_MEMORY_FILE.exists():
        TASKS_MEMORY_FILE.write_text("[]", encoding="utf-8")
    if not CHAT_HISTORY_FILE.exists():
        CHAT_HISTORY_FILE.write_text("[]", encoding="utf-8")


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def get_user_query(message: str | None = None, prompt_text: str = "Enter task: ") -> str:
    """First step: return the task message received from terminal or Telegram."""
    if message is not None:
        return str(message).strip()
    return input(prompt_text).strip()


def load_tasks_memory() -> list[dict[str, Any]]:
    _ensure_memory_files()
    try:
        data = json.loads(TASKS_MEMORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_tasks_memory(memory: list[dict[str, Any]]) -> None:
    _ensure_memory_files()
    TASKS_MEMORY_FILE.write_text(
        json.dumps(memory, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )


def update_tasks_memory(
    cycle: int,
    user_query: str,
    response: dict[str, Any],
    tool_results: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Append the current cycle's LLM JSON response + tool results to memory/tasks_memory.json."""
    memory = load_tasks_memory()
    entry = {
        "cycle": cycle,
        "timestamp": _now_iso(),
        "user_query": user_query,
        "llm_response": response,
        "tool_results": tool_results,
    }
    memory.append(entry)
    save_tasks_memory(memory)
    return memory


def load_chat_history() -> list[dict[str, Any]]:
    _ensure_memory_files()
    try:
        data = json.loads(CHAT_HISTORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_chat_history(history: list[dict[str, Any]]) -> None:
    _ensure_memory_files()
    CHAT_HISTORY_FILE.write_text(
        json.dumps(history, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )


def append_chat_history(role: str, content: str) -> list[dict[str, Any]]:
    history = load_chat_history()
    history.append({"role": role, "content": content, "timestamp": _now_iso()})
    save_chat_history(history)
    return history


def screenshot() -> bytes:
    """Capture the current screen in memory and return PNG bytes."""
    return livin_tools.screenshot(region=None, save_path=None)


def _parse_json(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    text = str(raw or "").strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start:end + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        cleaned = re.sub(r",\s*([}\]])", r"\1", text)
        py_like = re.sub(r"\btrue\b", "True", cleaned)
        py_like = re.sub(r"\bfalse\b", "False", py_like)
        py_like = re.sub(r"\bnull\b", "None", py_like)
        parsed = ast.literal_eval(py_like)
        if isinstance(parsed, dict):
            return parsed
        raise ValueError("LLM response is not a JSON object.")


def _get_window_maximize_warning(screen_w: int, screen_h: int) -> str:
    """Warn the LLM immediately when the active foreground window is smaller than full screen."""
    try:
        rect = livin_tools.get_foreground_window_rect()
        if not rect:
            return ""
        _, _, win_w, win_h = rect
        if win_w <= 0 or win_h <= 0:
            return ""
        if win_w < screen_w * 0.85 or win_h < screen_h * 0.85:
            return (
                f"ACTIVE WINDOW IS NOT MAXIMIZED ({win_w}x{win_h} on {screen_w}x{screen_h} screen). "
                "BEFORE clicking anything inside it, FIRST click its visible Maximize button (□) "
                "on the title bar or call maximize_active_window. Verify it is maximized on the next screenshot."
            )
    except Exception:
        pass
    return ""


def send_to_llm(
    text: str,
    image: bytes,
    history_chat: list[dict[str, Any]],
    tasks_history: list[dict[str, Any]],
    provider: str | None = None,
    model: str | None = None,
    last_click_norm: tuple[int, int] | None = None,
    screen_note: str = "",
    loop_warning: str = "",
    high_res: bool = False,
) -> dict[str, Any]:
    """Send query, screenshot (with 0-1000 grid & crosshair), chat history, task history, and tool_list to the LLM."""
    global _LAST_RAW_PNG, _ACTIVE_PROVIDER, _ACTIVE_MODEL
    active_provider = provider or get_active_provider() or "gemini"
    _LAST_RAW_PNG = image
    _ACTIVE_PROVIDER = active_provider
    _ACTIVE_MODEL = model
    screen_w, screen_h = livin_tools.get_screen_size()
    maximize_warning = _get_window_maximize_warning(screen_w, screen_h)
    prompt = json.dumps(
        {
            "user_query": text,
            "screen_dimensions": {"width": screen_w, "height": screen_h},
            "maximize_warning": maximize_warning,
            "screen_state": screen_note,
            "loop_warning": loop_warning,
            "tool_list": tool_list,
            "tasks_history": _compact_tasks_history(tasks_history, limit=5),
        },
        ensure_ascii=False,
        default=str,
    )
    raw = routers.chat_completion(
        provider=active_provider,
        prompt=prompt,
        model=model,
        image_bytes=_draw_grid_png(image, last_click_norm=last_click_norm, high_res=high_res),
        mime_type="image/png" if high_res else "image/jpeg",
        temperature=0.2,
        max_tokens=4096,
        json_mode=True,
        system_prompt=SYSTEM_PROMPT,
    )
    return _parse_json(raw)


def extract_actions(response: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract actions/tools from the LLM response and convert normalized 0-1000 bbox to exact desktop pixels."""
    raw_tools = response.get("tools") or response.get("actions") or []
    if not isinstance(raw_tools, list):
        return []
    sw, sh = livin_tools.get_screen_size()
    out: list[dict[str, Any]] = []
    for item in raw_tools:
        if not isinstance(item, dict) or not item.get("function_name"):
            continue
        name = item["function_name"]
        raw_args = item.get("arguments") if isinstance(item.get("arguments"), dict) else item.get("params", {})
        args = dict(raw_args or {})
        coord_space = (item.get("coord_space") or args.pop("coord_space", None) or "normalized").lower()
        bbox = item.get("bbox") or args.pop("bbox", None)
        if isinstance(bbox, dict) and all(k in bbox for k in ("x1", "y1", "x2", "y2")):
            bbox = [bbox["x1"], bbox["y1"], bbox["x2"], bbox["y2"]]
        if isinstance(bbox, (list, tuple)) and len(bbox) == 4 and name not in ("paint_tool", "screenshot", "record_screen"):
            cx = (float(bbox[0]) + float(bbox[2])) / 2.0
            cy = (float(bbox[1]) + float(bbox[3])) / 2.0
            if coord_space == "normalized":
                args["x"] = max(0, min(sw - 1, round((cx / 1000.0) * (sw - 1))))
                args["y"] = max(0, min(sh - 1, round((cy / 1000.0) * (sh - 1))))
            else:
                args["x"] = max(0, min(sw - 1, round(cx)))
                args["y"] = max(0, min(sh - 1, round(cy)))
        elif "x" in args and "y" in args and coord_space == "normalized" and float(args["x"]) <= 1000 and float(args["y"]) <= 1000:
            args["x"] = max(0, min(sw - 1, round((float(args["x"]) / 1000.0) * (sw - 1))))
            args["y"] = max(0, min(sh - 1, round((float(args["y"]) / 1000.0) * (sh - 1))))
        out.append({"function_name": name, "arguments": args})
    return out


def execute_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Execute extracted tools strictly one by one, completing each before starting the next or next cycle."""
    results = []
    total = len(tools)
    for idx, tool in enumerate(tools):
        name = tool["function_name"]
        raw_args = tool.get("arguments", {})
        function = tool_registry.get(name)
        if function is None:
            print(f"Unknown tool: {name}")
            results.append({"tool": name, "status": "failed", "error": f"Unknown tool: {name}"})
            break
        try:
            args = normalize_action_params(name, raw_args)
            if name == "press_key":
                args["key"] = _to_vk(args["key"])
                result = function(**args)
            elif name == "press_keys":
                keys = [_to_vk(k) for k in args["keys"]]
                result = function(*keys)
            else:
                result = function(**args)
            results.append({"tool": name, "status": "success", "result": result})
            if idx < total - 1:
                time.sleep(0.25)
        except Exception as e:
            results.append({"tool": name, "status": "failed", "error": str(e)})
            break
    return results
