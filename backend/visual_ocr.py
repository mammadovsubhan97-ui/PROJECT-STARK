"""Local text targets for one authorized window screenshot.

Vision reads the image file. It does not capture the screen, and the words it
reads are never typed or treated as instructions.
"""

import json
import os
import subprocess
import tempfile

from visual_target import box_ok

_DROP = {"the", "a", "an", "bar", "button", "link", "menu", "youtube", "video", "page", "tab", "on", "in"}
_MAX_ATTEMPTS = 3


def plain(text: str) -> str:
    return " ".join(str(text or "").lower().replace("'", "").split())


def queries_for(label: str) -> list:
    """The owner's words, from the full phrase down to the distinctive word."""
    full = plain(label)
    found = []

    def add(value):
        value = plain(value)
        if len(value) >= 2 and value not in found:
            found.append(value)

    add(full)
    add(full.replace("youtube ", ""))
    words = [word for word in full.split() if word not in _DROP]
    if len(words) >= 2:
        add(" ".join(words))
    if words:
        add(words[-1])
    return found


def _url_like(text: str) -> bool:
    value = plain(text)
    return value.startswith("http") or "www." in value or "://" in value


def text_box(observations, label: str):
    """The smallest visible text that says the requested control."""
    queries = queries_for(label)
    if not queries:
        return None
    ranked = []
    for item in observations or []:
        if not isinstance(item, dict) or _url_like(item.get("text")):
            continue
        text = plain(item.get("text"))
        if not text:
            continue
        for index, query in enumerate(queries):
            exact = text == query
            contained = f" {query} " in f" {text} "
            if not exact and not contained:
                continue
            try:
                box = {key: int(item[key]) for key in ("x", "y", "w", "h")}
            except (KeyError, TypeError, ValueError):
                continue
            if not box_ok(box):
                continue
            extra = max(0, len(text) - len(query))
            score = (200 if exact else 40) - index - extra
            ranked.append((score, int(box["x"]), int(box["w"]) * int(box["h"]), box))
            break
    if not ranked:
        return None
    ranked.sort(key=lambda row: (-row[0], row[1], row[2]))
    return ranked[0][3]


def editor_box(observations):
    """The Thonny document above the shell, confirmed by a line-number gutter."""
    numbers = []
    shell_top = None
    for item in observations or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        try:
            x, y, width, height = (int(item[key]) for key in ("x", "y", "w", "h"))
        except (KeyError, TypeError, ValueError):
            continue
        if text.isdigit() and x < 180 and height < 80:
            numbers.append((x, y, width, height))
        if _shell_label(item):
            shell_top = y if shell_top is None else min(shell_top, y)
    numbers = [row for row in numbers if shell_top is not None and row[1] < shell_top - 30]
    if len(numbers) < 1 or shell_top is None:
        return None
    top = min(row[1] for row in numbers)
    left = min(400, max(row[0] + row[2] for row in numbers))
    if shell_top is not None and shell_top > top + 40:
        bottom = min(shell_top - 8, 520)
    else:
        bottom = min(top + 320, 520)
    if bottom <= top + 20:
        return None
    box = {"x": left, "y": top, "w": min(960, 1000 - left), "h": bottom - top}
    center = (box["y"] + box["h"] / 2) / 1000
    if center >= 0.55 or not box_ok(box):
        return None
    return box


def local_target(observations, name: str, label: str, action: str):
    """A box the safety check can accept, or nothing."""
    app = plain(name)
    asked = plain(label)
    if "thonny" in app and (action == "type" or asked in {"editor", "code", "program"}):
        box = editor_box(observations)
        if box:
            return {"box": box, "region": "editor", "cues": "line_numbers"}
    box = text_box(observations, label)
    if not box:
        return None
    region = "search" if "search" in asked else "control"
    return {"box": box, "region": region, "cues": "document"}


def map_strip(item, origin_x, origin_y, crop_w, crop_h, full_w, full_h):
    """Move a box from a magnified crop back onto the full image."""
    def axis(value, origin, crop, full):
        return int(round(((int(value) / 1000) * crop + origin) / full * 1000))

    return {
        "text": str(item.get("text") or ""),
        "x": axis(item.get("x") or 0, origin_x, crop_w, full_w),
        "y": axis(item.get("y") or 0, origin_y, crop_h, full_h),
        "w": max(1, axis(item.get("w") or 0, 0, crop_w, full_w)),
        "h": max(1, axis(item.get("h") or 0, 0, crop_h, full_h)),
    }


def _read_observations(binary, path):
    completed = subprocess.run([binary, path], check=True, capture_output=True, timeout=20)
    parsed = json.loads(completed.stdout.decode("utf-8") or "[]")
    return parsed if isinstance(parsed, list) else []


def _gutter_digit(item):
    text = str(item.get("text") or "").strip()
    try:
        return text.isdigit() and int(item.get("x") or 999) < 180 and int(item.get("h") or 99) < 80
    except (TypeError, ValueError):
        return False


def _shell_label(item):
    text = str(item.get("text") or "")
    lowered = plain(text)
    if ">>>" in text:
        return True
    if lowered == "shell" or lowered.startswith("shell "):
        try:
            return int(item.get("w") or 999) < 160 and int(item.get("h") or 99) < 80
        except (TypeError, ValueError):
            return False
    return False


def _needs_gutter(rows):
    shell = False
    for item in rows or []:
        if not isinstance(item, dict):
            continue
        if _shell_label(item):
            shell = True
        if _gutter_digit(item):
            return False
    return shell


def _gutter_digits(binary, path):
    """Read a faint line-number gutter that the full-window pass missed."""
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return []
    image = Image.open(path)
    width, height = image.size
    if width < 80 or height < 80:
        return []
    crop_w = min(96, max(48, width // 20))
    top = int(height * 0.05)
    bottom = int(height * 0.60)
    if bottom - top < 40:
        return []
    strip = image.crop((0, top, crop_w, bottom))
    resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
    strip = ImageOps.autocontrast(strip.resize((strip.width * 4, strip.height * 4), resample))
    handle = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
    handle.close()
    try:
        strip.save(handle.name, quality=95)
        rows = _read_observations(binary, handle.name)
    finally:
        os.unlink(handle.name)
    mapped = []
    for item in rows:
        if not isinstance(item, dict) or not str(item.get("text") or "").strip().isdigit():
            continue
        placed = map_strip(item, 0, top, crop_w, bottom - top, width, height)
        if _gutter_digit(placed):
            mapped.append(placed)
    return mapped


def read_window(jpeg: bytes) -> list:
    """Read text from one JPEG. An unavailable reader returns no observations."""
    if not isinstance(jpeg, (bytes, bytearray)) or not bytes(jpeg).startswith(b"\xff\xd8"):
        return []
    source = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "electron", "read_text.swift")
    binary = os.path.join(tempfile.gettempdir(), "jarvis-beta-read-text")
    try:
        if not os.path.exists(binary) or os.path.getmtime(source) > os.path.getmtime(binary):
            subprocess.run(["swiftc", "-O", "-o", binary, source], check=True, timeout=60)
        handle = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
        handle.write(jpeg)
        handle.close()
        try:
            parsed = _read_observations(binary, handle.name)
            if _needs_gutter(parsed):
                parsed.extend(_gutter_digits(binary, handle.name))
        finally:
            os.unlink(handle.name)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def attempts_left(count: int) -> bool:
    return int(count or 0) < _MAX_ATTEMPTS
