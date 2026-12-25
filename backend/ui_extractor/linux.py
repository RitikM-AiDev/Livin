"""Linux AT-SPI2 backend via pyatspi (X11 & Wayland aware)."""

from __future__ import annotations

import time
from typing import Any

from .common import ALLOWED_TYPES, build_element, clamp_bbox, normalize_type

try:
    from tools import get_display_session, get_monitor_origin, get_screen_size, screenshot as linux_screenshot
except Exception:
    get_display_session = lambda: "unknown"
    get_monitor_origin = lambda: (0, 0)
    get_screen_size = lambda: (1920, 1080)
    linux_screenshot = None


def get_screen_dimensions() -> dict[str, Any]:
    sw, sh = get_screen_size()
    ox, oy = get_monitor_origin()
    return {
        "os": "linux",
        "display_session": get_display_session(),
        "screen_width": int(sw),
        "screen_height": int(sh),
        "monitor_origin": [int(ox), int(oy)],
    }


def capture_screenshot(region=None, save_path=None) -> bytes:
    if linux_screenshot is None:
        raise RuntimeError("tools.screenshot is unavailable")
    return linux_screenshot(region=region, save_path=save_path)


def _walk_node(
    node: Any,
    pyatspi: Any,
    app_name: str,
    window_name: str,
    ox: int,
    oy: int,
    sw: int,
    sh: int,
    elements: list[dict[str, Any]],
    handles: dict[int, Any],
    max_elements: int,
    deadline: float,
    depth: int = 0,
    max_depth: int = 12,
) -> None:
    if len(elements) >= max_elements or time.monotonic() >= deadline or depth > max_depth:
        return
    try:
        state = node.getState()
        if not state.contains(pyatspi.STATE_SHOWING) or not state.contains(pyatspi.STATE_VISIBLE):
            return
        if state.contains(pyatspi.STATE_ICONIFIED):
            return
    except Exception:
        pass

    try:
        role = node.getRoleName() or ""
        norm_t = normalize_type(role)
        name = (node.name or "").strip()
        if norm_t in ALLOWED_TYPES and name:
            comp = node.queryComponent()
            ext = comp.getExtents(pyatspi.DESKTOP_COORDS)
            if ext.width > 0 and ext.height > 0:
                bbox = clamp_bbox([ext.x, ext.y, ext.x + ext.width, ext.y + ext.height], ox, oy, sw, sh)
                if bbox:
                    enabled = True
                    try:
                        enabled = bool(node.getState().contains(pyatspi.STATE_ENABLED))
                    except Exception:
                        pass
                    eid = len(elements) + 1
                    elements.append(
                        build_element(
                            element_id=eid,
                            name=name,
                            el_type=role,
                            application=app_name,
                            window=window_name,
                            bbox=bbox,
                            origin_x=ox,
                            origin_y=oy,
                            screen_w=sw,
                            screen_h=sh,
                            enabled=enabled,
                            visible=True,
                            source="atspi2",
                        )
                    )
                    handles[eid] = node
    except Exception:
        pass

    try:
        child_count = node.childCount
        for i in range(child_count):
            if len(elements) >= max_elements or time.monotonic() >= deadline:
                break
            try:
                child = node.getChildAtIndex(i)
                if child is not None:
                    _walk_node(
                        child, pyatspi, app_name, window_name,
                        ox, oy, sw, sh, elements, handles,
                        max_elements, deadline, depth + 1, max_depth,
                    )
            except Exception:
                continue
    except Exception:
        pass


def extract_elements(
    max_elements: int = 150,
    timeout: float = 2.5,
) -> tuple[list[dict[str, Any]], dict[int, Any], list[str]]:
    """Extract visible AT-SPI2 elements across all visible Linux desktop applications."""
    limitations: list[str] = []
    elements: list[dict[str, Any]] = []
    handles: dict[int, Any] = {}
    dims = get_screen_dimensions()
    sw, sh = dims["screen_width"], dims["screen_height"]
    ox, oy = dims["monitor_origin"]
    deadline = time.monotonic() + max(0.3, timeout)

    try:
        import pyatspi
    except ImportError:
        limitations.append(
            "pyatspi is not installed; install system package 'python3-pyatspi at-spi2-core' "
            "or rely on OCR/coordinate fallback."
        )
        return [], {}, limitations

    try:
        desktop = pyatspi.Registry.getDesktop(0)
    except Exception as exc:
        limitations.append(f"AT-SPI2 desktop unavailable: {exc}")
        return [], {}, limitations

    for app in desktop:
        if len(elements) >= max_elements or time.monotonic() >= deadline:
            if time.monotonic() >= deadline:
                limitations.append("AT-SPI2 traversal hit time budget; partial results returned.")
            break
        if app is None:
            continue
        app_name = (getattr(app, "name", "") or "").strip()
        try:
            for win in app:
                if len(elements) >= max_elements or time.monotonic() >= deadline:
                    break
                if win is None:
                    continue
                win_name = (getattr(win, "name", "") or app_name).strip()
                _walk_node(
                    win, pyatspi, app_name, win_name,
                    ox, oy, sw, sh, elements, handles,
                    max_elements, deadline,
                )
        except Exception:
            continue

    return elements, handles, limitations


def perform_native_action(handle: Any) -> bool:
    """Invoke the element's default AT-SPI2 action (index 0) when supported."""
    try:
        action = handle.queryAction()
        if action and action.nActions > 0:
            return bool(action.doAction(0))
    except Exception:
        pass
    return False
