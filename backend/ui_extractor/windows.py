"""Windows UI Automation (UIA) backend via pywinauto."""

from __future__ import annotations

import time
from typing import Any

from .common import ALLOWED_TYPES, build_element, clamp_bbox, normalize_type

try:
    from tools import click as win_click, get_monitor_origin, get_screen_size, screenshot as win_screenshot
except Exception:
    win_click = None
    get_monitor_origin = lambda: (0, 0)
    get_screen_size = lambda: (1920, 1080)
    win_screenshot = None


def get_screen_dimensions() -> dict[str, Any]:
    sw, sh = get_screen_size()
    ox, oy = get_monitor_origin()
    return {
        "os": "windows",
        "display_session": "windows",
        "screen_width": int(sw),
        "screen_height": int(sh),
        "monitor_origin": [int(ox), int(oy)],
    }


def capture_screenshot(region=None, save_path=None) -> bytes:
    if win_screenshot is None:
        raise RuntimeError("tools.screenshot is unavailable")
    return win_screenshot(region=region, save_path=save_path)


def _is_window_minimized(hwnd: int) -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.user32.IsIconic(hwnd))
    except Exception:
        return False


def extract_elements(
    max_elements: int = 150,
    timeout: float = 2.5,
) -> tuple[list[dict[str, Any]], dict[int, Any], list[str]]:
    """Extract visible UIA elements across ALL visible top-level windows (including taskbar)."""
    limitations: list[str] = []
    handles: dict[int, Any] = {}
    elements: list[dict[str, Any]] = []
    dims = get_screen_dimensions()
    sw, sh = dims["screen_width"], dims["screen_height"]
    ox, oy = dims["monitor_origin"]
    deadline = time.monotonic() + max(0.3, timeout)

    try:
        from pywinauto import Desktop
    except ImportError:
        limitations.append("pywinauto is not installed; Windows UIA extraction disabled.")
        return [], {}, limitations

    try:
        desktop = Desktop(backend="uia")
        windows = desktop.windows(visible_only=True)
    except Exception as exc:
        limitations.append(f"UIA Desktop enumeration failed: {exc}")
        return [], {}, limitations

    next_id = 1
    for win in windows:
        if len(elements) >= max_elements or time.monotonic() >= deadline:
            if time.monotonic() >= deadline:
                limitations.append("UIA traversal hit time budget; partial results returned.")
            break
        try:
            hwnd = getattr(win, "handle", None)
            if hwnd and _is_window_minimized(hwnd):
                continue
            win_title = (win.window_text() or "").strip()
            win_rect = win.rectangle()
            if win_rect.width() <= 0 or win_rect.height() <= 0:
                continue
            app_name = ""
            try:
                app_name = win.element_info.class_name or win_title
            except Exception:
                app_name = win_title

            for ctrl in win.descendants():
                if len(elements) >= max_elements or time.monotonic() >= deadline:
                    break
                try:
                    if not ctrl.is_visible():
                        continue
                    raw_type = ctrl.element_info.control_type or ""
                    norm_t = normalize_type(raw_type)
                    if norm_t not in ALLOWED_TYPES:
                        continue
                    name = (ctrl.window_text() or "").strip()
                    if not name:
                        continue
                    r = ctrl.rectangle()
                    if r.width() <= 0 or r.height() <= 0:
                        continue
                    bbox = clamp_bbox([r.left, r.top, r.right, r.bottom], ox, oy, sw, sh)
                    if not bbox:
                        continue
                    enabled = True
                    try:
                        enabled = bool(ctrl.is_enabled())
                    except Exception:
                        pass
                    el = build_element(
                        element_id=next_id,
                        name=name,
                        el_type=raw_type,
                        application=app_name,
                        window=win_title,
                        bbox=bbox,
                        origin_x=ox,
                        origin_y=oy,
                        screen_w=sw,
                        screen_h=sh,
                        enabled=enabled,
                        visible=True,
                        source="uia",
                    )
                    elements.append(el)
                    handles[next_id] = ctrl
                    next_id += 1
                except Exception:
                    continue
        except Exception:
            continue

    return elements, handles, limitations


def perform_native_action(handle: Any) -> bool:
    """Attempt native UIA invoke/select/toggle before falling back to mouse clicks."""
    for method in ("invoke", "select", "toggle", "set_focus"):
        fn = getattr(handle, method, None)
        if callable(fn):
            try:
                if method == "set_focus":
                    return False  # focus alone does not click
                fn()
                return True
            except Exception:
                continue
    return False
