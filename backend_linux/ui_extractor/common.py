"""Shared schema, visibility filtering, coordinate math, Set-of-Marks drawing, and OCR fallback."""

from __future__ import annotations

import json
import os
import platform
import time
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

TYPE_MAP = {
    "push button": "button",
    "button": "button",
    "splitbutton": "button",
    "split button": "button",
    "togglebutton": "button",
    "toggle button": "button",
    "toggleswitch": "switch",
    "toggle switch": "switch",
    "edit": "text_field",
    "text": "text_field",
    "entry": "text_field",
    "document": "text_field",
    "password text": "text_field",
    "menu": "menu",
    "menubar": "menu",
    "menu bar": "menu",
    "menuitem": "menu_item",
    "menu item": "menu_item",
    "tab": "tab",
    "tabitem": "tab",
    "page tab": "tab",
    "checkbox": "checkbox",
    "check box": "checkbox",
    "radiobutton": "radio_button",
    "radio button": "radio_button",
    "hyperlink": "link",
    "link": "link",
    "image": "icon",
    "icon": "icon",
    "label": "label",
    "statictext": "label",
    "combobox": "dropdown",
    "combo box": "dropdown",
    "dropdown": "dropdown",
    "scrollbar": "scrollbar",
    "scroll bar": "scrollbar",
    "listitem": "list_item",
    "list item": "list_item",
    "treeitem": "tree_item",
    "tree item": "tree_item",
    "dialog": "dialog",
    "window": "window",
    "toolbar": "toolbar",
    "tool bar": "toolbar",
    "pane": "container",
    "group": "container",
}

ALLOWED_TYPES = {
    "button",
    "switch",
    "text_field",
    "menu",
    "menu_item",
    "tab",
    "checkbox",
    "radio_button",
    "link",
    "icon",
    "label",
    "dropdown",
    "scrollbar",
    "list_item",
    "tree_item",
    "dialog",
    "toolbar",
}

ACTIONABLE_TYPES = {
    "button",
    "switch",
    "text_field",
    "menu",
    "menu_item",
    "tab",
    "checkbox",
    "radio_button",
    "link",
    "icon",
    "dropdown",
    "scrollbar",
    "list_item",
    "tree_item",
}

_PALETTE = [
    (255, 99, 71),
    (50, 205, 50),
    (30, 144, 255),
    (255, 165, 0),
    (186, 85, 211),
    (0, 206, 209),
]


def os_name() -> str:
    sys_name = platform.system().lower()
    if sys_name == "darwin":
        return "macos"
    return sys_name


def normalize_type(raw_type: str | None) -> str:
    if not raw_type:
        return "unknown"
    low = str(raw_type).strip().lower()
    if low in TYPE_MAP:
        return TYPE_MAP[low]
    for key, val in TYPE_MAP.items():
        if key in low:
            return val
    return low.replace(" ", "_")


def clamp_bbox(
    bbox: list[int] | tuple[int, int, int, int],
    origin_x: int,
    origin_y: int,
    screen_w: int,
    screen_h: int,
) -> list[int] | None:
    x1, y1, x2, y2 = (int(round(v)) for v in bbox)
    max_x = origin_x + screen_w
    max_y = origin_y + screen_h
    if x2 <= origin_x or y2 <= origin_y or x1 >= max_x or y1 >= max_y:
        return None
    cx1 = max(origin_x, min(max_x - 1, x1))
    cy1 = max(origin_y, min(max_y - 1, y1))
    cx2 = max(origin_x, min(max_x, x2))
    cy2 = max(origin_y, min(max_y, y2))
    if cx2 - cx1 < 2 or cy2 - cy1 < 2:
        return None
    return [cx1, cy1, cx2, cy2]


def compute_normalized_center(
    center: list[int],
    origin_x: int,
    origin_y: int,
    screen_w: int,
    screen_h: int,
) -> list[int]:
    nx = round(((center[0] - origin_x) / max(1, screen_w)) * 1000)
    ny = round(((center[1] - origin_y) / max(1, screen_h)) * 1000)
    return [max(0, min(1000, int(nx))), max(0, min(1000, int(ny)))]


def build_element(
    element_id: int,
    name: str,
    el_type: str,
    application: str,
    window: str,
    bbox: list[int],
    origin_x: int,
    origin_y: int,
    screen_w: int,
    screen_h: int,
    enabled: bool = True,
    visible: bool = True,
    actionable: bool | None = None,
    source: str = "a11y",
) -> dict[str, Any]:
    norm_type = normalize_type(el_type)
    cx = (bbox[0] + bbox[2]) // 2
    cy = (bbox[1] + bbox[3]) // 2
    center = [cx, cy]
    norm_center = compute_normalized_center(center, origin_x, origin_y, screen_w, screen_h)
    is_actionable = bool(enabled and visible and (norm_type in ACTIONABLE_TYPES)) if actionable is None else bool(actionable)
    return {
        "id": int(element_id),
        "name": str(name or "").strip()[:80],
        "type": norm_type,
        "application": str(application or "").strip()[:60],
        "window": str(window or "").strip()[:60],
        "bbox": [int(v) for v in bbox],
        "center": center,
        "normalized_center": norm_center,
        "enabled": bool(enabled),
        "visible": bool(visible),
        "actionable": is_actionable,
        "source": source,
    }


def deduplicate_elements(raw_elements: list[dict[str, Any]], iou_threshold: float = 0.85) -> list[dict[str, Any]]:
    """Remove duplicate elements sharing the same name/type or nearly identical bounding boxes."""
    kept: list[dict[str, Any]] = []
    seen_keys: set[tuple] = set()

    def _iou(a: list[int], b: list[int]) -> float:
        ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
        ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
        if ix2 <= ix1 or iy2 <= iy1:
            return 0.0
        inter = (ix2 - ix1) * (iy2 - iy1)
        area_a = max(1, (a[2] - a[0]) * (a[3] - a[1]))
        area_b = max(1, (b[2] - b[0]) * (b[3] - b[1]))
        return inter / float(area_a + area_b - inter)

    for el in raw_elements:
        b = el["bbox"]
        key = (
            el.get("name", "").lower(),
            el.get("type", ""),
            b[0] // 8,
            b[1] // 8,
            b[2] // 8,
            b[3] // 8,
        )
        if key in seen_keys:
            continue
        dup = False
        for existing in kept:
            if (
                existing.get("type") == el.get("type")
                and existing.get("name", "").lower() == el.get("name", "").lower()
                and _iou(existing["bbox"], b) >= iou_threshold
            ):
                dup = True
                break
        if not dup:
            seen_keys.add(key)
            kept.append(el)
    return kept


def assign_element_ids(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for idx, el in enumerate(elements, start=1):
        el["id"] = idx
    return elements


def build_payload(
    screen_w: int,
    screen_h: int,
    elements: list[dict[str, Any]],
    origin_x: int = 0,
    origin_y: int = 0,
    display_session: str | None = None,
    limitations: list[str] | None = None,
) -> dict[str, Any]:
    deduped = assign_element_ids(deduplicate_elements(elements))
    return {
        "os": os_name(),
        "display_session": display_session or os_name(),
        "screen_width": int(screen_w),
        "screen_height": int(screen_h),
        "monitor_origin": [int(origin_x), int(origin_y)],
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "limitations": limitations or [],
        "elements": deduped,
    }


def draw_element_boxes(
    image: Image.Image,
    elements: list[dict[str, Any]],
    screen_dims: dict[str, Any] | None = None,
    show_labels: bool = True,
) -> Image.Image:
    """
    Draw numbered Set-of-Marks bounding boxes on a COPY of image.
    Original image is never modified.
    """
    base = image.convert("RGBA").copy()
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    img_w, img_h = base.size

    if screen_dims:
        sw = max(1, int(screen_dims.get("screen_width", img_w)))
        sh = max(1, int(screen_dims.get("screen_height", img_h)))
        ox, oy = screen_dims.get("monitor_origin", [0, 0])
    else:
        sw, sh = img_w, img_h
        ox, oy = 0, 0

    sx = img_w / float(sw)
    sy = img_h / float(sh)

    for el in elements:
        bbox = el.get("bbox")
        if not bbox or len(bbox) != 4:
            continue
        eid = el.get("id", "?")
        color = _PALETTE[(int(eid) if isinstance(eid, int) else 0) % len(_PALETTE)]
        x1 = max(0, min(img_w - 1, round((bbox[0] - ox) * sx)))
        y1 = max(0, min(img_h - 1, round((bbox[1] - oy) * sy)))
        x2 = max(0, min(img_w - 1, round((bbox[2] - ox) * sx)))
        y2 = max(0, min(img_h - 1, round((bbox[3] - oy) * sy)))
        if x2 <= x1 or y2 <= y1:
            continue
        draw.rectangle([x1, y1, x2, y2], outline=(*color, 235), width=2)
        if show_labels:
            tag = str(eid)
            tw = max(14, len(tag) * 7 + 6)
            th = 14
            lx = min(img_w - tw - 1, max(0, x1))
            ly = max(0, y1 - th) if y1 >= th else min(img_h - th - 1, y1)
            draw.rectangle([lx, ly, lx + tw, ly + th], fill=(*color, 235))
            draw.text((lx + 3, ly + 1), tag, fill=(0, 0, 0, 255))

    return Image.alpha_composite(base, overlay).convert("RGB")


def ocr_detect_elements(
    image: Image.Image,
    screen_w: int,
    screen_h: int,
    origin_x: int = 0,
    origin_y: int = 0,
    start_id: int = 1,
    min_conf: int = 55,
) -> list[dict[str, Any]]:
    """Optional OCR text-region fallback using pytesseract when accessibility APIs miss visual text."""
    try:
        import pytesseract
    except ImportError:
        return []

    try:
        img_w, img_h = image.size
        sx = screen_w / float(max(1, img_w))
        sy = screen_h / float(max(1, img_h))
        data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
        out: list[dict[str, Any]] = []
        n = len(data.get("text", []))
        next_id = start_id
        for i in range(n):
            txt = (data["text"][i] or "").strip()
            if not txt:
                continue
            try:
                conf = int(float(data["conf"][i]))
            except Exception:
                conf = -1
            if conf < min_conf:
                continue
            x, y, w, h = int(data["left"][i]), int(data["top"][i]), int(data["width"][i]), int(data["height"][i])
            bbox = clamp_bbox(
                [origin_x + x * sx, origin_y + y * sy, origin_x + (x + w) * sx, origin_y + (y + h) * sy],
                origin_x, origin_y, screen_w, screen_h,
            )
            if not bbox:
                continue
            out.append(
                build_element(
                    element_id=next_id,
                    name=txt,
                    el_type="label",
                    application="ocr_fallback",
                    window="",
                    bbox=bbox,
                    origin_x=origin_x,
                    origin_y=origin_y,
                    screen_w=screen_w,
                    screen_h=screen_h,
                    enabled=True,
                    visible=True,
                    actionable=True,
                    source="ocr",
                )
            )
            next_id += 1
        return out
    except Exception:
        return []


def image_from_png_bytes(png_bytes: bytes) -> Image.Image:
    return Image.open(BytesIO(png_bytes)).convert("RGB")


def save_diagnostic_bundle(
    output_dir: str | Path,
    payload: dict[str, Any],
    original_img: Image.Image,
    annotated_img: Image.Image,
) -> dict[str, str]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    orig_path = out / "original.png"
    ann_path = out / "annotated.png"
    json_path = out / "elements.json"
    original_img.save(orig_path, format="PNG")
    annotated_img.save(ann_path, format="PNG")
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "original": str(orig_path),
        "annotated": str(ann_path),
        "json": str(json_path),
    }
