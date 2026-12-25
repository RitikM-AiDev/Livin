"""
Unified cross-platform visible UI element extraction & Set-of-Marks interface for Livin.

Exports:
  - get_visible_elements()
  - get_screen_dimensions()
  - capture_screenshot()
  - click_element()
  - get_element_coordinates()
  - draw_element_boxes()
  - run_diagnostic()
"""

from __future__ import annotations

import json
import platform
import threading
import time
from pathlib import Path
from typing import Any

from .common import (
    assign_element_ids,
    build_payload,
    draw_element_boxes,
    image_from_png_bytes,
    ocr_detect_elements,
    save_diagnostic_bundle,
)

_SYS = platform.system().lower()
if _SYS == "windows":
    from . import windows as _backend
elif _SYS == "linux":
    from . import linux as _backend
elif _SYS == "darwin":
    from . import macos as _backend
else:
    raise RuntimeError(f"Unsupported operating system: {platform.system()}")

_cache_lock = threading.RLock()
_cache: dict[str, Any] = {
    "payload": None,
    "handles": {},
    "timestamp": 0.0,
}


def get_screen_dimensions() -> dict[str, Any]:
    return _backend.get_screen_dimensions()


def capture_screenshot(region=None, save_path=None) -> bytes:
    return _backend.capture_screenshot(region=region, save_path=save_path)


def get_visible_elements(
    max_elements: int = 150,
    timeout: float = 2.5,
    force_refresh: bool = False,
    cache_ttl: float = 1.0,
    use_ocr_fallback: bool = False,
    image=None,
) -> dict[str, Any]:
    """Extract all visible UI elements across visible windows with caching and non-blocking timeout."""
    now = time.monotonic()
    with _cache_lock:
        if (
            not force_refresh
            and _cache["payload"] is not None
            and (now - _cache["timestamp"]) <= cache_ttl
        ):
            return _cache["payload"]

    outcome: dict[str, Any] = {"elements": [], "handles": {}, "limitations": []}

    def _collect():
        els, hnds, lims = _backend.extract_elements(max_elements=max_elements, timeout=timeout)
        outcome["elements"] = els
        outcome["handles"] = hnds
        outcome["limitations"] = lims

    worker = threading.Thread(target=_collect, daemon=True)
    worker.start()
    worker.join(timeout=timeout + 0.5)
    if worker.is_alive():
        outcome["limitations"].append(f"Accessibility extraction exceeded {timeout + 0.5:.1f}s timeout.")

    dims = get_screen_dimensions()
    elements = list(outcome["elements"])
    limitations = list(outcome["limitations"])

    if use_ocr_fallback and len(elements) < 5:
        try:
            pil_img = image if image is not None else image_from_png_bytes(capture_screenshot())
            ox, oy = dims.get("monitor_origin", [0, 0])
            ocr_els = ocr_detect_elements(
                pil_img,
                dims["screen_width"],
                dims["screen_height"],
                origin_x=ox,
                origin_y=oy,
                start_id=len(elements) + 1,
            )
            if ocr_els:
                elements.extend(ocr_els)
            elif not elements:
                limitations.append("OCR fallback unavailable or detected no text (install pytesseract + tesseract-ocr).")
        except Exception as exc:
            limitations.append(f"OCR fallback error: {exc}")

    payload = build_payload(
        screen_w=dims["screen_width"],
        screen_h=dims["screen_height"],
        elements=elements,
        origin_x=dims["monitor_origin"][0],
        origin_y=dims["monitor_origin"][1],
        display_session=dims.get("display_session"),
        limitations=limitations,
    )
    with _cache_lock:
        _cache["payload"] = payload
        _cache["handles"] = outcome["handles"]
        _cache["timestamp"] = time.monotonic()
    return payload


def _find_cached_element(element_id: int) -> tuple[dict[str, Any] | None, Any]:
    with _cache_lock:
        payload = _cache.get("payload")
        if not payload:
            return None, None
        for el in payload.get("elements", []):
            if int(el.get("id", -1)) == int(element_id):
                return el, _cache["handles"].get(int(element_id))
        return None, None


def get_element_coordinates(element_id: int) -> tuple[int, int]:
    el, _ = _find_cached_element(element_id)
    if el is None:
        get_visible_elements(force_refresh=True)
        el, _ = _find_cached_element(element_id)
    if el is None:
        raise ValueError(f"Element ID {element_id} not found on screen.")
    cx, cy = el["center"]
    return int(cx), int(cy)


def click_element(
    element_id: int,
    button: str = "left",
    prefer_native: bool = True,
) -> dict[str, Any]:
    """Click an element by ID: prefers native accessibility action, falls back to exact center mouse click."""
    from tools import click as mouse_click

    el, handle = _find_cached_element(element_id)
    if el is None:
        get_visible_elements(force_refresh=True)
        el, handle = _find_cached_element(element_id)
    if el is None:
        raise ValueError(f"Element ID {element_id} is no longer present.")
    if not el.get("visible") or not el.get("enabled"):
        raise ValueError(f"Element ID {element_id} ('{el.get('name')}') is not actionable.")

    used_native = False
    if prefer_native and button == "left" and handle is not None:
        try:
            used_native = bool(_backend.perform_native_action(handle))
        except Exception:
            used_native = False

    cx, cy = int(el["center"][0]), int(el["center"][1])
    if not used_native:
        mouse_click(cx, cy, button=button)

    # Invalidate cache so next cycle refreshes the UI tree cleanly.
    with _cache_lock:
        _cache["timestamp"] = 0.0

    return {
        "element_id": int(element_id),
        "name": el.get("name"),
        "type": el.get("type"),
        "method": "native_a11y" if used_native else "mouse_click",
        "x": cx,
        "y": cy,
    }


def run_diagnostic(output_dir: str | Path = "ui_diagnostic", use_ocr_fallback: bool = True) -> dict[str, Any]:
    """Save original screenshot, annotated Set-of-Marks screenshot, and elements.json; print summary."""
    png_bytes = capture_screenshot()
    orig_img = image_from_png_bytes(png_bytes)
    payload = get_visible_elements(force_refresh=True, use_ocr_fallback=use_ocr_fallback, image=orig_img)
    annotated = draw_element_boxes(orig_img, payload["elements"], screen_dims=payload, show_labels=True)
    paths = save_diagnostic_bundle(output_dir, payload, orig_img, annotated)
    print(f"[UI Diagnostic] OS={payload['os']} session={payload['display_session']} "
          f"screen={payload['screen_width']}x{payload['screen_height']} "
          f"elements={len(payload['elements'])}")
    if payload["limitations"]:
        print("[UI Diagnostic] Limitations:", "; ".join(payload["limitations"]))
    print("[UI Diagnostic] Saved:", json.dumps(paths))
    return {"payload": payload, "paths": paths}


__all__ = [
    "get_visible_elements",
    "get_screen_dimensions",
    "capture_screenshot",
    "click_element",
    "get_element_coordinates",
    "draw_element_boxes",
    "run_diagnostic",
]
