import sys
import threading
import time

IS_WINDOWS = sys.platform == "win32"
mouse_lock = threading.RLock()


def _interpolate_points(points, step_px: float = 4.0):
    out = [points[0]]
    for (x0, y0), (x1, y1) in zip(points[:-1], points[1:]):
        dist = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
        steps = max(1, int(dist / step_px))
        for i in range(1, steps + 1):
            t = i / steps
            out.append((round(x0 + (x1 - x0) * t), round(y0 + (y1 - y0) * t)))
    return out


if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except Exception:
        user32.SetProcessDPIAware()

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("ki", KEYBDINPUT),
            ("mi", MOUSEINPUT),
            ("hi", HARDWAREINPUT),
        ]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [
            ("type", wintypes.DWORD),
            ("u", INPUT_UNION),
        ]

    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.SetCursorPos.restype = wintypes.BOOL
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.VkKeyScanW.argtypes = [wintypes.WCHAR]
    user32.VkKeyScanW.restype = ctypes.c_short
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL

    def get_screen_size():
        return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)

    def click(x: int, y: int, button: str = "left", delay: float = 0.2):
        if button not in ("left", "right"):
            raise ValueError("Button must be left or right")
        if not isinstance(x, int) or not isinstance(y, int):
            raise TypeError("Coordinates must be integers")
        if delay < 0:
            raise ValueError("Delay cannot be negative")
        width, height = get_screen_size()
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError("Coordinates outside screen")
        down, up = (0x0002, 0x0004) if button == "left" else (0x0008, 0x0010)
        with mouse_lock:
            if not user32.SetCursorPos(x, y):
                raise ctypes.WinError(ctypes.get_last_error())
            time.sleep(delay)
            user32.mouse_event(down, 0, 0, 0, 0)
            try:
                time.sleep(0.05)
            finally:
                user32.mouse_event(up, 0, 0, 0, 0)

    def move_cursor(x: int, y: int):
        width, height = get_screen_size()
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError("Coordinates outside screen")
        with mouse_lock:
            if not user32.SetCursorPos(x, y):
                raise ctypes.WinError(ctypes.get_last_error())

    def press_key(key: int, delay: float = 0.05):
        with mouse_lock:
            user32.keybd_event(key, 0, 0, 0)
            try:
                time.sleep(delay)
            finally:
                user32.keybd_event(key, 0, 0x0002, 0)

    def press_keys(*keys: int, delay: float = 0.05):
        with mouse_lock:
            for key in keys:
                user32.keybd_event(key, 0, 0, 0)
            try:
                time.sleep(delay)
            finally:
                for key in reversed(keys):
                    user32.keybd_event(key, 0, 0x0002, 0)

    def long_press_key(key: int, duration: float = 2.0):
        with mouse_lock:
            user32.keybd_event(key, 0, 0, 0)
            try:
                time.sleep(duration)
            finally:
                user32.keybd_event(key, 0, 0x0002, 0)

    def type_text(text: str, interval: float = 0.025):
        with mouse_lock:
            for char in text:
                if char == "\n":
                    press_key(0x0D, delay=0.02)
                    time.sleep(interval)
                    continue
                if char == "\t":
                    press_key(0x09, delay=0.02)
                    time.sleep(interval)
                    continue
                if char == " ":
                    press_key(0x20, delay=0.02)
                    time.sleep(interval)
                    continue
                if char == "\r":
                    continue
                code = ord(char)
                if code > 0xFFFF:
                    raise ValueError("Characters outside the BMP are not supported")

                vk_res = user32.VkKeyScanW(char)
                vk = vk_res & 0xFF
                shift_state = (vk_res >> 8) & 0xFF
                if vk_res != -1 and shift_state in (0, 1):
                    if shift_state == 1:
                        user32.keybd_event(0x10, 0, 0, 0)
                    user32.keybd_event(vk, 0, 0, 0)
                    time.sleep(0.01)
                    user32.keybd_event(vk, 0, 0x0002, 0)
                    if shift_state == 1:
                        user32.keybd_event(0x10, 0, 0x0002, 0)
                    time.sleep(interval)
                    continue

                down = (INPUT * 1)(INPUT(type=1, ki=KEYBDINPUT(0, code, 0x0004, 0, 0)))
                up = (INPUT * 1)(INPUT(type=1, ki=KEYBDINPUT(0, code, 0x0006, 0, 0)))
                if user32.SendInput(1, down, ctypes.sizeof(INPUT)) != 1:
                    error = ctypes.get_last_error()
                    raise RuntimeError(f"SendInput keydown failed: error={error}")
                time.sleep(0.005)
                if user32.SendInput(1, up, ctypes.sizeof(INPUT)) != 1:
                    error = ctypes.get_last_error()
                    raise RuntimeError(f"SendInput keyup failed: error={error}")
                time.sleep(interval)

    def set_clipboard_text(text: str):
        normalized = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
        data = normalized.encode("utf-16-le") + b"\x00\x00"
        hmem = kernel32.GlobalAlloc(0x0042, len(data))
        if not hmem:
            raise ctypes.WinError(ctypes.get_last_error())
        ptr = kernel32.GlobalLock(hmem)
        if not ptr:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            ctypes.memmove(ptr, data, len(data))
        finally:
            kernel32.GlobalUnlock(hmem)
        if not user32.OpenClipboard(None):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not user32.EmptyClipboard():
                raise ctypes.WinError(ctypes.get_last_error())
            if not user32.SetClipboardData(13, hmem):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            user32.CloseClipboard()

    def _send_mouse_input(x: int, y: int, flags: int):
        width, height = get_screen_size()
        abs_x = max(0, min(65535, int(round(x * 65535 / max(1, width - 1)))))
        abs_y = max(0, min(65535, int(round(y * 65535 / max(1, height - 1)))))
        inp = INPUT(
            type=0,
            mi=MOUSEINPUT(
                dx=abs_x,
                dy=abs_y,
                mouseData=0,
                dwFlags=flags | 0x8000,
                time=0,
                dwExtraInfo=0,
            ),
        )
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    def drag(start_x: int, start_y: int, end_x: int, end_y: int, duration: float = 1.0):
        if duration <= 0:
            raise ValueError("Duration must be positive")
        width, height = get_screen_size()
        if not (0 <= start_x < width and 0 <= start_y < height and 0 <= end_x < width and 0 <= end_y < height):
            raise ValueError("Coordinates outside screen")
        steps = max(1, int(duration * 60))
        with mouse_lock:
            _send_mouse_input(start_x, start_y, 0x0001)
            time.sleep(0.08)
            _send_mouse_input(start_x, start_y, 0x0002)
            try:
                for i in range(1, steps + 1):
                    x = round(start_x + (end_x - start_x) * i / steps)
                    y = round(start_y + (end_y - start_y) * i / steps)
                    _send_mouse_input(x, y, 0x0001)
                    time.sleep(duration / steps)
            finally:
                time.sleep(0.03)
                _send_mouse_input(end_x, end_y, 0x0004)

    def paint_tool(points: list = None, start_x: int = None, start_y: int = None, end_x: int = None, end_y: int = None, duration: float = None):
        """Double-tap-and-drag using real SendInput absolute move events so Windows Paint draws reliably."""
        if not points and None not in (start_x, start_y, end_x, end_y):
            points = [[start_x, start_y], [end_x, end_y]]
        if not points or len(points) < 2:
            raise ValueError("paint_tool requires at least 2 points [[x1, y1], [x2, y2], ...]")

        width, height = get_screen_size()
        cleaned = [
            (max(0, min(width - 1, int(round(p[0])))), max(0, min(height - 1, int(round(p[1])))))
            for p in points
            if isinstance(p, (list, tuple)) and len(p) >= 2
        ]
        if len(cleaned) < 2:
            raise ValueError("paint_tool requires at least 2 valid [x, y] points")

        dense = _interpolate_points(cleaned, step_px=4.0)
        delay = max(0.002, duration / max(1, len(dense) - 1)) if duration and duration > 0 else 0.005

        with mouse_lock:
            sx, sy = dense[0]
            _send_mouse_input(sx, sy, 0x0001)
            time.sleep(0.08)
            _send_mouse_input(sx, sy, 0x0002)
            time.sleep(0.03)
            _send_mouse_input(sx, sy, 0x0004)
            time.sleep(0.06)
            _send_mouse_input(sx, sy, 0x0002)
            time.sleep(0.04)
            try:
                for x, y in dense[1:]:
                    _send_mouse_input(x, y, 0x0001)
                    time.sleep(delay)
            finally:
                ex, ey = dense[-1]
                time.sleep(0.04)
                _send_mouse_input(ex, ey, 0x0004)
        return cleaned

    def scroll(direction: str = "down", amount: int = 500, x: int | None = None, y: int | None = None):
        direction = direction.lower()
        if direction not in ("up", "down"):
            raise ValueError("Direction must be 'up' or 'down'")
        step = abs(int(amount))
        if step == 0:
            return
        delta = step if step >= 120 else step * 120
        if direction == "down":
            delta = -delta
        with mouse_lock:
            if x is not None and y is not None:
                move_cursor(int(x), int(y))
                time.sleep(0.05)
            user32.mouse_event(0x0800, 0, 0, delta & 0xFFFFFFFF, 0)

else:
    import pyautogui
    import pyperclip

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

    def _vk_to_name(key):
        if isinstance(key, str):
            return key.lower()
        if key in _VK_TO_KEY:
            return _VK_TO_KEY[key]
        if isinstance(key, int) and (0x30 <= key <= 0x39 or 0x41 <= key <= 0x5A):
            return chr(key).lower()
        raise ValueError(f"Unsupported key code on Linux: {key}")

    def get_screen_size():
        size = pyautogui.size()
        return int(size.width), int(size.height)

    def click(x: int, y: int, button: str = "left", delay: float = 0.2):
        if button not in ("left", "right"):
            raise ValueError("Button must be left or right")
        if not isinstance(x, int) or not isinstance(y, int):
            raise TypeError("Coordinates must be integers")
        if delay < 0:
            raise ValueError("Delay cannot be negative")
        width, height = get_screen_size()
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError("Coordinates outside screen")
        with mouse_lock:
            pyautogui.moveTo(x, y)
            time.sleep(delay)
            pyautogui.click(x=x, y=y, button=button)

    def move_cursor(x: int, y: int):
        width, height = get_screen_size()
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError("Coordinates outside screen")
        with mouse_lock:
            pyautogui.moveTo(x, y)

    def press_key(key: int, delay: float = 0.05):
        name = _vk_to_name(key)
        with mouse_lock:
            pyautogui.keyDown(name)
            try:
                time.sleep(delay)
            finally:
                pyautogui.keyUp(name)

    def press_keys(*keys: int, delay: float = 0.05):
        names = [_vk_to_name(k) for k in keys]
        with mouse_lock:
            for name in names:
                pyautogui.keyDown(name)
            try:
                time.sleep(delay)
            finally:
                for name in reversed(names):
                    pyautogui.keyUp(name)

    def long_press_key(key: int, duration: float = 2.0):
        name = _vk_to_name(key)
        with mouse_lock:
            pyautogui.keyDown(name)
            try:
                time.sleep(duration)
            finally:
                pyautogui.keyUp(name)

    def type_text(text: str, interval: float = 0.035):
        with mouse_lock:
            pyautogui.write(text, interval=interval)

    def set_clipboard_text(text: str):
        pyperclip.copy(text)

    def drag(start_x: int, start_y: int, end_x: int, end_y: int, duration: float = 1.0):
        if duration <= 0:
            raise ValueError("Duration must be positive")
        width, height = get_screen_size()
        if not (0 <= start_x < width and 0 <= start_y < height and 0 <= end_x < width and 0 <= end_y < height):
            raise ValueError("Coordinates outside screen")
        with mouse_lock:
            pyautogui.moveTo(start_x, start_y)
            pyautogui.dragTo(end_x, end_y, duration=duration, button="left")

    def paint_tool(points: list = None, start_x: int = None, start_y: int = None, end_x: int = None, end_y: int = None, duration: float = None):
        """Double-tap-and-drag fallback for Linux using PyAutoGUI."""
        if not points and None not in (start_x, start_y, end_x, end_y):
            points = [[start_x, start_y], [end_x, end_y]]
        if not points or len(points) < 2:
            raise ValueError("paint_tool requires at least 2 points [[x1, y1], [x2, y2], ...]")

        width, height = get_screen_size()
        cleaned = [
            (max(0, min(width - 1, int(round(p[0])))), max(0, min(height - 1, int(round(p[1])))))
            for p in points
            if isinstance(p, (list, tuple)) and len(p) >= 2
        ]
        if len(cleaned) < 2:
            raise ValueError("paint_tool requires at least 2 valid [x, y] points")

        dense = _interpolate_points(cleaned, step_px=4.0)
        delay = max(0.002, duration / max(1, len(dense) - 1)) if duration and duration > 0 else 0.005

        with mouse_lock:
            sx, sy = dense[0]
            pyautogui.moveTo(sx, sy)
            time.sleep(0.06)
            pyautogui.click(sx, sy, button="left")
            time.sleep(0.06)
            pyautogui.mouseDown(sx, sy, button="left")
            try:
                for x, y in dense[1:]:
                    pyautogui.moveTo(x, y)
                    time.sleep(delay)
            finally:
                pyautogui.mouseUp(button="left")
        return cleaned

    def scroll(direction: str = "down", amount: int = 500, x: int | None = None, y: int | None = None):
        direction = direction.lower()
        if direction not in ("up", "down"):
            raise ValueError("Direction must be 'up' or 'down'")
        clicks = max(1, abs(int(amount)) // 120) if abs(int(amount)) >= 120 else max(1, abs(int(amount)))
        if direction == "down":
            clicks = -clicks
        with mouse_lock:
            if x is not None and y is not None:
                move_cursor(int(x), int(y))
                time.sleep(0.05)
            pyautogui.scroll(clicks)


def left_click(x: int, y: int):
    click(x, y, "left")


def right_click(x: int, y: int):
    click(x, y, "right")


def reveal_taskbar(wait_seconds: float = 0.4):
    """Move the cursor completely to the bottom edge of the screen so an auto-hidden taskbar/dock appears."""
    width, height = get_screen_size()
    with mouse_lock:
        move_cursor(width // 2, height - 1)
    time.sleep(max(0.1, float(wait_seconds)))
    return (width // 2, height - 1)


def paste_text(text: str, replace: bool = False):
    with mouse_lock:
        set_clipboard_text(text)
        time.sleep(0.05)
        if replace:
            press_keys(0x11, 0x41)
            time.sleep(0.05)
            press_key(0x08)
            time.sleep(0.05)
        press_keys(0x11, 0x56)
        time.sleep(0.1)


def serper_search(query: str, num: int = 5) -> dict:
    """Search the web via Serper.dev using the API key stored in .livin_data/config.json."""
    import json
    import os
    import urllib.request
    from setup_store import get_stored_api_key

    api_key = get_stored_api_key("serper") or os.getenv("SERPER_API_KEY")
    if not api_key:
        raise ValueError("Serper.dev API key not found in .livin_data/config.json or SERPER_API_KEY")

    payload = json.dumps({"q": str(query), "num": max(1, min(10, int(num)))}).encode("utf-8")
    req = urllib.request.Request(
        "https://google.serper.dev/search",
        data=payload,
        headers={
            "X-API-KEY": api_key,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    results = [
        {
            "title": item.get("title", ""),
            "link": item.get("link", ""),
            "snippet": item.get("snippet", ""),
        }
        for item in raw.get("organic", [])[: max(1, min(10, int(num)))]
    ]
    summary = {"query": query, "results": results}
    print("Serper search results:", summary)
    return summary


def antigravity_small_automation():
    click(27, 27)


if __name__ == "__main__":
    time.sleep(3)
    antigravity_small_automation()
