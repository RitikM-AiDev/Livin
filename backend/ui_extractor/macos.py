"""macOS Accessibility API (AXUIElement) backend via PyObjC."""

from __future__ import annotations

import time
from typing import Any

from .common import ALLOWED_TYPES, build_element, clamp_bbox, normalize_type

try:
    from tools import get_monitor_origin, get_screen_size, screenshot as mac_screenshot
except Exception:
    get_monitor_origin = lambda: (0, 0)
    get_screen_size = lambda: (1920, 1080)
    mac_screenshot = None


def get_screen_dimensions() -> dict[str, Any]:
    sw, sh = get_screen_size()
    ox, oy = get_monitor_origin()
    return {
        "os": "macos",
        "display_session": "quartz",
        "screen_width": int(sw),
        "screen_height": int(sh),
        "monitor_origin": [int(ox), int(oy)],
    }


def capture_screenshot(region=None, save_path=None) -> bytes:
    if mac_screenshot is None:
        raise RuntimeError("tools.screenshot is unavailable")
    return mac_screenshot(region=region, save_path=save_path)


def extract_elements(
    max_elements: int = 150,
    timeout: float = 2.5,
) -> tuple[list[dict[str, Any]], dict[int, Any], list[str]]:
    """Extract visible elements across running macOS applications using AXUIElement."""
    limitations: list[str] = []
    elements: list[dict[str, Any]] = []
    handles: dict[int, Any] = {}
    dims = get_screen_dimensions()
    sw, sh = dims["screen_width"], dims["screen_height"]
    ox, oy = dims["monitor_origin"]
    deadline = time.monotonic() + max(0.3, timeout)

    try:
        from AppKit import NSWorkspace
        from ApplicationServices import (
            AXUIElementCopyAttributeValue,
            AXUIElementCreateApplication,
            AXValueGetValue,
            kAXChildrenAttribute,
            kAXEnabledAttribute,
            kAXPositionAttribute,
            kAXRoleAttribute,
            kAXSizeAttribute,
            kAXTitleAttribute,
            kAXValueCGPointType,
            kAXValueCGSizeType,
            kAXWindowsAttribute,
        )
    except ImportError:
        limitations.append("PyObjC Accessibility packages not installed; install 'pyobjc-framework-ApplicationServices pyobjc-framework-Cocoa'.")
        return [], {}, limitations

    def _attr(el, name):
        err, val = AXUIElementCopyAttributeValue(el, name, None)
        return val if err == 0 else None

    def _walk(el, app_name: str, win_name: str, depth: int = 0):
        if len(elements) >= max_elements or time.monotonic() >= deadline or depth > 10:
            return
        role = _attr(el, kAXRoleAttribute) or ""
        norm_t = normalize_type(str(role).replace("AX", ""))
        title = str(_attr(el, kAXTitleAttribute) or "").strip()
        pos_val = _attr(el, kAXPositionAttribute)
        size_val = _attr(el, kAXSizeAttribute)
        if norm_t in ALLOWED_TYPES and title and pos_val is not None and size_val is not None:
            try:
                ok_p, pt = AXValueGetValue(pos_val, kAXValueCGPointType, None)
                ok_s, sz = AXValueGetValue(size_val, kAXValueCGSizeType, None)
                if ok_p and ok_s and sz.width > 0 and sz.height > 0:
                    bbox = clamp_bbox([pt.x, pt.y, pt.x + sz.width, pt.y + sz.height], ox, oy, sw, sh)
                    if bbox:
                        enabled = bool(_attr(el, kAXEnabledAttribute) if _attr(el, kAXEnabledAttribute) is not None else True)
                        eid = len(elements) + 1
                        elements.append(
                            build_element(
                                element_id=eid,
                                name=title,
                                el_type=str(role).replace("AX", ""),
                                application=app_name,
                                window=win_name,
                                bbox=bbox,
                                origin_x=ox,
                                origin_y=oy,
                                screen_w=sw,
                                screen_h=sh,
                                enabled=enabled,
                                visible=True,
                                source="axui",
                            )
                        )
                        handles[eid] = el
            except Exception:
                pass
        children = _attr(el, kAXChildrenAttribute) or []
        for child in children:
            if len(elements) >= max_elements or time.monotonic() >= deadline:
                break
            _walk(child, app_name, win_name, depth + 1)

    for app in NSWorkspace.sharedWorkspace().runningApplications():
        if len(elements) >= max_elements or time.monotonic() >= deadline:
            break
        if app.isHidden():
            continue
        pid = app.processIdentifier()
        app_name = str(app.localizedName() or "")
        ax_app = AXUIElementCreateApplication(pid)
        windows = _attr(ax_app, kAXWindowsAttribute) or []
        for win in windows:
            if len(elements) >= max_elements or time.monotonic() >= deadline:
                break
            win_title = str(_attr(win, kAXTitleAttribute) or app_name)
            _walk(win, app_name, win_title)

    return elements, handles, limitations


def perform_native_action(handle: Any) -> bool:
    try:
        from ApplicationServices import AXUIElementPerformAction, kAXPressAction
        return AXUIElementPerformAction(handle, kAXPressAction) == 0
    except Exception:
        return False
