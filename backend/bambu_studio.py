"""Local Bambu Studio detection, profile flattening, and offline slicing.

This module never contacts a printer and never starts a print.
"""

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

STUDIO_BIN = Path("/Applications/BambuStudio.app/Contents/MacOS/BambuStudio")
APP_PROFILES = Path("/Applications/BambuStudio.app/Contents/Resources/profiles/BBL")
USER_PROFILES = Path.home() / "Library/Application Support/BambuStudio/system/BBL"
ALLOWED_NOZZLES = ("0.2", "0.4", "0.6", "0.8")
PRINTER_MODEL = "P2S"
P2S_MODEL_PROFILE = "Bambu Lab P2S"
DEFAULT_NOZZLE = "0.4"
DEFAULT_MATERIAL = "PLA"
DEFAULT_BED_TYPE = "Textured PEI Plate"
DEFAULT_FILAMENT_COLOUR = "#00AE42"
_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
_HEX_COLOUR = re.compile(r"^#?[0-9A-Fa-f]{6}$")


class BambuStudioError(RuntimeError):
    """Bambu Studio is missing or the slice is not safe."""


def studio_status() -> dict:
    installed = STUDIO_BIN.is_file()
    version = None
    if installed:
        try:
            result = subprocess.run(
                [str(STUDIO_BIN), "--help"],
                capture_output=True,
                text=True,
                timeout=20,
                cwd=tempfile.gettempdir(),
            )
            first = (result.stdout or result.stderr or "").splitlines()
            if first:
                version = first[0].strip().rstrip(":")
        except (OSError, subprocess.TimeoutExpired):
            version = None
    return {
        "installed": installed,
        "path": str(STUDIO_BIN) if installed else None,
        "version": version,
        "profiles": APP_PROFILES.is_dir() or USER_PROFILES.is_dir(),
    }


def _profile_roots():
    roots = []
    if USER_PROFILES.is_dir():
        roots.append(USER_PROFILES)
    if APP_PROFILES.is_dir():
        roots.append(APP_PROFILES)
    return roots


def find_profile(kind: str, name: str) -> Path:
    filename = name if name.endswith(".json") else f"{name}.json"
    for root in _profile_roots():
        direct = root / kind / filename
        if direct.is_file() and not direct.is_symlink():
            return direct
        folder = root / kind
        if not folder.is_dir():
            continue
        for candidate in folder.glob("*.json"):
            if candidate.is_symlink():
                continue
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if data.get("name") == name:
                return candidate
    raise BambuStudioError(f"The {kind} profile {name} was not found.")


def flatten_profile(kind: str, name: str, seen=None) -> dict:
    seen = set() if seen is None else seen
    if name in seen:
        raise BambuStudioError(f"The {kind} profile inheritance is cyclic.")
    seen.add(name)
    path = find_profile(kind, name)
    data = json.loads(path.read_text(encoding="utf-8"))
    merged = {}
    parent = data.get("inherits")
    if parent:
        merged.update(flatten_profile(kind, parent, seen))
    for included in data.get("include") or []:
        merged.update(flatten_profile(kind, included, seen))
    merged.update(data)
    return merged


def machine_profile_name(nozzle: str) -> str:
    checked = str(nozzle or DEFAULT_NOZZLE)
    if checked not in ALLOWED_NOZZLES:
        raise BambuStudioError("Nozzle must be 0.2, 0.4, 0.6, or 0.8 millimetres.")
    return f"Bambu Lab P2S {checked} nozzle"


def process_profile_name(nozzle: str) -> str:
    checked = str(nozzle or DEFAULT_NOZZLE)
    if checked == "0.2":
        return "0.10mm Standard @BBL P2S 0.2 nozzle"
    if checked == "0.6":
        return "0.30mm Standard @BBL P2S 0.6 nozzle"
    if checked == "0.8":
        return "0.40mm Standard @BBL P2S 0.8 nozzle"
    return "0.20mm Standard @BBL P2S"


def p2s_model_profile() -> dict:
    path = find_profile("machine", P2S_MODEL_PROFILE)
    return json.loads(path.read_text(encoding="utf-8"))


def supported_bed_types() -> dict:
    model = p2s_model_profile()
    default = str(model.get("default_bed_type") or DEFAULT_BED_TYPE)
    unsupported = [
        item.strip()
        for item in str(model.get("not_support_bed_type") or "").split(";")
        if item.strip()
    ]
    return {
        "default": default,
        "unsupported": unsupported,
        "reported_by_printer": False,
    }


def resolve_bed_type(requested: str | None = None) -> str:
    settings = supported_bed_types()
    chosen = " ".join((requested or settings["default"]).split()) or settings["default"]
    if chosen in settings["unsupported"]:
        raise BambuStudioError(
            f"The P2S does not support {chosen}. Use {settings['default']}."
        )
    return chosen


def normalize_filament_colour(colour: str | None) -> str:
    text = str(colour or "").strip()
    if not text:
        return DEFAULT_FILAMENT_COLOUR
    if _HEX_COLOUR.match(text):
        return "#" + text.lstrip("#").upper()
    named = {
        "red": "#C12E1F",
        "green": "#00AE42",
        "blue": "#0000FF",
        "black": "#000000",
        "white": "#FFFFFF",
        "yellow": "#FFFF00",
        "orange": "#FF8A00",
        "pink": "#FF69B4",
        "brown": "#8B5A2B",
        "grey": "#808080",
        "gray": "#808080",
        "purple": "#800080",
    }
    mapped = named.get(text.lower())
    if not mapped:
        raise BambuStudioError("Use a filament colour name or a six-digit hex colour.")
    return mapped


def filament_profile_name(material: str, nozzle: str) -> str:
    kind = " ".join((material or DEFAULT_MATERIAL).split())
    checked = str(nozzle or DEFAULT_NOZZLE)
    if kind.upper() == "PLA":
        if checked == "0.4":
            return "Bambu PLA Basic @BBL P2S"
        return f"Bambu PLA Basic @BBL P2S {checked} nozzle"
    if kind.upper() == "PETG":
        return f"Bambu PETG Basic @BBL P2S {checked} nozzle"
    raise BambuStudioError("Material must be PLA or PETG in this stage.")


def write_flat_profiles(
    folder: Path,
    nozzle: str,
    material: str,
    colour: str | None = None,
    bed_type: str | None = None,
) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    machine = flatten_profile("machine", machine_profile_name(nozzle))
    model = p2s_model_profile()
    for key in (
        "default_bed_type",
        "not_support_bed_type",
        "bed_model",
        "bed_texture",
        "model_id",
        "image_bed_type",
    ):
        if model.get(key) is not None:
            machine[key] = model[key]
    chosen_bed = resolve_bed_type(bed_type or machine.get("default_bed_type"))
    machine["curr_bed_type"] = chosen_bed
    process_name = process_profile_name(nozzle)
    try:
        process = flatten_profile("process", process_name)
    except BambuStudioError:
        process = flatten_profile("process", "0.20mm Standard @BBL P2S")
        process_name = "0.20mm Standard @BBL P2S"
    process["curr_bed_type"] = chosen_bed
    filament = flatten_profile("filament", filament_profile_name(material, nozzle))
    filament_colour = normalize_filament_colour(colour)
    filament["filament_colour"] = [filament_colour]
    filament["default_filament_colour"] = [filament_colour]
    paths = {
        "machine": folder / "machine.json",
        "process": folder / "process.json",
        "filament": folder / "filament.json",
    }
    paths["machine"].write_text(json.dumps(machine), encoding="utf-8")
    paths["process"].write_text(json.dumps(process), encoding="utf-8")
    paths["filament"].write_text(json.dumps(filament), encoding="utf-8")
    density = filament.get("filament_density")
    if isinstance(density, list):
        density = density[0] if density else None
    return {
        "printer": PRINTER_MODEL,
        "machine": machine_profile_name(nozzle),
        "process": process_name,
        "filament": filament_profile_name(material, nozzle),
        "filament_colour": filament_colour,
        "bed_type": chosen_bed,
        "nozzle_mm": nozzle,
        "material": material,
        "density": density,
        "paths": paths,
    }


def _gcode_estimates(gcode_path: Path) -> dict:
    text = gcode_path.read_text(encoding="utf-8", errors="replace")
    estimates = {}
    time_match = re.search(r"total estimated time:\s*([0-9hms ]+)", text)
    model_match = re.search(r"model printing time:\s*([^;]+)", text)
    weight_match = re.search(r"total filament weight \[g\]\s*:\s*([0-9.]+)", text)
    length_match = re.search(r"total filament length \[mm\]\s*:\s*([0-9.]+)", text)
    if time_match:
        estimates["time_text"] = time_match.group(1).strip()
    if model_match:
        estimates["model_time_text"] = model_match.group(1).strip()
    if weight_match:
        estimates["filament_g"] = float(weight_match.group(1))
    if length_match:
        estimates["filament_mm"] = float(length_match.group(1))
    return estimates


def parse_slice_result(output_dir: Path) -> dict:
    result_path = output_dir / "result.json"
    gcode_path = output_dir / "plate_1.gcode"
    if not result_path.is_file():
        raise BambuStudioError("Bambu Studio did not write a slice result.")
    payload = json.loads(result_path.read_text(encoding="utf-8"))
    if int(payload.get("return_code") or 0) != 0:
        raise BambuStudioError(payload.get("error_string") or "Slicing failed.")
    plates = payload.get("sliced_plates") or []
    plate = plates[0] if plates else {}
    filaments = plate.get("filaments") or []
    filament = filaments[0] if filaments else {}
    seconds = plate.get("total_predication")
    grams = filament.get("total_used_g")
    estimates = _gcode_estimates(gcode_path) if gcode_path.is_file() else {}
    if (not grams) and estimates.get("filament_g") is not None:
        grams = estimates["filament_g"]
    if grams is None or float(grams) <= 0:
        raise BambuStudioError("The slicer did not report filament weight.")
    if seconds is None:
        raise BambuStudioError("The slicer did not report print time.")
    objects = plate.get("objects") or []
    bbox = (objects[0] or {}).get("bbox") if objects else {}
    return {
        "ok": True,
        "time_seconds": round(float(seconds), 1),
        "time_text": estimates.get("time_text") or _format_seconds(seconds),
        "model_time_text": estimates.get("model_time_text"),
        "filament_g": round(float(grams), 2),
        "filament_mm": estimates.get("filament_mm"),
        "layer_height": payload.get("layer_height"),
        "bbox": bbox,
        "gcode": gcode_path.name if gcode_path.is_file() else None,
        "warning": plate.get("warning_message") or "",
    }


def _format_seconds(seconds) -> str:
    total = int(round(float(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}h {minutes}m {secs}s"
    return f"{minutes}m {secs}s"


def slice_stl(
    stl_path: Path,
    output_dir: Path,
    nozzle: str = DEFAULT_NOZZLE,
    material: str = DEFAULT_MATERIAL,
    colour: str | None = None,
    bed_type: str | None = None,
) -> dict:
    status = studio_status()
    if not status["installed"]:
        raise BambuStudioError("Bambu Studio is not installed.")
    if not _SAFE_NAME.match(stl_path.name) or stl_path.suffix.lower() != ".stl":
        raise BambuStudioError("Use a short STL file name.")
    stl_path = Path(stl_path).resolve()
    if not stl_path.is_file() or stl_path.is_symlink():
        raise BambuStudioError("The STL file is missing.")
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    profiles = write_flat_profiles(
        output_dir / "profiles",
        nozzle,
        material,
        colour=colour,
        bed_type=bed_type,
    )
    datadir = output_dir / "studio-data"
    datadir.mkdir(parents=True, exist_ok=True)
    command = [
        str(STUDIO_BIN),
        "--datadir", str(datadir),
        "--orient", "1",
        "--arrange", "1",
        "--load-settings", f"{profiles['paths']['machine']};{profiles['paths']['process']}",
        "--load-filaments", str(profiles["paths"]["filament"]),
        "--slice", "0",
        "--export-3mf", "sliced.gcode.3mf",
        "--outputdir", str(output_dir),
        str(stl_path),
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=180,
            cwd=str(output_dir),
        )
    except subprocess.TimeoutExpired as exc:
        raise BambuStudioError("Bambu Studio slicing timed out.") from exc
    except OSError as exc:
        raise BambuStudioError("Bambu Studio could not be started.") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "Slicing failed.").strip().splitlines()
        raise BambuStudioError(detail[-1] if detail else "Slicing failed.")
    parsed = parse_slice_result(output_dir)
    parsed.update({
        "machine": profiles["machine"],
        "process": profiles["process"],
        "filament_profile": profiles["filament"],
        "nozzle_mm": nozzle,
        "material": material,
        "filament_colour": profiles["filament_colour"],
        "bed_type": profiles["bed_type"],
        "density": profiles["density"],
        "oriented": True,
        "arranged": True,
        "physical_print": False,
    })
    return parsed
