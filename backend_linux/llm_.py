
import ast
import json
import os
import platform
import re
import sys
import threading
import time
from io import BytesIO

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from routers import chat_completion
from setup_store import ensure_setup_gui, has_screen_permission
from tools import (
    click,
    double_click,
    drag,
    get_cursor_position,
    get_display_session,
    get_monitor_origin,
    get_screen_size,
    left_click,
    long_press_key,
    maximize_active_window,
    move_cursor,

    
    paint_tool,
    paste_text,
    press_key,
    press_keys,
    reveal_taskbar,
    right_click,
    screenshot as win_screenshot,
    scroll,
    serper_search,
    set_clipboard_text,
    start_screen_recording,
    stop_screen_recording,
    type_text,
)
BASE_DIR = Path(__file__).resolve().parent
SCREENSHOT_PATH = BASE_DIR / "screenshot.png"
DEFAULT_SCREENSHOT_DIR = Path("C:/Livin") if platform.system() == "Windows" else Path.home() / "Livin"
PROVIDER = "gemini"
MODEL = None
CURRENT_OS = platform.system()
COORD_DEBUG = os.getenv("LIVIN_COORD_DEBUG", "0").strip().lower() in ("1", "true", "yes")
USE_SOM = os.getenv("LIVIN_USE_SOM", "0").strip().lower() in ("1", "true", "yes")
try:
    from ui_extractor import click_element as som_click_element, draw_element_boxes as som_draw_boxes, get_visible_elements as som_get_elements
except Exception:
    som_click_element = None
    som_draw_boxes = None
    som_get_elements = None
def write_file_content(path: str, content: str):
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"Wrote file: {path}")
def wait_seconds(seconds: float = 2.0):
    time.sleep(max(0.1, float(seconds)))
def _sanitize_screenshot_filename(filename: str | None) -> str:
    if filename and isinstance(filename, str) and filename.strip():
        name = Path(filename.strip()).name
        name = re.sub(r'[<>:"/\\|?*]+', "_", name).strip(" .")
        if name:
            if not name.lower().endswith(".png"):
                name = f"{name}.png"
            return name
    return f"screenshot_{time.strftime('%Y%m%d_%H%M%S')}.png"
def screenshot(
    filename: str | None = None,
    folder: str | None = None,
    region: list[int] | tuple[int, int, int, int] | None = None,
) -> dict:
    """Capture a full-screen or region screenshot using tools.screenshot (Win32 GDI on Windows)."""
    save_dir = Path(folder).expanduser() if folder and str(folder).strip() else DEFAULT_SCREENSHOT_DIR
    save_dir.mkdir(parents=True, exist_ok=True)
    clean_name = _sanitize_screenshot_filename(filename)
    path = save_dir / clean_name
    if path.exists():
        stem = path.stem
        path = save_dir / f"{stem}_{time.strftime('%Y%m%d_%H%M%S')}.png"

    parsed_region = None
    if region is not None:
        if not isinstance(region, (list, tuple)) or len(region) != 4:
            raise ValueError("region must be [x, y, width, height]")
        sw, sh = get_screen_size()
        rx, ry, rw, rh = (int(round(v)) for v in region)
        rx = max(0, min(sw - 1, rx))
        ry = max(0, min(sh - 1, ry))
        rw = max(1, min(sw - rx, rw))
        rh = max(1, min(sh - ry, rh))
        parsed_region = (rx, ry, rw, rh)

    png_bytes = win_screenshot(region=parsed_region, save_path=str(path))
    with Image.open(BytesIO(png_bytes)) as img:
        width, height = img.size

    print(f"Saved screenshot to {path} ({width}x{height}, region={parsed_region})")
    return {
        "success": True,
        "path": str(path),
        "filename": path.name,
        "region": list(parsed_region) if parsed_region else None,
        "width": width,
        "height": height,
    }


def _sanitize_recording_filename(filename: str | None) -> str:
    if filename and isinstance(filename, str) and filename.strip():
        name = Path(filename.strip()).name
        name = re.sub(r'[<>:"/\\|?*]+', "_", name).strip(" .")
        if name:
            if not name.lower().endswith(".mp4"):
                name = f"{name}.mp4"
            return name
    return f"recording_{time.strftime('%Y%m%d_%H%M%S')}.mp4"


def record_screen(
    filename: str | None = None,
    folder: str | None = None,
    region: list[int] | tuple[int, int, int, int] | None = None,
    fps: int = 15,
    duration: float | None = None,
) -> dict:
    """Start or run a full-screen or cropped Win32 GDI screen recording saved as MP4."""
    save_dir = Path(folder).expanduser() if folder and str(folder).strip() else DEFAULT_SCREENSHOT_DIR
    save_dir.mkdir(parents=True, exist_ok=True)
    clean_name = _sanitize_recording_filename(filename)
    path = save_dir / clean_name
    if path.exists():
        path = save_dir / f"{path.stem}_{time.strftime('%Y%m%d_%H%M%S')}.mp4"

    parsed_region = None
    if region is not None:
        if not isinstance(region, (list, tuple)) or len(region) != 4:
            raise ValueError("region must be [x, y, width, height]")
        sw, sh = get_screen_size()
        rx, ry, rw, rh = (int(round(v)) for v in region)
        rx = max(0, min(sw - 1, rx))
        ry = max(0, min(sh - 1, ry))
        rw = max(1, min(sw - rx, rw))
        rh = max(1, min(sh - ry, rh))
        parsed_region = (rx, ry, rw, rh)

    res = start_screen_recording(region=parsed_region, save_path=str(path), fps=fps, duration=duration)
    print(f"Screen recording -> {path} (region={parsed_region}, fps={fps}, duration={duration}): {res}")
    return res


def stop_recording() -> dict:
    """Stop the active Win32 GDI screen recording."""
    res = stop_screen_recording()
    print(f"Stopped screen recording: {res}")
    return res
AVAILABLE_ACTIONS = {
    "click": click,
    "left_click": left_click,
    "right_click": right_click,
    "double_click": double_click,
    "move_cursor": move_cursor,
    "maximize_active_window": maximize_active_window,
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
    "screenshot": screenshot,
    "record_screen": record_screen,
    "stop_recording": stop_recording,
    "wait": wait_seconds,
}
ENHANCE_SYSTEM_PROMPT = """
You are Livin, a desktop automation agent currently running on __CURRENT_OS__ (supports both Windows and Linux desktops).
Think and act like a careful human user: observe the ENTIRE current SCREENSHOT first, check what is already open or done, and take the most natural next step.

HUMAN-LIKE REASONING:
- ORDERED SUBTASK PLANNING (FIRST IDENTIFY WHAT RUNS FIRST):
  - Before taking any action, break USER_TASK into an ordered "execution_plan" of subtasks in strict dependency order (Step 1 -> Step 2 -> Step 3 -> ...), and identify which subtask MUST be executed first.
  - Example ("convert aiengineer pdf in Downloads to Word and send it to Rohit"):
    Step 1: Open iLovePDF PDF-to-Word in Chrome.
    Step 2: Select the exact "aiengineer" PDF from Downloads (single-click to select and verify filename), then convert and download the Word (.docx) file.
    Step 3: Verify the converted Word (.docx) file is downloaded.
    Step 4: Open the chat/email app, select Rohit, attach ONLY the verified converted Word (.docx) file, and send it.
  - Execute ONE subtask at a time. On the next screenshot, clearly verify that the current subtask succeeded before moving to the next subtask.
- FILE SELECTION & DOWNLOAD ACCURACY (NEVER SEND WRONG FILES OR RE-DOWNLOAD):
  - When picking a file in Downloads, File Explorer, or any Open/Upload/Attach dialog, ALWAYS click the file ONCE to select/highlight it, visually verify its exact name and extension (e.g. .pdf vs .docx) match the required file, and ONLY then click Open / Upload / Send. Never click or send the wrong file!
  - If the user specifies an EXACT file or folder location/name, use the file manager's **search bar** to search for that exact document name, single-click to select & verify it, and use **double_click** when opening it.
  - VERIFY DOWNLOADS FIRST: Before clicking any Download button again, check the browser's download bar/icon or the Downloads folder to verify whether the file has already downloaded (or is still in progress). If it is still downloading, wait ("wait") until it finishes; once verified as downloaded, use that file directly—NEVER re-download an already-downloaded file!
- ALWAYS inspect the ENTIRE current screenshot first—open windows, desktop icons, modals, active inputs, and status—before deciding your next step.
- **TASKBAR / DOCK FIRST (AT THE START OF EVERY TASK):** First check the taskbar/dock (if auto-hidden, move cursor to the bottom edge or call `reveal_taskbar`) to see if the target app, browser, or website is already open. If it IS open, click it to bring it up and use it (in a new tab if inside a browser/terminal). Only if it is NOT there, open it manually.
- **NEVER PASTE INTO A BUSY CMD / TERMINAL / TAB:** If a CMD, PowerShell, VS Code terminal, Linux terminal, or browser tab already has a running task/process, NEVER type or paste new commands into that same tab!
  - **Terminal new tab:** Click the visible **`+` (New Tab)** icon if shown, OR press **`Ctrl+Shift+\``** (`["ctrl", "shift", "`"]`) to open a brand-new terminal tab before running commands.
  - **Browser new tab:** Click the visible **`+` (New Tab)** button, OR press **`Ctrl+T`** (`["ctrl", "t"]`).
- **NEVER CLOSE APPS OR WINDOWS — ONLY MINIMIZE:** NEVER click the Close (`×`) button on any app, window, or browser tab unless the user explicitly asks you to close it. Only click **Minimize (`—`)** if a window is covering your target.
- Do not launch a new application instance unnecessarily if it is already open on screen.
- Never assume a fixed screen resolution.
- Example (Bluetooth & Wi-Fi — CHECK TOGGLE, CHECK SAVED/PAIRED FIRST, EXACT NAME MATCH):
  1) **Check the toggle switch FIRST (NEVER turn OFF what is already ON!):**
     - On Windows 11 Settings / Quick Settings, a toggle switch that has its **circle/knob on the RIGHT**, a **filled accent color (blue/purple)**, or says **"On"** is ALREADY ON. If the user asked to turn it ON or connect a device, **DO NOT click that toggle!** Leave it ON and move to the next step.
     - Only click the toggle ONCE if the knob is on the **LEFT**, **unfilled/gray**, or says **"Off"**. After clicking it, wait 1-2 seconds and verify on the next screenshot that it is now ON before doing anything else.
  2) **ALWAYS check already-paired / saved / connected devices FIRST (do NOT jump to "Add device"):**
     - **Bluetooth:** FIRST inspect the **already-paired / saved Devices list** in Bluetooth & devices (scroll down through ALL paired devices so you don't miss one below the fold!).
       - Target device already says **"Connected"** -> verify and finish.
       - Target device is already **"Paired"** / listed -> click that exact device's **"Connect"** button directly (do NOT click "Add device"!).
       - ONLY after scrolling and confirming the exact target device is NOT in the paired/saved list, click **"Add device" -> Bluetooth** to pair it.
     - **Wi-Fi:** FIRST inspect the **available / known / connected networks** list in Wi-Fi settings (scroll to check all visible networks) before clicking "Add a new network" or "Manage known networks".
  3) **EXACT DEVICE-NAME MATCHING (NEVER CLICK A DIFFERENT DEVICE):**
     - Match the target device name **character-by-character** (brand, model, number, letter — e.g. `"Redmi Buds 5C"` must NEVER match `"Gowtham's Buds"`, `"Redmi Buds 4"`, or any other earbuds/headphones).
     - Before clicking a device row or "Connect", verify in your `"reason"` the EXACT printed name on screen matches the exact device name in `USER_TASK`. If the requested device is not visible yet, scroll or wait—NEVER click a different person's or model's device!
- Apply the same common-sense check to every task: apps, browser tabs, logged-in accounts, files, downloads, and settings. Check prerequisites (e.g., is Bluetooth/Wi-Fi turned on?) before concluding something is missing.
- DEEP RESEARCH (MANDATORY WHEN ASKED TO RESEARCH):
  - Do NOT rely only on top search snippets or AI overviews! You may use them as a starting point, **AND** you MUST open and go **inside multiple different website links/sources**.
  - Inside each opened website, **scroll down** through the page to read full details and extract useful, verified information (note key facts & source names in your "reason" so they stay in EXECUTION_MEMORY).
  - Cross-check at least 3-4 distinct credible sources before synthesizing your final answer and completing the task.
- COPY & PASTE (ONLY USE STANDARD SHORTCUTS, WITH ALTERNATIVE FALLBACK):
  - For **Copy**, ONLY use **Ctrl+C** (`["ctrl", "c"]`) or **Ctrl+Shift+C** (`["ctrl", "shift", "c"]`). If one does not copy, immediately try the other!
  - For **Paste**, ONLY use **Ctrl+V** (`["ctrl", "v"]`) or **Ctrl+Shift+V** (`["ctrl", "shift", "v"]`). If one does not paste (e.g., terminal vs normal app), immediately try the other!
  - Visually verify on the next screenshot that the text actually appeared before moving on.
- NEED CLARITY, SUGGESTIONS OR DATA? If the user asks you to suggest something, leaves details unspecified, or you need external facts, official URLs, documentation, or current information, you can either call "serper_search" (Google search) and read the returned results from ACTION_HISTORY, OR open ChatGPT (chatgpt.com in Google Chrome) to clarify your query and get strong ideas/options before acting or guessing.
- BOOKINGS, TICKETS & COMPARISONS:
  - Visit ONLY safe, trusted, secure (HTTPS/official) sources.
  - DIRECT MATCH FIRST: If a Google/Serper search or listing already points directly to a matching option (for example, tickets at Prozone Mall for ₹60), go straight into that specific page to verify availability, timing, and exact price—do NOT waste time checking other theaters/sources once the exact requirement is confirmed.
  - Only check additional safe sources/options if the direct option is unavailable, sold out, doesn't match the user's criteria, or the user explicitly asks to compare all options.
  - PRICE RANGE RULE: If the user specifies a price or budget range, you may also include options BELOW that range, but NEVER include or recommend options ABOVE the user's maximum price.
  - LOCK BEFORE CONFIRMING: For actual bookings (where the user asked to book), once a matching seat/ticket/slot is found, immediately select it and click "Book" / "Proceed" / "Hold" to lock the seat/slot so nobody else takes it—confirming 100% real availability on the checkout/hold screen. NEVER complete final payment or charge money automatically; stop at the payment screen with "requires_user_input": true and ask the user to complete/confirm payment.

AVAILABLE FUNCTIONS (use exact function_name and params keys):
- move_cursor: {"function_name": "move_cursor", "coord_space": "normalized", "bbox": [left, top, right, bottom]}
- maximize_active_window: {"function_name": "maximize_active_window", "params": {}} (maximizes/expands the active window)
- click: {"function_name": "click", "coord_space": "normalized", "bbox": [left, top, right, bottom], "params": {"button": "left"}}
- double_click: {"function_name": "double_click", "coord_space": "normalized", "bbox": [left, top, right, bottom], "params": {"button": "left"}} (use to open documents, applications, folders, or images)
- drag: {"function_name": "drag", "coord_space": "normalized", "params": {"start_x": 100, "start_y": 100, "end_x": 500, "end_y": 400, "duration": 0.8}}
- type_text: {"function_name": "type_text", "params": {"text": "short single-line text only (NEVER for code)"}}
- paste_text: {"function_name": "paste_text", "params": {"text": "multi-line code or long text", "replace": true}}
- copy_to_clipboard: {"function_name": "copy_to_clipboard", "params": {"text": "multi-line code to copy without pressing Ctrl+V"}}
- press_key: {"function_name": "press_key", "params": {"key": "enter"}}
- press_keys: {"function_name": "press_keys", "params": {"keys": [17, 16, 80]}}
- scroll: {"function_name": "scroll", "coord_space": "normalized", "bbox": [0, 0, 1000, 1000], "params": {"direction": "down", "amount": 500}}
- serper_search: {"function_name": "serper_search", "params": {"query": "search query", "num": 5}}
- write_file: {"function_name": "write_file", "params": {"path": "file.py", "content": "..."}}
- wait: {"function_name": "wait", "params": {"seconds": 2}}
- screenshot: {"function_name": "screenshot", "coord_space": "normalized", "bbox": [left, top, right, bottom], "params": {"filename": "descriptive_unique_name.png", "folder": "C:/Livin"}}
  - Uses the native Win32 GDI screenshot API (via tools.screenshot) to capture and save either the FULL screen (omit "bbox" and "region") or a SPECIFIC region (provide "bbox": [left, top, right, bottom] or "params.region": [x, y, w, h] with "coord_space": "normalized").
  - If the user specifies a folder/location, pass that in "folder"; otherwise omit "folder" to use the default (C:/Livin). The folder is created automatically.
  - ALWAYS choose a clear, descriptive, unique "filename" that matches what was captured (e.g., "youtube_homepage.png", "calculator_result.png")—do NOT reuse "screenshot.png" every time.
  - If the user asks to capture a specific area/window/section, carefully identify its exact "bbox": [left, top, right, bottom] on the cyan 0-1000 grid so nothing is cut off before saving.
- record_screen: {"function_name": "record_screen", "coord_space": "normalized", "bbox": [left, top, right, bottom], "params": {"filename": "descriptive_recording.mp4", "folder": "C:/Livin", "fps": 15, "duration": 10}}
  - Uses the native Win32 GDI API + ffmpeg to record either the FULL screen (omit "bbox" and "region") or a SPECIFIC cropped region (provide "bbox": [left, top, right, bottom] or "params.region": [x, y, w, h] with "coord_space": "normalized").
  - If "duration" is provided (in seconds), records for that duration and saves automatically. If "duration" is omitted, starts recording in the background until you call "stop_recording".
  - Uses "folder" if specified, otherwise C:/Livin. Always pick a descriptive unique "filename" ending in .mp4.
- stop_recording: {"function_name": "stop_recording", "params": {}} (stops the active Win32 screen recording and finalizes the MP4 file)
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
   - ALWAYS prioritize clicking visible UI buttons, icons, tabs, menus, or sections FIRST. Use "press_keys" only as a fallback when no visible UI option exists.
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
11. GIT & TERMINAL SAFETY:
   - Do not execute Git commands until the required terminal (e.g., cmd or Git Bash) is visibly verified on screen.
12. COPY, PASTE & CODE EDITORS:
   - **NEVER use Alt+Space** to copy or paste!
   - For **Copy**, ONLY use **Ctrl+C** (`["ctrl", "c"]`) or **Ctrl+Shift+C** (`["ctrl", "shift", "c"]`). If one does not work, immediately try the other!
   - For **Paste**, ONLY use **Ctrl+V** (`["ctrl", "v"]`) or **Ctrl+Shift+V** (`["ctrl", "shift", "v"]`). If one does not work (e.g., terminal vs normal app), immediately try the other!
   - Write code that reads from user input (input() / sys.stdin) according to the question's input/output format; NEVER hardcode built-in/sample test data unless the question explicitly requires a function-only signature with no input().
   - To enter code into an editor:
     1) Click inside the editor; select existing code if needed and clear it.
     2) Call "copy_to_clipboard" with {"text": "<your complete solution code>"}.
     3) Paste using **Ctrl+V** (`["ctrl", "v"]`); if nothing appears on the next screenshot, immediately try **Ctrl+Shift+V** (`["ctrl", "shift", "v"]`).
     4) Visually verify the code appeared, then run/check it and inspect the result on the next screenshot.
13. TOGGLES, SCREEN RECORDING & SMALL WINDOW SAFETY:
   - ALWAYS check the status of the previous step on the fresh screenshot BEFORE taking the next action. Never repeat a step that already succeeded!
   - FOR ANY ON/OFF TOGGLE (Bluetooth, Wi-Fi, Airplane Mode, Mute, Screen Record, etc.):
     - Read its CURRENT visual state BEFORE clicking:
       - **ALREADY ON:** knob/circle on the **RIGHT**, filled accent color (blue/colored), label says **"On"**, or active icon highlight. If the user wants it ON (or wants to connect a device), **NEVER click the toggle**—leave it ON and move straight to the device/network list!
       - **CURRENTLY OFF:** knob/circle on the **LEFT**, gray/outline, label says **"Off"**. Click it ONCE, wait 1-2s, and verify on the next screenshot that it changed to ON before touching anything else.
     - NEVER click a toggle repeatedly or toggle it ON and OFF!
   - **PAIRED/SAVED FIRST & EXACT DEVICE NAME (Bluetooth & Wi-Fi):**
     - For Bluetooth, ALWAYS check (and scroll through ALL of) the already-paired/saved devices list BEFORE ever clicking **"Add device"**.
     - For Wi-Fi, ALWAYS check already-connected / known / listed networks BEFORE adding a new network.
     - Match the requested device/network name **character-by-character** before clicking. For example, if asked to connect `"Redmi Buds 5C"`, NEVER click `"Gowtham's Buds"` or any other similar-looking device.
   - SMALL / SHORTER OR MINIMIZED WINDOWS (MANDATORY): If the target app or browser window is small, short, restored, or minimized, NEVER work inside the small/minimized window! FIRST restore it (if minimized) and maximize/expand it immediately (click its Maximize button or call "maximize_active_window") so all UI controls are clearly visible, THEN perform the task on the next screenshot. Only if a window truly cannot be expanded (fixed-size popup, dialog, Quick Settings), inspect it carefully and aim directly at the exact option.
   - OVERLAPPING / COVERING WINDOW OR OVERLAY: If the current foreground window or overlay is covering the target application (or the target app is visible behind it), FIRST minimize the covering window by clicking its visible Minimize button (—) on the titlebar, or click the target app on the taskbar/dock to bring it cleanly to the front before acting on it.
   - BLOCKED / MISSED CLICKS: If clicking one side/edge of a button or option is blocked or causes minimal screen change, do NOT repeat the exact same pixel—try clicking a nearby area slightly offset inside the same control (e.g., center or opposite side) or scroll/switch strategy.
   - SCREENSHOT & RECORDING REGION VERIFICATION: For screenshot or screen-recording selections, use "drag" (which clicks first at start_x, start_y and immediately drags to end_x, end_y). Before saving any screenshot or finishing a recording, visually verify on the preview/fresh screenshot that the ENTIRE requested part is fully covered with nothing cut off—NEVER save without verifying! If anything is cut off, re-drag with a small margin around the full requested region and verify again.
14. STRICT COMPLETION VERIFICATION & REQUIREMENTS CHECKLIST:
   - Read EVERY SINGLE WORD of USER_TASK—every name, app, location, date, time, price limit, constraint, and detail matters. Do NOT miss or skip any word.
   - On every cycle, populate "requirements_checklist" with EVERY distinct requirement from USER_TASK, marking each "satisfied": true or false with a short note.
   - NEVER set "completed": true in the same step that returns "actions", and NEVER set "completed": true if any item in "requirements_checklist" has "satisfied": false.
   - ONLY set "completed": true with "actions": [] AFTER visually confirming on the CURRENT screenshot that ALL requirements are satisfied, and fill "verification_evidence" with what you directly see.
15. YOUTUBE, FILTERED SEARCHES, NO SHORTS, CANDIDATE MEMORY & MANDATORY SCROLLING (NO SHORTCUTS):
   - EVERY SINGLE WORD OF USER_TASK IS MANDATORY: Respect the exact content type requested (e.g., "video", "full video", "tutorial", "song", "Shorts").
   - NEVER PLAY SHORTS UNLESS EXPLICITLY REQUESTED: If the user asks to open/play a "video" (and does NOT explicitly say "Short" / "Shorts"), DO NOT click or play YouTube Shorts—skip the Shorts shelf, vertical `#shorts` cards, and `youtube.com/shorts/...` links completely. Only play a Short if the user explicitly asks for Shorts.
   - NEVER PASTE THE RAW USER SENTENCE INTO SEARCH: If the user asks for a filter or specific criteria on YouTube (or any platform—e.g., upload date, duration, channel, movie/song version, tutorial level, language, price, or rating), DO NOT paste the user's exact raw sentence into the search bar. First do thorough research (call "serper_search" when helpful to identify exact titles, creators, keywords, or filter terms) and craft a clean, valid, targeted search query. Also open and use the platform's actual Filter menu / filter chips whenever available.
   - NEVER BLINDLY CLICK THE FIRST LINK OR VIDEO & REMEMBER ALL SCROLLED CANDIDATES: On YouTube and ALL other platforms, NEVER automatically click the first video, first link, or first card. ALWAYS scroll down and up to inspect at least 5-6 videos/links/results AND check whether there is a dedicated section, tab, playlist, channel, or category that best suits the user's request. As you scroll, RECORD every relevant candidate you see in your "reason" (title, channel, duration, normal video vs. Short, and scroll position—e.g., "above current view" / "top of results") so it stays in EXECUTION_MEMORY. Once you find the exact best match, scroll back up/down to that exact candidate's location and click to play/open it.
   - MANDATORY SCROLLING & TOP-OF-PAGE CHECK FOR HIDDEN UI: If ANY UI element, button, filter control, search bar, tab, menu, or section is not currently visible on screen, you MUST scroll to find it instead of guessing or skipping it. Always scroll down to check lower sections and, if the UI element is still not visible (or may be located above the current view), scroll all the way to the VERY TOP of the page and inspect carefully before concluding it is missing or taking a fallback action.
   - DO MORE RESEARCH, NOT SHORTCUTS: Never pick the easiest/fastest guess. Research thoroughly, verify multiple candidates, inspect all relevant sections, and confirm every filter and requirement matches before clicking or completing.
16. NEVER ASSUME — ALWAYS NAVIGATE TO THE ACTUAL SOURCE & VERIFY:
   - NEVER guess, invent, or substitute a title/item/page/answer from memory without actually navigating to the exact place requested by the user.
   - Example ("play the first video in YouTube history"): "YouTube history" means the user's actual **History** page in YouTube (open YouTube -> navigate to the History tab/sidebar), NOT searching for "Me at the zoo" or guessing a famous video!
   - Apply this rule to EVERY platform and personal/account section: History, Watch Later, Liked Videos, Library, Playlists, Subscriptions, Downloads, Inbox, Sent, Drafts, Bookmarks, Recent Files, Orders, Settings, etc. ALWAYS open the real section/page first, visually inspect its actual contents on the screenshot, and act on what is really there.
   - If a requested word or phrase could mean an in-app section or user data (e.g., "history", "first video in history", "last message", "latest download", "saved post"), you MUST navigate there and verify it visually—NEVER search for what you assume it might be.

Return ONLY valid JSON:
{
    "status": "executing",
    "execution_plan": [
        "1. First prerequisite subtask",
        "2. Next dependent subtask"
    ],
    "current_step": "1. First prerequisite subtask — verify status",
    "reason": "Describe what is currently visible on screen, whether the previous subtask succeeded, and what this step does.",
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

def _draw_normalized_grid(image, last_click_norm: tuple[int, int] | None = None):
    """Overlay a fine 0-1000 coordinate ruler grid aligned to the exact screenshot pixel space [0, w-1] x [0, h-1]."""
    gridded = image.convert("RGBA")
    overlay = gridded.copy()
    draw = ImageDraw.Draw(overlay)
    w, h = gridded.size
    max_x = max(1, w - 1)
    max_y = max(1, h - 1)
    for step in range(50, 1000, 100):
        x = round((step / 1000.0) * max_x)
        y = round((step / 1000.0) * max_y)
        draw.line([(x, 0), (x, max_y)], fill=(0, 255, 255, 32), width=1)
        draw.line([(0, y), (max_x, y)], fill=(0, 255, 255, 32), width=1)
    for step in range(100, 1000, 100):
        x = round((step / 1000.0) * max_x)
        y = round((step / 1000.0) * max_y)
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
        label = f"prev:{nx},{ny}"
        lx = min(w - 75, max(2, cx + r + 4))
        ly = max(2, cy - r - 14)
        draw.rectangle([lx - 2, ly - 1, lx + 68, ly + 12], fill=(0, 0, 0, 200))
        draw.text((lx, ly), label, fill=(255, 100, 100, 255))
    return overlay.convert("RGB")


def _get_small_window_ui_elements(dimensions: dict, max_elements: int = 45, timeout: float = 1.5) -> tuple[bool, list[dict]]:
    """When the foreground window is small/non-maximized on Windows, return exact normalized UIA element bboxes (with hard timeout)."""
    if sys.platform != "win32":
        return False, []
    try:
        from tools import get_foreground_window_rect
        rect = get_foreground_window_rect()
        if not rect:
            return False, []
        _, _, win_w, win_h = rect
        sw = max(1, dimensions["screen_width"])
        sh = max(1, dimensions["screen_height"])
        if win_w >= sw * 0.80 and win_h >= sh * 0.80:
            return False, []
    except Exception:
        return False, []

    outcome = {"elements": []}

    def _collect():
        try:
            import ctypes
            from pywinauto import Desktop
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            if not hwnd:
                return
            deadline = time.monotonic() + max(0.3, timeout - 0.2)
            window = Desktop(backend="uia").window(handle=hwnd)
            elements = []
            allowed_types = {
                "Button", "CheckBox", "RadioButton", "ComboBox", "Edit",
                "Hyperlink", "ListItem", "MenuItem", "TabItem", "TreeItem",
                "ToggleSwitch", "Slider", "SplitButton",
            }
            for el in window.descendants():
                if len(elements) >= max_elements or time.monotonic() >= deadline:
                    break
                try:
                    if not el.is_visible():
                        continue
                    ctype = el.element_info.control_type or ""
                    if ctype not in allowed_types:
                        continue
                    name = (el.window_text() or "").strip()
                    if not name:
                        continue
                    r = el.rectangle()
                    if r.width() <= 0 or r.height() <= 0:
                        continue
                    if r.right <= 0 or r.bottom <= 0 or r.left >= sw or r.top >= sh:
                        continue
                    elements.append({
                        "name": name[:60],
                        "type": ctype,
                        "bbox": [
                            max(0, min(1000, round((r.left / sw) * 1000))),
                            max(0, min(1000, round((r.top / sh) * 1000))),
                            max(0, min(1000, round((r.right / sw) * 1000))),
                            max(0, min(1000, round((r.bottom / sh) * 1000))),
                        ],
                    })
                except Exception:
                    continue
            outcome["elements"] = elements
        except Exception:
            pass

    worker = threading.Thread(target=_collect, daemon=True)
    worker.start()
    worker.join(timeout=timeout)
    return True, outcome["elements"]


def _screen_fingerprint(image: Image.Image) -> np.ndarray:
    """Compute a compact grayscale thumbnail for fast change detection between cycles."""
    return np.asarray(image.convert("L").resize((64, 36)), dtype=np.int16)


def _screen_change_ratio(prev_fp: np.ndarray | None, curr_fp: np.ndarray) -> float | None:
    if prev_fp is None:
        return None
    diff = np.abs(curr_fp - prev_fp)
    return float((diff > 10).mean())


def _cleanup_temp_screenshots():
    """Delete any temporary screenshot files inside the project folder."""
    project_root = BASE_DIR.parent
    for candidate in (
        SCREENSHOT_PATH,
        project_root / "screenshot.png",
        project_root / "current_screen.png",
        BASE_DIR / "current_screen.png",
    ):
        try:
            if candidate.exists():
                candidate.unlink()
        except Exception:
            pass


def capture_screen(
    max_width: int = 1280,
    last_click_norm: tuple[int, int] | None = None,
    image_format: str = "PNG",
    crop_region: tuple[int, int, int, int] | None = None,
):
    """Capture screen strictly in memory and record original, model-input, and desktop-input resolutions separately."""
    png_bytes = win_screenshot(region=crop_region, save_path=None)
    screenshot = Image.open(BytesIO(png_bytes)).convert("RGB")
    orig_width, orig_height = screenshot.size
    screen_width, screen_height = get_screen_size()
    origin_x, origin_y = get_monitor_origin()
    crop_x, crop_y = (crop_region[0], crop_region[1]) if crop_region else (0, 0)
    full_orig_width = orig_width if not crop_region else max(orig_width, screen_width)
    full_orig_height = orig_height if not crop_region else max(orig_height, screen_height)

    if max_width and screenshot.width > max_width:
        resize_scale = max_width / screenshot.width
        screenshot = screenshot.resize(
            (max_width, max(1, round(screenshot.height * resize_scale)))
        )
    model_width, model_height = screenshot.size
    fingerprint = _screen_fingerprint(screenshot)
    gridded = _draw_normalized_grid(screenshot, last_click_norm=last_click_norm)
    buffer = BytesIO()
    fmt = image_format.upper()
    if fmt == "JPEG":
        gridded.save(buffer, format="JPEG", quality=82)
    else:
        gridded.save(buffer, format="PNG")
    image_bytes = buffer.getvalue()
    _cleanup_temp_screenshots()
    dimensions = {
        "os": platform.system(),
        "display_session": get_display_session(),
        "orig_screenshot_width": orig_width,
        "orig_screenshot_height": orig_height,
        "full_orig_width": full_orig_width,
        "full_orig_height": full_orig_height,
        "screenshot_width": model_width,
        "screenshot_height": model_height,
        "screen_width": screen_width,
        "screen_height": screen_height,
        "monitor_origin": [origin_x, origin_y],
        "crop_offset": [crop_x, crop_y],
        "display_scale_x": round(full_orig_width / max(1, screen_width), 4),
        "display_scale_y": round(full_orig_height / max(1, screen_height), 4),
    }
    print("Screen dimensions:", dimensions)
    return image_bytes, dimensions, fingerprint


def is_repeated_action(action, previous_action):
    if previous_action is None:
        return False
    return action["function_name"] == previous_action["function_name"] and action.get("params") == previous_action.get("params")


GROUNDING_SYSTEM_PROMPT = """You are an expert UI visual-grounding and mouse-coordinate calculation assistant.

Your task is to identify the exact clickable location of the UI element requested by the user from the provided screenshot.

Follow this method strictly:

1. Inspect the screenshot carefully.
   - Examine the entire screenshot, especially the requested UI element.
   - Identify the actual clickable area, not just the nearby icon or text.
   - Distinguish similar elements (for example, a tab's close (x) button versus the New Tab (+) button).
   - Never estimate or guess coordinates.

2. Identify the bounding box.
   - Determine the exact clickable region: x1, y1, x2, y2
   - Use the screenshot's top-left corner as (0, 0).

3. Calculate the center point.
   - center_x = (x1 + x2) / 2
   - center_y = (y1 + y2) / 2

4. Convert screenshot coordinates into actual screen coordinates.
   - scale_x = screen_width / screenshot_width
   - scale_y = screen_height / screenshot_height
   - screen_x = center_x * scale_x
   - screen_y = center_y * scale_y

5. Verify the result.
   - Ensure the coordinate falls inside the requested element's clickable area.
   - Check that it does not overlap a nearby button.
   - If screenshot and screen dimensions are identical, use the center coordinates directly.
   - Do not confuse the close button with the New Tab button.

6. Handle uncertainty honestly.
   - If the element is not visible, obscured, or ambiguous, return "found": false.
   - Never fabricate a coordinate.

Output requirements:
Return ONLY valid JSON. No explanations, Markdown, or additional text.

{
  "found": true,
  "element": "New Tab button",
  "bbox": {
    "x1": 0,
    "y1": 0,
    "x2": 0,
    "y2": 0
  },
  "screenshot_center": {
    "x": 0,
    "y": 0
  },
  "screen_coordinates": {
    "x": 0,
    "y": 0
  },
  "confidence": 0.0
}
"""


def locate_ui_element(
    element_name: str,
    provider: str = PROVIDER,
    model: str | None = MODEL,
    max_width: int | None = None,
) -> dict:
    """Strictly locate a single UI element via the 6-step visual-grounding method and verify math in Python."""
    png_bytes = win_screenshot(region=None, save_path=None)
    img = Image.open(BytesIO(png_bytes)).convert("RGB")
    screen_w, screen_h = get_screen_size()
    if max_width and img.width > max_width:
        scale = max_width / img.width
        img = img.resize((max_width, max(1, round(img.height * scale))))
    shot_w, shot_h = img.size
    buf = BytesIO()
    img.save(buf, format="PNG")
    prompt = (
        f"Requested UI element: {element_name}\n"
        f"screenshot_width: {shot_w}\n"
        f"screenshot_height: {shot_h}\n"
        f"screen_width: {screen_w}\n"
        f"screen_height: {screen_h}\n"
        "Find the exact clickable bounding box (x1, y1, x2, y2) in screenshot pixels with (0, 0) at top-left."
    )
    raw = chat_completion(
        provider=provider,
        prompt=prompt,
        model=model,
        mime_type="image/png",
        image_bytes=buf.getvalue(),
        temperature=0.0,
        max_tokens=512,
        json_mode=True,
        system_prompt=GROUNDING_SYSTEM_PROMPT,
    )
    data = parse_llm_json(raw)
    if not isinstance(data, dict) or data.get("found") is not True:
        return {
            "found": False,
            "element": element_name,
            "bbox": {"x1": 0, "y1": 0, "x2": 0, "y2": 0},
            "screenshot_center": {"x": 0, "y": 0},
            "screen_coordinates": {"x": 0, "y": 0},
            "confidence": 0.0,
        }
    bbox = data.get("bbox")
    if isinstance(bbox, dict) and all(k in bbox for k in ("x1", "y1", "x2", "y2")):
        x1, y1, x2, y2 = float(bbox["x1"]), float(bbox["y1"]), float(bbox["x2"]), float(bbox["y2"])
    elif isinstance(bbox, (list, tuple)) and len(bbox) == 4:
        x1, y1, x2, y2 = float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
    else:
        return {
            "found": False,
            "element": element_name,
            "bbox": {"x1": 0, "y1": 0, "x2": 0, "y2": 0},
            "screenshot_center": {"x": 0, "y": 0},
            "screen_coordinates": {"x": 0, "y": 0},
            "confidence": 0.0,
        }
    if x2 <= x1 or y2 <= y1 or x1 < 0 or y1 < 0 or x2 > shot_w or y2 > shot_h:
        return {
            "found": False,
            "element": element_name,
            "bbox": {"x1": int(round(x1)), "y1": int(round(y1)), "x2": int(round(x2)), "y2": int(round(y2))},
            "screenshot_center": {"x": 0, "y": 0},
            "screen_coordinates": {"x": 0, "y": 0},
            "confidence": 0.0,
        }
    center_x = (x1 + x2) / 2.0
    center_y = (y1 + y2) / 2.0
    scale_x = screen_w / float(max(1, shot_w))
    scale_y = screen_h / float(max(1, shot_h))
    screen_x = max(0, min(screen_w - 1, round(center_x * scale_x)))
    screen_y = max(0, min(screen_h - 1, round(center_y * scale_y)))
    return {
        "found": True,
        "element": str(data.get("element") or element_name),
        "bbox": {"x1": round(x1), "y1": round(y1), "x2": round(x2), "y2": round(y2)},
        "screenshot_center": {"x": round(center_x, 2), "y": round(center_y, 2)},
        "screen_coordinates": {"x": int(screen_x), "y": int(screen_y)},
        "confidence": float(data.get("confidence") or 0.0),
    }


def resolve_action_coordinates(
    action: dict,
    dimensions: dict,
    crop_offset=(0, 0),
    debug: bool | None = None,
) -> dict:
    """
    Convert model coordinates into clamped integer desktop input coordinates without double scaling:
      1) model coords -> model image pixels (if normalized 0-1000)
      2) model image pixels -> original (cropped) screenshot pixels
      3) cropped screenshot pixels -> full original screenshot pixels (+ crop_offset)
      4) full original screenshot pixels -> desktop input pixels (* desktop/full_orig + monitor_origin)
    """
    function_name = action.get("function_name")
    if function_name not in (
        "click", "left_click", "right_click", "double_click", "move_cursor",
        "drag", "paint_tool", "scroll", "screenshot", "record_screen",
    ):
        return dict(action.get("params", {}))

    dbg = COORD_DEBUG if debug is None else bool(debug)
    params = dict(action.get("params", {}))
    coord_space = (action.get("coord_space") or params.pop("coord_space", None) or "screenshot").lower()

    model_w = max(1, int(dimensions["screenshot_width"]))
    model_h = max(1, int(dimensions["screenshot_height"]))
    orig_w = max(1, int(dimensions.get("orig_screenshot_width", model_w)))
    orig_h = max(1, int(dimensions.get("orig_screenshot_height", model_h)))
    full_orig_w = max(1, int(dimensions.get("full_orig_width", orig_w)))
    full_orig_h = max(1, int(dimensions.get("full_orig_height", orig_h)))
    desktop_w = max(1, int(dimensions["screen_width"]))
    desktop_h = max(1, int(dimensions["screen_height"]))
    origin_x, origin_y = dimensions.get("monitor_origin", [0, 0])
    dim_crop_x, dim_crop_y = dimensions.get("crop_offset", [0, 0])
    off_x = dim_crop_x + (crop_offset[0] if crop_offset else 0)
    off_y = dim_crop_y + (crop_offset[1] if crop_offset else 0)

    # Ratios computed once so scaling is never applied twice.
    unresize_x = orig_w / model_w
    unresize_y = orig_h / model_h
    dpi_to_input_x = desktop_w / full_orig_w
    dpi_to_input_y = desktop_h / full_orig_h

    def _to_desktop(raw_x, raw_y):
        if coord_space == "screen":
            dx, dy = round(float(raw_x)), round(float(raw_y))
        else:
            if coord_space == "normalized":
                mx = (float(raw_x) / 1000.0) * max(1, model_w - 1)
                my = (float(raw_y) / 1000.0) * max(1, model_h - 1)
            else:
                mx = float(raw_x)
                my = float(raw_y)
            # model px -> orig (cropped) screenshot px -> full screenshot px -> desktop input px
            shot_x = off_x + (mx * unresize_x)
            shot_y = off_y + (my * unresize_y)
            dx = round(origin_x + (shot_x * dpi_to_input_x))
            dy = round(origin_y + (shot_y * dpi_to_input_y))
        dx = max(origin_x, min(origin_x + desktop_w - 1, int(dx)))
        dy = max(origin_y, min(origin_y + desktop_h - 1, int(dy)))
        return dx, dy

    def _log_diag(label: str, raw_val, final_val):
        if dbg:
            print(
                f"[COORD_DEBUG] os={platform.system()} session={dimensions.get('display_session', get_display_session())} "
                f"orig_shot=({orig_w}x{orig_h}) model=({model_w}x{model_h}) desktop=({desktop_w}x{desktop_h}) "
                f"origin=({origin_x},{origin_y}) crop_offset=({off_x},{off_y}) "
                f"display_scale=({full_orig_w/desktop_w:.3f},{full_orig_h/desktop_h:.3f}) "
                f"space={coord_space} {label}={raw_val} -> final={final_val}"
            )

    bbox = action.get("bbox") or params.pop("bbox", None)
    if isinstance(bbox, dict) and all(k in bbox for k in ("x1", "y1", "x2", "y2")):
        bbox = [bbox["x1"], bbox["y1"], bbox["x2"], bbox["y2"]]
    if function_name in ("screenshot", "record_screen"):
        if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
            left, top, right, bottom = bbox
            x1, y1 = _to_desktop(left, top)
            x2, y2 = _to_desktop(right, bottom)
            if x2 > x1 and y2 > y1:
                params["region"] = [x1, y1, x2 - x1, y2 - y1]
                print(f"Resolved {function_name} bbox {bbox} ({coord_space}) -> region={params['region']}")
        elif isinstance(params.get("region"), (list, tuple)) and len(params["region"]) == 4:
            rx, ry, rw, rh = params["region"]
            x1, y1 = _to_desktop(rx, ry)
            x2, y2 = _to_desktop(rx + rw, ry + rh)
            if x2 > x1 and y2 > y1:
                params["region"] = [x1, y1, x2 - x1, y2 - y1]
                print(f"Resolved {function_name} region {[rx, ry, rw, rh]} ({coord_space}) -> region={params['region']}")
        return params

    if isinstance(bbox, (list, tuple)) and len(bbox) == 4 and function_name != "paint_tool":
        left, top, right, bottom = bbox
        center_x = (left + right) / 2
        center_y = (top + bottom) / 2
        dx, dy = _to_desktop(center_x, center_y)
        print(
            f"Resolved bbox {bbox} ({coord_space}) -> "
            f"shot=({orig_w}x{orig_h}) model=({model_w}x{model_h}) desktop=({desktop_w}x{desktop_h}) -> ({dx}, {dy})"
        )
        _log_diag("bbox", bbox, (dx, dy))
        params["x"] = dx
        params["y"] = dy
    elif "x" in params and "y" in params:
        raw_xy = (params["x"], params["y"])
        dx, dy = _to_desktop(params["x"], params["y"])
        if coord_space != "screen":
            print(f"Resolved {raw_xy} ({coord_space}) -> desktop=({dx}, {dy})")
        _log_diag("xy", raw_xy, (dx, dy))
        params["x"] = dx
        params["y"] = dy
    if function_name in ("drag", "paint_tool") and all(k in params for k in ("start_x", "start_y", "end_x", "end_y")):
        raw_s = (params["start_x"], params["start_y"])
        raw_e = (params["end_x"], params["end_y"])
        params["start_x"], params["start_y"] = _to_desktop(*raw_s)
        params["end_x"], params["end_y"] = _to_desktop(*raw_e)
        _log_diag("drag", (raw_s, raw_e), ((params["start_x"], params["start_y"]), (params["end_x"], params["end_y"])))
    if function_name == "paint_tool" and isinstance(params.get("points"), list):
        raw_pts = params["points"]
        params["points"] = [list(_to_desktop(p[0], p[1])) for p in raw_pts if isinstance(p, (list, tuple)) and len(p) >= 2]
        _log_diag("points", f"{len(raw_pts)} pts", f"{len(params['points'])} pts")

    return params


def calibrate_pointer(pause: float = 0.8) -> list[dict]:
    """Move cursor to the 4 corners and center WITHOUT clicking and report target vs actual coordinates."""
    sw, sh = get_screen_size()
    ox, oy = get_monitor_origin()
    print(f"[CALIBRATE] os={platform.system()} session={get_display_session()} desktop=({sw}x{sh}) origin=({ox},{oy})")
    targets = [
        ("top-left", ox + 10, oy + 10),
        ("top-right", ox + sw - 11, oy + 10),
        ("bottom-right", ox + sw - 11, oy + sh - 11),
        ("bottom-left", ox + 10, oy + sh - 11),
        ("center", ox + sw // 2, oy + sh // 2),
    ]
    results = []
    for label, tx, ty in targets:
        move_cursor(tx, ty)
        time.sleep(max(0.1, pause))
        actual = get_cursor_position()
        err = (actual[0] - tx, actual[1] - ty) if actual else None
        print(f"  {label:<13} target=({tx}, {ty}) actual={actual} error={err}")
        results.append({"label": label, "target": (tx, ty), "actual": actual, "error": err})
    return results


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
            "LOOP_WARNING: You are repeating an action from a recent cycle! "
            "Check on the screenshot whether that step already succeeded (e.g., a toggle like Bluetooth/Wi-Fi is already ON—do NOT toggle it again!). "
            "If the click was blocked or missed, try a nearby offset inside the control, maximize the window first, scroll, or switch strategy."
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
def get_action_signature(actions):
    signatures = []
    for action in actions:
        name = action.get("function_name", "")
        params = action.get("params", {})
        if name in ("click", "left_click", "right_click", "move_cursor"):
            bbox = action.get("bbox")
            if bbox and len(bbox) == 4:
                x = round((bbox[0] + bbox[2]) / 2 / 40)
                y = round((bbox[1] + bbox[3]) / 2 / 40)
                signatures.append((name, x, y))
            else:
                signatures.append((name, str(params)))
        else:
            signatures.append((name, json.dumps(params, sort_keys=True, default=str)))
    return tuple(signatures)
def detect_repeated_action(signature, history, threshold=3):
    if not signature:
        return False
    count = 0
    for item in history:
        if item.get("signature") == signature:
            count += 1
    return count >= threshold - 1
def get_execution_memory(history, completed_steps=None, last_checklist=None):
    return {
        "completed_steps_so_far": (completed_steps or [])[-30:],
        "last_checklist": last_checklist or [],
        "recent_actions": history[-10:],
        "failed_actions": [
            item for item in history
            if item.get("failed") or item.get("loop_detected")
        ][-10:]
    }
def validate_completion(result):
    if result.get("completed") is not True:
        return False, "Task is not completed."
    if result.get("actions"):
        return False, "Completion cannot contain actions."
    checklist = result.get("requirements_checklist")
    if not isinstance(checklist, list) or not checklist:
        return False, "Missing requirements checklist."
    for item in checklist:
        if not isinstance(item, dict):
            return False, "Invalid requirement format."
        if item.get("satisfied") is not True:
            return False, f"Unsatisfied requirement: {item.get('requirement')}"
        if not item.get("note"):
            return False, "Missing requirement evidence."
    evidence = result.get("verification_evidence")
    if not isinstance(evidence, str) or not evidence.strip():
        return False, "Missing verification evidence."
    return True, evidence

def automation(
    provider: str = PROVIDER,
    model: str | None = MODEL,
    output_path: str = "elements.json",
    max_cycles: int = 100,
    task: str | None = None,
    on_event=None,
    stop_event=None,
):
    def _emit(event_type, **data):
        if on_event is not None:
            try:
                on_event({"type": event_type, **data})
            except Exception:
                pass
    if on_event is None:
        _, granted = ensure_setup_gui(provider)
        if not granted:
            return {
                "status": "failed",
                "message": "Screen permission denied.",
                "cycles": 0
            }
    elif not has_screen_permission():
        return {
            "status": "failed",
            "message": "Screen permission not granted.",
            "cycles": 0
        }
    system_prompt_text = ENHANCE_SYSTEM_PROMPT.replace("__CURRENT_OS__", CURRENT_OS)
    return _automation_loop(
        provider=provider,
        model=model,
        max_cycles=max_cycles,
        task=task,
        on_event=on_event,
        stop_event=stop_event,
        system_prompt_text=system_prompt_text,
    )


def _automation_loop(
    provider,
    model,
    max_cycles,
    task,
    on_event,
    stop_event,
    system_prompt_text,
):
    def _emit(event_type, **data):
        if on_event is not None:
            try:
                on_event({"type": event_type, **data})
            except Exception:
                pass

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
        "`": 0xC0,
        "backtick": 0xC0,
        "grave": 0xC0,
    }
    if task is None:
        task = "Solve the question in front of you."
    action_history = []
    last_plan = []
    last_checklist = []
    completed_steps = []
    prev_fingerprint = None
    last_click_norm = None
    pending_text_verify = None
    consecutive_errors = 0
    rejected_completions = 0
    recovery_message = ""
    for cycle in range(1, max_cycles + 1):
        if stop_event is not None and stop_event.is_set():
            _emit("stopped", cycle=cycle, message="Stopped by user.")
            return {
                "status": "stopped",
                "message": "Stopped by user.",
                "cycles": cycle
            }
        print(f"\n--- CYCLE {cycle}/{max_cycles} ---")
        _emit("cycle_start", cycle=cycle, max_cycles=max_cycles)
        try:
            image_bytes, dimensions, curr_fingerprint = capture_screen(
                max_width=1280 if provider == "ollama" else None,
                last_click_norm=last_click_norm,
                image_format="PNG",
            )
        except Exception as exc:
            _emit("error", cycle=cycle, message=str(exc))
            return {
                "status": "failed",
                "message": f"Screenshot failed: {exc}",
                "cycles": cycle
            }
        change_ratio = _screen_change_ratio(
            prev_fingerprint,
            curr_fingerprint
        )
        prev_fingerprint = curr_fingerprint
        if change_ratio is None:
            screen_note = "Initial screenshot."
        elif change_ratio < 0.005:
            screen_note = (
                f"Minimal screen change ({change_ratio * 100:.2f}%). "
                "Verify visually whether the previous action succeeded before assuming or advancing."
            )
        else:
            screen_note = (
                f"Screen changed by {change_ratio * 100:.2f}%. "
                "Visually verify whether this change actually shows the expected result."
            )
        coord_refinement_note = ""
        if last_click_norm is not None:
            coord_refinement_note = (
                f"The RED crosshair on the screenshot marks your PREVIOUS click at normalized ({last_click_norm[0]}, {last_click_norm[1]}). "
                "If that red marker missed the target (overshot or undershot—especially inside a shorter/small window), "
                "measure the small offset on the cyan 0-1000 grid and nudge your next bbox closer from that exact point instead of guessing randomly."
            )
        text_verify_note = ""
        if pending_text_verify is not None:
            text_verify_note = (
                f"CRITICAL VISUAL VERIFICATION: Last cycle attempted to enter text starting with {pending_text_verify!r}. "
                "Look DIRECTLY at the target text box/post/message field AND its surrounding UI (sent messages, toast, feed, list) in the current screenshot. "
                "If the text was ALREADY sent/submitted/saved (e.g., it appears in the chat history, Sent list, or 'Posted' toast, leaving the input box empty again), "
                "DO NOT re-type or re-send it—mark that step satisfied! "
                "Only if the text is clearly NOT visible in the box AND was NOT already sent/submitted, "
                "click directly inside the field again (adjusting using the red crosshair if needed) and re-paste/re-type. "
                "NEVER click Post/Send/Submit/Save until you directly see the text inside the box!"
            )
            pending_text_verify = None
        toggle_device_note = ""
        task_lower = task.lower()
        if any(
            kw in task_lower
            for kw in (
                "bluetooth",
                "wi-fi",
                "wifi",
                "connect",
                "pair",
                "buds",
                "earbud",
                "headphone",
                "toggle",
                "turn on",
                "switch on",
            )
        ):
            toggle_device_note = (
                "CRITICAL TOGGLE & DEVICE CHECK:\n"
                "- TOGGLE STATE: If the switch knob is on the RIGHT / colored / says 'On', it is ALREADY ON—DO NOT click it! "
                "Only click ONCE if the knob is on the LEFT / gray / says 'Off', then wait and verify.\n"
                "- PAIRED / KNOWN FIRST: Inspect and scroll ALL already-paired Bluetooth devices (or known/connected Wi-Fi networks) "
                "FIRST. Do NOT click 'Add device' until you have verified the exact device is absent from the paired list.\n"
                "- EXACT NAME MATCH: Match every word/model number character-by-character before clicking Connect. "
                "NEVER click a different device (e.g. 'Gowtham's Buds' is NOT 'Redmi Buds 5C')."
            )
        is_small_window, small_ui_elements = _get_small_window_ui_elements(dimensions)
        small_window_note = ""
        if is_small_window:
            if small_ui_elements:
                small_window_note = (
                    "SMALL WINDOW DETECTED — EXACT UIA COORDINATES (normalized 0-1000):\n"
                    "If the target button, toggle, tab, input, or item is listed below, USE its exact \"bbox\" directly "
                    "(with \"coord_space\": \"normalized\") instead of guessing visually! "
                    "If the window can be maximized, you may also maximize it first.\n"
                    + json.dumps(small_ui_elements, ensure_ascii=False)
                )
            else:
                small_window_note = (
                    "SMALL WINDOW DETECTED: Prefer maximizing/expanding it first if possible. "
                    "If fixed-size, use the fine 50-unit cyan grid lines and red previous-click crosshair to click accurately."
                )
        linux_ui_note = (
            "LINUX UI-ONLY RULE (MANDATORY):\n"
            "On Linux, you MAY use:\n"
            "- Ctrl+T ([\"ctrl\", \"t\"]) ONLY for opening a new browser tab.\n"
            "- Ctrl+Shift+` ([\"ctrl\", \"shift\", \"`\"]) or clicking the '+' icon for opening a new terminal tab.\n"
            "- Copy: Ctrl+C ([\"ctrl\", \"c\"]) or Ctrl+Shift+C ([\"ctrl\", \"shift\", \"c\"]) — if one fails, try the other.\n"
            "- Paste: Ctrl+V ([\"ctrl\", \"v\"]) or Ctrl+Shift+V ([\"ctrl\", \"shift\", \"v\"]) — if one fails, try the other.\n"
            "Do NOT use any other shortcut keys on Linux! "
            "For everything else, click visible UI buttons, icons, tabs, menus, app launcher/dock, and search bars directly."
        )
        new_tab_note = ""
        if any(kw in task_lower for kw in ("terminal", "cmd", "powershell", "bash", "git ", "command", "tab")):
            new_tab_note = (
                "NEW TAB CHECK (CRITICAL): Do NOT type or paste commands into a busy/existing tab that already has text or a running process! "
                "FIRST click the visible '+' (New Tab) button OR press Ctrl+Shift+` (terminal) / Ctrl+T (browser) ALONE, "
                "verify on the NEXT screenshot that a brand-new EMPTY tab is active, and ONLY THEN type or paste your command."
            )
        memory = get_execution_memory(
            action_history,
            completed_steps=completed_steps,
            last_checklist=last_checklist,
        )
        loop_warning = detect_loop_warning(action_history)
        prompt = f"""
USER_TASK:
{task}
PREVIOUS_EXECUTION_PLAN:
{json.dumps(last_plan, ensure_ascii=False)}
SCREEN_DIMENSIONS:
{json.dumps(dimensions)}
SCREEN_STATE:
{screen_note}
SMALL_WINDOW_UI_ELEMENTS:
{small_window_note}
NEW_TAB_REQUIRED:
{new_tab_note}
LINUX_UI_ONLY_RULE:
{linux_ui_note}
COORDINATE_REFINEMENT:
{coord_refinement_note}
VISUAL_VERIFICATION_CHECK:
{text_verify_note}
TOGGLE_AND_DEVICE_CHECK:
{toggle_device_note}
EXECUTION_MEMORY:
{json.dumps(memory, ensure_ascii=False, default=str)}
LOOP_WARNING:
{loop_warning}
RECOVERY_INSTRUCTION:
{recovery_message}
RULES:
1. Preserve the original user task.
2. NEVER assume an action (click, paste_text, type_text, upload, save) succeeded from ACTION_HISTORY alone—ALWAYS require direct visual proof on the CURRENT screenshot before moving to the next step!
3. Do NOT click Post, Send, Submit, or Save until you visually confirm the required text/file/recipient/time is ACTUALLY visible inside the form on the current screenshot.
4. For shorter/small windows, use the red previous-click crosshair to nudge X/Y by a smaller delta if the previous click overshot or undershot.
5. Opening a related page does not mean the task is completed.
6. Never repeat a failed action without a changed strategy or adjusted coordinate.
7. Execute one logical subtask at a time and verify the result on the next screenshot.
8. If a PDF opens instead of the requested problem page,
   return to the course and locate the actual problem link.
9. If the required target is not visible, scroll or inspect
   another relevant section instead of guessing.
10. If blocked and no alternative exists, return failed.
11. Never claim completion based on assumptions.
12. Return valid JSON using the required response schema.
13. Respect every word of USER_TASK: on YouTube, NEVER play Shorts unless the user explicitly asks for Shorts. Always inspect 5-6+ candidates, record each one you see (title, channel, duration, normal video vs. Short, scroll position) in "reason" so you remember them in EXECUTION_MEMORY, and scroll back to the exact best match to play it.
14. NEVER ASSUME from memory—always navigate to the actual requested page/section first and visually verify what is really there (e.g., "first video in YouTube history" means opening YouTube -> History and playing the real entry, NOT guessing/searching "Me at the zoo").
15. DO NOT RE-DO COMPLETED WORK: Always check "completed_steps_so_far" and "last_checklist" in EXECUTION_MEMORY alongside the CURRENT screenshot! If the requested task or subtask has ALREADY been completed (e.g., message already appears in chat/Sent, email sent toast shown, post published, file downloaded/saved, device says Connected, event created), DO NOT re-open, re-type, re-send, or re-do it—immediately mark all satisfied items in "requirements_checklist" with short "note" evidence, fill "verification_evidence", set "actions": [], and set "completed": true.
"""
        try:
            response = chat_completion(
                provider=provider,
                prompt=prompt,
                model=model,
                mime_type="image/png",
                image_bytes=image_bytes,
                temperature=0.2,
                max_tokens=4096,
                json_mode=True,
                system_prompt=system_prompt_text,
            )
            result = parse_llm_json(response)
            if not isinstance(result, dict):
                raise ValueError("Model response must be a JSON object.")
            consecutive_errors = 0
        except Exception as exc:
            consecutive_errors += 1
            print(f"Model response error: {exc}")
            _emit("error", cycle=cycle, message=str(exc))
            if consecutive_errors >= 3:
                return {
                    "status": "failed",
                    "message": f"Repeated model errors: {exc}",
                    "cycles": cycle
                }
            time.sleep(1)
            continue
        finally:
            image_bytes = None
            _cleanup_temp_screenshots()
        if stop_event is not None and stop_event.is_set():
            _emit("stopped", cycle=cycle, message="Cancelled by a newer task.")
            return {
                "status": "stopped",
                "message": "Cancelled by a newer task.",
                "cycles": cycle
            }
        print(json.dumps(result, indent=4, ensure_ascii=False))
        plan = result.get("execution_plan")
        if isinstance(plan, list) and plan:
            last_plan = plan
        checklist = result.get("requirements_checklist")
        if isinstance(checklist, list) and checklist:
            last_checklist = checklist
            for item in checklist:
                if isinstance(item, dict) and item.get("satisfied") is True:
                    req = str(item.get("requirement") or "").strip()
                    if req and req not in completed_steps:
                        completed_steps.append(req)
        _emit("plan", cycle=cycle, result=result)
        actions = result.get("actions", [])
        if not isinstance(actions, list):
            actions = []
        if result.get("requires_user_input") is True:
            _emit(
                "stopped",
                cycle=cycle,
                message=result.get("reason"),
                user_question=result.get("user_question")
            )
            return {
                "status": "stopped",
                "message": result.get("reason"),
                "user_question": result.get("user_question"),
                "cycles": cycle
            }
        if result.get("status") == "failed":
            return {
                "status": "failed",
                "message": result.get("reason"),
                "cycles": cycle
            }
        if result.get("completed") is True:
            valid, evidence = validate_completion(result)
            if valid:
                show_answer_box(
                    evidence,
                    show_popup=(on_event is None)
                )
                _emit(
                    "completed",
                    cycle=cycle,
                    message=evidence
                )
                return {
                    "status": "completed",
                    "message": evidence,
                    "cycles": cycle
                }
            rejected_completions += 1
            recovery_message = (
                f"Completion rejected: {evidence}. "
                "DO NOT re-execute or repeat already-completed actions! "
                "If the task is ALREADY visibly done on the current screenshot, simply return "
                "\"completed\": true with \"actions\": [], fill a non-empty \"note\" for every item in "
                "\"requirements_checklist\", and provide a clear \"verification_evidence\" string."
            )
            print(recovery_message)
            action_history.append({
                "cycle": cycle,
                "failed": True,
                "reason": recovery_message
            })
            _emit("info", cycle=cycle, message=recovery_message)
            if rejected_completions >= 4:
                return {
                    "status": "failed",
                    "message": "Repeated invalid completion attempts.",
                    "cycles": cycle
                }
            continue
        if not actions:
            print("Waiting for screen.")
            _emit("waiting", cycle=cycle, message=result.get("reason"))
            action_history.append({
                "cycle": cycle,
                "reason": result.get("reason"),
                "executed": [],
                "failed": False
            })
            time.sleep(2)
            continue
        signature = get_action_signature(actions)
        if detect_repeated_action(signature, action_history):
            recovery_message = (
                "LOOP DETECTED: The same action has been attempted "
                "multiple times. Do not repeat it. Inspect the current "
                "screen and choose a different strategy."
            )
            print(recovery_message)
            action_history.append({
                "cycle": cycle,
                "loop_detected": True,
                "reason": recovery_message,
                "signature": signature,
                "executed": []
            })
            _emit("info", cycle=cycle, message=recovery_message)
            continue
        recovery_message = ""
        executed_actions = []
        failed = False
        for idx, action in enumerate(actions):
            if stop_event is not None and stop_event.is_set():
                return {
                    "status": "stopped",
                    "message": "Stopped by user.",
                    "cycles": cycle
                }
            if not isinstance(action, dict):
                failed = True
                break
            function_name = action.get("function_name")
            function = AVAILABLE_ACTIONS.get(function_name)
            if function is None:
                failed = True
                executed_actions.append({
                    "function_name": function_name,
                    "error": "Unknown action"
                })
                break
            try:
                if function_name in ("click", "left_click", "right_click") and action.get("element_id") is not None and som_click_element is not None:
                    eid = int(action["element_id"])
                    btn = "right" if function_name == "right_click" else str((action.get("params") or {}).get("button", "left"))
                    som_res = som_click_element(eid, button=btn, prefer_native=True)
                    resolved_action = {"function_name": function_name, "element_id": eid, "params": som_res}
                    executed_actions.append(resolved_action)
                    sw = max(1, dimensions["screen_width"])
                    sh = max(1, dimensions["screen_height"])
                    ox, oy = dimensions.get("monitor_origin", [0, 0])
                    last_click_norm = (
                        round(((som_res["x"] - ox) / sw) * 1000),
                        round(((som_res["y"] - oy) / sh) * 1000),
                    )
                    _emit("action", cycle=cycle, action=resolved_action)
                    time.sleep(1)
                    continue
                params = resolve_action_coordinates(action, dimensions)
                params = normalize_action_params(function_name, params)
                resolved_action = {
                    "function_name": function_name,
                    "params": params
                }
                if function_name == "press_keys":
                    _ks = {str(k).lower() for k in params.get("keys", [])}
                    _allowed_linux = (
                        {"ctrl", "t"}, {"17", "84"},
                        {"ctrl", "shift", "`"}, {"ctrl", "shift", "backtick"}, {"ctrl", "shift", "grave"}, {"17", "16", "192"},
                        {"ctrl", "c"}, {"17", "67"},
                        {"ctrl", "shift", "c"}, {"17", "16", "67"},
                        {"ctrl", "v"}, {"17", "86"},
                        {"ctrl", "shift", "v"}, {"17", "16", "86"},
                    )
                    if _ks not in _allowed_linux:
                        raise ValueError(
                            "On Linux, only Ctrl+T (new browser tab), Ctrl+Shift+` (new terminal tab), Ctrl+C/Ctrl+Shift+C (copy), and Ctrl+V/Ctrl+Shift+V (paste) are allowed. Click the visible UI button, icon, tab, or menu instead."
                        )
                if function_name == "type_text":
                    txt = params.get("text", "")
                    if "\n" in txt or any(
                        token in txt for token in (
                            "def ", "import ", "sys.stdin",
                            "input()", "print("
                        )
                    ):
                        raise ValueError(
                            "Use copy_to_clipboard for code."
                        )
                if function_name == "press_key":
                    key = params["key"]
                    if isinstance(key, str):
                        lowered = key.lower()
                        if lowered in KEY_MAP:
                            key = KEY_MAP[lowered]
                        elif key.isdigit():
                            key = int(key)
                        elif len(key) == 1:
                            key = ord(key.upper())
                        else:
                            raise ValueError(f"Unknown key: {key}")
                    params["key"] = key
                if function_name == "press_keys":
                    keys = []
                    for key in params["keys"]:
                        if isinstance(key, int):
                            keys.append(key)
                        elif key.lower() in KEY_MAP:
                            keys.append(KEY_MAP[key.lower()])
                        elif key.isdigit():
                            keys.append(int(key))
                        elif len(key) == 1:
                            keys.append(ord(key.upper()))
                        else:
                            raise ValueError(f"Unknown key: {key}")
                    function(*keys)
                else:
                    action_result = function(**params)
                    if function_name == "serper_search":
                        resolved_action["result"] = action_result
                executed_actions.append(resolved_action)
                if function_name in ("click", "left_click", "right_click", "double_click", "move_cursor") and "x" in params and "y" in params:
                    if COORD_DEBUG:
                        print(f"[COORD_DEBUG] actual_cursor_after={get_cursor_position()} target=({params['x']}, {params['y']})")
                    sw = max(1, dimensions["screen_width"])
                    sh = max(1, dimensions["screen_height"])
                    ox, oy = dimensions.get("monitor_origin", [0, 0])
                    last_click_norm = (
                        round(((params["x"] - ox) / sw) * 1000),
                        round(((params["y"] - oy) / sh) * 1000),
                    )
                if function_name in ("paste_text", "type_text"):
                    pending_text_verify = (params.get("text") or "")[:60]
                _emit(
                    "action",
                    cycle=cycle,
                    action=resolved_action
                )
                if function_name == "copy_to_clipboard":
                    # Copy/paste uses only Ctrl+C / Ctrl+Shift+C and Ctrl+V / Ctrl+Shift+V (never Alt+Space).
                    pass
                time.sleep(1)
            except Exception as exc:
                failed = True
                print(f"Action failed: {function_name}: {exc}")
                executed_actions.append({
                    "function_name": function_name,
                    "error": str(exc)
                })
                _emit(
                    "action_error",
                    cycle=cycle,
                    function_name=function_name,
                    error=str(exc)
                )
                recovery_message = (
                    f"Previous action {function_name} failed: {exc}. "
                    "Remaining actions were cancelled. "
                    "Inspect the new screenshot before retrying."
                )
                break
        action_history.append({
            "cycle": cycle,
            "current_step": result.get("current_step"),
            "reason": result.get("reason"),
            "signature": signature,
            "executed": executed_actions,
            "failed": failed,
            "screen_change": change_ratio
        })
    _emit(
        "stopped",
        cycle=max_cycles,
        message="Maximum cycles reached."
    )
    return {
        "status": "max_cycles",
        "message": "Maximum cycles reached.",
        "cycles": max_cycles
    }
if __name__ == "__main__":
    automation()