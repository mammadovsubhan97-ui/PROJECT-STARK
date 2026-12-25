"""Permanent CAD models and version history under projects/lab."""

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from path_guard import confine, open_nofollow, real_directory

_SAFE = re.compile(r"[^a-z0-9]+")


def lab_root(project_root) -> Path:
    root = Path(project_root) / "projects" / "lab"
    root.mkdir(parents=True, exist_ok=True)
    return real_directory(root)


def model_id_for(name: str) -> str:
    slug = _SAFE.sub("-", (name or "model").lower()).strip("-")
    return slug[:40] or "model"


def _write_bytes(path: Path, data: bytes):
    fd = open_nofollow(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)


def _write_text(path: Path, text: str):
    _write_bytes(path, text.encode("utf-8"))


def _read_json(path: Path):
    if path.is_symlink() or not path.is_file():
        return None
    fd = open_nofollow(path, os.O_RDONLY)
    with os.fdopen(fd, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _read_bytes(path: Path):
    if path.is_symlink() or not path.is_file():
        return None
    fd = open_nofollow(path, os.O_RDONLY)
    with os.fdopen(fd, "rb") as handle:
        return handle.read()


class CadStore:
    def __init__(self, project_root):
        self.root = lab_root(project_root)
        self.current_path = confine(self.root, "current.json")

    def current(self):
        data = _read_json(self.current_path)
        return data if isinstance(data, dict) else None

    def save_version(self, instruction, measured, validation, stl_bytes):
        model_id = model_id_for(instruction["name"])
        folder = confine(self.root, model_id)
        folder.mkdir(parents=True, exist_ok=True)
        versions = confine(folder, "versions")
        versions.mkdir(parents=True, exist_ok=True)
        history_path = confine(folder, "history.json")
        history = _read_json(history_path) or {"model_id": model_id, "versions": []}
        version = len(history["versions"]) + 1
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        record = {
            "model_id": model_id,
            "name": instruction["name"],
            "version": version,
            "saved_at": stamp,
            "units": "mm",
            "instruction": instruction,
            "dimensions": {
                "x": measured["x"],
                "y": measured["y"],
                "z": measured["z"],
            },
            "volume_mm3": measured["volume"],
            "validation": validation,
        }
        _write_text(confine(versions, f"v{version:03d}.json"), json.dumps(record, indent=2))
        _write_bytes(confine(versions, f"v{version:03d}.stl"), stl_bytes)
        history["versions"].append({
            "version": version,
            "saved_at": stamp,
            "name": instruction["name"],
        })
        history["current"] = version
        _write_text(history_path, json.dumps(history, indent=2))
        current = {
            "model_id": model_id,
            "version": version,
            "name": instruction["name"],
        }
        _write_text(self.current_path, json.dumps(current, indent=2))
        _write_text(confine(folder, "current.json"), json.dumps(record, indent=2))
        _write_bytes(confine(folder, "current.stl"), stl_bytes)
        return record

    def load_current_record(self):
        current = self.current()
        if not current:
            return None
        return self.load_record(current["model_id"], current["version"])

    def load_record(self, model_id, version):
        folder = confine(self.root, model_id)
        return _read_json(confine(folder, f"versions/v{int(version):03d}.json"))

    def load_stl(self, model_id=None, version=None):
        current = self.current()
        if model_id is None:
            if not current:
                return None
            model_id = current["model_id"]
            version = current["version"] if version is None else version
        folder = confine(self.root, model_id)
        if version is None:
            path = confine(folder, "current.stl")
        else:
            path = confine(folder, f"versions/v{int(version):03d}.stl")
        return _read_bytes(path)

    def export_name(self, record):
        if not record:
            return ""
        return f"{record['model_id']}-v{int(record['version']):03d}.stl"

    def export_exists(self, record):
        name = self.export_name(record)
        if not name:
            return False
        path = confine(self.root, f"exports/{name}")
        return path.is_file() and not path.is_symlink()

    def export_current(self):
        record = self.load_current_record()
        data = self.load_stl()
        if not record or not data:
            return None
        export_dir = confine(self.root, "exports")
        export_dir.mkdir(parents=True, exist_ok=True)
        name = self.export_name(record)
        path = confine(export_dir, name)
        _write_bytes(path, data)
        return {"name": name, "version": record["version"], "model_id": record["model_id"]}

    def history(self, model_id=None):
        current = self.current()
        chosen = model_id or (current or {}).get("model_id")
        if not chosen:
            return []
        folder = confine(self.root, chosen)
        history = _read_json(confine(folder, "history.json")) or {}
        return list(history.get("versions") or [])
