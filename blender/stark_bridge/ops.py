"""Trusted Blender operations. No caller-supplied Python is executed."""

import math
import os

import bpy
from mathutils import Vector

ALLOWED_SHAPES = frozenset({"cube", "box", "plate", "cylinder"})
ALLOWED_BOOLEANS = frozenset({"union", "difference", "intersect"})
MIN_MM = 0.4
MAX_MM = 1000.0
MAX_ANGLE = 180.0
NAMED_COLOURS = {
    "red": (0.8, 0.05, 0.05, 1.0),
    "green": (0.05, 0.55, 0.12, 1.0),
    "blue": (0.08, 0.22, 0.8, 1.0),
    "cyan": (0.1, 0.75, 0.85, 1.0),
    "yellow": (0.9, 0.8, 0.1, 1.0),
    "orange": (0.9, 0.4, 0.05, 1.0),
    "white": (0.92, 0.92, 0.92, 1.0),
    "black": (0.02, 0.02, 0.02, 1.0),
    "grey": (0.45, 0.45, 0.45, 1.0),
    "gray": (0.45, 0.45, 0.45, 1.0),
    "gold": (0.83, 0.68, 0.21, 1.0),
}


class BlenderOpError(ValueError):
    """The requested Blender operation is not safe or complete."""


def mm_per_bu():
    scale = float(bpy.context.scene.unit_settings.scale_length or 1.0)
    return 1000.0 * scale


def bu_from_mm(value):
    return float(value) / mm_per_bu()


def mm_from_bu(value):
    return float(value) * mm_per_bu()


def _need_number(value, field, minimum, maximum):
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise BlenderOpError(f"{field} must be a number.") from exc
    if number != number or number in (float("inf"), float("-inf")):
        raise BlenderOpError(f"{field} must be a finite value.")
    if number < minimum or number > maximum:
        raise BlenderOpError(f"{field} must be between {minimum} and {maximum}.")
    return number


def _need_name(value, field="name"):
    text = " ".join(str(value or "").split())
    if not text or len(text) > 40:
        raise BlenderOpError(f"{field} must be a short object name.")
    return text


def _object(name):
    wanted = _need_name(name, "object")
    obj = bpy.data.objects.get(wanted)
    if obj is None:
        matches = [item for item in bpy.data.objects if item.name.lower() == wanted.lower()]
        if len(matches) == 1:
            obj = matches[0]
    if obj is None or obj.type != "MESH":
        raise BlenderOpError(f"There is no mesh object named {wanted}.")
    return obj


def _mesh_bounds_mm(obj):
    corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    xs = [mm_from_bu(point.x) for point in corners]
    ys = [mm_from_bu(point.y) for point in corners]
    zs = [mm_from_bu(point.z) for point in corners]
    local = [Vector(corner) for corner in obj.bound_box]
    return {
        "x": round(max(xs) - min(xs), 3),
        "y": round(max(ys) - min(ys), 3),
        "z": round(max(zs) - min(zs), 3),
        "local_x": round(mm_from_bu(max(p.x for p in local) - min(p.x for p in local)) * obj.scale.x, 3),
        "local_y": round(mm_from_bu(max(p.y for p in local) - min(p.y for p in local)) * obj.scale.y, 3),
        "local_z": round(mm_from_bu(max(p.z for p in local) - min(p.z for p in local)) * obj.scale.z, 3),
    }


def _channel_list(values):
    return [round(float(channel), 3) for channel in list(values)[:3]]


def material_readback(obj):
    material = obj.data.materials[0] if obj.data.materials else None
    base = None
    viewport = None
    if material is not None:
        viewport = _channel_list(material.diffuse_color)
        if material.use_nodes and material.node_tree:
            principled = material.node_tree.nodes.get("Principled BSDF")
            if principled:
                base = _channel_list(principled.inputs["Base Color"].default_value)
    return {
        "material": material.name if material else "",
        "base_color": base,
        "viewport_color": viewport,
        "object_color": _channel_list(obj.color),
    }


def _show_material_viewport():
    screen = getattr(bpy.context, "screen", None)
    if screen is None:
        return "unavailable"
    shown = "solid"
    for area in screen.areas:
        if area.type != "VIEW_3D":
            continue
        for space in area.spaces:
            if space.type != "VIEW_3D":
                continue
            space.shading.type = "MATERIAL"
            space.shading.color_type = "MATERIAL"
            shown = "material"
    return shown


def scene_status():
    objects = []
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        item = {
            "name": obj.name,
            "dimensions_mm": _mesh_bounds_mm(obj),
            "location_mm": {
                "x": round(mm_from_bu(obj.location.x), 3),
                "y": round(mm_from_bu(obj.location.y), 3),
                "z": round(mm_from_bu(obj.location.z), 3),
            },
        }
        item.update(material_readback(obj))
        objects.append(item)
    return {
        "scene": bpy.context.scene.name,
        "filepath": bpy.data.filepath or "",
        "dirty": bool(bpy.data.is_dirty),
        "units": "mm",
        "mm_per_bu": mm_per_bu(),
        "objects": objects,
    }


def _activate(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def _apply_scale(obj):
    _activate(obj)
    with bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj]):
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)


def create_object(params):
    shape = str(params.get("shape") or "cube").strip().lower()
    if shape not in ALLOWED_SHAPES:
        raise BlenderOpError("Shape must be cube, box, plate, or cylinder.")
    name = _need_name(params.get("name") or shape)
    if shape == "cylinder":
        radius = _need_number(params.get("radius"), "radius", MIN_MM, MAX_MM)
        height = _need_number(params.get("height") or params.get("length"), "height", MIN_MM, MAX_MM)
        bpy.ops.mesh.primitive_cylinder_add(
            radius=bu_from_mm(radius),
            depth=bu_from_mm(height),
            location=(0.0, 0.0, bu_from_mm(height) / 2.0),
        )
        _apply_scale(bpy.context.view_layer.objects.active)
    else:
        length = _need_number(params.get("length"), "length", MIN_MM, MAX_MM)
        width = _need_number(params.get("width") or params.get("length"), "width", MIN_MM, MAX_MM)
        height = _need_number(
            params.get("height") or params.get("thickness") or (5.0 if shape == "plate" else params.get("length")),
            "height",
            MIN_MM,
            MAX_MM,
        )
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, bu_from_mm(height) / 2.0))
        obj = bpy.context.view_layer.objects.active
        obj.dimensions = (bu_from_mm(length), bu_from_mm(width), bu_from_mm(height))
        bpy.context.view_layer.update()
        _apply_scale(obj)
    obj = bpy.context.view_layer.objects.active
    obj.name = name
    obj["stark_mesh"] = True
    obj["stark_source"] = "blender"
    return {
        "name": obj.name,
        "shape": shape,
        "dimensions_mm": _mesh_bounds_mm(obj),
        "scene": scene_status(),
    }


def import_stl(params):
    path = str(params.get("path") or "")
    if not path or not os.path.isfile(path) or os.path.islink(path):
        raise BlenderOpError("The STL file is not available.")
    name = _need_name(params.get("name") or os.path.splitext(os.path.basename(path))[0])
    before = set(bpy.data.objects)
    scale = 1.0 / mm_per_bu()
    bpy.ops.wm.stl_import(filepath=path, global_scale=scale)
    created = [obj for obj in bpy.data.objects if obj not in before and obj.type == "MESH"]
    if not created:
        raise BlenderOpError("The STL file did not create a mesh object.")
    obj = created[0]
    obj.name = name
    obj["stark_mesh"] = True
    obj["stark_source"] = "lab_stl"
    return {
        "name": obj.name,
        "dimensions_mm": _mesh_bounds_mm(obj),
        "scene": scene_status(),
    }


def modify_object(params):
    obj = _object(params.get("object") or params.get("name"))
    changed = False
    if any(params.get(key) is not None for key in ("length", "width", "height", "thickness", "radius")):
        dims = list(obj.dimensions)
        if params.get("length") is not None:
            dims[0] = bu_from_mm(_need_number(params.get("length"), "length", MIN_MM, MAX_MM))
            changed = True
        if params.get("width") is not None:
            dims[1] = bu_from_mm(_need_number(params.get("width"), "width", MIN_MM, MAX_MM))
            changed = True
        height = params.get("height")
        if height is None:
            height = params.get("thickness")
        if height is not None:
            dims[2] = bu_from_mm(_need_number(height, "height", MIN_MM, MAX_MM))
            changed = True
        if params.get("radius") is not None:
            radius = bu_from_mm(_need_number(params.get("radius"), "radius", MIN_MM, MAX_MM))
            dims[0] = radius * 2.0
            dims[1] = radius * 2.0
            changed = True
        obj.dimensions = dims
        bpy.context.view_layer.update()
        _apply_scale(obj)
    if any(params.get(key) is not None for key in ("x", "y", "z")):
        location = list(obj.location)
        for index, key in enumerate(("x", "y", "z")):
            if params.get(key) is not None:
                location[index] = bu_from_mm(_need_number(params.get(key), key, -MAX_MM, MAX_MM))
                changed = True
        obj.location = location
    if any(params.get(key) is not None for key in ("rx", "ry", "rz", "angle")):
        rotation = list(obj.rotation_euler)
        mapping = (("rx", 0), ("ry", 1), ("rz", 2))
        if params.get("angle") is not None and params.get("rx") is None:
            rotation[0] = math.radians(_need_number(params.get("angle"), "angle", -MAX_ANGLE, MAX_ANGLE))
            changed = True
        for key, index in mapping:
            if params.get(key) is not None:
                rotation[index] = math.radians(_need_number(params.get(key), key, -MAX_ANGLE, MAX_ANGLE))
                changed = True
        obj.rotation_euler = rotation
    if any(params.get(key) is not None for key in ("sx", "sy", "sz", "scale")):
        scale = list(obj.scale)
        if params.get("scale") is not None:
            value = _need_number(params.get("scale"), "scale", 0.01, 100.0)
            scale = [value, value, value]
            changed = True
        for index, key in enumerate(("sx", "sy", "sz")):
            if params.get(key) is not None:
                scale[index] = _need_number(params.get(key), key, 0.01, 100.0)
                changed = True
        obj.scale = scale
    if not changed:
        raise BlenderOpError("No dimension, position, rotation, or scale change was given.")
    bpy.context.view_layer.update()
    return {
        "name": obj.name,
        "dimensions_mm": _mesh_bounds_mm(obj),
        "location_mm": {
            "x": round(mm_from_bu(obj.location.x), 3),
            "y": round(mm_from_bu(obj.location.y), 3),
            "z": round(mm_from_bu(obj.location.z), 3),
        },
        "scene": scene_status(),
    }


def _apply_modifier(obj, modifier):
    _activate(obj)
    with bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj]):
        bpy.ops.object.modifier_apply(modifier=modifier.name)


def bevel_object(params):
    obj = _object(params.get("object") or params.get("name"))
    width = _need_number(params.get("width") or params.get("bevel"), "bevel", MIN_MM, 50.0)
    modifier = obj.modifiers.new("StarkBevel", "BEVEL")
    modifier.width = bu_from_mm(width)
    modifier.segments = 2
    _apply_modifier(obj, modifier)
    return {"name": obj.name, "dimensions_mm": _mesh_bounds_mm(obj), "scene": scene_status()}


def subdivide_object(params):
    obj = _object(params.get("object") or params.get("name"))
    levels = int(_need_number(params.get("levels") or 1, "levels", 1, 3))
    modifier = obj.modifiers.new("StarkSubsurf", "SUBSURF")
    modifier.levels = levels
    modifier.render_levels = levels
    _apply_modifier(obj, modifier)
    return {"name": obj.name, "dimensions_mm": _mesh_bounds_mm(obj), "scene": scene_status()}


def boolean_objects(params):
    target = _object(params.get("object") or params.get("target"))
    cutter = _object(params.get("other") or params.get("cutter"))
    operation = str(params.get("operation") or "difference").strip().lower()
    if operation not in ALLOWED_BOOLEANS:
        raise BlenderOpError("Boolean operation must be union, difference, or intersect.")
    mapping = {"union": "UNION", "difference": "DIFFERENCE", "intersect": "INTERSECT"}
    modifier = target.modifiers.new("StarkBoolean", "BOOLEAN")
    modifier.operation = mapping[operation]
    modifier.object = cutter
    _apply_modifier(target, modifier)
    return {
        "name": target.name,
        "operation": operation,
        "dimensions_mm": _mesh_bounds_mm(target),
        "scene": scene_status(),
    }


def _colour(params):
    named = str(params.get("colour") or params.get("color") or "").strip().lower()
    if named in NAMED_COLOURS:
        return NAMED_COLOURS[named]
    if all(params.get(key) is not None for key in ("red", "green", "blue")):
        channels = []
        for key in ("red", "green", "blue"):
            value = float(params.get(key))
            if value > 1.0:
                value = value / 255.0
            channels.append(_need_number(value, key, 0.0, 1.0))
        return (channels[0], channels[1], channels[2], 1.0)
    raise BlenderOpError("Give a colour name or red, green, and blue values.")


def set_material(params):
    obj = _object(params.get("object") or params.get("name"))
    colour = _colour(params)
    material = bpy.data.materials.get(f"Stark {obj.name}") or bpy.data.materials.new(f"Stark {obj.name}")
    material.use_nodes = True
    principled = material.node_tree.nodes.get("Principled BSDF")
    if principled:
        principled.inputs["Base Color"].default_value = colour
    if obj.data.materials:
        obj.data.materials[0] = material
    else:
        obj.data.materials.append(material)
    material.diffuse_color = colour
    obj.color = colour
    viewport = _show_material_viewport()
    readback = material_readback(obj)
    return {
        "name": obj.name,
        "colour": [round(channel, 3) for channel in colour[:3]],
        "material": readback["material"],
        "base_color": readback["base_color"],
        "viewport_color": readback["viewport_color"],
        "viewport": viewport,
        "stl_materials": False,
        "scene": scene_status(),
    }


def save_blend(params):
    path = str(params.get("path") or "")
    if not path:
        raise BlenderOpError("A save path is required.")
    if os.path.lexists(path) and not params.get("overwrite"):
        raise BlenderOpError("That Blender file already exists. Explicit approval is required to overwrite it.")
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    return {"path": path, "dirty": bool(bpy.data.is_dirty), "scene": scene_status()}


def export_stl(params):
    path = str(params.get("path") or "")
    if not path:
        raise BlenderOpError("An export path is required.")
    if os.path.lexists(path) and not params.get("overwrite"):
        raise BlenderOpError("That STL file already exists. Explicit approval is required to overwrite it.")
    obj = None
    if params.get("object") or params.get("name"):
        obj = _object(params.get("object") or params.get("name"))
        _activate(obj)
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    scale = mm_per_bu()
    kwargs = {"filepath": path, "global_scale": scale}
    if obj is not None:
        kwargs["export_selected_objects"] = True
    bpy.ops.wm.stl_export(**kwargs)
    if not os.path.isfile(path):
        raise BlenderOpError("The STL file was not written.")
    target = obj or next((item for item in bpy.data.objects if item.type == "MESH"), None)
    dimensions = _mesh_bounds_mm(target) if target else {"x": 0, "y": 0, "z": 0}
    return {
        "path": path,
        "name": target.name if target else "",
        "dimensions_mm": dimensions,
        "stl_materials": False,
        "scene": scene_status(),
    }


HANDLERS = {
    "status": lambda _params: scene_status(),
    "create": create_object,
    "import_stl": import_stl,
    "modify": modify_object,
    "bevel": bevel_object,
    "subdivide": subdivide_object,
    "boolean": boolean_objects,
    "material": set_material,
    "save_blend": save_blend,
    "export_stl": export_stl,
}


def run_operation(op, params):
    handler = HANDLERS.get(op)
    if handler is None:
        raise BlenderOpError("That Blender operation is not allowed.")
    return handler(params or {})
