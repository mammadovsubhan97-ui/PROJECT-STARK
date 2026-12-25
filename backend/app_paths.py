"""Resolve packaged and development data locations.

Development keeps the existing files beside the backend. A packaged launch
sets JARVIS_DATA_DIR so memory, settings, and credentials stay outside the
installed application bundle.
"""

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
REPO_ROOT = BACKEND_DIR.parent


def data_dir() -> Path:
    raw = (os.environ.get("JARVIS_DATA_DIR") or "").strip()
    if raw:
        return Path(raw).expanduser()
    return BACKEND_DIR


def resource_dir() -> Path:
    raw = (os.environ.get("JARVIS_RESOURCE_DIR") or "").strip()
    if raw:
        return Path(raw).expanduser()
    return REPO_ROOT


def settings_path() -> Path:
    return data_dir() / "settings.json"


def memory_db_path() -> Path:
    return data_dir() / "memory" / "jarvis.sqlite"


def memory_files_dir() -> Path:
    return data_dir() / "long_term_memory"


def folder_aliases_path() -> Path:
    return data_dir() / "folder_aliases.json"


def credentials_dir() -> Path:
    return data_dir()


def env_path() -> Path:
    return data_dir() / ".env"


def gemini_key_file() -> Path | None:
    raw = (os.environ.get("JARVIS_GEMINI_KEY_FILE") or "").strip()
    return Path(raw) if raw else None


def projects_root() -> Path:
    raw = (os.environ.get("JARVIS_DATA_DIR") or "").strip()
    if raw:
        return Path(raw).expanduser()
    return REPO_ROOT


def cache_root() -> Path:
    """Browser profiles, code runs, and backups. Electron sets JARVIS_CACHE_DIR."""
    raw = (os.environ.get("JARVIS_CACHE_DIR") or "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / "Library" / "Caches" / "JARVIS Beta"


def native_dir() -> Path:
    return resource_dir() / "native"


def packaged() -> bool:
    return (os.environ.get("JARVIS_PACKAGED") or "").strip() == "1"
