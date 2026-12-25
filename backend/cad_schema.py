"""Validate structured CAD instructions. Units are millimetres."""

ALLOWED_KINDS = frozenset({
    "box",
    "cylinder",
    "hole",
    "cutout",
    "phone_stand",
    "move",
    "rotate",
    "union",
    "subtract",
    "fillet",
    "chamfer",
})
PRIMITIVE_KINDS = frozenset({"box", "cylinder", "phone_stand"})
CUTTER_KINDS = frozenset({"hole", "cutout"})
ALLOWED_UNITS = "mm"
MIN_MM = 0.4
MAX_MM = 250.0
MAX_ANGLE = 180.0
MAX_FEATURES = 40


class CadSchemaError(ValueError):
    """The instruction is not a safe CAD document."""


def _number(value, field):
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise CadSchemaError(f"{field} must be a number.") from exc
    if number != number or number in (float("inf"), float("-inf")):
        raise CadSchemaError(f"{field} must be a finite value.")
    return number


def _size(value, field):
    number = _number(value, field)
    if number < MIN_MM or number > MAX_MM:
        raise CadSchemaError(f"{field} must be between {MIN_MM} and {MAX_MM} mm.")
    return number


def _optional_size(value, field):
    if value in (None, ""):
        return None
    return _size(value, field)


def _angle(value, field):
    number = _number(value, field)
    if number < -MAX_ANGLE or number > MAX_ANGLE:
        raise CadSchemaError(f"{field} must be between {-MAX_ANGLE} and {MAX_ANGLE} degrees.")
    return number


def _name(value, field="name"):
    text = " ".join(str(value or "").split())
    if not text or len(text) > 40:
        raise CadSchemaError(f"{field} must be a short feature name.")
    return text


def _pose(raw, feature):
    feature["x"] = _number(raw.get("x", 0), "x")
    feature["y"] = _number(raw.get("y", 0), "y")
    feature["z"] = _number(raw.get("z", 0), "z")
    feature["rx"] = _angle(raw.get("rx", 0), "rx")
    feature["ry"] = _angle(raw.get("ry", 0), "ry")
    feature["rz"] = _angle(raw.get("rz", 0), "rz")
    fillet = _optional_size(raw.get("fillet"), "fillet")
    chamfer = _optional_size(raw.get("chamfer"), "chamfer")
    if fillet is not None:
        feature["fillet"] = fillet
    if chamfer is not None:
        feature["chamfer"] = chamfer
    return feature


def validate_feature(raw, index):
    if not isinstance(raw, dict):
        raise CadSchemaError(f"Feature {index} must be an object.")
    kind = str(raw.get("kind") or "").strip().lower()
    if kind not in ALLOWED_KINDS:
        raise CadSchemaError(f"Feature {index} uses an unsupported kind.")
    feature = {
        "id": _name(raw.get("id") or raw.get("name") or f"{kind}_{index}", "id"),
        "name": _name(raw.get("name") or raw.get("id") or kind.replace("_", " ")),
        "kind": kind,
    }
    if kind == "box":
        feature["length"] = _size(raw.get("length"), "length")
        feature["width"] = _size(raw.get("width"), "width")
        feature["height"] = _size(raw.get("height"), "height")
        return _pose(raw, feature)
    if kind == "cylinder":
        feature["radius"] = _size(raw.get("radius"), "radius")
        feature["height"] = _size(raw.get("height"), "height")
        return _pose(raw, feature)
    if kind == "hole":
        feature["radius"] = _size(raw.get("radius"), "radius")
        feature["depth"] = _size(raw.get("depth"), "depth")
        feature["x"] = _number(raw.get("x", 0), "x")
        feature["y"] = _number(raw.get("y", 0), "y")
        feature["z"] = _number(raw.get("z", 0), "z")
        return feature
    if kind == "cutout":
        feature["length"] = _size(raw.get("length"), "length")
        feature["width"] = _size(raw.get("width"), "width")
        feature["height"] = _size(raw.get("height"), "height")
        return _pose(raw, feature)
    if kind == "phone_stand":
        feature["width"] = _size(raw.get("width", 80), "width")
        feature["depth"] = _size(raw.get("depth", 70), "depth")
        feature["base_thickness"] = _size(raw.get("base_thickness", 8), "base_thickness")
        feature["back_height"] = _size(raw.get("back_height", 90), "back_height")
        feature["back_thickness"] = _size(raw.get("back_thickness", 8), "back_thickness")
        feature["lip_height"] = _size(raw.get("lip_height", 10), "lip_height")
        feature["lip_depth"] = _size(raw.get("lip_depth", 12), "lip_depth")
        feature["slot_width"] = _size(raw.get("slot_width", 14), "slot_width")
        feature["slot_depth"] = _size(raw.get("slot_depth", 16), "slot_depth")
        if feature["slot_width"] >= feature["width"] - 8:
            raise CadSchemaError("The cable slot must be narrower than the stand.")
        if feature["lip_depth"] >= feature["depth"] / 2:
            raise CadSchemaError("The front lip must leave room on the base.")
        return feature
    if kind in {"move", "rotate"}:
        feature["target"] = _name(raw.get("target") or "result", "target")
        if kind == "move":
            feature["x"] = _number(raw.get("x", 0), "x")
            feature["y"] = _number(raw.get("y", 0), "y")
            feature["z"] = _number(raw.get("z", 0), "z")
        else:
            feature["rx"] = _angle(raw.get("rx", 0), "rx")
            feature["ry"] = _angle(raw.get("ry", 0), "ry")
            feature["rz"] = _angle(raw.get("rz", 0), "rz")
        return feature
    if kind in {"union", "subtract"}:
        feature["target"] = _name(raw.get("target") or "result", "target")
        feature["tool"] = _name(raw.get("tool") or raw.get("with"), "tool")
        return feature
    if kind == "fillet":
        feature["radius"] = _size(raw.get("radius"), "radius")
        feature["target"] = _name(raw.get("target") or "result", "target")
        return feature
    if kind == "chamfer":
        feature["length"] = _size(raw.get("length"), "length")
        feature["target"] = _name(raw.get("target") or "result", "target")
        return feature
    raise CadSchemaError(f"Feature {index} uses an unsupported kind.")


def validate_instruction(raw):
    if not isinstance(raw, dict):
        raise CadSchemaError("The CAD instruction must be an object.")
    units = str(raw.get("units") or ALLOWED_UNITS).strip().lower()
    if units != ALLOWED_UNITS:
        raise CadSchemaError("CAD units must be millimetres.")
    features = raw.get("features")
    if not isinstance(features, list) or not features:
        raise CadSchemaError("The CAD instruction needs at least one feature.")
    if len(features) > MAX_FEATURES:
        raise CadSchemaError("The CAD instruction has too many features.")
    checked = [validate_feature(item, index + 1) for index, item in enumerate(features)]
    ids = [item["id"] for item in checked]
    if len(ids) != len(set(ids)):
        raise CadSchemaError("Each feature id must be unique.")
    if not any(item["kind"] in PRIMITIVE_KINDS for item in checked):
        raise CadSchemaError("The CAD instruction needs a solid body.")
    title = _name(raw.get("name") or checked[0]["name"], "name")
    return {
        "name": title,
        "units": ALLOWED_UNITS,
        "features": checked,
    }


def apply_dimension_changes(instruction, changes):
    """Return a new instruction with named millimetre fields replaced."""
    current = validate_instruction(instruction)
    if not isinstance(changes, dict) or not changes:
        raise CadSchemaError("No dimension change was given.")
    updated = {
        "name": current["name"],
        "units": ALLOWED_UNITS,
        "features": [dict(feature) for feature in current["features"]],
    }
    feature_id = str(changes.get("feature") or changes.get("id") or "").strip()
    target = None
    if feature_id:
        for feature in updated["features"]:
            if feature["id"] == feature_id or feature["name"].lower() == feature_id.lower():
                target = feature
                break
        if target is None:
            raise CadSchemaError("That feature is not on the current model.")
    reserved = {"feature", "id", "name", "kind"}
    changed = False
    for key, value in changes.items():
        if key in reserved:
            continue
        host = target
        if host is None:
            host = next((feature for feature in updated["features"] if key in feature), None)
        if host is None or key not in host or key in {"id", "name", "kind"}:
            raise CadSchemaError(f"{key} is not a dimension on the current model.")
        host[key] = value
        changed = True
    if not changed:
        raise CadSchemaError("No dimension change was given.")
    return validate_instruction(updated)
