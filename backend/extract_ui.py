
from time import time
import sys

def extract_ui() -> list[dict]:
    if sys.platform != "win32":
        raise NotImplementedError("extract_ui() uses Windows UI Automation (pywinauto) and is only supported on Windows.")
    import ctypes
    from pywinauto import Desktop
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        raise RuntimeError("No foreground window found")
    desktop = Desktop(backend="uia")
    window = desktop.window(handle=hwnd)
    elements = []
    for element in window.descendants():
        try:
            if not element.is_visible():
                continue
            name = element.window_text().strip()
            if not name:
                continue
            rect = element.rectangle()
            if rect.width() <= 0 or rect.height() <= 0:
                continue
            item = {
                "name": name,
                "control_type": element.element_info.control_type,
                "center": [
                    (rect.left + rect.right) // 2,
                    (rect.top + rect.bottom) // 2
                ]
            }
            elements.append(item)
            print(elements)
        except Exception:
            continue
    return elements
import time
if __name__ == "__main__":
    time.sleep(3)
    extract_ui()
