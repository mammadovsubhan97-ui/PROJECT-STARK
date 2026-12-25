"""Geometry analysis from the built solid.

Measured values come from the solid or from explicit samples.
Preliminary values are geometric estimates, not slicer or printer results.
Unavailable items are named and left empty.
"""

OVERHANG_NORMAL_Z = -0.5
BRIDGE_NORMAL_Z = -0.9
THIN_SAMPLE_MM = 1.2
MIN_FEATURE_MM = 0.8


def _item(name, klass, value=None, unit=None, note="", indicator="green"):
    payload = {
        "name": name,
        "class": klass,
        "indicator": indicator,
        "note": note,
    }
    if value is not None:
        payload["value"] = value
    if unit:
        payload["unit"] = unit
    return payload


def _region(face, code, level, message):
    box = face.bounding_box()
    center = face.center()
    size = box.size
    return {
        "code": code,
        "level": level,
        "message": message,
        "center": {
            "x": round(float(center.X), 3),
            "y": round(float(center.Y), 3),
            "z": round(float(center.Z), 3),
        },
        "size": {
            "x": round(max(float(size.X), 1.0), 3),
            "y": round(max(float(size.Y), 1.0), 3),
            "z": round(max(float(size.Z), 1.0), 3),
        },
    }


def _sample_thickness(part):
    import build123d as b

    samples = []
    thin_faces = []
    for face in part.faces():
        center = face.center()
        normal = face.normal_at()
        origin = (
            center.X - normal.X * 0.05,
            center.Y - normal.Y * 0.05,
            center.Z - normal.Z * 0.05,
        )
        direction = (-normal.X, -normal.Y, -normal.Z)
        try:
            hits = part.faces_intersected_by_axis(b.Axis(origin, direction))
        except Exception:
            continue
        distances = []
        for hit in hits:
            point = hit.center()
            dx = point.X - origin[0]
            dy = point.Y - origin[1]
            dz = point.Z - origin[2]
            distance = (dx * dx + dy * dy + dz * dz) ** 0.5
            if distance > 0.2:
                distances.append(distance)
        if not distances:
            continue
        thickness = min(distances)
        samples.append(thickness)
        if thickness < THIN_SAMPLE_MM:
            thin_faces.append((face, thickness))
    if not samples:
        return None, []
    return {
        "samples": len(samples),
        "smallest_sample_mm": round(min(samples), 3),
        "largest_sample_mm": round(max(samples), 3),
    }, thin_faces


def validate_geometry(instruction, part, measured):
    warnings = []
    highlights = []
    measured_items = []
    preliminary_items = []
    unavailable_items = [
        _item("printer_fit", "unavailable", note="Printer fit is not analysed in this phase.", indicator="amber"),
        _item("slicer_time", "unavailable", note="Slicer time is not analysed in this phase.", indicator="amber"),
        _item("strength", "unavailable", note="Strength is not analysed in this phase.", indicator="amber"),
        _item(
            "guaranteed_minimum_wall_thickness",
            "unavailable",
            note="A guaranteed minimum wall thickness is not available. Only sampled thickness is reported.",
            indicator="amber",
        ),
    ]

    if not measured.get("valid"):
        warnings.append({
            "level": "error",
            "code": "invalid-solid",
            "class": "measured",
            "message": "The built solid is not valid.",
        })
    if measured.get("volume", 0) <= 0:
        warnings.append({
            "level": "error",
            "code": "empty-volume",
            "class": "measured",
            "message": "The built solid has no volume.",
        })
    for axis in ("x", "y", "z"):
        if measured.get(axis, 0) <= 0:
            warnings.append({
                "level": "error",
                "code": "empty-bounds",
                "class": "measured",
                "message": f"The {axis} size is not a real millimetre length.",
            })

    measured_items.append(_item("solid_valid", "measured", bool(measured.get("valid")), indicator="green" if measured.get("valid") else "red"))
    measured_items.append(_item("volume", "measured", measured.get("volume"), "mm3"))
    measured_items.append(_item("bounds", "measured", {
        "x": measured.get("x"),
        "y": measured.get("y"),
        "z": measured.get("z"),
    }, "mm"))

    min_edge = None
    try:
        lengths = [float(edge.length) for edge in part.edges() if float(edge.length) > 0]
        if lengths:
            min_edge = round(min(lengths), 3)
    except Exception:
        min_edge = None
    if min_edge is None:
        unavailable_items.append(_item("minimum_edge_length", "unavailable", note="Edge lengths could not be measured.", indicator="amber"))
    else:
        edge_indicator = "amber" if min_edge < 1.2 else "green"
        measured_items.append(_item(
            "minimum_edge_length",
            "measured",
            min_edge,
            "mm",
            note="This is the shortest measured edge, not a full feature-size study. Fillet seams can create short edges.",
            indicator=edge_indicator,
        ))
        if min_edge < MIN_FEATURE_MM:
            warnings.append({
                "level": "warning",
                "code": "short-edge",
                "class": "measured",
                "message": f"The shortest measured edge is {min_edge} mm. Fillet seams can create short edges.",
            })

    hole_sizes = []
    for feature in instruction["features"]:
        if feature["kind"] == "hole":
            hole_sizes.append(feature["radius"] * 2)
        if feature["kind"] == "cutout":
            hole_sizes.append(min(feature["length"], feature["width"], feature["height"]))
        if feature["kind"] == "phone_stand" and feature["slot_width"] < 8:
            warnings.append({
                "level": "warning",
                "code": "slot-narrow",
                "class": "measured",
                "message": "The charging cable slot is narrower than 8 mm.",
            })
        if feature["kind"] == "cutout" and "slot" in feature["name"] and feature["length"] < 8:
            warnings.append({
                "level": "warning",
                "code": "slot-narrow",
                "class": "measured",
                "message": "The charging cable slot is narrower than 8 mm.",
            })
    if hole_sizes:
        smallest_opening = round(min(hole_sizes), 3)
        measured_items.append(_item("smallest_opening", "measured", smallest_opening, "mm"))

    thickness, thin_faces = _sample_thickness(part)
    if thickness is None:
        unavailable_items.append(_item(
            "sampled_wall_thickness",
            "unavailable",
            note="Wall thickness samples could not be taken from this solid.",
            indicator="amber",
        ))
    else:
        sample_indicator = "amber" if thickness["smallest_sample_mm"] < THIN_SAMPLE_MM else "green"
        measured_items.append(_item(
            "sampled_wall_thickness",
            "measured",
            thickness,
            "mm",
            note="This is the smallest successful inward sample. It is not a guaranteed minimum thickness.",
            indicator=sample_indicator,
        ))
        if thickness["smallest_sample_mm"] < THIN_SAMPLE_MM:
            warnings.append({
                "level": "warning",
                "code": "thin-sample",
                "class": "measured",
                "message": (
                    f"The smallest sampled wall thickness is {thickness['smallest_sample_mm']} mm. "
                    "This is not a guaranteed minimum thickness."
                ),
            })
            for face, value in thin_faces[:8]:
                highlights.append(_region(
                    face,
                    "thin-sample",
                    "amber",
                    f"Sampled thickness {round(value, 3)} mm",
                ))

    min_z = measured.get("min_z", 0)
    overhangs = []
    bridges = []
    try:
        for face in part.faces():
            normal_z = float(face.normal_at().Z)
            center_z = float(face.center().Z)
            if normal_z <= BRIDGE_NORMAL_Z and center_z > min_z + 1.0:
                bridges.append(face)
            elif normal_z < OVERHANG_NORMAL_Z and center_z > min_z + 1.0:
                overhangs.append(face)
    except Exception:
        overhangs = None
        bridges = None

    if overhangs is None:
        unavailable_items.append(_item("overhang_faces", "unavailable", note="Overhang faces could not be read.", indicator="amber"))
    else:
        preliminary_items.append(_item(
            "overhang_faces",
            "preliminary",
            len(overhangs),
            note="Preliminary Z-up overhang count from face normals. This is not a slicer result.",
            indicator="amber" if overhangs else "green",
        ))
        if overhangs:
            warnings.append({
                "level": "warning",
                "code": "overhang",
                "class": "preliminary",
                "message": f"{len(overhangs)} faces look like overhangs in a Z-up orientation. This is a preliminary estimate.",
            })
            for face in overhangs[:8]:
                highlights.append(_region(face, "overhang", "amber", "Preliminary overhang face"))

    if bridges is None:
        unavailable_items.append(_item("bridge_faces", "unavailable", note="Bridge faces could not be read.", indicator="amber"))
    else:
        preliminary_items.append(_item(
            "bridge_faces",
            "preliminary",
            len(bridges),
            note="Preliminary downward spans above the base. Support and slicer bridging are not analysed.",
            indicator="amber" if bridges else "green",
        ))
        if bridges:
            warnings.append({
                "level": "warning",
                "code": "bridge",
                "class": "preliminary",
                "message": f"{len(bridges)} faces look like bridges above the base. This is a preliminary estimate.",
            })
            for face in bridges[:6]:
                highlights.append(_region(face, "bridge", "amber", "Preliminary bridge face"))

    for note in instruction.get("build_notes") or []:
        warnings.append({
            "level": "error",
            "code": "build-note",
            "class": "measured",
            "message": note,
        })

    status = "ok"
    if any(item["level"] == "error" for item in warnings):
        status = "error"
    elif warnings:
        status = "warning"

    indicator = "green"
    if status == "error" or any(item.get("indicator") == "red" for item in measured_items):
        indicator = "red"
    elif status == "warning" or preliminary_items and any(item.get("indicator") == "amber" for item in preliminary_items + measured_items):
        indicator = "amber"

    return {
        "status": status,
        "indicator": indicator,
        "warnings": warnings,
        "checks": {
            "solid_valid": bool(measured.get("valid")),
            "volume_mm3": measured.get("volume"),
            "bounds_mm": {
                "x": measured.get("x"),
                "y": measured.get("y"),
                "z": measured.get("z"),
            },
        },
        "analysis": {
            "measured": measured_items,
            "preliminary": preliminary_items,
            "unavailable": unavailable_items,
        },
        "highlights": highlights,
        "printability": {
            "class": "preliminary",
            "indicator": indicator,
            "note": "Printability is a preliminary geometric estimate. No slicer or printer was used.",
            "unavailable": ["printer_fit", "slicer_time", "strength", "guaranteed_minimum_wall_thickness"],
        },
    }
