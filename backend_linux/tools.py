"""
Linux desktop automation tools for Livin.

Mouse movement:  pyautogui.moveTo(x, y, duration=...) + settle delay
Mouse click:     ydotool click 0xC0 (left) / 0xC1 (right)
Screenshot:      pyautogui.screenshot() -> PNG bytes (with optional region crop)
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

mouse_lock = threading.RLock()
_pyautogui_mod = None
_pyperclip_mod = None


def _get_pyautogui():
    global _pyautogui_mod
    if _pyautogui_mod is None:
        import pyautogui as _pg
        _pg.FAILSAFE = False
        _pyautogui_mod = _pg
    return _pyautogui_mod


def _get_pyperclip():
    global _pyperclip_mod
    if _pyperclip_mod is None:
        import pyperclip as _pc
        _pyperclip_mod = _pc
    return _pyperclip_mod


def _is_wayland() -> bool:
    return (
        bool(os.environ.get("WAYLAND_DISPLAY"))
        or os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
    )


def get_display_session() -> str:
    if _is_wayland():
        return "wayland"
    if os.environ.get("DISPLAY"):
        return "x11"
    return "unknown"


def get_monitor_origin() -> tuple[int, int]:
    return (0, 0)


def get_foreground_window_rect():
    return None


def get_screen_size() -> tuple[int, int]:
    """Return actual desktop screen resolution via pyautogui.size()."""
    size = _get_pyautogui().size()
    return int(size.width), int(size.height)


def get_cursor_position() -> tuple[int, int] | None:
    try:
        pos = _get_pyautogui().position()
        return (int(pos.x), int(pos.y))
    except Exception:
        return None


def _ydotool_click(button: str = "left") -> bool:
    """Click using ydotool (0xC0 = left, 0xC1 = right)."""
    if not shutil.which("ydotool"):
        return False
    code = "0xC0" if button == "left" else "0xC1"
    res = subprocess.run(["ydotool", "click", code], check=False)
    return res.returncode == 0


def move_cursor(x: float, y: float, duration: float = 0.25) -> None:
    width, height = get_screen_size()
    tx = max(0.0, min(float(width - 1), float(x)))
    ty = max(0.0, min(float(height - 1), float(y)))
    with mouse_lock:
        _get_pyautogui().moveTo(tx, ty, duration=duration)


def click(
    x: float,
    y: float,
    button: str = "left",
    delay: float = 0.5,
    duration: float = 0.35,
) -> None:
    """Move cursor with pyautogui.moveTo(), wait, then click using ydotool."""
    if button not in ("left", "right"):
        raise ValueError("Button must be left or right")
    if delay < 0:
        raise ValueError("Delay cannot be negative")
    width, height = get_screen_size()
    tx = max(0.0, min(float(width - 1), float(x)))
    ty = max(0.0, min(float(height - 1), float(y)))
    with mouse_lock:
        pg = _get_pyautogui()
        pg.moveTo(tx, ty, duration=duration)
        if delay > 0:
            time.sleep(delay)
        if not _ydotool_click(button):
            pg.click(button=button)


def left_click(x: float, y: float, delay: float = 0.5) -> None:
    click(x, y, button="left", delay=delay)


def right_click(x: float, y: float, delay: float = 0.5) -> None:
    click(x, y, button="right", delay=delay)


def double_click(x: float, y: float, button: str = "left", interval: float = 0.08) -> None:
    """Move cursor to (x, y) and double-click to open documents, applications, folders, or images."""
    width, height = get_screen_size()
    tx = max(0.0, min(float(width - 1), float(x)))
    ty = max(0.0, min(float(height - 1), float(y)))
    with mouse_lock:
        pg = _get_pyautogui()
        pg.moveTo(tx, ty, duration=0.25)
        time.sleep(0.2)
        if not _ydotool_click(button):
            pg.click(button=button)
        time.sleep(max(0.03, float(interval)))
        if not _ydotool_click(button):
            pg.click(button=button)


def change_coordinates(dx: float = 0, dy: float = 0, click_after: bool = False, button: str = "left") -> dict:
    """Nudge cursor by relative offset (dx, dy) from current position: (x+dx, y+dy)."""
    cur = get_cursor_position()
    if cur is None:
        raise RuntimeError("Could not read current cursor position.")
    sw, sh = get_screen_size()
    nx = max(0, min(sw - 1, int(round(cur[0] + dx))))
    ny = max(0, min(sh - 1, int(round(cur[1] + dy))))
    move_cursor(nx, ny, duration=0.15)
    if click_after:
        time.sleep(0.15)
        if not _ydotool_click(button):
            _get_pyautogui().click(button=button)
    return {"old": [cur[0], cur[1]], "new": [nx, ny], "dx": int(round(dx)), "dy": int(round(dy)), "clicked": bool(click_after)}


def _interpolate_points(points, step_px: float = 4.0):
    out = [points[0]]
    for (x0, y0), (x1, y1) in zip(points[:-1], points[1:]):
        dist = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
        steps = max(1, int(dist / step_px))
        for i in range(1, steps + 1):
            t = i / steps
            out.append((round(x0 + (x1 - x0) * t), round(y0 + (y1 - y0) * t)))
    return out


def drag(
    start_x: float,
    start_y: float,
    end_x: float,
    end_y: float,
    duration: float = 0.8,
    click_first: bool = True,
) -> None:
    if duration <= 0:
        raise ValueError("Duration must be positive")
    pg = _get_pyautogui()
    with mouse_lock:
        pg.moveTo(start_x, start_y, duration=0.2)
        time.sleep(0.08)
        if click_first:
            if not _ydotool_click("left"):
                pg.click(button="left")
            time.sleep(0.05)
        pg.mouseDown(start_x, start_y, button="left")
        try:
            pg.moveTo(end_x, end_y, duration=duration)
        finally:
            time.sleep(0.05)
            pg.mouseUp(end_x, end_y, button="left")


def paint_tool(
    points: list | None = None,
    start_x: float | None = None,
    start_y: float | None = None,
    end_x: float | None = None,
    end_y: float | None = None,
    duration: float | None = None,
):
    if not points and None not in (start_x, start_y, end_x, end_y):
        points = [[start_x, start_y], [end_x, end_y]]
    if not points or len(points) < 2:
        raise ValueError("paint_tool requires at least 2 points")
    width, height = get_screen_size()
    cleaned = [
        (max(0, min(width - 1, int(round(p[0])))), max(0, min(height - 1, int(round(p[1])))))
        for p in points
        if isinstance(p, (list, tuple)) and len(p) >= 2
    ]
    dense = _interpolate_points(cleaned, step_px=4.0)
    delay = max(0.002, duration / max(1, len(dense) - 1)) if duration and duration > 0 else 0.005
    pg = _get_pyautogui()
    with mouse_lock:
        sx, sy = dense[0]
        pg.moveTo(sx, sy, duration=0.15)
        time.sleep(0.06)
        if not _ydotool_click("left"):
            pg.click(button="left")
        time.sleep(0.06)
        pg.mouseDown(sx, sy, button="left")
        try:
            for x, y in dense[1:]:
                pg.moveTo(x, y)
                time.sleep(delay)
        finally:
            pg.mouseUp(button="left")
    return cleaned


def scroll(direction: str = "down", amount: int = 500, x: float | None = None, y: float | None = None) -> None:
    direction = direction.lower()
    if direction not in ("up", "down"):
        raise ValueError("Direction must be 'up' or 'down'")
    clicks = max(1, abs(int(amount)) // 120) if abs(int(amount)) >= 120 else max(1, abs(int(amount)))
    with mouse_lock:
        if x is not None and y is not None:
            move_cursor(x, y, duration=0.15)
            time.sleep(0.05)
        _get_pyautogui().scroll(-clicks if direction == "down" else clicks)


_VK_TO_KEY = {
    0x08: "backspace",
    0x09: "tab",
    0x0D: "enter",
    0x10: "shift",
    0x11: "ctrl",
    0x12: "alt",
    0x1B: "esc",
    0x20: "space",
    0x25: "left",
    0x26: "up",
    0x27: "right",
    0x28: "down",
    0x2E: "delete",
    0x5B: "win",
    0x5C: "winright",
}


def _vk_to_name(key) -> str:
    if isinstance(key, str):
        return key.lower()
    if key in _VK_TO_KEY:
        return _VK_TO_KEY[key]
    if isinstance(key, int) and (0x30 <= key <= 0x39 or 0x41 <= key <= 0x5A):
        return chr(key).lower()
    raise ValueError(f"Unsupported key code on Linux: {key}")


def press_key(key, delay: float = 0.05) -> None:
    name = _vk_to_name(key)
    pg = _get_pyautogui()
    with mouse_lock:
        pg.keyDown(name)
        try:
            time.sleep(delay)
        finally:
            pg.keyUp(name)


def press_keys(*keys, delay: float = 0.05) -> None:
    names = [_vk_to_name(k) for k in keys]
    # Allow ONLY Ctrl+T on Linux for opening a new browser tab.
    if set(names) != {"ctrl", "t"}:
        raise RuntimeError(
            "Only Ctrl+T (new browser tab) shortcut is allowed on Linux. "
            "For everything else, click the visible UI button, icon, tab, or menu."
        )
    pg = _get_pyautogui()
    with mouse_lock:
        for name in names:
            pg.keyDown(name)
        try:
            time.sleep(delay)
        finally:
            for name in reversed(names):
                pg.keyUp(name)


def long_press_key(key, duration: float = 2.0) -> None:
    name = _vk_to_name(key)
    pg = _get_pyautogui()
    with mouse_lock:
        pg.keyDown(name)
        try:
            time.sleep(duration)
        finally:
            pg.keyUp(name)


def type_text(text: str, interval: float = 0.035) -> None:
    with mouse_lock:
        _get_pyautogui().write(text, interval=interval)


def set_clipboard_text(text: str) -> None:
    if _is_wayland() and shutil.which("wl-copy"):
        subprocess.run(["wl-copy"], input=text.encode("utf-8"), check=True)
        return
    if shutil.which("xclip"):
        subprocess.run(["xclip", "-selection", "clipboard"], input=text.encode("utf-8"), check=True)
        return
    if shutil.which("xsel"):
        subprocess.run(["xsel", "--clipboard", "--input"], input=text.encode("utf-8"), check=True)
        return
    _get_pyperclip().copy(text)


def paste_text(text: str, replace: bool = False) -> None:
    """Enter text on Linux without shortcut keys (writes directly via type_text)."""
    set_clipboard_text(text)
    time.sleep(0.05)
    type_text(text, interval=0.01)


def reveal_taskbar(wait_seconds: float = 0.4) -> None:
    width, height = get_screen_size()
    move_cursor(width / 2.0, height - 1)
    if wait_seconds > 0:
        time.sleep(wait_seconds)


def maximize_active_window() -> bool:
    return False


def screenshot(region=None, save_path: str | None = None) -> bytes:
    """Capture screen via pyautogui.screenshot() silently in memory and optionally save/crop."""
    img = _get_pyautogui().screenshot()
    if region is not None:
        x, y, w, h = region
        if not all(isinstance(v, int) for v in (x, y, w, h)):
            raise TypeError("Region values must be integers")
        if w <= 0 or h <= 0:
            raise ValueError("Invalid screenshot size")
        if x < 0 or y < 0 or x + w > img.width or y + h > img.height:
            raise ValueError("Region outside screen")
        img = img.crop((x, y, x + w, y + h))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data = buf.getvalue()
    if save_path:
        os.makedirs(os.path.dirname(os.path.abspath(save_path)), exist_ok=True)
        with open(save_path, "wb") as f:
            f.write(data)
    return data


_recorder_lock = threading.RLock()
_recorder_state: dict = {
    "active": False,
    "stop_event": None,
    "thread": None,
    "path": None,
    "region": None,
    "frames": 0,
    "error": None,
}


def start_screen_recording(
    region=None,
    save_path: str = "recording.mp4",
    fps: int = 15,
    duration: float | None = None,
) -> dict:
    """Record full screen or a cropped region using pyautogui.screenshot() piped to ffmpeg."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required for screen recording but was not found on PATH")
    sw, sh = get_screen_size()
    x, y, w, h = (0, 0, sw, sh) if region is None else region
    fps = max(1, min(60, int(fps)))
    out_path = str(save_path)
    with _recorder_lock:
        if _recorder_state["active"]:
            return {"success": True, "status": "already_recording", "path": _recorder_state["path"]}
        stop_event = threading.Event()
        _recorder_state.update(
            {"active": True, "stop_event": stop_event, "path": out_path, "region": (x, y, w, h), "frames": 0, "error": None}
        )

    def _record():
        proc = None
        frames = 0
        try:
            os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
            proc = subprocess.Popen(
                [
                    ffmpeg, "-y", "-f", "rawvideo", "-vcodec", "rawvideo",
                    "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
                    "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "ultrafast",
                    out_path,
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            interval = 1.0 / fps
            end_time = time.monotonic() + float(duration) if duration else None
            while not stop_event.is_set() and (end_time is None or time.monotonic() < end_time):
                t0 = time.monotonic()
                img = _get_pyautogui().screenshot()
                if region is not None:
                    img = img.crop((x, y, x + w, y + h))
                proc.stdin.write(img.convert("RGB").tobytes())
                frames += 1
                remain = interval - (time.monotonic() - t0)
                if remain > 0:
                    time.sleep(remain)
        except Exception as exc:
            with _recorder_lock:
                _recorder_state["error"] = str(exc)
        finally:
            if proc is not None:
                try:
                    proc.stdin.close()
                except Exception:
                    pass
                proc.wait(timeout=10)
            with _recorder_lock:
                _recorder_state["active"] = False
                _recorder_state["frames"] = frames

    thread = threading.Thread(target=_record, daemon=True)
    with _recorder_lock:
        _recorder_state["thread"] = thread
    thread.start()
    if duration is not None:
        thread.join(timeout=float(duration) + 15.0)
        return {
            "success": _recorder_state["error"] is None,
            "status": "completed",
            "path": out_path,
            "frames": _recorder_state["frames"],
            "error": _recorder_state["error"],
        }
    return {"success": True, "status": "recording", "path": out_path, "region": [x, y, w, h], "fps": fps}


def stop_screen_recording() -> dict:
    with _recorder_lock:
        if not _recorder_state["active"]:
            return {"success": False, "status": "not_recording"}
        stop_event = _recorder_state["stop_event"]
        thread = _recorder_state["thread"]
        path = _recorder_state["path"]
    if stop_event is not None:
        stop_event.set()
    if thread is not None:
        thread.join(timeout=15.0)
    with _recorder_lock:
        return {
            "success": _recorder_state["error"] is None,
            "status": "stopped",
            "path": path,
            "frames": _recorder_state["frames"],
            "error": _recorder_state["error"],
        }


def serper_search(query: str, num: int = 5) -> dict:
    """Search Google via Serper.dev using the API key saved in .livin_data/config.json (or SERPER_API_KEY)."""
    import requests
    from setup_store import get_stored_api_key

    api_key = get_stored_api_key("serper") or os.getenv("SERPER_API_KEY")
    if not api_key:
        raise ValueError("Serper.dev API key is not configured.")
    resp = requests.post(
        "https://google.serper.dev/search",
        headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
        json={"q": query, "num": max(1, min(10, int(num)))},
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()
