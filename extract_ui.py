
import ctypes
from pywinauto import Desktop


def extract_ui() -> list[dict]:
    """Extract visible UI elements from the currently active foreground window."""
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()

    if not hwnd:
        raise RuntimeError("No foreground window found")

    desktop = Desktop(backend="uia")
    window = desktop.window(handle=hwnd)

    print("Current window:", window.window_text())
    print("Window rectangle:", window.rectangle())

    elements: list[dict] = []
    for element in window.descendants():
        try:
            if not element.is_visible():
                continue
            rect = element.rectangle()
            if rect.width() <= 0 or rect.height() <= 0:
                continue
            item = {
                "name": element.window_text(),
                "control_type": element.element_info.control_type,
                "automation_id": element.element_info.automation_id,
                "coordinates": {
                    "left": rect.left,
                    "top": rect.top,
                    "right": rect.right,
                    "bottom": rect.bottom,
                },
                "center": {
                    "x": (rect.left + rect.right) // 2,
                    "y": (rect.top + rect.bottom) // 2,
                },
            }
            elements.append(item)
            print(item)

        except Exception:
            continue

    return elements


if __name__ == "__main__":
    extract_ui()
