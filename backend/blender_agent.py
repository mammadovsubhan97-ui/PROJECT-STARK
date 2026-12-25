"""Voice-facing Blender agent. Mesh edits stay separate from parametric CAD."""

import base64
import json
from pathlib import Path

from blender_bridge import BlenderBridge, BlenderBridgeError
from blender_schema import BlenderSchemaError, file_stem, validate_operation
from cad_store import CadStore
from path_guard import confine, real_directory

BLENDER_CODE_EXECUTION = False
_STOPS = (
    "stop using blender",
    "stop blender control",
    "revoke blender",
    "turn off blender",
)


def is_blender_stop(text: str) -> bool:
    plain = " ".join((text or "").lower().replace("'", "").split())
    return any(phrase in plain for phrase in _STOPS)


def blender_root(project_root) -> Path:
    root = Path(project_root) / "projects" / "blender"
    root.mkdir(parents=True, exist_ok=True)
    (root / "exports").mkdir(parents=True, exist_ok=True)
    return real_directory(root)


class BlenderAgent:
    def __init__(self, project_root=None, on_cad_data=None, on_status=None):
        self.project_root = Path(project_root) if project_root else Path(__file__).resolve().parent.parent
        self.bridge = BlenderBridge(self.project_root)
        self.store = CadStore(self.project_root)
        self.on_cad_data = on_cad_data
        self.on_status = on_status
        self.last_error = None
        self.last_error_code = None
        self.last_export = None
        self.last_save = None

    def grant(self):
        self.bridge.enable()
        self.last_error = None
        self.last_error_code = None

    def revoke(self):
        self.bridge.revoke()

    @property
    def enabled(self):
        return self.bridge.enabled

    def _root(self):
        return blender_root(self.project_root)

    def _refuse_overwrite(self, path: Path, overwrite: bool):
        if path.exists() and not overwrite:
            raise BlenderSchemaError(
                f"{path.name} already exists. Explicit approval is required to overwrite it."
            )

    def _available_path(self, folder: Path, filename: str) -> Path:
        path = confine(folder, filename)
        if not path.exists():
            return path
        stem = path.stem
        suffix = path.suffix
        index = 2
        while index < 1000:
            candidate = confine(folder, f"{stem}-v{index:03d}{suffix}")
            if not candidate.exists():
                return candidate
            index += 1
        raise BlenderSchemaError("No free Blender file name is available.")

    def run(self, op, params=None, background=False):
        self.last_error = None
        self.last_error_code = None
        try:
            checked_op, checked = validate_operation(op, params)
            if checked_op in {"save_blend", "export_stl"}:
                path = Path(checked["path"])
                self._refuse_overwrite(path, checked.get("overwrite"))
            self.bridge.ensure_session(background=background)
            result = self.bridge.request(checked_op, checked)
            return result
        except BlenderBridgeError as exc:
            self.last_error = str(exc)
            self.last_error_code = getattr(exc, "code", None)
            return None
        except BlenderSchemaError as exc:
            self.last_error = str(exc)
            self.last_error_code = "invalid_operation"
            return None

    def import_lab_model(self, name=None, background=False):
        record = self.store.load_current_record()
        stl = self.store.load_stl()
        if not record or not stl:
            self.last_error = "There is no current Engineering Lab model to import."
            return None
        folder = self._root() / "imports"
        folder.mkdir(parents=True, exist_ok=True)
        source = confine(folder, f"{record['model_id']}-v{int(record['version']):03d}.stl")
        source.write_bytes(stl)
        object_name = name or record["name"]
        result = self.run(
            "import_stl",
            {"path": str(source), "name": object_name},
            background=background,
        )
        if result:
            result["lab_model_id"] = record["model_id"]
            result["lab_version"] = record["version"]
            result["lab_preserved"] = True
        return result

    def save_blend(self, name, overwrite=False, background=False):
        try:
            filename = file_stem(name or "stark-scene", ".blend")
            path = confine(self._root(), filename)
            if path.exists() and not overwrite:
                path = self._available_path(self._root(), filename)
        except (BlenderSchemaError, Exception) as exc:
            self.last_error = str(exc)
            return None
        result = self.run("save_blend", {"path": str(path), "overwrite": overwrite}, background=background)
        if result:
            self.last_save = path
            result["file_name"] = path.name
        return result

    def export_stl(self, name=None, object_name=None, overwrite=False, background=False):
        try:
            filename = file_stem(name or object_name or "blender-model", ".stl")
            folder = self._root() / "exports"
            path = confine(folder, filename)
            if path.exists() and not overwrite:
                path = self._available_path(folder, filename)
        except (BlenderSchemaError, Exception) as exc:
            self.last_error = str(exc)
            return None
        result = self.run(
            "export_stl",
            {"path": str(path), "object": object_name, "overwrite": overwrite},
            background=background,
        )
        if result:
            self.last_export = path
            result["file_name"] = path.name
        return result

    def show_in_lab(self, object_name=None, background=False):
        preview_name = "lab-preview-" + "".join(
            ch if ch.isalnum() or ch in "._-" else "-"
            for ch in (object_name or "scene")
        )
        exported = self.export_stl(
            name=preview_name,
            object_name=object_name,
            overwrite=True,
            background=background,
        )
        if not exported or not self.last_export:
            return None
        data = self.last_export.read_bytes()
        dimensions = exported.get("dimensions_mm") or {}
        payload = {
            "format": "stl",
            "data": base64.b64encode(data).decode("utf-8"),
            "name": exported.get("name") or "blender model",
            "model_id": "blender-preview",
            "version": 1,
            "units": "mm",
            "dimensions": {
                "x": dimensions.get("x") or 0,
                "y": dimensions.get("y") or 0,
                "z": dimensions.get("z") or 0,
            },
            "volume_mm3": None,
            "features": [{
                "id": "blender_mesh",
                "name": exported.get("name") or "blender mesh",
                "kind": "mesh",
                "label": f"{exported.get('name') or 'blender mesh'} · Blender mesh, not parametric CAD",
                "center": {"x": 0, "y": 0, "z": (dimensions.get("z") or 0) / 2.0},
            }],
            "validation": {
                "status": "ok",
                "indicator": "amber",
                "warnings": [{
                    "level": "amber",
                    "message": "This is a Blender mesh preview. The original Engineering Lab model and its versions were not changed.",
                }, {
                    "level": "amber",
                    "message": "The Engineering Lab uses a default cyan appearance. STL export does not preserve Blender materials.",
                }],
                "analysis": {"measured": [], "preliminary": [], "unavailable": []},
                "highlights": [],
            },
            "history": [],
            "source": "blender",
            "stl_materials": False,
        }
        if self.on_cad_data:
            self.on_cad_data(payload)
        return payload


def spoken_blender_failure(failure, code=None):
    text = str(failure or "")
    kind = code or ""
    lowered = text.lower()
    if kind == "permission_denied" or "enable blend" in lowered or "control is off" in lowered:
        return "Blender control is off. Enable BLEND first."
    if kind == "invalid_token" or "not authenticated" in lowered or "session token" in lowered:
        return "The Blender session token was rejected."
    if kind == "bridge_disconnected" or "handshake did not complete" in lowered or "disconnected" in lowered or "not reachable" in lowered:
        return "The Blender bridge is disconnected."
    if kind == "blender_not_running" or "not installed" in lowered or "not running" in lowered:
        return "Blender is not running."
    if kind == "blender_open_without_bridge" or "already open" in lowered:
        return (
            "Blender is already open without the trusted bridge. "
            "The open scene was left unchanged."
        )
    return text or "The Blender operation did not complete."


def spoken_blender_result(result, failure=None, code=None):
    if not result:
        return spoken_blender_failure(failure, code)
    if result.get("ready"):
        return "Blender is ready. The trusted bridge handshake succeeded. This is mesh editing, not parametric CAD."
    material_note = ""
    if result.get("base_color") or result.get("colour"):
        colour = result.get("base_color") or result.get("colour")
        material_note = (
            f" Blender read back material {result.get('material') or 'assigned'} "
            f"with base colour {colour[0]}, {colour[1]}, {colour[2]}."
        )
        if result.get("viewport") == "material":
            material_note += " The viewport is in Material Preview so the colour is visible."
        material_note += " STL export does not preserve materials."
    elif result.get("stl_materials") is False:
        material_note = " STL export does not preserve materials."
    if result.get("dimensions_mm"):
        dims = result["dimensions_mm"]
        size = f" Measured size is {dims.get('x')} by {dims.get('y')} by {dims.get('z')} millimetres."
    else:
        size = ""
    name = result.get("name") or result.get("path") or "the Blender scene"
    extra = ""
    if result.get("lab_preserved"):
        extra = (
            f" The lab model {result.get('lab_model_id')} version {result.get('lab_version')} "
            "and its history were not changed."
        )
    dirty = ""
    scene = result.get("scene") or result
    if isinstance(scene, dict) and scene.get("dirty"):
        dirty = " The Blender scene has unsaved changes."
    return f"Blender updated {name}.{size}{extra}{dirty}{material_note} This is mesh editing, not parametric CAD."
