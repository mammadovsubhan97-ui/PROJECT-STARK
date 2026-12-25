"""Checks for a visual pointer target.

The model may describe a box inside one fresh window image. This module decides
whether that box is allowed. It does not capture the screen or post a click.
Screenshot text is never accepted as an instruction or as text to type.
"""

import hashlib
import hmac
import json
import re

_SHELL = {"prompt", "shell", "repl"}
_EDITOR = {"line_numbers", "file_tab"}
_TEXT = _EDITOR | {"document", "text_area", "field", "search"}
_DIALOGS = {"open", "save", "print", "export", "alert", "warning"}


def _plain(text: str) -> str:
    return " ".join(str(text or "").lower().replace("'", "").replace(",", " ").split())


def cue_set(cues) -> set:
    if isinstance(cues, (list, tuple)):
        cues = " ".join(str(item) for item in cues)
    return set(_plain(cues).replace("_", "_").split())


def _number(value):
    if isinstance(value, bool) or value is None:
        raise ValueError("missing")
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        raise ValueError("missing")
    return float(text)


def jpeg_size(data: bytes):
    if not isinstance(data, (bytes, bytearray)) or not bytes(data).startswith(b"\xff\xd8"):
        return None
    blob = bytes(data)
    index = 2
    while index + 9 < len(blob):
        if blob[index] != 0xFF:
            return None
        marker = blob[index + 1]
        if marker in (0xC0, 0xC1, 0xC2):
            height = int.from_bytes(blob[index + 5:index + 7], "big")
            width = int.from_bytes(blob[index + 7:index + 9], "big")
            return width, height
        if marker in (0xD8, 0xD9):
            index += 2
            continue
        length = int.from_bytes(blob[index + 2:index + 4], "big")
        if length < 2:
            return None
        index += 2 + length
    return None


def _from_corners(top, left, bottom, right):
    return {"x": left, "y": top, "w": right - left, "h": bottom - top}


def parse_box(args) -> tuple:
    """Read a model box. Returns integer x, y, w, h and the rule, or an error."""
    args = args or {}
    corners = ("ymin", "xmin", "ymax", "xmax")
    if all(key in args for key in corners):
        try:
            box = _from_corners(*(_number(args[key]) for key in corners))
        except (TypeError, ValueError):
            return None, "corners"
        return _scale_fraction(box), "corners"
    listed = args.get("box_2d", args.get("box"))
    if isinstance(listed, str):
        listed = [part for part in listed.replace("[", " ").replace("]", " ").replace(",", " ").split() if part]
    if isinstance(listed, (list, tuple)) and len(listed) == 4:
        try:
            top, left, bottom, right = (_number(item) for item in listed)
        except (TypeError, ValueError):
            return None, "box-list"
        return _scale_fraction(_from_corners(top, left, bottom, right)), "box-list"
    fields = {
        "x": args.get("x", args.get("left")),
        "y": args.get("y", args.get("top")),
        "w": args.get("w", args.get("width")),
        "h": args.get("h", args.get("height")),
    }
    if any(value is None or value == "" for value in fields.values()):
        return None, "missing"
    try:
        box = {key: _number(value) for key, value in fields.items()}
    except (TypeError, ValueError):
        return None, "not-numeric"
    return _scale_fraction(box), "xywh"


def _scale_fraction(box: dict):
    values = [float(box[key]) for key in ("x", "y", "w", "h")]
    scale = 1000 if max(abs(value) for value in values) <= 1 and any(value % 1 for value in values) else 1
    return {key: int(round(float(box[key]) * scale)) for key in ("x", "y", "w", "h")}


def fit_box(box: dict, image_w: int = 0, image_h: int = 0):
    """Keep a 0–1000 box. A box in image pixels is scaled into that range."""
    if box_ok(box):
        return box, "normalized"
    try:
        width = int(image_w)
        height = int(image_h)
        x, y, box_w, box_h = (int(box[key]) for key in ("x", "y", "w", "h"))
    except (TypeError, ValueError, KeyError):
        return None, "outside"
    if width < 1 or height < 1 or box_w < 1 or box_h < 1 or x < 0 or y < 0:
        return None, "outside"
    if x + box_w > width or y + box_h > height:
        return None, "outside"
    scaled = {
        "x": int(round(x / width * 1000)),
        "y": int(round(y / height * 1000)),
        "w": max(1, int(round(box_w / width * 1000))),
        "h": max(1, int(round(box_h / height * 1000))),
    }
    if not box_ok(scaled):
        return None, "outside"
    return scaled, "pixels"


def box_ok(box: dict) -> bool:
    if not isinstance(box, dict):
        return False
    values = []
    for key in ("x", "y", "w", "h"):
        value = box.get(key)
        if isinstance(value, bool) or not isinstance(value, int):
            return False
        values.append(value)
    x, y, width, height = values
    if width < 1 or height < 1 or x < 0 or y < 0:
        return False
    return x + width <= 1000 and y + height <= 1000


def map_target(box: dict, bounds: dict) -> dict:
    across = (int(box["x"]) + int(box["w"]) / 2) / 1000
    down = (int(box["y"]) + int(box["h"]) / 2) / 1000
    return {
        "x": float(bounds["x"]) + across * float(bounds["w"]),
        "y": float(bounds["y"]) + down * float(bounds["h"]),
    }


def aspect_ok(image: dict, bounds: dict) -> bool:
    try:
        image_ratio = float(image["w"]) / float(image["h"])
        bounds_ratio = float(bounds["w"]) / float(bounds["h"])
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return False
    if image_ratio <= 0 or bounds_ratio <= 0:
        return False
    return abs(image_ratio - bounds_ratio) / bounds_ratio <= 0.04


def stable_title(title: str) -> str:
    return re.sub(r"\s*@\s*\d+\s*:\s*\d+\s*$", "", _plain(title)).strip()


def same_window(before: dict, after: dict) -> bool:
    if not isinstance(before, dict) or not isinstance(after, dict):
        return False
    return str(before.get("window") or "") == str(after.get("window") or "") and stable_title(before.get("title") or "") == stable_title(after.get("title") or "")


def bounds_fresh(before: dict, after: dict) -> bool:
    if not same_window(before, after):
        return False
    try:
        return all(abs(float(before[key]) - float(after[key])) <= 8 for key in ("x", "y", "w", "h"))
    except (KeyError, TypeError, ValueError):
        return False


def point_inside(point: dict, bounds: dict) -> bool:
    try:
        return (
            float(bounds["x"]) <= float(point["x"]) <= float(bounds["x"]) + float(bounds["w"])
            and float(bounds["y"]) <= float(point["y"]) <= float(bounds["y"]) + float(bounds["h"])
        )
    except (KeyError, TypeError, ValueError):
        return False


def allow_visual(name: str, action: str, region: str, cues, box: dict, label: str = "") -> bool:
    if not box_ok(box):
        return False
    where = _plain(region)
    marks = cue_set(cues)
    asked = _plain(label)
    if not where or where == "unknown" or where == "shell" or "ambiguous" in marks:
        return False
    if marks & _SHELL:
        return False
    if "address" in marks and "address" not in asked:
        return False
    editor_cue = bool(marks & _EDITOR)
    text_cue = bool(marks & _TEXT)
    if action == "type" and "thonny" in _plain(name):
        center = (int(box["y"]) + int(box["h"]) / 2) / 1000
        return where == "editor" and editor_cue and center < 0.55
    if action == "type":
        return where in {"editor", "field", "search"} and text_cue
    if action == "click":
        return where in {"control", "editor", "field", "search"}
    return False


def file_open_panel(title: str, role: str = "") -> bool:
    """TextEdit and similar apps show a normal Open panel before a document exists."""
    named = _plain(title)
    if named != "open":
        return False
    return role in {"", "AXWindow", "AXSheet", "AXDialog", "AXSystemDialog"}


def open_panel_click_allowed(title: str) -> bool:
    return _plain(title) in {"new document", "cancel"}


def unexpected_dialog(title: str, role: str, label: str = "") -> bool:
    named = _plain(title)
    dialog = role in {"AXSheet", "AXDialog", "AXSystemDialog"}
    titled = named in _DIALOGS
    if not dialog and not titled:
        return False
    return named != _plain(label)


def visual_payload(kind: str, name: str, request: int, epoch: int, capture: str = "", label: str = "", text: str = "", x: int = 0, y: int = 0, w: int = 0, h: int = 0, preview: bool = False, region: str = "", cues: str = "", source: str = "") -> dict:
    return {
        "capture": capture or "",
        "cues": cues or "",
        "epoch": int(epoch),
        "h": int(h),
        "kind": kind,
        "label": label or "",
        "name": name or "",
        "preview": "true" if preview else "false",
        "region": region or "",
        "request": int(request),
        "source": source if source in {"dictated", "generated"} else "",
        "text": text or "",
        "w": int(w),
        "x": int(x),
        "y": int(y),
    }


def sign_visual(payload: dict, token: str) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hmac.new(token.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()
