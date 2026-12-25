"""Turn a spoken CAD request into a structured instruction. No code is generated."""

import json
import re

from cad_schema import CadSchemaError, _size, apply_dimension_changes, validate_instruction

_NUMBER = r"(\d+(?:\.\d+)?)"
_COUNT_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
}


class CadClarifyError(CadSchemaError):
    """The request needs a missing or ambiguous dimension."""


def angled_phone_stand_instruction():
    return validate_instruction({
        "name": "angled phone stand",
        "units": "mm",
        "features": [
            {
                "id": "base",
                "name": "base",
                "kind": "box",
                "length": 80,
                "width": 78,
                "height": 6,
                "z": 3,
                "fillet": 1.5,
            },
            {
                "id": "back",
                "name": "angled back",
                "kind": "box",
                "length": 80,
                "width": 8,
                "height": 92,
                "y": 28,
                "z": 43,
                "rx": -18,
                "fillet": 1.5,
            },
            {
                "id": "lip",
                "name": "front lip",
                "kind": "box",
                "length": 80,
                "width": 12,
                "height": 12,
                "y": -33,
                "z": 9,
                "fillet": 1.2,
            },
            {
                "id": "brace",
                "name": "support brace",
                "kind": "box",
                "length": 10,
                "width": 36,
                "height": 48,
                "y": 10,
                "z": 25,
                "rx": -18,
                "fillet": 1.0,
            },
            {
                "id": "slot",
                "name": "charging cable slot",
                "kind": "cutout",
                "length": 14,
                "width": 16,
                "height": 20,
                "y": -33,
                "z": 9,
            },
        ],
    })


_SHAPE_WORDS = (
    "plate", "box", "block", "panel", "rectangle", "rectangular", "bracket",
    "bar", "cylinder", "cube", "stand", "phone", "holder",
)
_PARAM_SIZES = (
    "length", "width", "height", "thickness", "radius", "hole_diameter",
    "diameter", "fillet", "chamfer", "angle", "rx", "ry", "rz",
)


def _normalize(prompt):
    text = str(prompt or "").lower().replace("×", "x")
    text = (
        text.replace("millimetres", "mm")
        .replace("millimetre", "mm")
        .replace("millimeters", "mm")
        .replace("millimeter", "mm")
    )
    text = re.sub(r"(\d+(?:\.\d+)?)\s*-\s*mm", r"\1 mm", text)
    previous = None
    while previous != text:
        previous = text
        text = re.sub(r"(\d+(?:\.\d+)?)\s+by\s+(\d+(?:\.\d+)?)", r"\1 x \2", text)
    return " ".join(text.split())


def empty_requirements(text=""):
    return {
        "text": text,
        "length": None,
        "width": None,
        "height": None,
        "radius": None,
        "hole_count": None,
        "hole_diameter": None,
        "corner_holes": False,
        "fillet": None,
        "chamfer": None,
        "angle": None,
        "cutout": False,
        "shape": None,
        "feature": None,
    }


def overlay_requirements(base, extra):
    merged = empty_requirements((extra or {}).get("text") or (base or {}).get("text") or "")
    for source in (base or {}, extra or {}):
        for key, value in source.items():
            if key == "text":
                if value:
                    merged["text"] = value
                continue
            if key == "corner_holes" or key == "cutout":
                merged[key] = bool(merged.get(key) or value)
                continue
            if value not in (None, "", False):
                merged[key] = value
    return merged


def _optional_mm(value, field):
    if value in (None, ""):
        return None
    return _size(value, field)


def requirements_from_params(params):
    req = empty_requirements()
    if not params:
        return req
    if not isinstance(params, dict):
        raise CadSchemaError("CAD parameters must be an object.")
    req["length"] = _optional_mm(params.get("length"), "length")
    req["width"] = _optional_mm(params.get("width"), "width")
    height = params.get("height")
    if height in (None, ""):
        height = params.get("thickness")
    req["height"] = _optional_mm(height, "height")
    req["radius"] = _optional_mm(params.get("radius"), "radius")
    diameter = params.get("hole_diameter")
    if diameter in (None, ""):
        diameter = params.get("diameter")
    req["hole_diameter"] = _optional_mm(diameter, "hole_diameter")
    if params.get("hole_count") not in (None, ""):
        try:
            count = int(params.get("hole_count"))
        except (TypeError, ValueError) as exc:
            raise CadSchemaError("hole_count must be a whole number.") from exc
        if count < 1 or count > 8:
            raise CadSchemaError("hole_count must be between 1 and 8.")
        req["hole_count"] = count
    req["fillet"] = _optional_mm(params.get("fillet"), "fillet")
    req["chamfer"] = _optional_mm(params.get("chamfer"), "chamfer")
    angle = params.get("angle")
    if angle in (None, ""):
        angle = params.get("rx")
    if angle not in (None, ""):
        req["angle"] = float(angle)
    if params.get("ry") not in (None, ""):
        req["ry"] = float(params.get("ry"))
    if params.get("rz") not in (None, ""):
        req["rz"] = float(params.get("rz"))
    if params.get("corner_holes") in (True, "true", "True", 1, "1"):
        req["corner_holes"] = True
    shape = " ".join(str(params.get("shape") or "").lower().split())
    if shape:
        req["shape"] = shape
        req["text"] = shape
    feature = " ".join(str(params.get("feature") or "").lower().split())
    if feature:
        req["feature"] = feature
    return req


def cad_params_from_args(args):
    raw = args or {}
    params = {}
    for key in ("shape", "feature", "corner_holes", "hole_count") + _PARAM_SIZES:
        if raw.get(key) not in (None, ""):
            params[key] = raw.get(key)
    return params


def is_measurement_followup(prompt, req):
    text = _normalize(prompt)
    if not text:
        return False
    if any(word in text for word in _SHAPE_WORDS):
        return False
    if any((req or {}).get(key) for key in ("length", "width", "height", "radius", "hole_diameter")):
        return True
    return bool(re.search(_NUMBER, text))


def apply_followup_measurement(prior, prompt):
    req = overlay_requirements(prior, requirements_from_prompt(prompt))
    text = _normalize(prompt)
    lone = re.fullmatch(rf"{_NUMBER}\s*(?:mm)?", text)
    if not lone:
        return req
    value = _size(lone.group(1), "measurement")
    if req.get("hole_count") and req.get("hole_diameter") is None:
        req["hole_diameter"] = value
    elif req.get("length") is None:
        req["length"] = value
    elif req.get("width") is None:
        req["width"] = value
    elif req.get("height") is None:
        req["height"] = value
    elif req.get("radius") is None and "cylinder" in (req.get("text") or ""):
        req["radius"] = value
    return req


def _first_number(patterns, text):
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return float(match.group(1))
    return None


def requirements_from_prompt(prompt: str):
    text = _normalize(prompt)
    req = empty_requirements(text)
    triple = re.search(
        rf"{_NUMBER}\s*x\s*{_NUMBER}\s*x\s*{_NUMBER}(?:\s*mm)?",
        text,
    )
    if triple:
        req["length"], req["width"], req["height"] = (float(triple.group(i)) for i in (1, 2, 3))
    req["length"] = req["length"] or _first_number((
        rf"{_NUMBER}\s*mm\s+(?:long|length)",
        rf"(?:length|long)(?:\s+of|\s+is)?\s*{_NUMBER}(?:\s*mm)?",
    ), text)
    req["width"] = req["width"] or _first_number((
        rf"{_NUMBER}\s*mm\s+(?:wide|width)",
        rf"(?:width|wide)(?:\s+of|\s+is)?\s*{_NUMBER}(?:\s*mm)?",
    ), text)
    req["height"] = req["height"] or _first_number((
        rf"{_NUMBER}\s*mm\s+(?:thick|thickness|tall|high|height)",
        rf"(?:thickness|thick|height|tall)(?:\s+of|\s+is)?\s*{_NUMBER}(?:\s*mm)?",
    ), text)
    cube = _first_number((
        rf"{_NUMBER}\s*mm\s+cube",
        rf"cube.*?{_NUMBER}\s*mm",
    ), text)
    if "cube" in text and cube:
        req["length"] = req["width"] = req["height"] = cube
    req["radius"] = _first_number((
        rf"radius(?:\s+of|\s+is)?\s*{_NUMBER}",
        rf"{_NUMBER}\s*mm\s+radius",
    ), text)
    diameter = _first_number((
        rf"diameter(?:\s+of|\s+is)?\s*{_NUMBER}",
        rf"{_NUMBER}\s*mm\s+diameter",
    ), text)
    if req["radius"] is None and diameter and "hole" not in text and "cylinder" in text:
        req["radius"] = diameter / 2
    count_match = (
        re.search(r"\b(one|two|three|four|five|six|seven|eight)\b(?:\s+\d+(?:\.\d+)?)?(?:\s*mm)?(?:\s+diameter)?\s+holes?\b", text)
        or re.search(rf"\b{_NUMBER}\s+(?:\d+(?:\.\d+)?\s*mm\s+)?(?:diameter\s+)?holes?\b", text)
        or re.search(r"\b(one|two|three|four|five|six|seven|eight)\b.*\bholes?\b", text)
    )
    if count_match:
        token = count_match.group(1)
        req["hole_count"] = _COUNT_WORDS.get(token, None)
        if req["hole_count"] is None:
            req["hole_count"] = max(1, min(8, int(float(token))))
    elif re.search(r"\b(?:a|one)\s+(?:\d+(?:\.\d+)?\s*mm\s+)?(?:diameter\s+)?holes?\b", text) or re.search(r"\bhole\b", text):
        req["hole_count"] = 1
    req["hole_diameter"] = _first_number((
        rf"{_NUMBER}\s*mm\s+diameter\s+holes?",
        rf"holes?\s+(?:of\s+|with\s+)?(?:a\s+)?{_NUMBER}\s*mm(?:\s+diameter)?",
        rf"{_NUMBER}\s*mm\s+holes?",
        rf"hole.*?{_NUMBER}\s*mm",
        rf"diameter(?:\s+of)?\s*{_NUMBER}",
    ), text)
    req["corner_holes"] = bool(re.search(r"\b(?:each\s+)?corners?\b", text))
    if "fillet" in text or "rounded" in text or "round edges" in text:
        req["fillet"] = _first_number((
            rf"(?:fillet|rounded edges|round edges)(?:\s+by|\s+of)?\s*{_NUMBER}",
        ), text) or 1.5
    req["cutout"] = "cutout" in text or "slot" in text
    return req


def _need(value, message):
    if value is None:
        raise CadClarifyError(message)
    return value


def _hole_positions(count, length, width, diameter, corner_holes):
    radius = diameter / 2
    inset = max(diameter, radius + 3.0, 6.0)
    if length <= 2 * (radius + 0.4) or width <= 2 * (radius + 0.4):
        raise CadSchemaError("The holes are too large for that plate.")
    if corner_holes or count == 4:
        if count != 4:
            raise CadClarifyError("Corner holes need four holes, one near each corner.")
        x = length / 2 - inset
        y = width / 2 - inset
        if x <= radius or y <= radius:
            inset = radius + 1.0
            x = length / 2 - inset
            y = width / 2 - inset
        return [(-x, -y), (x, -y), (-x, y), (x, y)]
    if count == 1:
        return [(0.0, 0.0)]
    if count == 2:
        span = min(length, width) / 4
        if length >= width:
            return [(-span, 0.0), (span, 0.0)]
        return [(0.0, -span), (0.0, span)]
    spacing = min(length, width) / (count + 1)
    start = -((count - 1) * spacing) / 2
    return [(start + index * spacing, 0.0) for index in range(count)]


def _add_holes(features, req, length, width, height, z=0.0):
    if not req["hole_count"]:
        return
    diameter = _need(
        req["hole_diameter"],
        "Please give the hole diameter in millimetres.",
    )
    positions = _hole_positions(req["hole_count"], length, width, diameter, req["corner_holes"])
    for index, (x, y) in enumerate(positions, start=1):
        features.append({
            "id": f"hole_{index}",
            "name": f"hole {index}",
            "kind": "hole",
            "radius": diameter / 2,
            "depth": height + 2,
            "x": x,
            "y": y,
            "z": z,
        })


def _compose_box(req, name):
    length = _need(req["length"], "Please give the length in millimetres.")
    width = _need(req["width"], "Please give the width in millimetres.")
    height = _need(req["height"], "Please give the thickness or height in millimetres.")
    body = {
        "id": "body",
        "name": name,
        "kind": "box",
        "length": length,
        "width": width,
        "height": height,
    }
    if req["fillet"]:
        body["fillet"] = req["fillet"]
    features = [body]
    _add_holes(features, req, length, width, height)
    if req["cutout"] and "slot" not in name:
        features.append({
            "id": "cutout",
            "name": "cutout",
            "kind": "cutout",
            "length": min(10.0, length / 3),
            "width": min(8.0, width / 3),
            "height": height + 2,
        })
    return validate_instruction({
        "name": name,
        "units": "mm",
        "features": features,
    })


def _compose_cylinder(req):
    radius = req["radius"]
    if radius is None and req["hole_diameter"] and "hole" not in req["text"]:
        radius = req["hole_diameter"] / 2
    radius = _need(radius, "Please give the cylinder radius in millimetres.")
    height = _need(req["height"], "Please give the cylinder height in millimetres.")
    feature = {
        "id": "body",
        "name": "cylinder",
        "kind": "cylinder",
        "radius": radius,
        "height": height,
    }
    if req["fillet"]:
        feature["fillet"] = min(req["fillet"], 1.0)
    features = [feature]
    if req["hole_count"]:
        diameter = _need(req["hole_diameter"], "Please give the hole diameter in millimetres.")
        if diameter >= radius * 2 - 0.8:
            raise CadSchemaError("The hole is too large for that cylinder.")
        features.append({
            "id": "hole_1",
            "name": "hole 1",
            "kind": "hole",
            "radius": diameter / 2,
            "depth": height + 2,
            "x": 0,
            "y": 0,
            "z": 0,
        })
    return validate_instruction({
        "name": "cylinder",
        "units": "mm",
        "features": features,
    })


def _compose_l_bracket(req):
    length = _need(req["length"], "Please give the bracket length in millimetres.")
    width = _need(req["width"], "Please give the bracket width in millimetres.")
    thickness = _need(req["height"], "Please give the bracket thickness in millimetres.")
    upright = max(thickness * 4, min(width, 40.0))
    features = [
        {
            "id": "base",
            "name": "base",
            "kind": "box",
            "length": length,
            "width": width,
            "height": thickness,
            "z": thickness / 2,
            "fillet": req["fillet"] or 1.0,
        },
        {
            "id": "upright",
            "name": "upright",
            "kind": "box",
            "length": length,
            "width": thickness,
            "height": upright,
            "y": (width / 2) - (thickness / 2),
            "z": thickness + (upright / 2),
            "fillet": req["fillet"] or 1.0,
        },
    ]
    _add_holes(features, req, length, width, thickness, z=thickness / 2)
    return validate_instruction({
        "name": "bracket",
        "units": "mm",
        "features": features,
    })


def instruction_matches_requirements(instruction, req):
    features = instruction.get("features") or []
    holes = [feature for feature in features if feature.get("kind") == "hole"]
    if req.get("hole_count") is not None and len(holes) != req["hole_count"]:
        return False
    if req.get("hole_diameter") is not None:
        if not holes:
            return False
        if any(abs(feature["radius"] * 2 - req["hole_diameter"]) > 0.05 for feature in holes):
            return False
    boxes = [feature for feature in features if feature.get("kind") == "box"]
    if boxes and req.get("length") and req.get("width") and req.get("height"):
        body = boxes[0]
        dims = {round(body["length"], 3), round(body["width"], 3), round(body["height"], 3)}
        wanted = {round(req["length"], 3), round(req["width"], 3), round(req["height"], 3)}
        if dims != wanted and not (
            abs(body["length"] - req["length"]) < 0.05
            and abs(body["width"] - req["width"]) < 0.05
            and abs(body["height"] - req["height"]) < 0.05
        ):
            return False
    cylinders = [feature for feature in features if feature.get("kind") == "cylinder"]
    if cylinders and req.get("radius") and abs(cylinders[0]["radius"] - req["radius"]) > 0.05:
        return False
    if cylinders and req.get("height") and abs(cylinders[0]["height"] - req["height"]) > 0.05:
        return False
    return True


def _axis_has(measured, value, tolerance=1.0):
    return any(abs(float(measured[axis]) - float(value)) <= tolerance for axis in ("x", "y", "z"))


def _rotated(instruction):
    return any(
        feature.get(axis)
        for feature in instruction.get("features") or []
        for axis in ("rx", "ry", "rz")
    )


def requirements_from_instruction(instruction):
    req = empty_requirements()
    features = instruction.get("features") or []
    body = next((feature for feature in features if feature.get("kind") in {"box", "cylinder", "phone_stand"}), None)
    if body and body.get("kind") == "box":
        req["length"] = body.get("length")
        req["width"] = body.get("width")
        req["height"] = body.get("height")
        req["fillet"] = body.get("fillet")
        req["chamfer"] = body.get("chamfer")
    elif body and body.get("kind") == "cylinder":
        req["radius"] = body.get("radius")
        req["height"] = body.get("height")
        req["fillet"] = body.get("fillet")
        req["chamfer"] = body.get("chamfer")
    holes = [feature for feature in features if feature.get("kind") == "hole"]
    if holes:
        req["hole_count"] = len(holes)
        diameters = {round(feature["radius"] * 2, 3) for feature in holes}
        if len(diameters) == 1:
            req["hole_diameter"] = holes[0]["radius"] * 2
    return req


def measured_matches_requirements(instruction, measured, req):
    if not instruction_matches_requirements(instruction, req):
        return False
    features = instruction.get("features") or []
    boxes = [feature for feature in features if feature.get("kind") == "box"]
    cylinders = [feature for feature in features if feature.get("kind") == "cylinder"]
    simple_box = len(boxes) == 1 and not _rotated(instruction) and not any(
        feature.get("kind") == "phone_stand" for feature in features
    )
    if simple_box:
        for key in ("length", "width", "height"):
            if req.get(key) and not _axis_has(measured, req[key], 1.0):
                return False
    if len(cylinders) == 1 and not _rotated(instruction):
        if req.get("radius") and abs(measured["x"] - req["radius"] * 2) > 1.5 and abs(measured["y"] - req["radius"] * 2) > 1.5:
            return False
        if req.get("height") and abs(measured["z"] - req["height"]) > 1.0:
            return False
    if req.get("length") and req.get("width") and req.get("height") and not any(
        feature.get("kind") == "phone_stand" for feature in features
    ):
        sizes = sorted([measured["x"], measured["y"], measured["z"]])
        wanted = sorted([req["length"], req["width"], req["height"]])
        if any(abs(got - need) > 1.0 for got, need in zip(sizes, wanted)):
            # L-brackets and stands are taller than the plate thickness.
            if measured["z"] + 0.2 < min(req["height"], req["length"], req["width"]):
                return False
            if abs(measured["x"] - req["length"]) > 1.5 and abs(measured["y"] - req["length"]) > 1.5:
                return False
    return True


def compose_from_requirements(prompt: str, req=None):
    text = _normalize(prompt)
    req = overlay_requirements(requirements_from_prompt(text), req or {})
    if req.get("shape"):
        text = f"{req['shape']} {text}".strip()
        req["text"] = text
    if "phone stand" in text or ("stand" in text and "charg" in text) or ("angled" in text and "stand" in text) or ("holder" in text and "phone" in text):
        instruction = angled_phone_stand_instruction()
        if req["width"]:
            return changes_from_prompt(f"make the width {req['width']}", instruction)
        return instruction
    if "cube" in text:
        size = req["length"] or req["width"] or req["height"]
        size = _need(size, "Please give the cube size in millimetres.")
        req["length"] = req["width"] = req["height"] = size
        return _compose_box(req, "cube")
    if "cylinder" in text:
        return _compose_cylinder(req)
    l_bracket = bool(re.search(r"\b(?:l[\s-]?bracket|angle bracket|upright)\b", text))
    if l_bracket:
        return _compose_l_bracket(req)
    if any(word in text for word in ("plate", "box", "block", "panel", "rectangle", "rectangular", "bracket", "bar")) or (
        req["length"] and req["width"] and req["height"]
    ):
        name = "plate" if "plate" in text or "panel" in text or "rectangular" in text else (
            "bracket" if "bracket" in text else "box"
        )
        return _compose_box(req, name)
    raise CadSchemaError("That shape is not in the trusted CAD set.")


def instruction_from_prompt(prompt: str):
    raw = str(prompt or "").strip()
    if raw.startswith("{"):
        return parse_instruction_text(raw)
    text = _normalize(raw)
    if not text:
        raise CadSchemaError("No CAD request was given.")
    return compose_from_requirements(text)


def parse_instruction_text(raw):
    if isinstance(raw, dict):
        return validate_instruction(raw)
    text = str(raw or "").strip()
    if not text:
        raise CadSchemaError("The CAD instruction is empty.")
    try:
        loaded = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CadSchemaError("The CAD instruction is not valid JSON.") from exc
    return validate_instruction(loaded)


def merged_requirements(prompt="", params=None, prior=None):
    req = empty_requirements()
    if prompt and not str(prompt).strip().startswith("{"):
        req = overlay_requirements(req, requirements_from_prompt(prompt))
    req = overlay_requirements(req, requirements_from_params(params))
    if prior and is_measurement_followup(prompt, req):
        req = apply_followup_measurement(overlay_requirements(prior, req), prompt)
        if prior.get("text") and not any(word in (req.get("text") or "") for word in _SHAPE_WORDS):
            req["text"] = f"{prior.get('text')} {req.get('text') or ''}".strip()
            if prior.get("shape") and not req.get("shape"):
                req["shape"] = prior.get("shape")
    return req


def resolve_instruction(prompt="", instruction=None, params=None, prior=None):
    req = None
    if (prompt and not str(prompt).strip().startswith("{")) or params or prior:
        req = merged_requirements(prompt, params, prior)
    parsed = None
    if instruction:
        try:
            parsed = parse_instruction_text(instruction)
        except CadSchemaError:
            parsed = None
    if parsed and (req is None or instruction_matches_requirements(parsed, req)):
        return parsed
    if prompt or params or prior:
        text = (req or {}).get("text") or prompt or (params or {}).get("shape") or ""
        if str(prompt or "").strip().startswith("{"):
            return instruction_from_prompt(prompt)
        return compose_from_requirements(text, req)
    if parsed:
        return parsed
    raise CadSchemaError("No CAD request was given.")


def _feature_by_words(instruction, text):
    aliases = (
        ("slot", ("slot", "cable", "charging")),
        ("back", ("back", "angle", "angled")),
        ("brace", ("brace", "support")),
        ("lip", ("lip",)),
        ("base", ("base", "thickness")),
        ("round", ("fillet", "round", "rounded")),
    )
    for feature_id, words in aliases:
        if any(word in text for word in words):
            for feature in instruction["features"]:
                if feature["id"] == feature_id or feature_id in feature["name"]:
                    return feature
    return instruction["features"][0]


def modification_from_prompt(prompt: str):
    text = _normalize(prompt)
    req = empty_requirements(text)
    req["hole_diameter"] = _first_number((
        rf"(?:hole\s+)?diameter(?:\s+to|\s+of|\s+is)?\s*{_NUMBER}",
        rf"{_NUMBER}\s*mm\s+diameter\s+holes?",
        rf"holes?\s+(?:diameter\s+)?(?:to|of)\s*{_NUMBER}",
        rf"{_NUMBER}\s*mm\s+holes?",
    ), text)
    count_match = (
        re.search(r"\b(one|two|three|four|five|six|seven|eight)\b(?:\s+\d+(?:\.\d+)?)?(?:\s*mm)?(?:\s+diameter)?\s+holes?\b", text)
        or re.search(rf"\b{_NUMBER}\s+holes?\b", text)
        or re.search(rf"hole\s+count(?:\s+to|\s+of)?\s*{_NUMBER}", text)
    )
    if count_match and ("hole" in text):
        token = count_match.group(1)
        req["hole_count"] = _COUNT_WORDS.get(token, None)
        if req["hole_count"] is None:
            req["hole_count"] = max(1, min(8, int(float(token))))
    req["length"] = _first_number((
        rf"length(?:\s+to|\s+of|\s+is)?\s*{_NUMBER}",
        rf"{_NUMBER}\s*mm\s+(?:long|length)",
    ), text)
    req["width"] = _first_number((
        rf"(?<!slot )width(?:\s+to|\s+of|\s+is)?\s*{_NUMBER}",
        rf"{_NUMBER}\s*mm\s+(?:wide|width)",
    ), text)
    req["height"] = _first_number((
        rf"(?:height|thickness|thick)(?:\s+to|\s+of|\s+is)?\s*{_NUMBER}",
        rf"{_NUMBER}\s*mm\s+(?:thick|thickness|tall|high|height)",
    ), text)
    req["radius"] = _first_number((
        rf"radius(?:\s+to|\s+of|\s+is)?\s*{_NUMBER}",
        rf"{_NUMBER}\s*mm\s+radius",
    ), text)
    req["fillet"] = _first_number((
        rf"(?:fillet|rounded edges|round edges)(?:\s+to|\s+of|\s+by)?\s*{_NUMBER}",
    ), text)
    req["chamfer"] = _first_number((
        rf"chamfer(?:\s+to|\s+of|\s+by)?\s*{_NUMBER}",
    ), text)
    req["angle"] = _first_number((
        rf"(?:angle|angled|tilt)(?:\s+to|\s+of|\s+is)?\s*{_NUMBER}",
    ), text)
    named = re.search(r"\b(hole\s*\d+|slot|back|brace|lip|base|body|cylinder)\b", text)
    if named:
        req["feature"] = named.group(1).replace(" ", "_") if named.group(1).startswith("hole") else named.group(1)
        if named.group(1).startswith("hole"):
            req["feature"] = named.group(1).replace(" ", "_")
    return req


def _body_feature(instruction):
    for feature in instruction["features"]:
        if feature["kind"] in {"box", "cylinder", "phone_stand"}:
            return feature
    return instruction["features"][0]


def _target_feature(instruction, req, text):
    wanted = (req.get("feature") or "").replace(" ", "_")
    if wanted:
        for feature in instruction["features"]:
            if feature["id"] == wanted or feature["name"].replace(" ", "_") == wanted:
                return feature
    if "hole" in text:
        holes = [feature for feature in instruction["features"] if feature["kind"] == "hole"]
        if holes:
            return holes[0]
    return _feature_by_words(instruction, text)


def _hole_fits(instruction, hole):
    body = _body_feature(instruction)
    radius = hole["radius"]
    if body["kind"] == "cylinder":
        return radius < body["radius"] - 0.4
    if body["kind"] == "box":
        return (
            abs(hole.get("x", 0)) + radius < body["length"] / 2 - 0.2
            and abs(hole.get("y", 0)) + radius < body["width"] / 2 - 0.2
        )
    return True


def apply_model_modification(instruction, prompt="", params=None):
    current = validate_instruction(instruction)
    text = _normalize(prompt)
    req = overlay_requirements(modification_from_prompt(prompt), requirements_from_params(params))
    updated = {
        "name": current["name"],
        "units": "mm",
        "features": [dict(feature) for feature in current["features"]],
    }
    body = _body_feature(updated)
    target = _target_feature(updated, req, text)
    changed = False

    if req.get("hole_diameter") is not None:
        holes = [feature for feature in updated["features"] if feature["kind"] == "hole"]
        if req.get("feature") and str(req["feature"]).startswith("hole"):
            holes = [feature for feature in holes if feature["id"] == req["feature"] or feature["name"].replace(" ", "_") == req["feature"]]
        if not holes:
            raise CadSchemaError("There is no hole on the current model.")
        for hole in holes:
            hole["radius"] = req["hole_diameter"] / 2
            if not _hole_fits(updated, hole):
                raise CadSchemaError("The updated hole is too large for the current model.")
        changed = True

    if req.get("hole_count") is not None:
        holes = [feature for feature in updated["features"] if feature["kind"] == "hole"]
        others = [feature for feature in updated["features"] if feature["kind"] != "hole"]
        count = req["hole_count"]
        if count < len(holes):
            holes = holes[:count]
        elif count > len(holes):
            if body["kind"] != "box":
                raise CadSchemaError("Hole count can be changed on a plate or box.")
            diameter = (req.get("hole_diameter") or (holes[0]["radius"] * 2 if holes else None))
            diameter = _need(diameter, "Please give the hole diameter in millimetres.")
            positions = _hole_positions(count, body["length"], body["width"], diameter, count == 4)
            existing = {(round(hole.get("x", 0), 3), round(hole.get("y", 0), 3)) for hole in holes}
            next_id = len(holes) + 1
            for x, y in positions:
                if len(holes) >= count:
                    break
                key = (round(x, 3), round(y, 3))
                if key in existing:
                    continue
                holes.append({
                    "id": f"hole_{next_id}",
                    "name": f"hole {next_id}",
                    "kind": "hole",
                    "radius": diameter / 2,
                    "depth": body.get("height", 5) + 2,
                    "x": x,
                    "y": y,
                    "z": body.get("z", 0),
                })
                existing.add(key)
                next_id += 1
            if len(holes) < count:
                raise CadSchemaError("The extra holes could not be placed without moving the existing holes.")
        updated["features"] = others + holes
        body = _body_feature(updated)
        changed = True

    size_map = (
        ("length", "length"),
        ("width", "width"),
        ("height", "height"),
        ("radius", "radius"),
        ("fillet", "fillet"),
        ("chamfer", "chamfer"),
    )
    host = body if not req.get("feature") or "hole" in text and req.get("hole_diameter") is not None and not any(
        req.get(key) is not None for key in ("length", "width", "height", "radius", "fillet", "chamfer", "angle")
    ) else target
    if any(req.get(key) is not None for key in ("length", "width", "height", "radius", "fillet", "chamfer")):
        host = body if body["kind"] in {"box", "cylinder"} and not (req.get("feature") and not str(req.get("feature")).startswith("hole")) else target
        if req.get("feature") in {"slot", "back", "brace", "lip", "base"}:
            host = target
        for key, field in size_map:
            if req.get(key) is None:
                continue
            if field == "radius" and host["kind"] == "hole":
                host["radius"] = req[key]
            elif field in host or field in {"fillet", "chamfer"} and host["kind"] in {"box", "cylinder", "phone_stand"}:
                host[field] = req[key]
            elif field == "height" and host["kind"] == "box":
                host["height"] = req[key]
            elif field == "radius" and host["kind"] == "cylinder":
                host["radius"] = req[key]
            else:
                continue
            changed = True
        if req.get("height") is not None:
            for hole in updated["features"]:
                if hole["kind"] == "hole":
                    hole["depth"] = (body.get("height") or hole["depth"]) + 2

    if req.get("angle") is not None:
        angle_host = target if "rx" in target or target["kind"] in {"box", "cylinder"} else body
        if "back" in text:
            angle_host = next((feature for feature in updated["features"] if feature["id"] == "back"), angle_host)
        angle_host["rx"] = req["angle"]
        changed = True
    if req.get("ry") is not None:
        target["ry"] = req["ry"]
        changed = True
    if req.get("rz") is not None:
        target["rz"] = req["rz"]
        changed = True

    if not changed:
        return changes_from_prompt(prompt, current)
    checked = validate_instruction(updated)
    for hole in checked["features"]:
        if hole["kind"] == "hole" and not _hole_fits(checked, hole):
            raise CadSchemaError("The updated hole is too large for the current model.")
    return checked


def changes_from_prompt(prompt: str, instruction: dict):
    text = _normalize(prompt)
    feature = _feature_by_words(instruction, text)
    changes = {"feature": feature["id"]}
    mapping = (
        ("length", r"slot(?:\s+width)?(?:\s+to|\s+of)?\s*" + _NUMBER),
        ("slot_width", r"slot(?:\s+width)?(?:\s+to|\s+of)?\s*" + _NUMBER),
        ("rx", r"(?:angle|angled|tilt)(?:\s+to|\s+of)?\s*" + _NUMBER),
        ("height", r"(?:back(?:\s+height)?|taller|height)(?:\s+to|\s+of)?\s*" + _NUMBER),
        ("fillet", r"(?:fillet|round(?:ed)?)(?:\s+to|\s+of)?\s*" + _NUMBER),
        ("radius", r"radius(?:\s+to|\s+of)?\s*" + _NUMBER),
        ("width", r"(?<!slot )width(?:\s+to|\s+of)?\s*" + _NUMBER),
        ("depth", r"depth(?:\s+to|\s+of)?\s*" + _NUMBER),
        ("length", r"length(?:\s+to|\s+of)?\s*" + _NUMBER),
        ("base_thickness", r"(?:base(?:\s+thickness)?|thickness)(?:\s+to|\s+of)?\s*" + _NUMBER),
    )
    slot_request = "slot" in text
    for field, pattern in mapping:
        if slot_request and field in {"width", "depth"}:
            continue
        match = re.search(pattern, text)
        if not match:
            continue
        value = float(match.group(1))
        if field in feature:
            changes[field] = value
        elif field == "length" and feature.get("kind") == "cutout":
            changes["length"] = value
        elif field == "width" and feature.get("kind") == "box":
            changes["length"] = value
        elif field == "height" and feature.get("kind") == "box" and feature.get("id") == "body":
            changes["height"] = value
    if "thicker" in text:
        if "height" in feature and feature.get("id") in {"base", "body"}:
            changes["height"] = feature["height"] + 2
        elif "base_thickness" in feature:
            changes["base_thickness"] = feature["base_thickness"] + 2
    if "thinner" in text:
        if "height" in feature and feature.get("id") in {"base", "body"}:
            changes["height"] = max(0.4, feature["height"] - 2)
        elif "base_thickness" in feature:
            changes["base_thickness"] = max(0.4, feature["base_thickness"] - 2)
    if "wider slot" in text:
        if feature.get("kind") == "cutout":
            changes["length"] = feature["length"] + 2
        elif "slot_width" in feature:
            changes["slot_width"] = feature["slot_width"] + 2
    if "taller" in text and "height" in feature and "height" not in changes and not re.search(_NUMBER, text):
        changes["height"] = feature["height"] + 10
    if "steeper" in text and "rx" in feature:
        changes["rx"] = feature["rx"] - 5
    if len(changes) == 1:
        raise CadSchemaError("No dimension change was recognised.")
    return apply_dimension_changes(instruction, changes)
