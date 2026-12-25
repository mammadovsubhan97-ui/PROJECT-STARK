"""Validate structured Blender instructions. Units are millimetres."""

import math
import re

ALLOWED_OPS = frozenset({
    "status",
    "create",
    "import_stl",
    "modify",
    "bevel",
    "subdivide",
    "boolean",
    "material",
    "save_blend",
    "export_stl",
})
ALLOWED_SHAPES = frozenset({"cube", "box", "plate", "cylinder"})
ALLOWED_BOOLEANS = frozenset({"union", "difference", "intersect"})
MIN_MM = 0.4
MAX_MM = 1000.0
MAX_ANGLE = 180.0
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,39}$")
_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,60}$")


class BlenderSchemaError(ValueError):
    """The Blender instruction is not safe."""


def _number(value, field, minimum, maximum):
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise BlenderSchemaError(f"{field} must be a number.") from exc
    if not math.isfinite(number):
        raise BlenderSchemaError(f"{field} must be a finite value.")
    if number < minimum or number > maximum:
        raise BlenderSchemaError(f"{field} must be between {minimum} and {maximum}.")
    return number


def _optional_mm(params, key, minimum=MIN_MM, maximum=MAX_MM):
    if params.get(key) in (None, ""):
        return None
    return _number(params.get(key), key, minimum, maximum)


def object_name(value, field="object"):
    text = " ".join(str(value or "").split())
    if not _NAME.match(text):
        raise BlenderSchemaError(f"{field} must be a short object name.")
    return text


def file_stem(value, suffix):
    text = str(value or "").strip()
    if text.lower().endswith(suffix):
        text = text[: -len(suffix)]
    if not _FILE.match(text):
        raise BlenderSchemaError("Use a short file name without a folder path.")
    return text + suffix


def validate_operation(op, params=None):
    op = str(op or "").strip()
    if op not in ALLOWED_OPS:
        raise BlenderSchemaError("That Blender operation is not allowed.")
    raw = dict(params or {})
    checked = {}
    if op == "status":
        return op, checked
    if op == "create":
        shape = str(raw.get("shape") or "cube").strip().lower()
        if shape not in ALLOWED_SHAPES:
            raise BlenderSchemaError("Shape must be cube, box, plate, or cylinder.")
        checked["shape"] = shape
        checked["name"] = object_name(raw.get("name") or shape, "name")
        if shape == "cylinder":
            checked["radius"] = _number(raw.get("radius"), "radius", MIN_MM, MAX_MM)
            checked["height"] = _number(raw.get("height") or raw.get("length"), "height", MIN_MM, MAX_MM)
        else:
            checked["length"] = _number(raw.get("length"), "length", MIN_MM, MAX_MM)
            checked["width"] = _number(raw.get("width") or raw.get("length"), "width", MIN_MM, MAX_MM)
            height = raw.get("height")
            if height in (None, ""):
                height = raw.get("thickness")
            if height in (None, "") and shape == "plate":
                height = 5
            if height in (None, ""):
                height = raw.get("length")
            checked["height"] = _number(height, "height", MIN_MM, MAX_MM)
        return op, checked
    if op == "import_stl":
        checked["path"] = str(raw.get("path") or "")
        if not checked["path"]:
            raise BlenderSchemaError("An STL path is required.")
        if raw.get("name"):
            checked["name"] = object_name(raw.get("name"), "name")
        return op, checked
    if op == "modify":
        checked["object"] = object_name(raw.get("object") or raw.get("name"))
        for key in ("length", "width", "height", "thickness", "radius"):
            value = _optional_mm(raw, key)
            if value is not None:
                checked[key] = value
        for key in ("x", "y", "z"):
            value = _optional_mm(raw, key, -MAX_MM, MAX_MM)
            if value is not None:
                checked[key] = value
        for key in ("rx", "ry", "rz", "angle"):
            if raw.get(key) not in (None, ""):
                checked[key] = _number(raw.get(key), key, -MAX_ANGLE, MAX_ANGLE)
        for key in ("sx", "sy", "sz", "scale"):
            if raw.get(key) not in (None, ""):
                checked[key] = _number(raw.get(key), key, 0.01, 100.0)
        if len(checked) == 1:
            raise BlenderSchemaError("No dimension, position, rotation, or scale change was given.")
        return op, checked
    if op == "bevel":
        checked["object"] = object_name(raw.get("object") or raw.get("name"))
        checked["width"] = _number(raw.get("width") or raw.get("bevel"), "bevel", MIN_MM, 50.0)
        return op, checked
    if op == "subdivide":
        checked["object"] = object_name(raw.get("object") or raw.get("name"))
        checked["levels"] = int(_number(raw.get("levels") or 1, "levels", 1, 3))
        return op, checked
    if op == "boolean":
        checked["object"] = object_name(raw.get("object") or raw.get("target"), "object")
        checked["other"] = object_name(raw.get("other") or raw.get("cutter"), "other")
        operation = str(raw.get("operation") or "difference").strip().lower()
        if operation not in ALLOWED_BOOLEANS:
            raise BlenderSchemaError("Boolean operation must be union, difference, or intersect.")
        checked["operation"] = operation
        return op, checked
    if op == "material":
        checked["object"] = object_name(raw.get("object") or raw.get("name"))
        colour = str(raw.get("colour") or raw.get("color") or "").strip().lower()
        if colour:
            checked["colour"] = colour
        for key in ("red", "green", "blue"):
            if raw.get(key) not in (None, ""):
                checked[key] = raw.get(key)
        if not colour and not all(key in checked for key in ("red", "green", "blue")):
            raise BlenderSchemaError("Give a colour name or red, green, and blue values.")
        return op, checked
    if op in {"save_blend", "export_stl"}:
        checked["path"] = str(raw.get("path") or "")
        if not checked["path"]:
            raise BlenderSchemaError("A file path is required.")
        if raw.get("object") or raw.get("name"):
            checked["object"] = object_name(raw.get("object") or raw.get("name"))
        checked["overwrite"] = bool(raw.get("overwrite"))
        return op, checked
    raise BlenderSchemaError("That Blender operation is not allowed.")
