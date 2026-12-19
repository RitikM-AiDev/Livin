
import ctypes
import time
import threading
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
try:
    ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
except Exception:
    user32.SetProcessDPIAware()
mouse_lock = threading.RLock()

class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t)
    ]

class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t)
    ]

class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD)
    ]

class INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("ki", KEYBDINPUT),
        ("mi", MOUSEINPUT),
        ("hi", HARDWAREINPUT)
    ]

class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("u", INPUT_UNION)
    ]

user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int

def click(x: int, y: int, button: str = "left", delay: float = 0.2):
    if button not in ("left", "right"):
        raise ValueError("Button must be left or right")
    if not isinstance(x, int) or not isinstance(y, int):
        raise TypeError("Coordinates must be integers")
    if delay < 0:
        raise ValueError("Delay cannot be negative")
    width = user32.GetSystemMetrics(0)
    height = user32.GetSystemMetrics(1)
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

def left_click(x: int, y: int):
    click(x, y, "left")

def right_click(x: int, y: int):
    click(x, y, "right")

def move_cursor(x: int, y: int):
    width = user32.GetSystemMetrics(0)
    height = user32.GetSystemMetrics(1)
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
            for key in       reversed(keys):
                user32.keybd_event(key, 0, 0x0002, 0)

def long_press_key(key: int, duration: float = 2.0):
    with mouse_lock:
        user32.keybd_event(key, 0, 0, 0)
        try:
            time.sleep(duration)
        finally:
            user32.keybd_event(key, 0, 0x0002, 0)

def type_text(text: str, interval: float = 0.01):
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
            if char == "\r":
                continue
            code = ord(char)
            if code > 0xFFFF:
                raise ValueError("Characters outside the BMP are not supported")
            inputs = (INPUT * 2)(
                INPUT(type=1, ki=KEYBDINPUT(0, code, 0x0004, 0, 0)),
                INPUT(type=1, ki=KEYBDINPUT(0, code, 0x0006, 0, 0))
            )
            sent = user32.SendInput(2, inputs, ctypes.sizeof(INPUT))
            if sent != 2:
                error = ctypes.get_last_error()
                raise RuntimeError(f"SendInput failed: sent={sent}/2, error={error}")
            time.sleep(interval)

def drag(start_x: int, start_y: int, end_x: int, end_y: int, duration: float = 1.0):
    if duration <= 0:
        raise ValueError("Duration must be positive")
    steps = max(1, int(duration * 60))
    with mouse_lock:
        move_cursor(start_x, start_y)
        time.sleep(0.1)
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        try:
            for i in range(1, steps + 1):
                x = round(start_x + (end_x - start_x) * i / steps)
                y = round(start_y + (end_y - start_y) * i / steps)
                move_cursor(x, y)
                time.sleep(duration / steps)
        finally:
            user32.mouse_event(0x0004, 0, 0, 0, 0)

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

def get_screen_size():
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    
def antigravity_small_automation():
    click(27,27)
if __name__ == "__main__":
        time.sleep(3)
        antigravity_small_automation()

