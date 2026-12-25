"""Local folder approvals. Paths in this file never go to Gemini."""

import json
import os
from pathlib import Path

from file_access import normalize_alias


class FolderStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def _read(self) -> dict:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(data, dict):
            return {}
        clean = {}
        for key, value in data.items():
            if not isinstance(value, dict):
                continue
            folder = value.get("path")
            label = value.get("label")
            if isinstance(folder, str) and isinstance(label, str) and folder and label:
                clean[str(key)] = {
                    "label": label,
                    "path": folder,
                    "memory_id": value.get("memory_id"),
                }
        return clean

    def _write(self, data: dict):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
        os.chmod(temporary, 0o600)
        os.replace(temporary, self.path)
        os.chmod(self.path, 0o600)

    def labels(self) -> list:
        return [item["label"] for item in self._read().values()]

    def local_items(self) -> list:
        """Alias and path for the local window. Do not send this to the model."""
        return [
            {"alias": item["label"], "path": item["path"]}
            for item in self._read().values()
        ]

    def path_for(self, alias: str):
        key = normalize_alias(alias)
        for name, item in self._read().items():
            if name == key or normalize_alias(item["label"]) == key:
                return Path(item["path"])
        return None

    def approve(self, label: str, folder: str, memory_id=None):
        data = self._read()
        data[normalize_alias(label)] = {
            "label": " ".join(label.split()),
            "path": str(folder),
            "memory_id": memory_id,
        }
        self._write(data)

    def revoke(self, alias: str):
        key = normalize_alias(alias)
        data = self._read()
        removed = None
        for name, item in list(data.items()):
            if name == key or normalize_alias(item["label"]) == key:
                removed = data.pop(name)
        if removed is None:
            return None
        self._write(data)
        return removed
