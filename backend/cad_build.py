"""Trusted build123d builders. This module never executes model-written Python."""

from cad_schema import CUTTER_KINDS, PRIMITIVE_KINDS, CadSchemaError, validate_instruction


def _build123d():
    import build123d
    return build123d


def _place(part, feature):
    b = _build123d()
    posed = part
    rx = float(feature.get("rx") or 0)
    ry = float(feature.get("ry") or 0)
    rz = float(feature.get("rz") or 0)
    if rx or ry or rz:
        posed = b.Rot(rx, ry, rz) * posed
    x = float(feature.get("x") or 0)
    y = float(feature.get("y") or 0)
    z = float(feature.get("z") or 0)
    if x or y or z:
        posed = b.Pos(x, y, z) * posed
    return posed


def _round_solid(part, feature, notes):
    b = _build123d()
    radius = feature.get("fillet")
    chamfer = feature.get("chamfer")
    if radius:
        try:
            part = b.fillet(part.edges(), float(radius))
        except Exception as exc:
            raise CadSchemaError(
                f"{feature['name']} could not take a {radius} mm fillet on every edge."
            ) from exc
    if chamfer:
        try:
            part = b.chamfer(part.edges(), float(chamfer))
        except Exception as exc:
            raise CadSchemaError(
                f"{feature['name']} could not take a {chamfer} mm chamfer on every edge."
            ) from exc
    return part


def build_box(feature):
    b = _build123d()
    return b.Box(feature["length"], feature["width"], feature["height"])


def build_cylinder(feature):
    b = _build123d()
    return b.Cylinder(radius=feature["radius"], height=feature["height"])


def build_hole_cutter(feature):
    b = _build123d()
    cutter = b.Cylinder(radius=feature["radius"], height=feature["depth"] + 0.2)
    return _place(cutter, feature)


def build_cutout(feature):
    return _place(build_box(feature), feature)


def build_phone_stand(feature):
    b = _build123d()
    width = feature["width"]
    depth = feature["depth"]
    base_t = feature["base_thickness"]
    back_h = feature["back_height"]
    back_t = feature["back_thickness"]
    lip_h = feature["lip_height"]
    lip_d = feature["lip_depth"]
    slot_w = feature["slot_width"]
    slot_d = feature["slot_depth"]

    base = b.Box(width, depth, base_t)
    back = b.Pos(0, (depth / 2) - (back_t / 2), (base_t / 2) + (back_h / 2)) * b.Box(width, back_t, back_h)
    lip = b.Pos(0, -(depth / 2) + (lip_d / 2), (base_t / 2) + (lip_h / 2)) * b.Box(width, lip_d, lip_h)
    slot = b.Pos(0, -(depth / 2) + (lip_d / 2), (base_t / 2) + (lip_h / 2)) * b.Box(
        slot_w, slot_d, lip_h + base_t + 1
    )
    return base + back + lip - slot


def _anchor(feature, part):
    box = part.bounding_box()
    center = part.center()
    size = box.size
    return {
        "id": feature["id"],
        "name": feature["name"],
        "kind": feature["kind"],
        "center": {
            "x": round(float(center.X), 3),
            "y": round(float(center.Y), 3),
            "z": round(float(center.Z), 3),
        },
        "size": {
            "x": round(float(size.X), 3),
            "y": round(float(size.Y), 3),
            "z": round(float(size.Z), 3),
        },
    }


def _apply_result_op(result, feature, notes):
    b = _build123d()
    kind = feature["kind"]
    try:
        if kind == "fillet":
            return b.fillet(result.edges(), feature["radius"])
        if kind == "chamfer":
            return b.chamfer(result.edges(), feature["length"])
        if kind == "rotate":
            return b.Rot(feature.get("rx", 0), feature.get("ry", 0), feature.get("rz", 0)) * result
        if kind == "move":
            return b.Pos(feature.get("x", 0), feature.get("y", 0), feature.get("z", 0)) * result
    except Exception as exc:
        if kind in {"fillet", "chamfer", "move", "rotate"}:
            raise CadSchemaError(f"{feature['name']} could not be applied to the combined solid.") from exc
        notes.append(f"{feature['name']} could not be applied to the combined solid.")
    return result


def build_instruction(instruction):
    checked = validate_instruction(instruction)
    notes = []
    parts = {}
    anchors = []
    result = None

    for feature in checked["features"]:
        kind = feature["kind"]
        if kind in PRIMITIVE_KINDS:
            if kind == "box":
                solid = build_box(feature)
            elif kind == "cylinder":
                solid = build_cylinder(feature)
            else:
                solid = build_phone_stand(feature)
            solid = _round_solid(solid, feature, notes)
            solid = _place(solid, feature)
            parts[feature["id"]] = solid
            anchors.append(_anchor(feature, solid))
            result = solid if result is None else result + solid
        elif kind in CUTTER_KINDS:
            if result is None:
                raise CadSchemaError("A hole or cutout needs a solid body.")
            cutter = build_hole_cutter(feature) if kind == "hole" else build_cutout(feature)
            parts[feature["id"]] = cutter
            anchors.append(_anchor(feature, cutter))
            result = result - cutter
        elif kind in {"move", "rotate"}:
            target = feature.get("target") or "result"
            if target in parts:
                parts[target] = _apply_result_op(parts[target], feature, notes)
                result = None
                for solid_id, solid in parts.items():
                    host = next(item for item in checked["features"] if item["id"] == solid_id)
                    if host["kind"] in CUTTER_KINDS:
                        continue
                    result = solid if result is None else result + solid
                for host in checked["features"]:
                    if host["kind"] in CUTTER_KINDS and result is not None:
                        cutter = parts.get(host["id"])
                        if cutter is not None:
                            result = result - cutter
            elif result is not None:
                result = _apply_result_op(result, feature, notes)
        elif kind in {"union", "subtract"}:
            tool = parts.get(feature.get("tool"))
            if result is None or tool is None:
                raise CadSchemaError(f"{feature['name']} is missing a solid to combine.")
            result = result + tool if kind == "union" else result - tool
        elif kind in {"fillet", "chamfer"}:
            if result is None:
                raise CadSchemaError("A fillet or chamfer needs a solid body.")
            result = _apply_result_op(result, feature, notes)
        else:
            raise CadSchemaError("That feature cannot be built.")

    if result is None:
        raise CadSchemaError("The CAD instruction needs a solid body.")
    result, anchors = _sit_on_bed(result, anchors)
    checked = dict(checked)
    checked["anchors"] = anchors
    checked["build_notes"] = notes
    return checked, result


def _sit_on_bed(part, anchors):
    b = _build123d()
    box = part.bounding_box()
    dx = -float((box.min.X + box.max.X) / 2)
    dy = -float((box.min.Y + box.max.Y) / 2)
    dz = -float(box.min.Z)
    if abs(dx) < 1e-9 and abs(dy) < 1e-9 and abs(dz) < 1e-9:
        return part, anchors
    posed = b.Pos(dx, dy, dz) * part
    moved = []
    for anchor in anchors:
        center = dict(anchor["center"])
        center["x"] = round(float(center["x"]) + dx, 3)
        center["y"] = round(float(center["y"]) + dy, 3)
        center["z"] = round(float(center["z"]) + dz, 3)
        moved.append({**anchor, "center": center})
    return posed, moved


def measure_part(part):
    box = part.bounding_box()
    size = box.size
    return {
        "x": round(float(size.X), 3),
        "y": round(float(size.Y), 3),
        "z": round(float(size.Z), 3),
        "volume": round(float(part.volume), 3),
        "valid": bool(part.is_valid),
        "min_z": round(float(box.min.Z), 3),
    }


def export_stl_bytes(part, path):
    b = _build123d()
    b.export_stl(part, str(path))
    return path.read_bytes()
