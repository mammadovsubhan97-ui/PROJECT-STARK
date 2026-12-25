"""Trusted CAD generation for J.A.R.V.I.S.

Nazir Louis’s original CAD agent asked a model to write build123d Python.
That execution path stays disabled. Models are now built only from validated
structured instructions and local geometry functions.
"""

import base64
import json
from pathlib import Path

from cad_build import build_instruction, export_stl_bytes, measure_part
from cad_prompt import (
    apply_model_modification,
    changes_from_prompt,
    measured_matches_requirements,
    merged_requirements,
    modification_from_prompt,
    overlay_requirements,
    parse_instruction_text,
    requirements_from_instruction,
    requirements_from_params,
    resolve_instruction,
)
from cad_schema import CadSchemaError
from cad_store import CadStore
from cad_validate import validate_geometry

CAD_EXECUTION_DISABLED = (
    "CAD Python execution is disabled until an isolated execution environment is available."
)


def _execute_generated_cad(_script_path):
    """Generated CAD Python is not executed in this phase."""
    raise RuntimeError(CAD_EXECUTION_DISABLED)


class CadAgent:
    def __init__(self, on_thought=None, on_status=None, project_root=None):
        self.on_thought = on_thought
        self.on_status = on_status
        self.project_root = Path(project_root) if project_root else Path(__file__).resolve().parent.parent
        self.store = CadStore(self.project_root)
        self.model = None
        self.last_error = None
        self.last_prompt = ""
        self.last_requirements = None

    def _status(self, status, error=None):
        if self.on_status:
            self.on_status({
                "status": status,
                "attempt": 1,
                "max_attempts": 1,
                "error": error,
            })

    def _payload(self, record, stl_bytes):
        features = []
        anchors = {
            item["id"]: item
            for item in (record["instruction"].get("anchors") or record["validation"].get("anchors") or [])
        }
        for feature in record["instruction"]["features"]:
            anchor = anchors.get(feature["id"], {})
            features.append({
                "id": feature["id"],
                "name": feature["name"],
                "kind": feature["kind"],
                "label": _feature_label(feature),
                "center": anchor.get("center"),
                "size": anchor.get("size"),
            })
        return {
            "format": "stl",
            "data": base64.b64encode(stl_bytes).decode("utf-8"),
            "name": record["name"],
            "model_id": record["model_id"],
            "version": record["version"],
            "units": "mm",
            "dimensions": record["dimensions"],
            "volume_mm3": record["volume_mm3"],
            "features": features,
            "validation": record["validation"],
            "history": self.store.history(record["model_id"]),
            "export_name": self.store.export_name(record),
            "exported": self.store.export_exists(record),
            "current_version": (self.store.current() or {}).get("version"),
            "preview": (self.store.current() or {}).get("version") not in (None, record["version"]),
        }

    def _build_and_store(self, instruction, prompt="", req=None):
        checked, part = build_instruction(instruction)
        measured = measure_part(part)
        if req is None and prompt and not str(prompt).strip().startswith("{"):
            req = merged_requirements(prompt)
        if req and not measured_matches_requirements(checked, measured, req):
            raise CadSchemaError(
                "The built model does not match the requested dimensions or hole count."
            )
        validation = validate_geometry(checked, part, measured)
        validation["anchors"] = checked.get("anchors") or []
        if validation["status"] == "error":
            raise CadSchemaError(validation["warnings"][0]["message"])
        work = self.store.root / "build.stl"
        stl_bytes = export_stl_bytes(part, work)
        record = self.store.save_version(checked, measured, validation, stl_bytes)
        if work.exists():
            work.unlink()
        return self._payload(record, stl_bytes)

    def instruction_from_request(self, prompt="", instruction=None, params=None, prior=None):
        return resolve_instruction(prompt, instruction, params=params, prior=prior)

    async def generate_prototype(self, prompt: str, output_dir=None, instruction=None, params=None):
        print(f"[CadAgent] Trusted generation started for: '{prompt}' params={params or {}}")
        self.last_prompt = prompt or ""
        self.last_error = None
        self._status("generating")
        req = None
        try:
            prior = self.last_requirements
            req = merged_requirements(prompt, params, prior)
            self.last_requirements = req
            built = self.instruction_from_request(
                prompt,
                instruction,
                params=params,
                prior=prior,
            )
            payload = self._build_and_store(built, prompt, req=req)
            self._status("ready")
            return payload
        except Exception as exc:
            print(f"[CadAgent] Generation failed: {exc}")
            self.last_error = str(exc)
            if req:
                self.last_requirements = req
            self._status("failed", str(exc))
            return None

    async def iterate_prototype(self, prompt: str, output_dir=None, instruction=None, changes=None, params=None, model_id=None, version=None):
        print(f"[CadAgent] Trusted iteration started for: '{prompt}' params={params or {}}")
        self.last_prompt = prompt or ""
        self.last_error = None
        self._status("generating")
        try:
            if model_id and version is not None:
                current = self.store.load_record(model_id, version)
            else:
                current = self.store.load_current_record()
            if instruction:
                built = parse_instruction_text(instruction)
            elif changes:
                if not current:
                    raise CadSchemaError("There is no current model to modify.")
                from cad_schema import apply_dimension_changes
                built = apply_dimension_changes(current["instruction"], changes if isinstance(changes, dict) else json.loads(changes))
            else:
                if not current:
                    return await self.generate_prototype(prompt, params=params)
                built = apply_model_modification(current["instruction"], prompt, params)
            requested = overlay_requirements(modification_from_prompt(prompt), requirements_from_params(params))
            req = overlay_requirements(requirements_from_instruction(built), requested)
            holes = [feature for feature in built["features"] if feature.get("kind") == "hole"]
            if requested.get("hole_count") is not None and len(holes) != requested["hole_count"]:
                raise CadSchemaError("The updated model does not match the requested hole count.")
            if requested.get("hole_diameter") is not None and holes:
                named = str(requested.get("feature") or "")
                checked_holes = holes
                if named.startswith("hole"):
                    checked_holes = [
                        feature for feature in holes
                        if feature["id"] == named or feature["name"].replace(" ", "_") == named
                    ]
                if any(abs(feature["radius"] * 2 - requested["hole_diameter"]) > 0.05 for feature in checked_holes):
                    raise CadSchemaError("The updated model does not match the requested hole diameter.")
            payload = self._build_and_store(built, prompt, req=req)
            self._status("ready")
            return payload
        except Exception as exc:
            print(f"[CadAgent] Iteration failed: {exc}")
            self.last_error = str(exc)
            self._status("failed", str(exc))
            return None

    def export_current(self):
        return self.store.export_current()

    def current_payload(self):
        record = self.store.load_current_record()
        data = self.store.load_stl()
        if not record or not data:
            return None
        return self._payload(record, data)

    def version_payload(self, model_id, version):
        record = self.store.load_record(model_id, version)
        data = self.store.load_stl(model_id, version)
        if not record or not data:
            return None
        return self._payload(record, data)


def spoken_cad_result(payload, failure=None):
    if not payload:
        return failure or "The CAD model could not be built."
    dims = payload.get("dimensions") or {}
    validation = payload.get("validation") or {}
    warnings = validation.get("warnings") or []
    if warnings:
        warning_text = " ".join(item.get("message", "") for item in warnings if item.get("message"))
    else:
        warning_text = "No geometry warnings."
    analysis = validation.get("analysis") or {}
    sampled = next(
        (item for item in analysis.get("measured") or [] if item.get("name") == "sampled_wall_thickness"),
        None,
    )
    if sampled and isinstance(sampled.get("value"), dict):
        thickness_text = (
            f"The smallest sampled wall thickness is {sampled['value'].get('smallest_sample_mm')} millimetres. "
            "That sample is not a guaranteed minimum thickness."
        )
    else:
        thickness_text = "Sampled wall thickness is unavailable."
    preliminary = analysis.get("preliminary") or []
    if preliminary:
        preliminary_text = "Preliminary overhang and bridge estimates are shown in the lab."
    else:
        preliminary_text = "Preliminary printability estimates are unavailable."
    return (
        f"The {payload.get('name', 'model')} is displayed as version {payload.get('version')}. "
        f"Measured size is {dims.get('x')} by {dims.get('y')} by {dims.get('z')} millimetres. "
        f"Volume is {payload.get('volume_mm3')} cubic millimetres. "
        f"Geometry validation status is {validation.get('status', 'unknown')}. {warning_text} "
        f"{thickness_text} {preliminary_text} "
        "Printer fit, slicer time, and strength are unavailable."
    )


def _feature_label(feature):
    kind = feature["kind"]
    if kind == "box":
        return f"{feature['name']}: {feature['length']} × {feature['width']} × {feature['height']} mm"
    if kind == "cylinder":
        return f"{feature['name']}: radius {feature['radius']} mm, height {feature['height']} mm"
    if kind == "hole":
        return f"{feature['name']}: radius {feature['radius']} mm, depth {feature['depth']} mm"
    if kind == "cutout":
        return f"{feature['name']}: {feature['length']} × {feature['width']} × {feature['height']} mm"
    if kind == "fillet":
        return f"{feature['name']}: radius {feature['radius']} mm"
    if kind == "chamfer":
        return f"{feature['name']}: {feature['length']} mm"
    if kind == "rotate":
        return f"{feature['name']}: {feature.get('rx', 0)}, {feature.get('ry', 0)}, {feature.get('rz', 0)} deg"
    if kind == "phone_stand":
        return (
            f"{feature['name']}: {feature['width']} × {feature['depth']} mm base, "
            f"back {feature['back_height']} mm, cable slot {feature['slot_width']} mm"
        )
    return feature["name"]
